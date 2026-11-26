# -*- coding: utf-8 -*-

from odoo import api, fields, models


class ResUsers(models.Model):
    """Expose les services en suppléance, pour les règles d'enregistrement.

    POURQUOI CE CHAMP
        Une ir.rule Odoo 10 est évaluée avec pour seule variable `user` :
        elle ne peut pas lancer de recherche. Pour qu'un suppléant de Chef DSS
        voie les demandes du service pendant l'absence du titulaire, la règle
        compare donc le service de la demande à la liste calculée ici.
        Le champ n'est PAS stocké : la fenêtre début/fin est réévaluée à
        chaque contrôle, sans tâche planifiée de rafraîchissement.
    """

    _inherit = "res.users"

    dss_suppleance_service_ids = fields.Many2many(
        "dss.service",
        compute="_compute_dss_suppleance_service_ids",
        string=u"Services en suppléance (Chef DSS)",
    )

    @api.multi
    def _compute_dss_suppleance_service_ids(self):
        # sudo() : la lecture des délégations ne doit pas dépendre des droits
        # de l'utilisateur évalué (les règles du modèle de délégation le
        # limiteraient à ses propres lignes, ce qui est déjà le cas ici).
        Delegation = self.env["dss.delegation"].sudo()
        now = fields.Datetime.now()
        for user in self:
            delegations = Delegation.search([
                ("role", "=", "chef_service"),
                ("suppleant_id", "=", user.id),
                ("active", "=", True),
                ("date_debut", "<=", now),
                ("date_fin", ">=", now),
            ])
            user.dss_suppleance_service_ids = [
                (6, 0, delegations.mapped("service_id").ids)
            ]
