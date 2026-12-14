# -*- coding: utf-8 -*-

from psycopg2.extensions import TransactionRollbackError

from odoo import api, fields, models
from odoo.exceptions import ValidationError
from odoo.tools import html_escape
from odoo.tools.float_utils import float_compare, float_is_zero


class DssRequestStock(models.Model):
    """Ajoute à une demande DSS la création de ses mouvements de stock."""

    _inherit = "dss.request"

    # ------------------------------------------------------------------
    # AM-04 : STOCK INSUFFISANT ET RELIQUAT
    # ------------------------------------------------------------------
    def _dss_sortie_consomme_stock(self):
        """Vrai si la demande retire réellement du stock à la validation."""
        # ensure_one() : garantit qu'on traite UNE seule demande. Si le
        # recordset en contient plusieurs, Odoo leve une erreur plutot que
        # d'agir au hasard.
        self.ensure_one()
        # « in (...) » : verifie que le sens fait partie de cette liste.
        return self.sens_mouvement in self._DSS_SENS_QUI_CONSOMMENT

    def _dss_qty_disponible(self, product):
        """Quantité réellement disponible dans l'emplacement source.

        Même règle que dss.request.line.qty_standard : le domaine compare
        l'emplacement exact, les sous-emplacements ne sont pas consolidés.
        """
        self.ensure_one()
        if not self.location_id or not product:
            return 0.0
        # sudo() : lecture seule de disponibilité, sans dépendre des droits
        # Inventory du magasinier ou du chef.
        # read_group(domaine, champs additionnes, champs de groupe) : le 3e
        # argument est vide, donc on demande UN SEUL total. Le resultat est
        # une liste de dictionnaires, vide si aucun quant n'existe.
        quants = self.env["stock.quant"].sudo().read_group(
            [
                ("location_id", "=", self.location_id.id),
                ("product_id", "=", product.id),
            ],
            ["qty"],
            [],
        )
        # Aucun quant trouve : read_group renvoie une liste vide, donc 0.
        if not quants:
            return 0.0
        # quants[0]["qty"] : total du premier (et unique) groupe. Odoo peut
        # renvoyer None (ou False) quand la somme est vide : on force 0.0
        # pour que les comparaisons de stock restent toujours numeriques.
        qty = quants[0].get("qty") or 0.0
        # AM-04 : la scission est supprimee, donc plus aucune reserve de
        # reliquat n'est deduite : la ligne voit tout le stock.
        return max(qty, 0.0)

    # ------------------------------------------------------------------
    # AM-04 (2/2) : MANQUE DE STOCK, MESSAGE UNIQUE ET BLOCAGE A L'ENVOI
    # ------------------------------------------------------------------
    def _dss_qty_disponible_ligne(self, line):
        """Disponibilité d'une ligne : numéros libres ou stock physique."""
        self.ensure_one()
        if line.product_id.tracking == "serial":
            return self._dss_qty_disponible_lot(line)
        return self._dss_qty_disponible(line.product_id)

    def _dss_lots_libres(self, product):
        """Numéros présents à la source et libres pour Odoo.

        Lecture seule des quants : aucune écriture, aucune réservation.
        """
        self.ensure_one()
        if (
            not self.location_id
            or not product
            or product.tracking != "serial"
        ):
            return self.env["stock.production.lot"]
        return self.env["stock.quant"].sudo().search(
            [
                ("location_id", "=", self.location_id.id),
                ("product_id", "=", product.id),
                ("lot_id", "!=", False),
                ("qty", ">", 0),
                ("reservation_id", "=", False),
            ]
        ).mapped("lot_id")

    def _dss_lots_disponibles(self, product):
        """Lots distincts physiquement libres et non retenus par une autre DSS."""
        self.ensure_one()
        lots = self._dss_lots_libres(product)
        if not lots:
            return lots
        domain = [
            ("lot_ids", "in", lots.ids),
            (
                "request_id.state",
                "not in",
                ("brouillon", "rejete", "cloture"),
            ),
        ]
        if self.id and not isinstance(self.id, models.NewId):
            domain.append(("request_id", "!=", self.id))
        retenus = self.env["dss.request.line"].sudo().search(domain).mapped(
            "lot_ids"
        )
        return lots - retenus

    def _dss_lignes_en_manque(self):
        """Lignes dont la quantité demandée dépasse le stock disponible.

        Renvoie une liste de dictionnaires, un par ligne en manque :
        line, product_id, nom, demandee, disponible, manque et message.
        Le stock est relu en direct, sans les droits Inventory de
        l'utilisateur. Seules les sorties sont concernées : un retour de
        matériel fait entrer du stock et n'a jamais de manque.
        """
        self.ensure_one()
        manques = []
        if not self._dss_sortie_consomme_stock():
            return manques
        formateur = self._dss_format_quantite
        if not self.location_id:
            for line in self.line_ids:
                if (
                    not line.product_id
                    or line.product_id.tracking != "serial"
                    or line.is_retour_complement
                    or float_is_zero(
                        line.qty_demandee - len(line.lot_ids),
                        precision_digits=6,
                    )
                ):
                    continue
                manques.append(
                    {
                        "line": line,
                        "product_id": line.product_id.id,
                        "nom": line.product_id.display_name or u"",
                        "demandee": line.qty_demandee,
                        "disponible": 0.0,
                        "manque": 0.0,
                        "message": (
                            u"Article %s : %s numéros demandés, "
                            u"%s sélectionnés."
                            % (
                                line.product_id.display_name or u"",
                                formateur(line.qty_demandee),
                                len(line.lot_ids),
                            )
                        ),
                    }
                )
            return manques
        for line in self.line_ids:
            if not line.product_id:
                continue
            # Chaque ligne passe par le point d'extension ci-dessus.
            disponible = self._dss_qty_disponible_ligne(line)
            demandee = line.qty_demandee
            manque = max(demandee - disponible, 0.0)
            messages = []
            if float_compare(manque, 0.0, precision_digits=2) > 0:
                messages.append(
                    u"Le stock n'est pas suffisant pour l'article %s : "
                    u"la quantité disponible est %s, il manque %s."
                    % (
                        line.product_id.display_name or u"",
                        formateur(disponible),
                        formateur(manque),
                    )
                )
            if (
                line.product_id.tracking == "serial"
                and not line.is_retour_complement
                and not float_is_zero(
                    demandee - len(line.lot_ids),
                    precision_digits=6,
                )
            ):
                messages.append(
                    u"Article %s : %s numéros demandés, %s sélectionnés."
                    % (
                        line.product_id.display_name or u"",
                        formateur(demandee),
                        len(line.lot_ids),
                    )
                )
            if not messages:
                continue
            manques.append(
                {
                    "line": line,
                    "product_id": line.product_id.id,
                    "nom": line.product_id.display_name or u"",
                    "demandee": demandee,
                    "disponible": disponible,
                    "manque": manque,
                    "message": u"\n".join(messages),
                }
            )
        return manques

    def _dss_message_manque(self, manques):
        """Message unique : une phrase par article, puis un conseil unique."""
        self.ensure_one()
        if not manques:
            return u""
        phrases = [item["message"] for item in manques]
        if len(manques) > 1:
            phrases.append(
                u"Veuillez modifier la quantité demandée de ces articles si "
                u"vous voulez quand même faire la demande, ou attendre le "
                u"réapprovisionnement."
            )
        else:
            phrases.append(
                u"Veuillez modifier la quantité demandée de cet article si "
                u"vous voulez quand même faire la demande, ou attendre le "
                u"réapprovisionnement."
            )
        # « \n » : le bandeau l'affiche grace a white-space: pre-line.
        return u"\n".join(phrases)

    def _dss_controles_avant_envoi(self):
        """Contrôles bloquants du passage brouillon -> étape suivante.

        Le contrôle relit le stock et vérifie les numéros au moment du clic.
        """
        self.ensure_one()
        self._dss_verifier_series_avant_envoi()
        manques = self._dss_lignes_en_manque()
        if manques:
            raise ValidationError(self._dss_message_manque(manques))

    def _dss_verrouiller_lots(self, lots):
        """Réserve les numéros de série pour la transaction en cours.

        POURQUOI UNE MISE À JOUR ET PAS SEULEMENT « FOR UPDATE »
        Odoo 10 travaille en REPEATABLE READ : chaque transaction garde un
        instantané pris à sa première requête. Un simple verrou de lecture
        attend la transaction concurrente, puis relit l'ancienne version de
        la ligne d'autrui (état « brouillon ») et ne voit donc aucun
        conflit : deux DSS pouvaient réserver le même numéro.
        La mise à jour technique crée une nouvelle version des lignes de
        numéro. La transaction qui attend le verrou échoue alors en erreur
        de sérialisation au lieu de lire un état périmé. Le point de
        sauvegarde permet de convertir cette erreur en refus lisible.
        """
        self.ensure_one()
        if not lots:
            return
        try:
            with self.env.cr.savepoint():
                self.env.cr.execute(
                    """
                    SELECT id
                      FROM stock_production_lot
                     WHERE id IN %s
                     ORDER BY id
                       FOR UPDATE
                    """,
                    (tuple(lots.ids),),
                )
                # Écriture volontairement neutre : seule la nouvelle version
                # de la ligne compte, aucune donnée métier ne change.
                self.env.cr.execute(
                    """
                    UPDATE stock_production_lot
                       SET write_date = write_date
                     WHERE id IN %s
                    """,
                    (tuple(lots.ids),),
                )
        except TransactionRollbackError:
            raise ValidationError(
                u"Les numéros de série de la DSS %s sont en cours de "
                u"traitement par une autre demande. Rechargez la fiche et "
                u"réessayez." % (self.name or u"sans référence")
            )

    def _dss_verifier_series_avant_envoi(self):
        """Verrouille les numéros et refuse ceux retenus par une DSS envoyée."""
        self.ensure_one()
        lots = self._dss_lignes_series_sortie().mapped("lot_ids").sorted(
            key=lambda lot: lot.id
        )
        if not lots:
            return
        self._dss_verrouiller_lots(lots)
        for lot in lots:
            autre = self.env["dss.request.line"].sudo().search(
                [
                    ("lot_ids", "in", [lot.id]),
                    ("request_id", "!=", self.id),
                    (
                        "request_id.state",
                        "not in",
                        ("brouillon", "rejete", "cloture"),
                    ),
                ],
                limit=1,
            )
            if autre:
                raise ValidationError(
                    u"Le numéro de série %s est déjà retenu par la DSS %s."
                    % (lot.name, autre.request_id.name or u"sans référence")
                )

    def _dss_ordre_envoi(self):
        """Clé d'ancienneté d'une DSS envoyée : date d'envoi, puis id.

        Sert au départage quand deux DSS envoyées retiennent le même numéro.
        """
        self.ensure_one()
        return (
            self.date_soumission or self.create_date or u"",
            self.id,
        )

    def _dss_lignes_series_sortie(self):
        self.ensure_one()
        if (
            self.type_intervention == "retour_materiel"
            or not self._dss_sortie_consomme_stock()
        ):
            return self.env["dss.request.line"]
        return self.line_ids.filtered(
            lambda line: (
                not line.is_retour_complement
                and line.product_id.tracking == "serial"
            )
        )

    def _dss_verifier_series_avant_validation(self, verifier_sortie=False):
        """Vérifie et verrouille les numéros qui seront sortis."""
        self.ensure_one()
        lignes = self._dss_lignes_series_sortie()
        if not lignes:
            return
        if not self.location_id:
            raise ValidationError(
                u"Un emplacement source est requis pour vérifier les numéros "
                u"de série de la DSS %s." % (self.name or u"sans référence")
            )

        lots_selectionnes = lignes.mapped("lot_ids").sorted(
            key=lambda lot: lot.id
        )
        if lots_selectionnes:
            self._dss_verrouiller_lots(lots_selectionnes)

        for ligne in lignes:
            lots = ligne.lot_ids
            if not lots:
                raise ValidationError(
                    u"Numéro de série manquant pour l'article %s (DSS %s)."
                    % (
                        ligne.product_id.name or u"sans article",
                        self.name or u"sans référence",
                    )
                )
            if not float_is_zero(
                (ligne.qty_sortie if (verifier_sortie and self.is_qty_modified)
                 else ligne.qty_demandee) - len(lots), precision_digits=6
            ):
                raise ValidationError(
                    u"Article %s : %s numéros demandés, %s sélectionnés."
                    % (
                        ligne.product_id.name or u"sans article",
                        self._dss_format_quantite(ligne.qty_demandee),
                        len(lots),
                    )
                )
            qty_sortie = ligne.qty_sortie
            if verifier_sortie and not self.is_qty_modified:
                qty_sortie = ligne.qty_demandee
            if verifier_sortie and not float_is_zero(
                qty_sortie - len(lots), precision_digits=6
            ):
                raise ValidationError(
                    u"Article %s : %s numéros sélectionnés, alors que la "
                    u"quantité à sortir est %s. Ajustez les numéros de "
                    u"série de la ligne, ou la quantité à sortir avec "
                    u"« Modifier Qte » (DSS %s)."
                    % (
                        ligne.product_id.name or u"sans article",
                        len(lots),
                        self._dss_format_quantite(qty_sortie),
                        self.name or u"sans référence",
                    )
                )
            for lot in lots:
                lot = lot.sudo()
                if lot.product_id.id != ligne.product_id.id:
                    raise ValidationError(
                        u"Le numéro de série %s ne correspond pas à l'article %s "
                        u"(DSS %s)."
                        % (
                            lot.name,
                            ligne.product_id.name or u"sans article",
                            self.name or u"sans référence",
                        )
                    )
                autres = self.env["dss.request.line"].sudo().search(
                    [
                        ("lot_ids", "in", [lot.id]),
                        ("request_id", "!=", self.id),
                        (
                            "request_id.state",
                            "not in",
                            ("brouillon", "rejete", "cloture"),
                        ),
                    ]
                )
                # Départage : quand plusieurs DSS envoyées retiennent déjà le
                # même numéro (cas d'une donnée créée avant le correctif), la
                # plus ancienne garde le numéro ; les autres sont refusées en
                # citant cette DSS. Sans ce départage, les deux validations
                # s'annulaient et aucune ne pouvait aboutir.
                gardiens = autres.filtered(
                    lambda line: (
                        line.request_id._dss_ordre_envoi()
                        < self._dss_ordre_envoi()
                    )
                )
                if gardiens:
                    autre = gardiens.sorted(
                        key=lambda line: line.request_id._dss_ordre_envoi()
                    )[0]
                    raise ValidationError(
                        u"Le numéro de série %s est retenu par la DSS %s."
                        % (
                            lot.name,
                            autre.request_id.name or u"sans référence",
                        )
                    )

        # Verrouille les quants dans un ordre stable jusqu'à la fin de la
        # transaction, afin que deux validations ne réservent pas le même SN.
        for ligne in sorted(lignes, key=lambda item: (item.lot_ids.ids, item.id)):
            for lot in ligne.lot_ids.sorted(key=lambda item: item.id):
                self.env.cr.execute(
                    """
                    SELECT id, qty
                      FROM stock_quant
                     WHERE product_id = %s
                       AND location_id = %s
                       AND lot_id = %s
                       AND qty > 0
                       AND reservation_id IS NULL
                     ORDER BY id
                       FOR UPDATE
                    """,
                    (
                        ligne.product_id.id,
                        self.location_id.id,
                        lot.id,
                    ),
                )
                quants = self.env.cr.fetchall()
                quantite_disponible = sum(quant[1] for quant in quants)
                if float_compare(
                    quantite_disponible, 1.0, precision_digits=2
                ) < 0:
                    raise ValidationError(
                        u"Le numéro de série %s de l'article %s n'est plus "
                        u"disponible dans l'emplacement source de la DSS %s."
                        % (
                            lot.sudo().name,
                            ligne.product_id.name or u"sans article",
                            self.name or u"sans référence",
                        )
                    )

    def _dss_qty_disponible_lot(self, line):
        """Nombre de numéros libres pour l'article et la DSS."""
        self.ensure_one()
        if not self.location_id or not line.product_id:
            return 0.0
        return float(len(self._dss_lots_disponibles(line.product_id)))

    def _dss_disponibilites_lignes(self, lines):
        """Disponibilité de chaque ligne selon sa règle de suivi.

        Renvoie un dictionnaire {id ligne: quantité disponible} :
          - ligne sérialisée : nombre de numéros présents et disponibles ;
          - ligne sans numéro : stock total de l'article.

        Même résultat que qty_dispo et le manque enregistré. Les lignes
        sérialisées d'un même article partagent leur calcul.
        """
        self.ensure_one()
        if not self.location_id:
            return dict((line.id, 0.0) for line in lines)
        Quant = self.env["stock.quant"].sudo()
        resultat = {}
        lignes_serie = lines.filtered(
            lambda line: (
                line.product_id and line.product_id.tracking == "serial"
            )
        )
        lignes_article = lines.filtered(
            lambda line: (
                line.product_id and line.product_id.tracking != "serial"
            )
        )
        disponibilites_serie = {}
        for line in lignes_serie:
            product_id = line.product_id.id
            if product_id not in disponibilites_serie:
                disponibilites_serie[product_id] = float(
                    len(self._dss_lots_disponibles(line.product_id))
                )
            resultat[line.id] = disponibilites_serie[product_id]
        produits = lignes_article.mapped("product_id").ids
        if produits:
            groupes = Quant.read_group(
                [
                    ("location_id", "=", self.location_id.id),
                    ("product_id", "in", produits),
                ],
                ["qty", "product_id"],
                ["product_id"],
                lazy=False,
            )
            stocks = {}
            for groupe in groupes:
                stocks[groupe["product_id"][0]] = groupe.get("qty") or 0.0
            for line in lignes_article:
                resultat[line.id] = max(
                    stocks.get(line.product_id.id, 0.0), 0.0
                )
        return resultat

    def _dss_figer_stock_validation_magasin(self):
        """Fige le stock disponible AVANT le mouvement de la validation Magasin.

        Chaque ligne recoit la disponibilite calculee par la meme methode que
        qty_dispo (_dss_qty_disponible), puis ses champs d'alerte sont remis a
        zero. La demande porte la date du figeage : a partir de la, plus aucun
        recalcul ne compare la DSS au stock deja consomme.
        """
        self.ensure_one()
        # La meme regle que qty_dispo : nombre de numeros libres ou stock
        # total de l'article, selon le suivi.
        disponibles = self._dss_disponibilites_lignes(self.line_ids)
        for line in self.line_ids:
            quantite_figee = disponibles.get(line.id, 0.0)
            # Le contexte evite que l'ecriture technique ne rappelle
            # _rafraichir_alerte_stock() ligne par ligne.
            line.sudo().with_context(dss_alerte_stock_refresh=True).write(
                {
                    "qty_dispo_figee": quantite_figee,
                    "manque_enreg": 0.0,
                    "alerte_enreg": False,
                }
            )
        self.sudo().with_context(dss_alerte_stock_refresh=True).write(
            {
                "date_stock_fige": fields.Datetime.now(),
                "a_manque_stock": False,
                # Le bandeau est deja masque par a_manque_stock ; on vide
                # aussi son texte pour ne laisser aucune alerte perimee.
                "resume_alerte": False,
            }
        )

    def _dss_defiger_stock_validation_magasin(self):
        """Retire le figeage quand la demande revient avant le Magasin.

        Appelee par le retour du Chef Magasin et par le rejet de la
        validation finale : la demande redevient une DSS en attente, donc
        comparable au stock actuel.
        """
        self.ensure_one()
        self.sudo().with_context(dss_alerte_stock_refresh=True).write(
            {
                "date_stock_fige": False,
                "a_manque_stock": False,
                "resume_alerte": False,
            }
        )
        self._rafraichir_alerte_stock()

    def _dss_plafonner_sorties(self):
        """Ramène chaque quantité sortie au stock réellement disponible.

        Dernier rempart contre un stock négatif : même si une quantité a été
        forcée par un appel direct (script, import), aucun mouvement ne peut
        dépasser ce que l'emplacement contient.
        """
        self.ensure_one()
        details = []
        for line in self.line_ids:
            # Une quantite nulle ou negative n'a rien a plafonner.
            if float_compare(line.qty_sortie, 0.0, precision_digits=2) <= 0:
                continue
            disponible = self._dss_qty_disponible(line.product_id)
            if float_compare(line.qty_sortie, disponible, precision_digits=2) > 0:
                quantite_demandee = line.qty_sortie
                # write() refuse toute quantité hors brouillon ou Validation
                # Stock : le contexte du workflow autorise cette correction
                # technique, déjà contrôlée par l'étape courante.
                # max(disponible, 0.0) : jamais de quantite negative.
                line._dss_write_workflow({"qty_sortie": max(disponible, 0.0)})
                # html_escape : neutralise < et > pour qu'un nom d'article
                # ne puisse pas injecter du HTML dans l'historique.
                details.append(
                    u"%s : sortie plafonnée à %s au lieu de %s."
                    % (
                        html_escape(line.product_id.name or u""),
                        self._dss_format_quantite(disponible),
                        self._dss_format_quantite(quantite_demandee),
                    )
                )
        if details:
            # message_post : ajoute une note dans le chatter de la demande.
            # subtype="mail.mt_note" : note interne, pas un courriel.
            self.message_post(
                body=(
                    u"<b>Stock insuffisant</b><br/>%s<br/>"
                    u"La quantité non servie doit être traitée dans une "
                    u"nouvelle DSS."
                ) % u"<br/>".join(details),
                subtype="mail.mt_note",
            )

    def _dss_plafonner_avant_validation(self):
        """Contrôle le stock juste avant la validation du Magasin.

        Les quantités sorties sont plafonnées au stock réellement présent,
        afin de ne jamais créer de mouvement au-delà du réel. Plus aucun
        refus : la scission et le reliquat sont supprimés.
        """
        self.ensure_one()
        # Les entrees (retour de materiel) ne consomment pas de stock :
        # il n'y a rien a controler.
        if not self._dss_sortie_consomme_stock():
            return
        # AM-04 : la demande est toujours ramenee au stock reel.
        self._dss_plafonner_sorties()

    def _generer_mouvement_retour_cloture(self):
        """Réintègre les retours de clôture dans l'emplacement source."""
        self.ensure_one()
        request = self.sudo()
        lignes_a_traiter = request.line_ids.filtered(
            lambda line: line.qty_retour > 0
        )
        if not lignes_a_traiter:
            return False
        if not request.location_id or request.location_id.usage != "internal":
            raise ValidationError(
                u"Un emplacement source interne est requis pour enregistrer le retour."
            )

        is_transfert = request.sens_mouvement == "Transfert"
        if is_transfert:
            # Un approvisionnement distant a déjà déplacé le matériel vers
            # l'emplacement destination. Le retour est donc un transfert
            # interne de cet emplacement vers l'emplacement source d'origine,
            # et non une entrée depuis un emplacement client.
            if (
                not request.location_dest_id
                or request.location_dest_id.usage != "internal"
            ):
                raise ValidationError(
                    u"Un emplacement destination interne est requis pour "
                    u"enregistrer le retour d'un approvisionnement distant."
                )
            emplacement_source = request.location_dest_id
            emplacement_destination = request.location_id
            code_picking = "internal"
            partenaire = request.env["res.partner"]
        else:
            # Une sortie seule ramène le matériel depuis l'emplacement client.
            emplacement_source = request.partner_id.property_stock_customer
            if not emplacement_source:
                emplacement_source = request.env.ref(
                    "stock.stock_location_customers"
                )
            emplacement_destination = request.location_id
            code_picking = "incoming"
            partenaire = request.partner_id

        picking_type = request.env["stock.picking.type"].search(
            [("code", "=", code_picking)], limit=1
        )
        if not picking_type:
            raise ValidationError(
                u"Aucun type de transfert %s n'est configuré pour le retour."
                % (u"interne" if is_transfert else u"entrant")
            )

        picking = request.env["stock.picking"].create(
            {
                "partner_id": partenaire.id if partenaire else False,
                "picking_type_id": picking_type.id,
                "location_id": emplacement_source.id,
                "location_dest_id": emplacement_destination.id,
                "origin": request.name,
            }
        )
        for line in lignes_a_traiter:
            request.env["stock.move"].create(
                {
                    "name": line.product_id.name,
                    "product_id": line.product_id.id,
                    "product_uom_qty": line.qty_retour,
                    "product_uom": line.product_id.uom_id.id,
                    "location_id": emplacement_source.id,
                    "location_dest_id": emplacement_destination.id,
                    "picking_id": picking.id,
                }
            )
        picking.action_confirm()
        picking.action_assign()
        picking.action_done()
        request.picking_retour_cloture_id = picking.id
        return picking

    def _generer_mouvement_retour_basculement(self, lignes_retour):
        """Enregistre le retour Basculement sans écraser la sortie initiale.

        Cette méthode est volontairement distincte de
        _generer_mouvement_entree() : cette dernière écrit son transfert dans
        picking_id, qui doit ici continuer à désigner la sortie. L'appelant
        conserve le nouveau transfert dans picking_retour_id.
        """
        self.ensure_one()
        # Le contrôle du groupe DSS / Magasin a déjà été effectué par
        # action_confirmer_retour(). sudo() permet ensuite à Odoo de créer et
        # terminer le transfert, comme pour le retour de clôture existant.
        request = self.sudo()
        # On reprend EXACTEMENT les lignes validées par
        # action_confirmer_retour(). Un nouveau filtrage brut « qty_retour > 0 »
        # créerait par exemple un mouvement pour 0.001 alors que la validation
        # à deux décimales a déjà écarté cette ligne du récapitulatif.
        lignes_a_traiter = lignes_retour
        if not lignes_a_traiter:
            raise ValidationError(
                u"Aucune quantité positive ne permet de créer le retour."
            )
        if not request.location_id or request.location_id.usage != "internal":
            raise ValidationError(
                u"Un emplacement interne est requis comme destination du retour."
            )

        # Le matériel revient réellement de l'emplacement client vers le stock
        # interne de la demande. Aucun stock.quant n'est écrit directement.
        emplacement_source = request.partner_id.property_stock_customer
        if not emplacement_source:
            emplacement_source = request.env.ref(
                "stock.stock_location_customers"
            )
        emplacement_destination = request.location_id

        picking_type = request.env["stock.picking.type"].search(
            [("code", "=", "incoming")], limit=1
        )
        if not picking_type:
            raise ValidationError(
                u"Aucun type de transfert entrant n'est configuré pour le retour."
            )

        picking = request.env["stock.picking"].create({
            "partner_id": request.partner_id.id,
            "picking_type_id": picking_type.id,
            "location_id": emplacement_source.id,
            "location_dest_id": emplacement_destination.id,
            "origin": request.name,
        })
        for line in lignes_a_traiter:
            request.env["stock.move"].create({
                "name": line.product_id.name,
                "product_id": line.product_id.id,
                "product_uom_qty": line.qty_retour,
                "product_uom": line.product_id.uom_id.id,
                "location_id": emplacement_source.id,
                "location_dest_id": emplacement_destination.id,
                "picking_id": picking.id,
            })

        # Le stock est mis à jour par le cycle standard Odoo : confirmation,
        # réservation puis validation effective du transfert entrant.
        picking.action_confirm()
        picking.action_assign()
        picking.action_done()
        return picking

    def _dss_renseigner_lots_operations(self, picking):
        """Fait correspondre les numéros des opérations aux mouvements DSS."""
        serial_moves = picking.move_lines.filtered(
            lambda move: (
                move.product_id.tracking == "serial"
                and move.restrict_lot_id
            )
        )
        if not serial_moves:
            return
        for operation in picking.pack_operation_ids:
            liens = operation.linked_move_operation_ids.filtered(
                lambda link: (
                    link.move_id.product_id.tracking == "serial"
                    and link.move_id.restrict_lot_id
                )
            )
            if not liens:
                continue
            lots_quantites = {}
            for lien in liens:
                lot_id = lien.move_id.restrict_lot_id.id
                quantite = lien.move_id.product_id.uom_id._compute_quantity(
                    lien.qty, operation.product_uom_id
                )
                lots_quantites[lot_id] = (
                    lots_quantites.get(lot_id, 0.0) + quantite
                )
            quantite_totale = sum(lots_quantites.values())
            if float_compare(
                quantite_totale,
                operation.product_qty,
                precision_rounding=operation.product_uom_id.rounding,
            ) != 0:
                raise ValidationError(
                    u"Les numéros de série réservés ne correspondent pas "
                    u"aux quantités du transfert %s."
                    % (picking.name or picking.origin or u"")
                )
            commandes_lots = [(5, 0, 0)]
            for lot_id, quantite in lots_quantites.items():
                commandes_lots.append(
                    (
                        0,
                        0,
                        {
                            "lot_id": lot_id,
                            "qty": quantite,
                            "qty_todo": quantite,
                        },
                    )
                )
            operation.write(
                {
                    "pack_lot_ids": commandes_lots,
                    "qty_done": quantite_totale,
                }
            )

    def _generer_mouvement_sortie(self):
        """Transfère les quantités sorties de l'emplacement vers le client."""
        # Cette méthode traite une seule demande, condition nécessaire à ensure_one().
        self.ensure_one()
        # env donne accès aux modèles Odoo ; ces variables sont des modèles ORM, pas des lignes.
        StockMove = self.env["stock.move"]
        StockPicking = self.env["stock.picking"]

        # filtered() garde les lignes dont la quantité à sortir est strictement positive.
        # La fonction lambda reçoit chaque ligne et fournit le critère de filtrage.
        lignes_a_traiter = self.line_ids.filtered(lambda l: l.qty_sortie > 0)
        if not lignes_a_traiter:
            # Aucun mouvement n'est nécessaire si aucune ligne n'a de quantité à sortir.
            return

        # AM-04 : la sortie ne dépasse JAMAIS le stock réellement présent.
        # _dss_plafonner_avant_validation() a déjà plafonné les quantités
        # Validation Stock ; ce second contrôle protège les appels directs
        # (script, reprise de données) et interdit tout stock négatif.
        # float_compare(...) > 0 : la quantite sortie depasse le disponible.
        for ligne in lignes_a_traiter:
            qty_disponible = self._dss_qty_disponible(ligne.product_id)
            if (
                float_compare(
                    ligne.qty_sortie, qty_disponible, precision_digits=2
                )
                > 0
            ):
                ligne._dss_write_workflow(
                    {"qty_sortie": max(qty_disponible, 0.0)}
                )
        # Une ligne ramenée à zéro ne produit aucun mouvement.
        # filtered(lambda l: l.qty_sortie > 0) : ne garde que les lignes qui
        # ont encore une quantite a sortir.
        lignes_a_traiter = self.line_ids.filtered(lambda l: l.qty_sortie > 0)
        if not lignes_a_traiter:
            return
        # Odoo peut définir un emplacement client propre au partenaire.
        emplacement_destination = self.partner_id.property_stock_customer
        if not emplacement_destination:
            # ref() charge l'emplacement client standard à partir de son identifiant XML externe.
            emplacement_destination = self.env.ref("stock.stock_location_customers")
        # Recherche le type de transfert sortant ; limit=1 évite de retourner plusieurs résultats.
        picking_type = self.env["stock.picking.type"].search(
            [("code", "=", "outgoing")], limit=1
        )
        # create() crée l'en-tête du transfert et renvoie l'enregistrement obtenu.
        picking = StockPicking.create(
            {
                "partner_id": self.partner_id.id,
                "picking_type_id": picking_type.id,
                "location_id": self.location_id.id,
                "location_dest_id": emplacement_destination.id,
                "origin": self.name,
            }
        )
        # Chaque ligne DSS devient un mouvement de stock lié à l'en-tête créé plus haut.
        for ligne in lignes_a_traiter:
            lots = (
                ligne.lot_ids
                if (
                    ligne.product_id.tracking == "serial"
                    and not ligne.is_retour_complement
                )
                else self.env["stock.production.lot"]
            )
            if lots:
                for lot in lots.sorted(key=lambda item: item.id):
                    StockMove.create(
                        {
                            "name": ligne.product_id.name,
                            "product_id": ligne.product_id.id,
                            "product_uom_qty": 1.0,
                            "product_uom": ligne.product_id.uom_id.id,
                            "location_id": self.location_id.id,
                            "location_dest_id": emplacement_destination.id,
                            "picking_id": picking.id,
                            "restrict_lot_id": lot.id,
                        }
                    )
            else:
                StockMove.create(
                    {
                        "name": ligne.product_id.name,
                        "product_id": ligne.product_id.id,
                        "product_uom_qty": ligne.qty_sortie,
                        "product_uom": ligne.product_id.uom_id.id,
                        "location_id": self.location_id.id,
                        "location_dest_id": emplacement_destination.id,
                        "picking_id": picking.id,
                    }
                )
        # Ces actions Odoo confirment, réservent puis terminent réellement le transfert.
        picking.action_confirm()
        picking.action_assign()
        self._dss_renseigner_lots_operations(picking)
        picking.action_done()
        # Conserve le lien vers le transfert pour le retrouver depuis la demande DSS.
        self.picking_id = picking.id

    def _generer_mouvement_entree(self):
        """Réintègre dans le stock les quantités retournées par le client."""
        # Un seul dossier est traité à la fois ; les lignes sont filtrées sur la quantité retournée.
        self.ensure_one()
        StockMove = self.env["stock.move"]
        StockPicking = self.env["stock.picking"]

        # filtered() conserve uniquement les lignes dont le retour est supérieur à zéro.
        lignes_a_traiter = self.line_ids.filtered(lambda l: l.qty_retour > 0)
        if not lignes_a_traiter:
            # Rien à réintégrer : la méthode se termine sans créer de transfert vide.
            return

        # Le client est la source du retour ; le stock interne de la demande en est la destination.
        emplacement_source = self.partner_id.property_stock_customer
        if not emplacement_source:
            # En l'absence de configuration partenaire, utilise l'emplacement client standard d'Odoo.
            emplacement_source = self.env.ref("stock.stock_location_customers")
        # Le code incoming désigne un transfert entrant dans la configuration de stock Odoo.
        picking_type = self.env["stock.picking.type"].search(
            [("code", "=", "incoming")], limit=1
        )
        # Crée le transfert entrant avec ses emplacements et l'origine de la demande.
        picking = StockPicking.create(
            {
                "partner_id": self.partner_id.id,
                "picking_type_id": picking_type.id,
                "location_id": emplacement_source.id,
                "location_dest_id": self.location_id.id,
                "origin": self.name,
            }
        )
        # Crée un mouvement par article retourné, avec son unité de mesure d'origine.
        for ligne in lignes_a_traiter:
            StockMove.create(
                {
                    "name": ligne.product_id.name,
                    "product_id": ligne.product_id.id,
                    "product_uom_qty": ligne.qty_retour,
                    "product_uom": ligne.product_id.uom_id.id,
                    "location_id": emplacement_source.id,
                    "location_dest_id": self.location_id.id,
                    "picking_id": picking.id,
                }
            )
        # Confirme, réserve puis valide le transfert selon le cycle standard d'Odoo 10.
        picking.action_confirm()
        picking.action_assign()
        picking.action_done()
        # Le champ permet de consulter le transfert depuis la demande.
        self.picking_id = picking.id

    def _generer_mouvement_transfert(self):
        """Déplace les quantités entre deux emplacements internes de stock."""
        # Un seul dossier est traité à la fois ; l'ORM fournit ensuite ses lignes et ses emplacements.
        self.ensure_one()
        StockMove = self.env["stock.move"]
        StockPicking = self.env["stock.picking"]

        # Pour un transfert interne, la quantité déplacée est portée par qty_sortie.
        lignes_a_traiter = self.line_ids.filtered(lambda l: l.qty_sortie > 0)
        if not lignes_a_traiter:
            # Aucun article à transférer : ne crée pas d'opération vide.
            return
        if not self.location_dest_id:
            # La destination doit être définie avant de pouvoir construire un mouvement interne.
            raise ValidationError(
                "L emplacement destination est obligatoire pour un Transfert."
            )
        # AM-04 : même plafond que pour une sortie, pour ne jamais transférer
        # plus que le stock réel de l'emplacement source.
        # float_compare(...) > 0 : la quantite demandee depasse le stock.
        for ligne in lignes_a_traiter:
            qty_disponible = self._dss_qty_disponible(ligne.product_id)
            if (
                float_compare(
                    ligne.qty_sortie, qty_disponible, precision_digits=2
                )
                > 0
            ):
                ligne._dss_write_workflow(
                    {"qty_sortie": max(qty_disponible, 0.0)}
                )
        lignes_a_traiter = self.line_ids.filtered(lambda l: l.qty_sortie > 0)
        if not lignes_a_traiter:
            return
        # Le code internal demande à Odoo un type de transfert entre emplacements internes.
        picking_type = self.env["stock.picking.type"].search(
            [("code", "=", "internal")], limit=1
        )
        # L'en-tête du transfert relie l'emplacement source à l'emplacement destination.
        picking = StockPicking.create(
            {
                "picking_type_id": picking_type.id,
                "location_id": self.location_id.id,
                "location_dest_id": self.location_dest_id.id,
                "origin": self.name,
            }
        )
        # Chaque article devient un mouvement rattaché à ce transfert interne.
        for ligne in lignes_a_traiter:
            lots = (
                ligne.lot_ids
                if (
                    ligne.product_id.tracking == "serial"
                    and not ligne.is_retour_complement
                )
                else self.env["stock.production.lot"]
            )
            if lots:
                for lot in lots.sorted(key=lambda item: item.id):
                    StockMove.create(
                        {
                            "name": ligne.product_id.name,
                            "product_id": ligne.product_id.id,
                            "product_uom_qty": 1.0,
                            "product_uom": ligne.product_id.uom_id.id,
                            "location_id": self.location_id.id,
                            "location_dest_id": self.location_dest_id.id,
                            "picking_id": picking.id,
                            "restrict_lot_id": lot.id,
                        }
                    )
            else:
                StockMove.create(
                    {
                        "name": ligne.product_id.name,
                        "product_id": ligne.product_id.id,
                        "product_uom_qty": ligne.qty_sortie,
                        "product_uom": ligne.product_id.uom_id.id,
                        "location_id": self.location_id.id,
                        "location_dest_id": self.location_dest_id.id,
                        "picking_id": picking.id,
                    }
                )
        # Termine le cycle standard : confirmation, réservation, puis validation du transfert.
        picking.action_confirm()
        picking.action_assign()
        self._dss_renseigner_lots_operations(picking)
        picking.action_done()
        # Enregistre le transfert créé sur la demande DSS.
        self.picking_id = picking.id

