# -*- coding: utf-8 -*-

from odoo import models, fields, api


class DssValidationFinaleRetourWizard(models.TransientModel):
    """Assistant de retour au magasin après une validation finale.

    Comme les autres assistants du module, il ne contient aucune logique
    métier : il recueille le motif obligatoire, l'écrit sur la demande via le
    contexte du workflow (les champs de validation sont verrouillés en
    écriture directe), puis appelle l'action réelle sur dss.request.
    """

    _name = "dss.validation.finale.retour.wizard"
    _description = u"Assistant de retour au magasin (validation finale)"

    request_id = fields.Many2one(
        "dss.request", string=u"Demande DSS", required=True, readonly=True
    )
    motif = fields.Text(string=u"Motif du retour", required=True)

    @api.multi
    def action_confirmer(self):
        self.ensure_one()
        self.request_id._dss_write_workflow({
            "motif_retour_validation_finale": self.motif,
        })
        self.request_id.action_retourner_magasin()
        return {"type": "ir.actions.act_window_close"}
