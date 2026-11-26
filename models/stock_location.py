# -*- coding: utf-8 -*-

from odoo import SUPERUSER_ID, api, fields, models
from odoo.exceptions import AccessError


class StockLocation(models.Model):
    """Ajoute l'indicateur « double validation requise » aux emplacements.

    HYPOTHÈSE DOCUMENTÉE (spécification, décision 1)
        Les sous-emplacements ne sont PAS gérés. L'indicateur est lu
        directement sur l'emplacement choisi dans la demande DSS
        (dss.request.location_id) : il n'est jamais hérité d'un emplacement
        parent ni consolidé sur les enfants. Un emplacement enfant non coché
        reste donc un emplacement « normal », même si son parent est coché.
    """

    _inherit = "stock.location"

    double_validation_requise = fields.Boolean(
        string="Double validation requise",
        default=False,
        copy=False,
        help=u"Si cette case est cochée, une demande DSS portant sur cet "
             u"emplacement exige, après la validation du magasinier, une "
             u"validation finale par un utilisateur du groupe "
             u"DSS / Chef Magasin.",
    )

    def _dss_check_double_validation_write(self, vals):
        """Réserve la modification de l'indicateur à l'administrateur.

        Le champ est aussi masqué dans la vue pour les non-administrateurs
        (views/dss_stock_location_views.xml), mais un attribut de vue ne
        protège rien : un appel RPC direct pourrait sinon transformer un
        emplacement normal en emplacement à double validation, ou l'inverse,
        et changer ainsi le circuit de toutes les demandes à venir.
        """
        if not vals or "double_validation_requise" not in vals:
            return
        # Le superutilisateur garde l'accès complet (maintenance et tests).
        if self.env.uid == SUPERUSER_ID:
            return
        if self.env.user.has_group("base.group_system"):
            return
        raise AccessError(
            u"Seul un administrateur peut modifier l'indicateur "
            u"« Double validation requise » d'un emplacement de stock."
        )

    @api.model
    def create(self, vals):
        self._dss_check_double_validation_write(vals)
        return super(StockLocation, self).create(vals)

    @api.multi
    def write(self, vals):
        self._dss_check_double_validation_write(vals)
        return super(StockLocation, self).write(vals)
