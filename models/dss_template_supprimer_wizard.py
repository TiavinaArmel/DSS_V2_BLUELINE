# -*- coding: utf-8 -*-

from odoo import api, fields, models
from odoo.exceptions import UserError


class DssTemplateSupprimerWizard(models.TransientModel):
    """Confirmation de suppression d'un template (Odoo 10 : pas de confirm
    sur les boutons de card kanban)."""

    _name = "dss.template.supprimer.wizard"
    _description = "Confirmation de suppression de template"

    template_id = fields.Many2one(
        "dss.template",
        string="Template",
        required=True,
        ondelete="cascade",
    )
    template_name = fields.Char(
        related="template_id.name",
        string="Titre",
        readonly=True,
    )

    @api.multi
    def action_confirmer(self):
        """Supprime le template, puis recharge la DSS si elle est connue."""
        self.ensure_one()
        template = self.template_id
        if not template:
            raise UserError(u"Le template à supprimer est introuvable.")
        template.action_supprimer()
        dss_id = self.env.context.get("dss_id")
        if dss_id:
            request = self.env["dss.request"].browse(dss_id).exists()
            if request:
                return request._dss_action_recharger()
        return {"type": "ir.actions.act_window_close"}
