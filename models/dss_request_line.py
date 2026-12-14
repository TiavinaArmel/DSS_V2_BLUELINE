# -*- coding: utf-8 -*-

from odoo import (
    SUPERUSER_ID,
    models,
    fields,
    api,
)

# AccessError : refuse une action interdite à l'utilisateur connecté.
# ValidationError : refuse une donnée métier invalide et annule l'écriture.
from odoo.exceptions import AccessError, ValidationError

# float_compare : compare deux décimaux en respectant une précision donnée.
# Indispensable ici, car comparer des flottants avec < 0 peut refuser -0.001
# à cause des arrondis internes de Python.
from odoo.tools.float_utils import float_compare, float_is_zero
from odoo.tools import html_escape


class DssRequestLine(
    models.Model
):  # Nom de la classe Python, représente une ligne d'article à l'intérieur d'une
    # demande DSS (le dss.request)
    _name = "dss.request.line"  # nom technique du modèle utilisé par Odoo == nom de la table dans PostgreSQL
    _description = (
        "Ligne de DSS"  # une DSS Request Line est une ligne qui se trouve dans un DSS
    )
    # une ligne contient un article et ses caractéristiques de demande

    # champ de relation : request_id, clé étrangère qui référence dss.request
    # depuis le modèle dss.request.line (crée la colonne request_id dans la
    # table dss_request_line en base PostgreSQL)
    request_id = fields.Many2one(
        "dss.request",
        string="Demande DSS",
        ondelete="cascade",  # à la suppression du parent dss.request, cette ligne
        # sera supprimée aussi : pas de ligne orpheline
    )
    # champ de relation product_id qui se réfère à un article, dans le modèle
    # standard d'Odoo pour les articles/produits
    product_id = fields.Many2one("product.product", string="Article", required=True)
    # Suivi de l'article : pilote l'affichage du numero de serie.
    tracking = fields.Selection(
        related="product_id.tracking",
        string="Suivi",
        readonly=True,
    )
    peut_selectionner_series = fields.Boolean(
        string=u"Peut sélectionner les numéros de série",
        compute="_compute_peut_selectionner_series",
    )
    # Numéros de série exacts à sortir. Un numéro est unique par ligne.
    lot_ids = fields.Many2many(
        "stock.production.lot",
        "dss_request_line_lot_rel",
        "line_id",
        "lot_id",
        string=u"Numéros de série",
        copy=False,
    )
    lot_ids_resume = fields.Char(
        string=u"N° de série",
        compute="_compute_lot_ids_resume",
    )

    # champ de type décimal CALCULÉ (compute=...) : sa valeur n'est pas saisie
    # à la main par l'utilisateur mais calculée automatiquement par la méthode
    # _compute_qty_standard, et le résultat du calcul est sauvegardé en base
    # (store=True)
    qty_standard = fields.Float(
        string="Qte Disponible", compute="_compute_qty_standard", store=True
    )
    # ------------------------------------------------------------------
    # AM-04 : STOCK INSUFFISANT
    # Ces champs sont calcules et non stockes : ils relisent toujours le
    # stock reel, si bien que l'alerte disparait des le reapprovisionnement.
    # ------------------------------------------------------------------
    # compute="..." : en Odoo 10, on donne le NOM de la méthode sous forme
    # de texte (les versions récentes acceptent la fonction directement).
    # store=False : aucune colonne en base, la valeur est recalculée à
    # chaque lecture, donc toujours à jour par rapport au stock.
    qty_dispo = fields.Float(
        string=u"Qte disponible",
        compute="_compute_qty_dispo",
        store=False,
    )
    # Colonne unique de la vue : le stock actuel avant la validation
    # Magasin, la valeur figee ensuite. Aucune couleur apres le figement.
    qty_dispo_affichee = fields.Float(
        string=u"Qté dispo",
        compute="_compute_qty_dispo_affichee",
        store=False,
    )
    # ------------------------------------------------------------------
    # AM-04 : RESULTAT ECRIT A LA SAUVEGARDE (et non plus a la saisie)
    # Ces deux champs sont STOCKES : leur valeur ne change qu'apres un
    # create() ou un write(), via dss.request._rafraichir_alerte_stock().
    # La saisie reste donc parfaitement libre : ni alerte, ni ligne rouge,
    # ni bouton « Scinder la demande » avant l'enregistrement.
    # ------------------------------------------------------------------
    manque_enreg = fields.Float(
        string=u"Qte manquante",
        default=0.0,
        readonly=True,
        copy=False,
    )
    alerte_enreg = fields.Char(
        string=u"Alerte stock",
        readonly=True,
        copy=False,
    )
    # Stock disponible au moment exact de la validation Magasin, avant le
    # mouvement de sortie. Vide sur une DSS jamais validee (et sur les DSS
    # validees avant la 2.33 : aucun remplissage retroactif).
    qty_dispo_figee = fields.Float(
        string=u"Stock à la validation",
        digits=(16, 2),
        copy=False,
    )
    # Vrai des que la demande parente a fige son stock (date renseignee ou
    # etat atteint apres la validation Magasin). Non stocke : recalcule a la
    # lecture pour les DSS anciennes, sans migration de donnees.
    stock_fige = fields.Boolean(
        string=u"Stock figé",
        compute="_compute_stock_fige",
        store=False,
    )
    # champ de type décimal, pour la saisie de la quantité demandée en sortie/retour
    qty_demandee = fields.Float(string="Qte Demandee")
    # champ de type décimal, pour la quantité réellement sortie du stock
    qty_sortie = fields.Float(string="Qte Sortie")
    # champ de type décimal, pour la quantité réellement installée chez le
    # client, une fois l'intervention terminée
    qty_installee = fields.Float(string="Qte Installee")
    # champ décimal, dédié à la quantité de matériel qui retourne en stock
    # (en cas de retour)
    qty_retour = fields.Float(string="Qte Retour")
    # Motif saisi lorsque les quantités validées ne correspondent pas à la
    # quantité initialement demandée.
    motif_ecart = fields.Text(string="Motif de l'écart")
    # simple champ de texte libre, pour une remarque sur la ligne de DSS
    observation = fields.Char(string="Observation")
    # champ booléen qui sert uniquement à piloter l'affichage du champ
    # qty_demandee dans la vue (le rendre modifiable ou non)
    qty_demandee_readonly = fields.Boolean(
        string="Qte Demandee lecture seule", default=False
    )
    is_sortie_only = fields.Boolean(
        string="Intervention avec mouvement sortie uniquement",
        compute="_compute_is_sortie_only",
    )
    is_retour_materiel = fields.Boolean(
        string="Intervention de retour de matériel",
        compute="_compute_is_retour_materiel",
    )
    # Vrai uniquement pour un article ajouté pendant la saisie du retour d'un
    # Basculement. Les lignes de la sortie initiale conservent False : le bon
    # combiné peut ainsi séparer les deux parties sans dupliquer les articles.
    is_retour_complement = fields.Boolean(
        string="Ligne supplémentaire du retour",
        default=False,
        readonly=True,
        copy=False,
    )
    # ------------------------------------------------------------------
    # DOUBLONS D'ARTICLES
    # Un article sans suivi (ni lot, ni numero de serie) n'a besoin que
    # d'une seule ligne : la quantite se corrige sur cette ligne. Ce champ
    # calcule (non stocke) vaut vrai des qu'une autre ligne de la meme DSS
    # porte le meme article ; la vue colore alors la ligne en jaune. Aucun
    # blocage.
    # Un article suivi par lot ou par numero de serie reste hors du
    # controle : plusieurs lignes du meme article y sont normales
    # (AM-02, AM-03).
    # ------------------------------------------------------------------
    dss_doublon = fields.Boolean(
        string=u"Article en doublon",
        compute="_compute_dss_doublon",
    )

    def _dss_autres_lignes_meme_article(self):
        """Autres lignes de la DSS qui portent le meme article.

        Renvoie un ensemble vide si la ligne n'a pas d'article, pas de
        demande, ou si l'article est suivi par lot ou numero de serie.
        """
        self.ensure_one()
        if (
            not self.product_id
            or not self.request_id
            or self.product_id.tracking != "none"
        ):
            return self.env["dss.request.line"]
        # id != self.id ecarte la ligne elle-meme, y compris une ligne non
        # enregistree (NewId) pendant la saisie.
        return self.request_id.line_ids.filtered(
            lambda l: l.id != self.id and l.product_id == self.product_id
        )

    @api.depends("product_id", "request_id.line_ids.product_id")
    def _compute_dss_doublon(self):
        """Vrai si le meme article figure deja sur une autre ligne."""
        for line in self:
            line.dss_doublon = bool(line._dss_autres_lignes_meme_article())

    # Décorateur @api.depends : recalcule la disponibilité quand l'article ou
    # l'emplacement source de la demande change.
    # C'est ce qui relie ce compute à sa déclaration plus haut.
    @api.depends("product_id", "request_id.location_id")
    def _compute_qty_standard(self):
        StockQuant = self.env["stock.quant"]

        for line in self:
            # Sans article ou sans emplacement source, aucune quantité locale
            # ne peut être déterminée de manière fiable.
            if not line.product_id or not line.request_id.location_id:
                line.qty_standard = 0.0
                continue

            # Le domaine utilise '=' volontairement : les sous-emplacements
            # ne doivent pas être consolidés dans cette disponibilité.
            quants = StockQuant.search(
                [
                    ("location_id", "=", line.request_id.location_id.id),
                    ("product_id", "=", line.product_id.id),
                ]
            )
            line.qty_standard = sum(quant.qty for quant in quants)

    @api.depends("request_id.state", "request_id.date_stock_fige")
    def _compute_stock_fige(self):
        """Vrai si la demande a deja fige son stock (validation Magasin)."""
        for line in self:
            request = line.request_id
            line.stock_fige = bool(request and request._dss_stock_fige())

    @api.depends("lot_ids", "lot_ids.name")
    def _compute_lot_ids_resume(self):
        for line in self:
            count = len(line.lot_ids)
            if count == 1:
                line.lot_ids_resume = u"1 numéro"
            elif count:
                line.lot_ids_resume = u"%s numéros" % count
            else:
                line.lot_ids_resume = False

    @api.depends(
        "product_id",
        "lot_ids",
        "request_id.location_id",
    )
    def _compute_qty_dispo(self):
        """Disponibilité réelle de la ligne dans l'emplacement source.

        Le calcul est delegue a dss.request._dss_disponibilites_lignes() :
        une ligne         une ligne serialisee compte les numeros disponibles pour l'article ;
        une ligne non serialisee garde le stock total de l'article.
        """
        for request in self.mapped("request_id"):
            lignes = self.filtered(lambda l: l.request_id == request)
            dispos = request._dss_disponibilites_lignes(lignes)
            for line in lignes:
                line.qty_dispo = dispos.get(line.id, 0.0)
        # Ligne non rattachee (saisie en cours) : rien a compter.
        for line in self.filtered(lambda l: not l.request_id or not l.product_id):
            line.qty_dispo = 0.0

    @api.depends(
        "qty_dispo",
        "request_id.date_stock_fige",
    )
    def _compute_qty_dispo_affichee(self):
        """Qté dispo affichee : stock actuel, puis valeur figee.

        Avant la validation Magasin, la ligne montre le stock reel. Apres,
        elle montre qty_dispo_figee, fige au moment de la validation : la
        sortie de stock ne fait donc pas chuter la colonne a zero.
        """
        for line in self:
            if line.request_id.date_stock_fige:
                line.qty_dispo_affichee = line.qty_dispo_figee
            else:
                line.qty_dispo_affichee = line.qty_dispo

    @api.depends("request_id.sens_mouvement", "request_id.type_intervention")
    def _compute_is_sortie_only(self):
        # Une intervention concernée ne produit pas de retour au moment de la
        # validation Stock : le retour éventuel se décide à la clôture.
        # La règle métier est centralisée sur la demande concernée.
        for line in self:
            request = line.request_id
            line.is_sortie_only = bool(
                request and request._closure_uses_complement_quantities()
            )

    @api.depends("request_id.type_intervention")
    def _compute_is_retour_materiel(self):
        for line in self:
            line.is_retour_materiel = (
                line.request_id.type_intervention == "retour_materiel"
            )

    # @api.onchange (différent de @api.depends) : s'exécute UNIQUEMENT
    # côté interface, en direct pendant que l'utilisateur remplit le
    # formulaire, AVANT toute sauvegarde en base. Sert à ajuster
    # dynamiquement l'écran (ici, verrouiller ou non un champ).
    @api.onchange("product_id")
    def _onchange_product_id_qty_demandee_readonly(self):
        if self.request_id:
            # on vérifie que la ligne est bien rattachée à une demande
            # (sécurité : au tout début de la saisie, ça peut ne pas
            # encore être le cas)

            # Logique métier : si le type d'intervention de la demande
            # parente est "Retour de materiel", alors qty_demandee devient
            # en lecture seule sur cette ligne (dans ce cas, c'est plutôt
            # qty_retour qui a du sens à remplir, pas une nouvelle demande)
            self.qty_demandee_readonly = (
                self.request_id.type_intervention == "retour_materiel"
            )

    @api.onchange("product_id")
    def _onchange_product_id_doublon(self):
        """Avertit, sans bloquer, si l'article existe deja sur une autre ligne."""
        if not self._dss_autres_lignes_meme_article():
            return
        return {
            "warning": {
                "title": u"Article déjà ajouté",
                "message": (
                    u"Vous avez déjà ajouté cet article plus haut : « %s ». "
                    u"Si vous voulez plus de quantité, veuillez juste "
                    u"modifier la quantité demandée de cette ligne."
                    % self.product_id.display_name
                ),
            }
        }

    def _dss_lots_disponibles(self):
        """Numéros présents à la source, non réservés ni retenus ailleurs."""
        self.ensure_one()
        if (
            not self.product_id
            or self.product_id.tracking != "serial"
            or not self.request_id
        ):
            return self.env["stock.production.lot"]
        return self.request_id._dss_lots_disponibles(self.product_id)

    def _dss_lots_selectionnables(self):
        """Numéros proposés : les libres, plus ceux déjà portés par la ligne.

        Un numéro déjà coché sur cette ligne reste donc sélectionnable, même
        s'il n'est plus listé comme libre (AM-03).
        """
        self.ensure_one()
        return self._dss_lots_disponibles() | self.lot_ids

    @api.depends(
        "product_id.tracking",
        "request_id.state",
        "request_id.type_intervention",
        "request_id.demandeur_id",
        "request_id.create_uid",
        "is_retour_complement",
        "is_retour_materiel",
    )
    @api.multi
    def _compute_peut_selectionner_series(self):
        user = self.env.user
        magasin = user.has_group("dss_v2.group_dss_magasin")
        for line in self:
            request = line.request_id
            demandeur = bool(
                request
                and (
                    request.demandeur_id == user
                    or request.create_uid == user
                )
            )
            ligne_serialisee = bool(
                request
                and line.product_id
                and line.product_id.tracking == "serial"
                and not line.is_retour_complement
                and not line.is_retour_materiel
                and request.type_intervention != "retour_materiel"
            )
            line.peut_selectionner_series = bool(
                ligne_serialisee
                and (
                    (demandeur and request.state == "brouillon")
                    or (magasin and request.state == "valide_magasin")
                )
            )

    @api.multi
    def action_select_serials(self):
        """Ouvre l'assistant sur cette ligne sérialisée."""
        self.ensure_one()
        if (
            not self.request_id
            or not self.product_id
            or self.product_id.tracking != "serial"
            or self.is_retour_complement
            or self.is_retour_materiel
        ):
            raise ValidationError(
                u"Cette ligne ne peut pas recevoir de numéros de série."
            )
        return self.request_id.with_context(
            default_line_a_traiter_id=self.id
        ).action_open_modifier_series()

    @api.multi
    def action_view_serials(self):
        """Affiche les numéros de cette ligne dans une liste en lecture seule."""
        self.ensure_one()
        if not self.lot_ids:
            raise ValidationError(
                u"Aucun numéro de série n'est sélectionné sur cette ligne."
            )
        view = self.env.ref("dss_v2.view_dss_request_line_lots_tree")
        return {
            "type": "ir.actions.act_window",
            "name": u"Numéros de série",
            "res_model": "stock.production.lot",
            "view_mode": "tree",
            "views": [(view.id, "tree")],
            "target": "new",
            "domain": [("id", "in", self.lot_ids.ids)],
            "context": {
                "create": False,
                "edit": False,
                "delete": False,
            },
        }

    @api.onchange("product_id")
    def _onchange_product_id_lot_ids(self):
        """Vide les numéros incompatibles et renvoie le domaine disponible."""
        if not self.product_id or self.product_id.tracking != "serial":
            self.lot_ids = [(5, 0, 0)]
            return {"domain": {"lot_ids": [("id", "in", [])]}}
        if (
            not self.is_retour_complement
            and self.request_id
            and self.request_id._dss_sortie_consomme_stock()
        ):
            if not self.lot_ids:
                self.qty_demandee = 1.0
        lots = self._dss_lots_selectionnables()
        self.lot_ids = self.lot_ids & lots
        return {"domain": {"lot_ids": [("id", "in", lots.ids)]}}

    @api.onchange("lot_ids")
    def _onchange_lot_ids_qty_demandee(self):
        """Aligne la quantité demandée sur les numéros cochés."""
        for line in self:
            if (
                line.lot_ids
                and line.product_id
                and line.product_id.tracking == "serial"
                and not line.is_retour_complement
                and line.request_id
                and line.request_id._dss_sortie_consomme_stock()
            ):
                line.qty_demandee = len(line.lot_ids)
            if line.product_id and line.product_id.tracking == "serial":
                lots = line._dss_lots_selectionnables()
                return {"domain": {"lot_ids": [("id", "in", lots.ids)]}}

    # ------------------------------------------------------------------
    # PROTECTION DU RETOUR BASCULEMENT
    # Les attrs des vues rendent les champs lisibles ou modifiables, mais un
    # appel RPC peut les contourner. Les mêmes règles sont donc répétées ici,
    # côté serveur. Les autres types d'intervention ne sont pas concernés.
    # ------------------------------------------------------------------
    # Champs de quantité protégés après la sortie de stock.
    _DSS_QUANTITY_FIELDS = (
        "qty_demandee",
        "qty_sortie",
        "qty_installee",
        "qty_retour",
        "motif_ecart",
    )

    # Etat ou le magasinier valide la sortie : seuls les numeros y changent.
    _DSS_STATE_SERIES_EDITABLE = "valide_magasin"

    def _dss_peut_modifier_series(self):
        """Vrai pour le Magasin, le Chef Magasin et le superutilisateur."""
        return bool(
            self.env.uid == SUPERUSER_ID
            or self.env.user.has_group("dss_v2.group_dss_magasin")
            or self.env.user.has_group("dss_v2.group_dss_chef_magasin")
        )

    def _dss_valeur_inchangee(self, champ, valeur):
        """Vrai si la valeur transmise est identique a la valeur actuelle."""
        actuel = self[champ]
        if hasattr(actuel, "_ids"):
            # Champ relationnel : la valeur recue est un identifiant.
            if isinstance(valeur, (list, tuple)):
                return False
            return actuel.id == valeur
        if isinstance(valeur, (list, tuple)):
            return False
        return actuel == valeur

    def _check_series_and_state_write(self, vals):
        """Controle serveur : a Validation Stock, seuls les numeros changent.

        Les attrs de la vue ne protegent rien : un appel RPC, un import ou un
        script ecrirait directement la ligne. Ce controle refuse donc :
          - toute modification autre que lot_ids a l'etape Validation Stock ;
          - toute modification de lot_ids par un utilisateur hors Magasin /
            Chef Magasin, ainsi que hors brouillon et Validation Stock.
        Les actions du circuit (assistant Modifier Qte, plafonnement, retour)
        ecrivent avec le contexte dss_workflow_write et passent sans controle :
        elles ont deja verifie leur acteur et leur etape.
        """
        if self.env.uid == SUPERUSER_ID:
            return
        if self.env.context.get("dss_workflow_write"):
            return
        # ------------------------------------------------------------------
        # CHEF MAGASIN : PORTEE MINIMALE
        # L'ACL Odoo 10 est par MODELE, jamais par champ : autoriser l'ecriture
        # sur les lignes pour changer lot_ids donne aussi, au niveau ACL,
        # product_id, observation ou les quantites. Ce controle ramene donc le
        # droit reel du Chef Magasin a son strict minimum : les numeros de
        # serie, a Validation Stock, et rien d'autre, dans aucun autre etat.
        # A Validation Stock, la boucle ci-dessous applique deja la regle
        # commune (lot_ids seuls, message « Modifier Qte ») : on la laisse
        # parler pour garder le meme message a tous les acteurs.
        # Un utilisateur cumulant Chef Magasin et Magasin garde les droits du
        # Magasin : son role de preparation de sortie ne doit pas regresser.
        # ------------------------------------------------------------------
        if self.env.user.has_group(
            "dss_v2.group_dss_chef_magasin"
        ) and not self.env.user.has_group("dss_v2.group_dss_magasin"):
            for line in self:
                request = line.request_id
                if not request:
                    continue
                if request.state == self._DSS_STATE_SERIES_EDITABLE:
                    continue
                raise AccessError(
                    u"Un utilisateur du groupe DSS / Chef Magasin ne peut "
                    u"modifier une ligne que pour ses numéros de série, et "
                    u"uniquement à l'étape Validation Stock. Article %s "
                    u"(DSS %s) : aucune modification n'est possible dans "
                    u"l'état actuel."
                    % (
                        line.product_id.name or u"sans article",
                        request.name or u"sans référence",
                    )
                )
        for line in self:
            request = line.request_id
            if not request or request.state == "brouillon":
                continue
            if request.state == self._DSS_STATE_SERIES_EDITABLE:
                if "lot_ids" in vals and not line._dss_peut_modifier_series():
                    raise AccessError(
                        u"Seul un utilisateur du groupe DSS / Magasin ou "
                        u"DSS / Chef Magasin peut modifier les numéros de "
                        u"série à l'étape Validation Stock."
                    )
                autres = [
                    champ
                    for champ in vals
                    if champ != "lot_ids"
                    and not line._dss_valeur_inchangee(champ, vals[champ])
                ]
                if autres:
                    raise AccessError(
                        u"Article %s : à l'étape Validation Stock, seuls les "
                        u"numéros de série sont modifiables sur une ligne. "
                        u"Pour la quantité à sortir, utilisez le bouton "
                        u"« Modifier Qte ». Aucun article ne peut être ajouté "
                        u"ni supprimé à cette étape."
                        % (line.product_id.name or u"sans article")
                    )
                continue
            if "lot_ids" in vals:
                raise AccessError(
                    u"Les numéros de série ne sont modifiables qu'en brouillon "
                    u"ou à l'étape Validation Stock."
                )

    def _dss_tracer_changement_series(self, anciens, nouveaux):
        """Poste dans l'historique les numeros remplaces par le magasinier."""
        self.ensure_one()
        request = self.request_id
        if not request:
            return

        def noms(lots):
            liste = [lot.name or u"" for lot in lots]
            return u", ".join(sorted(liste)) or u"aucun"

        request.message_post(
            body=(
                u"<b>%s</b> a modifié les numéros de série à la validation "
                u"Magasin.<br/>Article %s : anciens numéros : %s ; "
                u"nouveaux numéros : %s."
                % (
                    html_escape(self.env.user.name or u""),
                    html_escape(self.product_id.name or u"sans article"),
                    html_escape(noms(anciens)),
                    html_escape(noms(nouveaux)),
                )
            ),
            subtype="mail.mt_note",
        )

    def _dss_write_workflow(self, vals):
        """Écrit une quantité depuis une action interne du circuit.

        Réservé aux méthodes qui ont déjà contrôlé l'acteur et l'état
        (clôture, normalisation à la validation Stock).
        """
        return self.with_context(dss_workflow_write=True).write(vals)

    def _check_locked_quantity_write(self, vals):
        """Interdit la modification des quantités hors des étapes autorisées.

        Les quantités ne se corrigent qu'en brouillon (demandeur) ou à
        l'étape Validation Stock (Magasin). Après la sortie, une écriture
        directe fausserait les mouvements déjà enregistrés et l'historique.
        """
        # Le superutilisateur garde l'accès complet (maintenance et tests).
        if self.env.uid == SUPERUSER_ID:
            return
        # Une action du workflow a déjà contrôlé son acteur et son étape.
        if self.env.context.get("dss_workflow_write") or self.env.context.get(
            "dss_return_confirmation"
        ):
            return

        quantity_fields = set(vals) & set(self._DSS_QUANTITY_FIELDS)
        if not quantity_fields:
            return

        for line in self:
            request = line.request_id
            if not request:
                continue
            if request.state in ("brouillon", "valide_magasin"):
                continue
            # Retour Basculement : le Magasin ne saisit que la quantité
            # retournée à l'étape dédiée, jamais les autres quantités.
            if (
                request.type_intervention == "basculement"
                and request.state == "saisie_retour"
                and quantity_fields <= set(("qty_retour",))
            ):
                continue
            raise AccessError(
                u"Les quantités de cette ligne ne sont plus modifiables dans "
                u"l'état actuel de la demande. Elles ne se corrigent qu'en "
                u"brouillon ou à l'étape Validation Stock."
            )

    def _check_basculement_return_writer(self):
        """Exige le groupe Magasin pour modifier le retour d'un Basculement."""
        # Le superutilisateur reste disponible pour les migrations et les tests,
        # conformément aux autres contrôles de rôle du module.
        if self.env.uid != SUPERUSER_ID and not self.env.user.has_group(
            "dss_v2.group_dss_magasin"
        ):
            raise AccessError(
                "Seul un utilisateur du groupe DSS / Magasin peut traiter "
                "le retour d'un Basculement client."
            )

    @api.model
    def create(self, vals):
        """Marque et protège les articles ajoutés pendant le retour."""
        vals = dict(vals)
        # Le drapeau « ligne supplementaire du retour » appartient au workflow :
        # un appel RPC ne doit pas pouvoir le poser a la creation. Seule la
        # branche Basculement ci-dessous le remet, pour la saisie du retour.
        vals.pop("is_retour_complement", None)
        request = self.env["dss.request"].browse(vals.get("request_id"))
        if (
            request
            and request.type_intervention == "basculement"
            and request.state
            in (
                "attente_retour",
                "saisie_retour",
                "retour_effectue",
                "cloture",
            )
        ):
            self._check_basculement_return_writer()
            if request.state != "saisie_retour":
                raise ValidationError(
                    "Un article supplémentaire ne peut être ajouté que "
                    "pendant la saisie du retour."
                )
            # La création dans la vue de retour transmet déjà cette valeur par
            # défaut. On la force aussi ici pour sécuriser les appels directs.
            vals["is_retour_complement"] = True
            # Une ligne supplémentaire ne faisait pas partie de la sortie.
            # Seules sa quantité retournée et son observation ont un sens.
            vals["qty_demandee"] = 0.0
            vals["qty_sortie"] = 0.0
            vals["qty_installee"] = 0.0
            vals["motif_ecart"] = False
        # Aucun article ne s'ajoute a une demande sortie du brouillon : le
        # seul cas prevu est la ligne supplementaire du retour Basculement.
        if (
            request
            and request.state != "brouillon"
            and not (
                request.type_intervention == "basculement"
                and request.state == "saisie_retour"
            )
            and self.env.uid != SUPERUSER_ID
            and not self.env.context.get("dss_workflow_write")
        ):
            raise AccessError(
                u"Aucun article ne peut être ajouté à une demande sortie du "
                u"brouillon (DSS %s)." % (request.name or u"sans référence")
            )
        line = super(DssRequestLine, self).create(vals)
        # Le stock est controle APRES l'enregistrement, jamais pendant la
        # saisie : c'est ce qui arme manque_enreg, alerte_enreg et
        # a_manque_stock.
        line.mapped("request_id")._rafraichir_alerte_stock()
        return line

    @api.multi
    def write(self, vals):
        """Limite les champs modifiables après la sortie d'un Basculement."""
        # Ecriture interne du rafraichissement d'alerte stock : elle ne pose
        # que manque_enreg et alerte_enreg, jamais une quantite. Elle doit
        # donc passer sans repasser par les verrous ci-dessous (sinon elle
        # serait refusee pendant le retour d'un Basculement, et elle se
        # rappellerait elle-meme sans fin).
        if self.env.context.get("dss_alerte_stock_refresh"):
            return super(DssRequestLine, self).write(vals)
        # Verrou des quantités après la sortie de stock (faille S1).
        self._check_locked_quantity_write(vals)
        # AM-03 : a Validation Stock, seuls les numeros de serie changent.
        self._check_series_and_state_write(vals)
        for line in self:
            request = line.request_id
            if (
                not request
                or request.type_intervention != "basculement"
                or request.state
                not in (
                    "attente_retour",
                    "saisie_retour",
                    "retour_effectue",
                    "cloture",
                )
            ):
                continue

            self._check_basculement_return_writer()
            if request.state != "saisie_retour":
                raise AccessError(
                    "Les lignes de la sortie initiale et du retour sont "
                    "verrouillées dans cet état."
                )

            # Une ligne initiale ne permet que la saisie du retour et de son
            # observation. Une ligne supplémentaire permet aussi de corriger
            # l'article choisi tant que le retour n'est pas confirmé.
            allowed_fields = set(("qty_retour", "observation"))
            if line.is_retour_complement:
                allowed_fields.add("product_id")
            forbidden_fields = set(vals) - allowed_fields
            if forbidden_fields:
                raise AccessError(
                    "Pendant le retour, seuls la quantité retournée et "
                    "l'observation sont modifiables sur les lignes initiales. "
                    "L'article reste modifiable uniquement sur une nouvelle "
                    "ligne supplémentaire."
                )
        # AM-03 : memorise les numeros avant l'ecriture pour tracer un
        # eventuel changement fait a la validation Magasin.
        series_avant = {}
        if "lot_ids" in vals:
            for line in self:
                request = line.request_id
                if (
                    request
                    and request.state == self._DSS_STATE_SERIES_EDITABLE
                    and request.type_intervention != "retour_materiel"
                ):
                    series_avant[line.id] = line.lot_ids
        result = super(DssRequestLine, self).write(vals)
        for line in self:
            anciens = series_avant.get(line.id)
            if anciens is None or set(anciens.ids) == set(line.lot_ids.ids):
                continue
            line._dss_tracer_changement_series(anciens, line.lot_ids)
        # Quantites enregistrees : le stock est recontrole maintenant, donc
        # l'alerte et la ligne rouge n'apparaissent qu'apres la sauvegarde.
        self.mapped("request_id")._rafraichir_alerte_stock()
        return result

    @api.multi
    def unlink(self):
        """Recontrole le stock APRES la suppression d'une ligne.

        Sans ce rafraichissement, a_manque_stock pouvait rester vrai sur une
        demande dont la ligne en manque venait d'etre supprimee.
        """
        for line in self:
            if line.request_id.state != "brouillon":
                raise AccessError(
                    u"Un article ne peut être supprimé que sur une demande "
                    u"en brouillon."
                )
        # mapped() est lu AVANT le unlink : les lignes n'existent plus apres.
        requests = self.mapped("request_id")
        result = super(DssRequestLine, self).unlink()
        requests._rafraichir_alerte_stock()
        return result

    # ------------------------------------------------------------------
    # CONTRÔLE DES QUANTITÉS (version 2.15)
    # @api.constrains : méthode appelée automatiquement par Odoo après chaque
    # create() et après chaque write() sur les champs listés. Si elle lève une
    # exception, l'écriture est annulée : rien n'est enregistré en base.
    # Elle s'exécute côté serveur : impossible de la contourner par un import
    # ou un appel RPC, contrairement à un attribut de vue.
    # ------------------------------------------------------------------
    @api.constrains("qty_demandee", "qty_sortie", "qty_installee", "qty_retour")
    def _check_quantities_are_not_negative(self):
        """Refuse toute quantité négative sur une ligne de demande.

        POURQUOI CETTE RÈGLE EXISTE
        Une quantité négative n'a aucun sens métier et provoque deux effets
        graves, tous deux constatés dans le code :

          1. Les mouvements de stock sont filtrés sur « quantité > 0 » :
             une sortie négative ne crée donc AUCUN mouvement, mais la
             demande peut tout de même être validée puis clôturée. On obtient
             une DSS officiellement approuvée qui n'a jamais bougé de stock.

          2. La clôture impose « 0 <= quantité saisie <= quantité sortie ».
             Si la quantité sortie est négative, aucune valeur ne peut
             satisfaire cette condition : la demande devient impossible à
             clôturer et exige une correction manuelle en base.

        CHOIX DE CONCEPTION : >= 0 ET NON > 0
        On se limite ici au SIGNE. Exiger « > 0 » empêcherait l'utilisateur
        d'ajouter une ligne vide puis de la remplir, puisque la contrainte
        s'exécute dès la création de la ligne. L'exigence d'une quantité
        réellement exploitable est vérifiée plus tard, à la soumission, par
        dss.request._check_lines_have_positive_quantity(), qui connaît le
        type d'intervention et peut donc choisir le bon champ.

        PRÉCISION
        float_compare(..., precision_digits=2) compare avec deux décimales,
        comme partout dans le module : -0.001 est ainsi traité comme zéro
        et ne bloque pas la saisie pour un simple arrondi.
        """
        # On parcourt chaque ligne pour identifier précisément la fautive.
        for line in self:
            # Les quatre quantités métier suivent la même règle de signe.
            for field_name in (
                "qty_demandee",
                "qty_sortie",
                "qty_installee",
                "qty_retour",
            ):
                # line[champ] lit la valeur courante, y compris non stockée.
                value = line[field_name]
                # Une valeur inférieure à zéro est refusée.
                if float_compare(value, 0.0, precision_digits=2) < 0:
                    # _fields[...].string renvoie le libellé du champ
                    # (« Qte Demandee », etc.) : le message reste lisible.
                    # Message en u"" : sans le préfixe, Python 2 décode la
                    # chaîne en ASCII et les accents lèvent UnicodeDecodeError.
                    # Odoo remplaçait alors le refus par un message illisible.
                    raise ValidationError(
                        u"La quantité « %s » ne peut pas être négative "
                        u"pour l'article %s (valeur saisie : %s)."
                        % (
                            line._fields[field_name].string,
                            line.product_id.name or u"sans article",
                            line.env["dss.request"]._dss_format_quantite(
                                value
                            ),
                        )
                    )

    @api.constrains("product_id", "qty_demandee")
    def _check_serial_quantity_is_positive_integer(self):
        """Une ligne serialisée demande une quantité entière positive."""
        for line in self:
            if (
                not line.product_id
                or line.product_id.tracking != "serial"
                or line.is_retour_complement
                or not line.request_id
                or not line.request_id._dss_sortie_consomme_stock()
            ):
                continue
            if (
                float_compare(line.qty_demandee, 0.0, precision_digits=2) <= 0
                or not float_is_zero(
                    line.qty_demandee - round(line.qty_demandee),
                    precision_digits=6,
                )
            ):
                raise ValidationError(
                    u"L'article %s est suivi par numéro de série : la ligne "
                    u"doit demander une quantité entière positive."
                    % (
                        line.product_id.name,
                    )
                )

    @api.constrains("product_id", "lot_ids")
    def _check_lots_match_product(self):
        """Chaque numéro de série doit appartenir à l'article de la ligne."""
        for line in self:
            for lot in line.lot_ids:
                if lot.product_id != line.product_id:
                    raise ValidationError(
                        u"Le numéro de série %s appartient à l'article %s, "
                        u"pas à l'article %s (DSS %s)."
                        % (
                            lot.name,
                            lot.product_id.name or u"sans article",
                            line.product_id.name or u"sans article",
                            line.request_id.name or u"sans référence",
                        )
                    )

    @api.constrains("product_id", "lot_ids")
    def _check_lots_require_serial_tracking(self):
        """Les numéros de série sont interdits sans suivi par numéro."""
        for line in self:
            if line.lot_ids and (
                not line.product_id or line.product_id.tracking != "serial"
            ):
                raise ValidationError(
                    u"Un numéro de série ne peut pas être renseigné pour "
                    u"l'article %s, qui n'est pas suivi par numéro de série "
                    u"(DSS %s)."
                    % (
                        line.product_id.name or u"sans article",
                        line.request_id.name or u"sans référence",
                    )
                )

    @api.constrains("lot_ids", "request_id")
    def _check_lots_are_unique_on_request(self):
        """Un numéro ne peut figurer qu'une fois dans la même DSS."""
        for line in self:
            if not line.lot_ids or not line.request_id:
                continue
            autre = self.sudo().search(
                [
                    ("lot_ids", "in", line.lot_ids.ids),
                    ("id", "!=", line.id),
                    ("request_id", "=", line.request_id.id),
                ],
                limit=1,
            )
            if autre:
                lot = (line.lot_ids & autre.lot_ids)[:1]
                raise ValidationError(
                    u"Le numéro de série %s figure déjà sur une autre ligne "
                    u"de la DSS %s (article %s)."
                    % (
                        lot.name or u"sans numéro",
                        line.request_id.name or u"sans référence",
                        line.product_id.name or u"sans article",
                    )
                )
