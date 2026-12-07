# -*- coding: utf-8 -*-

from odoo import models, fields, api


class DssAutoValidationWizard(models.TransientModel):
    """Assistant d'auto-validation du Chef demandeur (spécification, 12).

    Comme les autres assistants du module, il ne porte aucune logique métier :
    il confirme l'intention, puis appelle action_auto_valider_chef() sur la
    demande, seul point d'entrée autorisé à contourner la séparation des
    tâches de _dss_role_actor().
    """

    _name = "dss.auto_validation.wizard"
    _description = u"Assistant d'auto-validation du Chef DSS"

    request_id = fields.Many2one(
        "dss.request", string=u"Demande DSS", required=True, readonly=True
    )

    @api.multi
    def action_confirmer(self):
        self.ensure_one()
        self.request_id.action_auto_valider_chef()
        return {"type": "ir.actions.act_window_close"}

    @api.multi
    def action_annuler(self):
        return {"type": "ir.actions.act_window_close"}
