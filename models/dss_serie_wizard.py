# -*- coding: utf-8 -*-
"""Assistant de choix des numéros de série d'une DSS.

Le même assistant sert deux acteurs :
  - le demandeur, en brouillon, pour choisir les numéros de SES lignes ;
  - le Magasin, à l'étape Validation Stock, pour les ajuster, comme avant.

La version native affiche, pour la ligne sérialisée choisie, la liste des
numéros candidats avec une case à cocher. La source de vérité reste
lot_ids de la ligne DSS : l'assistant ne crée aucune réservation et
réécrit lot_ids à la confirmation.

Il reprend les règles existantes : _dss_lots_selectionnables() pour la
liste proposée, _check_series_and_state_write() et
_dss_tracer_changement_series() à l'écriture. Aucune règle n'est dupliquée :
l'égalité stricte reste contrôlée à l'envoi et à la validation Magasin.
"""
from odoo import SUPERUSER_ID, api, fields, models
from odoo.exceptions import AccessError, ValidationError
from odoo.tools import html_escape


class DssSerieWizard(models.TransientModel):

    _name = "dss.serie.wizard"
    _description = "Assistant de choix des numeros de serie"

    request_id = fields.Many2one(
        "dss.request", string="Demande DSS", required=True, readonly=True
    )
    # Ancienne liste (une ligne par article sérialisé). Conservée pour les
    # tests et la compatibilité ; la vue utilise la liste de candidats.
    line_ids = fields.One2many(
        "dss.serie.wizard.line", "wizard_id", string="Articles"
    )
    # Ligne DSS en cours de traitement : ses numéros candidats sont affichés.
    line_a_traiter_id = fields.Many2one(
        "dss.request.line", string=u"Ligne à traiter"
    )
    # Ligne dont la liste affichée est celle des candidats. Sert à savoir
    # quelle ligne mémoriser quand le sélecteur change de ligne.
    line_affichee_id = fields.Many2one(
        "dss.request.line", string=u"Ligne affichée", readonly=True
    )
    # Un candidat par numéro de série de la ligne choisie.
    candidat_ids = fields.One2many(
        "dss.serie.wizard.candidat", "wizard_id", string=u"Numéros de série"
    )
    # Filtre de recherche natif : reconstruit les candidats sans perdre les
    # cases cochées.
    search_lot = fields.Char(string=u"Filtrer par numéro")
    # Vrai dès qu'une case a changé : action_valider() réécrit alors lot_ids
    # depuis les candidats cochés, même si la sélection est vide.
    candidats_modifies = fields.Boolean(default=False)
    # Déclenche la sélection rapide depuis la case d'en-tête du tableau.
    selection_rapide = fields.Boolean(default=False)
    reference = fields.Char(
        string=u"Référence", related="request_id.name", readonly=True
    )
    product_id = fields.Many2one(
        "product.product", string="Article",
        related="line_a_traiter_id.product_id", readonly=True,
    )
    qty_cible = fields.Float(
        string=u"Qté cible", compute="_compute_entete", readonly=True
    )
    qty_cible_label = fields.Char(
        string=u"Qté cible", compute="_compute_entete", readonly=True
    )
    serie_count = fields.Integer(
        string=u"Numéros cochés", compute="_compute_entete", readonly=True
    )
    serie_compteur = fields.Char(
        string=u"Compteur", compute="_compute_entete", readonly=True
    )
    serie_etat = fields.Char(
        string=u"État", compute="_compute_entete", readonly=True
    )
    serie_absents_info = fields.Char(
        string=u"Numéros absents", compute="_compute_entete", readonly=True
    )
    serie_retires_info = fields.Char(
        string=u"Numéros retirés", compute="_compute_entete", readonly=True
    )
    aucun_disponible = fields.Boolean(
        string=u"Aucun numéro disponible", compute="_compute_entete",
        readonly=True,
    )

    # ------------------------------------------------------------------
    # Outils
    # ------------------------------------------------------------------
    def _dss_quantite_cible(self, request, line):
        """Quantité à honorer : sortie corrigée si elle existe, sinon demandée."""
        if request.state == "brouillon" or not request.is_qty_modified:
            return line.qty_demandee
        return line.qty_sortie

    def _dss_format_quantite(self, valeur):
        """Entier sans « .0 », sinon deux décimales utiles."""
        valeur = valeur or 0.0
        if valeur == int(valeur):
            return u"%s" % int(valeur)
        return u"%s" % valeur

    def _dss_line(self):
        """Ligne DSS traitée : celle du sélecteur, sinon la première."""
        self.ensure_one()
        if self.line_a_traiter_id:
            return self.line_a_traiter_id
        return self.line_ids[:1].request_line_id

    def _dss_lots_candidats(self, request_line, filtre=None):
        """Numéros physiquement libres à la source, filtrés par nom."""
        if not request_line or not request_line.product_id:
            return self.env["stock.production.lot"]
        request = request_line.request_id
        lots = request._dss_lots_libres(request_line.product_id)
        if filtre:
            filtre = filtre.strip()
            if filtre:
                lots = lots.filtered(
                    lambda lot: filtre.lower() in (lot.name or u"").lower()
                )
        return lots.sorted(key=lambda lot: lot.name or u"")

    def _dss_retenus_par(self, request, lots):
        """Dictionnaire {id lot: nom de la DSS qui le retient}."""
        if not lots:
            return {}
        retenus = request._dss_lots_libres(
            lots[:1].product_id
        ) - request._dss_lots_disponibles(lots[:1].product_id)
        retenus = retenus & lots
        if not retenus:
            return {}
        domain = [
            ("lot_ids", "in", retenus.ids),
            ("request_id", "!=", request.id),
            (
                "request_id.state",
                "not in",
                ("brouillon", "rejete", "cloture"),
            ),
        ]
        par_lot = {}
        for autre in self.env["dss.request.line"].sudo().search(domain):
            for lot in autre.lot_ids & retenus:
                par_lot.setdefault(
                    lot.id, autre.request_id.name or u"sans référence"
                )
        return par_lot

    def _dss_commands_candidats(self, request_line, selection=None,
                                filtre=None):
        """Remplacement complet des candidats d'une ligne.

        Le premier élément est (5, 0, 0) : la liste est vidée, puis toutes
        les lignes sont recréées, dans l'ordre des numéros. Ce format est
        celui qu'Odoo 10 attend d'un onchange de One2many (le serveur le
        reconstruit ensuite avec convert_to_onchange, voir la note de
        _onchange_candidats).

        selection : ids de lots à cocher. Un numéro devenu non sélectionnable
        (retenu par une autre DSS) n'est jamais coché.
        """
        request = request_line.request_id
        autorises = request_line._dss_lots_selectionnables()
        lots = self._dss_lots_candidats(request_line, filtre)
        # Les numéros déjà cochés restent affichés même s'ils ne répondent
        # pas au filtre : une recherche ne perd aucune case.
        deja_choisis = self.env["stock.production.lot"].browse(
            list(selection or [])
        )
        lots = (lots | deja_choisis).sorted(key=lambda lot: lot.name or u"")
        retenus_par = self._dss_retenus_par(request, lots)
        # Un numéro retenu par une autre DSS envoyée n'est jamais coché,
        # même s'il est encore porté par cette ligne : _dss_lots_
        # selectionnables() l'accepte (la ligne le porte déjà), la case est
        # donc décochable, et il ne peut pas rester compté sans recours.
        selection = set(selection or []) - set(retenus_par.keys())
        commands = [(5, 0, 0)]
        for lot in lots:
            commands.append(
                (0, 0, {
                    "request_line_id": request_line.id,
                    "lot_id": lot.id,
                    "location_id": request.location_id.id,
                    "selected": lot.id in selection,
                    "selectable": lot in autorises,
                    "retenu_par": retenus_par.get(lot.id, u""),
                })
            )
        return commands

    @api.model
    def default_get(self, fields_list):
        """Préremplit une ligne par article sérialisé et les candidats."""
        res = super(DssSerieWizard, self).default_get(fields_list)
        request_id = self.env.context.get("default_request_id") or \
            self.env.context.get("active_id")
        if not request_id:
            return res
        request = self.env["dss.request"].browse(request_id)
        lignes = []
        lignes_series = []
        premiere = None
        for line in request.line_ids:
            # Seules les sorties d'articles suivis par numéro sont concernées :
            # une ligne de retour complémentaire ou un retour de matériel
            # n'a pas de numéros à choisir.
            if (
                not line.product_id
                or line.product_id.tracking != "serial"
                or line.is_retour_complement
                or line.is_retour_materiel
            ):
                continue
            if premiere is None:
                premiere = line
            lignes_series.append(line)
            lignes.append(
                (0, 0, {
                    "request_line_id": line.id,
                    "product_id": line.product_id.id,
                    "qty_cible": self._dss_quantite_cible(request, line),
                    "lot_ids": [(6, 0, line.lot_ids.ids)],
                    # Même liste que le contrôle serveur : numéros libres à
                    # l'emplacement, plus ceux déjà portés par cette ligne.
                    "lot_proposes": [
                        (6, 0, line._dss_lots_selectionnables().ids)
                    ],
                })
            )
        ligne_demandee_id = self.env.context.get(
            "default_line_a_traiter_id"
        )
        if ligne_demandee_id:
            premiere = next(
                (
                    line for line in lignes_series
                    if line.id == ligne_demandee_id
                ),
                premiere,
            )
        res["request_id"] = request_id
        res["line_ids"] = lignes
        if premiere:
            res["line_a_traiter_id"] = premiere.id
            res["line_affichee_id"] = premiere.id
            # Un numéro déjà coché mais retenu ailleurs n'est pas coché ici :
            # il ne peut donc jamais rester compté sans pouvoir être retiré.
            commands = self._dss_commands_candidats(
                premiere, selection=premiere.lot_ids.ids
            )
            res["candidat_ids"] = commands
            # Un retrait à l'ouverture vaut modification : Confirmer doit
            # alors réécrire lot_ids depuis les cases.
            coches = len([
                command for command in commands
                if command[0] == 0 and command[2]["selected"]
            ])
            res["candidats_modifies"] = coches != len(premiere.lot_ids)
        return res

    # ------------------------------------------------------------------
    # Changements d'écran
    # ------------------------------------------------------------------
    def _dss_memoire_ligne(self, request_line):
        """Ligne de l'assistant qui mémorise la sélection d'une ligne DSS."""
        if not request_line:
            return self.env["dss.serie.wizard.line"]
        return self.line_ids.filtered(
            lambda item: item.request_line_id == request_line
        )[:1]

    @api.onchange("line_a_traiter_id")
    def _onchange_line_a_traiter(self):
        """Mémorise la ligne quittée et recharge les candidats de la nouvelle.

        La sélection affichée est écrite dans la ligne mémoire de l'assistant
        par une commande (1, id, ...) sur l'enregistrement existant : pas de
        recréation, donc pas d'identifiants virtuels envoyés au serveur et
        pas de plantage de lecture. La mémoire survit aux changements de
        ligne tant que les cases sont cochées/décochées côté navigateur.
        """
        valeurs = {}
        ancienne = self.line_affichee_id
        # 1. La sélection affichée est mémorisée dans la ligne quittée.
        if ancienne and self.candidat_ids:
            memoire = self._dss_memoire_ligne(ancienne)
            if memoire:
                selection = self.candidat_ids.filtered(
                    "selected"
                ).mapped("lot_id").ids
                memoire.lot_ids = [(6, 0, selection)]
                # Odoo 10 interprète les lignes omises du résultat d'un
                # onchange One2many comme des suppressions côté navigateur.
                # Renvoyer toutes les lignes mémoire évite de perdre celle
                # de l'article vers lequel on bascule.
                valeurs["line_ids"] = [
                    (1, item.id, {
                        "lot_ids": [(6, 0, item.lot_ids.ids)],
                    })
                    for item in self.line_ids
                ]
        self.line_affichee_id = self.line_a_traiter_id
        valeurs["line_affichee_id"] = self.line_a_traiter_id.id or False
        valeurs["candidats_modifies"] = False
        valeurs["selection_rapide"] = False
        line = self.line_a_traiter_id
        if not line:
            valeurs["candidat_ids"] = [(5, 0, 0)]
            return {"value": valeurs}
        # 2. La sélection de la nouvelle ligne est restituée depuis sa
        # mémoire ; à défaut, depuis la ligne DSS.
        memoire = self._dss_memoire_ligne(line)
        selection = memoire.lot_ids.ids if memoire else line.lot_ids.ids
        valeurs["candidat_ids"] = self._dss_commands_candidats(
            line, selection=selection, filtre=self.search_lot
        )
        return {"value": valeurs}

    @api.onchange("selection_rapide")
    def _onchange_selection_rapide(self):
        """Coche les numéros disponibles jusqu'à la quantité cible."""
        line = self._dss_line()
        if not line:
            return {}
        selection = []
        if self.selection_rapide:
            cible = int(round(
                self._dss_quantite_cible(line.request_id, line) or 0.0
            ))
            candidats = self.candidat_ids.filtered(
                lambda candidat: candidat.selectable and candidat.lot_id
            )
            # Conserver d'abord les choix déjà faits, puis compléter selon
            # l'ordre du tableau sans dépasser la quantité demandée.
            selection = candidats.filtered("selected").mapped("lot_id").ids
            selection = selection[:cible]
            for candidat in candidats:
                lot_id = candidat.lot_id.id
                if len(selection) >= cible:
                    break
                if lot_id not in selection:
                    selection.append(lot_id)
        return {
            "value": {
                "candidat_ids": self._dss_commands_candidats(
                    line, selection=selection, filtre=self.search_lot
                ),
                "candidats_modifies": True,
            }
        }

    @api.onchange("search_lot")
    def _onchange_search_lot(self):
        """Filtre les candidats sans perdre les cases cochées."""
        line = self._dss_line()
        if not line:
            return {}
        selection = self.candidat_ids.filtered("selected").mapped("lot_id").ids
        return {
            "value": {
                "candidat_ids": self._dss_commands_candidats(
                    line, selection=selection, filtre=self.search_lot
                ),
                "candidats_modifies": self.candidats_modifies,
                "selection_rapide": False,
            }
        }

    @api.onchange("candidat_ids")
    def _onchange_candidats(self):
        """Signale le dépassement de la quantité cible.

        Aucune case n'est décochée ici, et ce n'est pas un choix : dans
        Odoo 10, models.onchange() retire le *2many déclencheur du retour
        (dirty.discard(field_name), odoo/models.py, avant result['value']).
        Aucune commande (5, 0, 0) / (0, 0, ...) / (1, id, ...) renvoyée par
        cet onchange n'atteint donc le navigateur : la liste affichée reste
        celle que l'utilisateur vient de cocher. Le plafond est donc bloqué
        à la confirmation, avec le numéro en trop encore coché et visible.
        """
        line = self._dss_line()
        if not line:
            return {}
        cible = int(
            round(self._dss_quantite_cible(line.request_id, line) or 0.0)
        )
        choisis = self.candidat_ids.filtered("selected")
        self.candidats_modifies = True
        if len(choisis) <= cible:
            return {"value": {
                "candidats_modifies": True,
                "selection_rapide": False,
            }}
        surplus = len(choisis) - cible
        return {
            "value": {
                "candidats_modifies": True,
                "selection_rapide": False,
            },
            "warning": {
                "title": u"Quantité maximale atteinte",
                "message": (
                    u"Quantité maximale atteinte : %s numéros. %s coché%s "
                    u"en trop. Décochez %s numéro%s, sinon la confirmation "
                    u"est refusée."
                    % (
                        cible, surplus, u"s" if surplus > 1 else u"",
                        surplus, u"s" if surplus > 1 else u"",
                    )
                ),
            },
        }

    # ------------------------------------------------------------------
    # Calculs d'en-tête
    # ------------------------------------------------------------------
    @api.depends(
        "candidat_ids.selected", "candidat_ids.lot_id", "candidats_modifies",
        "line_a_traiter_id", "line_a_traiter_id.lot_ids", "line_ids.lot_ids",
        "search_lot",
    )
    def _compute_entete(self):
        for wizard in self:
            line = wizard._dss_line()
            if line:
                quantite = wizard._dss_quantite_cible(
                    line.request_id, line
                )
                cible = int(round(quantite or 0.0))
            else:
                quantite = 0.0
                cible = 0
            # Le compteur suit toujours ce qui est affiché : un numéro
            # retiré (retenu ailleurs) n'est jamais compté.
            if wizard.candidat_ids:
                choisis = len(wizard.candidat_ids.filtered("selected"))
            elif line:
                choisis = len(line.lot_ids)
            else:
                choisis = 0
            wizard.qty_cible = quantite
            wizard.qty_cible_label = wizard._dss_format_quantite(quantite)
            wizard.serie_count = choisis
            wizard.serie_compteur = u"%s / %s" % (choisis, cible)
            manque = cible - choisis
            if manque == 0:
                wizard.serie_etat = u"Complet"
            elif manque > 0:
                wizard.serie_etat = (
                    u"Il manque 1 numéro" if manque == 1
                    else u"Il manque %s numéros" % manque
                )
            else:
                wizard.serie_etat = u"Trop de numéros (%s pour %s)" % (
                    choisis, cible
                )
            # Numéros de la ligne absents de l'emplacement source.
            absents = self.env["stock.production.lot"]
            if line:
                presents = wizard.candidat_ids.mapped("lot_id")
                absents = line.lot_ids - presents
            if absents:
                wizard.serie_absents_info = (
                    u"N° %s : absent%s de l'emplacement source."
                    % (
                        u", ".join(absents.mapped("name")),
                        u"" if len(absents) == 1 else u"s",
                    )
                )
            else:
                wizard.serie_absents_info = u""
            # Numéros cochés sur la ligne DSS mais devenus retenus par une
            # autre DSS : ils sont retirés à l'ouverture.
            retires = self.env["stock.production.lot"]
            retenus = {}
            if line and line.lot_ids and wizard.candidat_ids:
                retenus = wizard._dss_retenus_par(
                    line.request_id, line.lot_ids
                )
                retires = line.lot_ids.filtered(
                    lambda lot: lot.id in retenus
                )
            if retires:
                morceaux = [
                    u"%s (DSS %s)" % (lot.name, retenus[lot.id])
                    for lot in retires.sorted(key=lambda item: item.name or u"")
                ]
                suffixe = u"" if len(retires) == 1 else u"s"
                wizard.serie_retires_info = (
                    u"%s numéro%s retiré%s car retenu%s ailleurs : %s"
                    % (len(retires), suffixe, suffixe, suffixe,
                       u", ".join(morceaux))
                )
            else:
                wizard.serie_retires_info = u""
            wizard.aucun_disponible = not bool(
                wizard.candidat_ids.filtered("selectable")
            )

    def _dss_verifier_droit(self):
        """Refuse un utilisateur qui n'est ni le demandeur ni le Magasin."""
        request = self.request_id
        if self.env.uid == SUPERUSER_ID:
            return
        user = self.env.user
        magasin = user.has_group("dss_v2.group_dss_magasin")
        demandeur = request.demandeur_id == user or request.create_uid == user
        if magasin and request.state == "valide_magasin":
            return
        if demandeur and request.state == "brouillon":
            return
        if magasin or demandeur:
            raise ValidationError(
                u"Les numéros de série ne se choisissent qu'en brouillon "
                u"(demandeur) ou à l'étape Validation Stock (Magasin)."
            )
        raise AccessError(
            u"Seul le demandeur de la DSS en brouillon ou le groupe DSS / "
            u"Magasin peut choisir les numéros de série."
        )

    @api.multi
    def action_valider(self):
        """Écrit les numéros choisis sur les lignes de la DSS."""
        self.ensure_one()
        request = self.request_id
        self._dss_verifier_droit()
        if not self.line_ids:
            raise ValidationError(
                u"Aucun article suivi par numéro de série n'est à modifier "
                u"sur la DSS %s." % (request.name or u"sans référence")
            )
        # Les cases cochées font foi dès qu'elles ont changé (clic, recherche,
        # retrait à l'ouverture). Sinon la ligne mémoire de l'assistant reste
        # la source, comme avant. La sélection des autres lignes est déjà
        # dans leur propre ligne mémoire.
        if self.candidats_modifies and self.line_a_traiter_id and \
                self.candidat_ids:
            lots = self.candidat_ids.filtered("selected").mapped("lot_id")
            ligne = self._dss_memoire_ligne(self.line_a_traiter_id)
            if ligne:
                ligne.lot_ids = [(6, 0, lots.ids)]
        manques = []
        for line in self.line_ids:
            request_line = line.request_line_id
            lots = line.lot_ids
            quantite = self._dss_quantite_cible(request, request_line)
            cible = int(round(quantite or 0.0))
            # Trop de numéros : refus. Le surplus ne peut pas être sorti.
            if len(lots) > cible:
                surplus = len(lots) - cible
                raise ValidationError(
                    u"Article %s : %s numéros choisis pour %s attendus. "
                    u"Retirez %s numéro%s."
                    % (
                        request_line.product_id.name or u"sans article",
                        len(lots),
                        cible,
                        surplus,
                        u"" if surplus == 1 else u"s",
                    )
                )
            # Un numéro doit être libre à l'emplacement, ou déjà porté par
            # cette ligne. Un numéro retenu par une autre DSS est refusé.
            autorises = request_line._dss_lots_selectionnables()
            refusees = lots - autorises
            if refusees:
                raise ValidationError(
                    u"Le numéro de série %s n'est pas disponible pour "
                    u"l'article %s."
                    % (
                        u", ".join(refusees.mapped("name")),
                        request_line.product_id.name or u"sans article",
                    )
                )
            # Écriture sur la vraie ligne : le contrôle serveur AM-03 et la
            # trace dans le suivi s'appliquent normalement.
            request_line.write({"lot_ids": [(6, 0, lots.ids)]})
            if len(lots) < cible:
                manque = cible - len(lots)
                manques.append(
                    u"Article %s : il manque %s numéro%s"
                    % (
                        request_line.product_id.name or u"sans article",
                        manque,
                        u"" if manque == 1 else u"s",
                    )
                )
        if manques:
            # Odoo 10 n'a pas d'action client de notification : le message
            # est écrit dans le suivi de la DSS, et la sélection incomplète
            # reste bloquante à l'envoi.
            request.message_post(
                body=u"<b>Sélection des numéros de série incomplète</b><br/>"
                u"%s. L'envoi restera bloqué tant que la sélection "
                u"n'atteint pas la quantité demandée."
                % html_escape(u". ".join(manques))
            )
        return {"type": "ir.actions.act_window_close"}


