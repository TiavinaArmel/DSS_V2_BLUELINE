# -*- coding: utf-8 -*-
"""Assistant de choix des numéros de série d'une DSS.

Le même assistant sert deux acteurs :
  - le demandeur, en brouillon, pour choisir les numéros de SES lignes ;
  - le Magasin, à l'étape Validation Stock, pour les ajuster, comme avant.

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
    line_ids = fields.One2many(
        "dss.serie.wizard.line", "wizard_id", string="Articles"
    )

    def _dss_quantite_cible(self, request, line):
        """Quantité à honorer : sortie corrigée si elle existe, sinon demandée."""
        if request.state == "brouillon" or not request.is_qty_modified:
            return line.qty_demandee
        return line.qty_sortie

    @api.model
    def default_get(self, fields_list):
        """Préremplit une ligne par article suivi par numéro de série."""
        res = super(DssSerieWizard, self).default_get(fields_list)
        request_id = self.env.context.get("default_request_id") or \
            self.env.context.get("active_id")
        if not request_id:
            return res
        request = self.env["dss.request"].browse(request_id)
        lines = []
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
            lines.append(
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
        res["request_id"] = request_id
        res["line_ids"] = lines
        return res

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