class DssSerieWizardCandidat(models.TransientModel):

    _name = "dss.serie.wizard.candidat"
    _description = "Numero de serie candidat"
    _order = "lot_id"

    wizard_id = fields.Many2one(
        "dss.serie.wizard", string="Assistant", ondelete="cascade",
        required=True,
    )
    request_line_id = fields.Many2one(
        "dss.request.line", string=u"Ligne DSS", readonly=True
    )
    lot_id = fields.Many2one(
        "stock.production.lot", string=u"N° de série", readonly=True
    )
    # Renseigné à la création de la ligne, pas en champ related : un related
    # coûte cher pour 500 candidats lors de l'onchange de reconstruction.
    # L'article n'est pas affiché par ligne : il est dans l'en-tête, et son
    # name_get() pour 500 lignes coûtait 1,2 s.
    location_id = fields.Many2one(
        "stock.location", string="Emplacement", readonly=True
    )
    selected = fields.Boolean(string=u"Coché", default=False)
    # Faux pour un numéro retenu par une autre DSS envoyée : la case est
    # alors masquée et le numéro n'est pas écrivable.
    selectable = fields.Boolean(string=u"Sélectionnable", default=True)
    retenu_par = fields.Char(string=u"Retenu par", default=u"")
    lot_state = fields.Char(
        string=u"État", compute="_compute_lot_state", readonly=True
    )

    @api.depends("selected", "selectable", "retenu_par")
    def _compute_lot_state(self):
        for candidat in self:
            if candidat.retenu_par:
                candidat.lot_state = u"Retenu par la DSS %s" % (
                    candidat.retenu_par
                )
            elif candidat.selected:
                candidat.lot_state = u"Sélectionné"
            else:
                candidat.lot_state = u"Disponible"


class DssSerieWizardLine(models.TransientModel):

    _name = "dss.serie.wizard.line"
    _description = "Ligne de assistant des numeros de serie"

    wizard_id = fields.Many2one(
        "dss.serie.wizard", string="Assistant", ondelete="cascade"
    )
    request_line_id = fields.Many2one(
        "dss.request.line", string="Ligne DSS", readonly=True, required=True
    )
    product_id = fields.Many2one(
        "product.product", string="Article", readonly=True
    )
    # Quantité à honorer : la quantité sortie si elle a été corrigée avec
    # « Modifier Qte », sinon la quantité demandée.
    qty_cible = fields.Float(string=u"Qté attendue", readonly=True)
    serie_count = fields.Integer(
        string=u"N° de série choisis", compute="_compute_serie_etat"
    )
    serie_compteur = fields.Char(
        string=u"Compteur", compute="_compute_serie_etat"
    )
    serie_etat = fields.Char(
        string=u"État", compute="_compute_serie_etat"
    )
    lot_ids = fields.Many2many(
        "stock.production.lot", "dss_serie_wizard_line_lot_rel",
        "wizard_line_id", "lot_id", string=u"N° de série",
    )
    # Numéros proposés à la sélection : la vue limite le domaine à cette
    # liste ; action_valider() revalide avec _dss_lots_selectionnables().
    lot_proposes = fields.Many2many(
        "stock.production.lot", "dss_serie_wizard_line_prop_rel",
        "wizard_line_id", "lot_id", string=u"Numéros proposés",
    )
    serie_retenus_info = fields.Char(
        string=u"Retenus par une autre DSS",
        compute="_compute_serie_retenus",
    )

    @api.depends("lot_ids", "qty_cible")
    def _compute_serie_etat(self):
        """Compteur « X / N » et état de la sélection."""
        for line in self:
            choisis = len(line.lot_ids)
            cible = int(round(line.qty_cible or 0.0))
            line.serie_count = choisis
            line.serie_compteur = u"%s / %s" % (choisis, cible)
            manque = cible - choisis
            if manque == 0:
                line.serie_etat = u"Complet"
            elif manque == 1:
                line.serie_etat = u"Il manque 1 numéro"
            elif manque > 0:
                line.serie_etat = u"Il manque %s numéros" % manque
            else:
                line.serie_etat = u"Trop de numéros (%s pour %s)" % (
                    choisis,
                    cible,
                )

    @api.depends("request_line_id")
    def _compute_serie_retenus(self):
        """Liste les numéros de la ligne retenus par une autre DSS envoyée."""
        for line in self:
            request_line = line.request_line_id
            if not request_line or not request_line.product_id:
                line.serie_retenus_info = u""
                continue
            request = request_line.request_id
            libres = request._dss_lots_libres(request_line.product_id)
            disponibles = request._dss_lots_disponibles(
                request_line.product_id
            )
            retenus = libres - disponibles
            if not retenus:
                line.serie_retenus_info = u""
                continue
            autres = self.env["dss.request.line"].sudo().search(
                [
                    ("lot_ids", "in", retenus.ids),
                    ("request_id", "!=", request.id),
                    (
                        "request_id.state",
                        "not in",
                        ("brouillon", "rejete", "cloture"),
                    ),
                ]
            )
            par_lot = {}
            for autre in autres:
                for lot in autre.lot_ids & retenus:
                    par_lot.setdefault(
                        lot.id,
                        autre.request_id.name or u"sans référence",
                    )
            # Limitée aux lignes réellement retenues, dans l'ordre des noms.
            paires = [
                (lot, par_lot[lot.id])
                for lot in retenus.sorted(key=lambda item: item.name or u"")
                if lot.id in par_lot
            ]
            morceaux = [
                u"%s (DSS %s)" % (lot.name, reference)
                for lot, reference in paires[:10]
            ]
            if len(paires) > 10:
                morceaux.append(u"et %s autres" % (len(paires) - 10))
            line.serie_retenus_info = u", ".join(morceaux)
