# -*- coding: utf-8 -*-

from odoo import SUPERUSER_ID, api, fields, models
from odoo.exceptions import AccessError, ValidationError
from odoo.tools.float_utils import float_compare, float_is_zero


class DssTemplate(models.Model):
    """Kit d'articles propre à un service (AM-02)."""

    _name = "dss.template"
    # Description sans accent : Odoo 10 construit certains messages
    # d'erreur en bytes, et un accent y provoque UnicodeDecodeError.
    _description = "Template de materiel DSS"
    _order = "sequence, name, id"

    name = fields.Char(string="Titre", required=True)
    sequence = fields.Integer(string="Séquence", default=10)
    service_id = fields.Many2one(
        "dss.service",
        string="Service",
        required=True,
        ondelete="cascade",
        default=lambda self: self._dss_default_service(),
    )
    location_id = fields.Many2one(
        "stock.location",
        string="Emplacement",
        domain=[("usage", "=", "internal")],
        ondelete="restrict",
    )
    line_ids = fields.One2many(
        "dss.template.line",
        "template_id",
        string="Lignes",
        copy=True,
    )

    _sql_constraints = [
        (
            "dss_template_name_service_uniq",
            "unique(service_id, name)",
            u"Un template porte déjà ce titre dans ce service.",
        ),
    ]

    # ------------------------------------------------------------------
    # DROITS : création libre dans son service, modification et
    # suppression réservées au créateur, au Chef du même service ou à un
    # administrateur (AM-02, décision de l'encadreur).
    # ------------------------------------------------------------------
    @api.model
    def _dss_is_admin(self):
        """Vrai pour le superutilisateur ou un membre de base.group_system."""
        return (
            self.env.uid == SUPERUSER_ID
            or self.env.user.has_group("base.group_system")
        )

    @api.multi
    def _dss_est_chef_du_service(self):
        """Vrai si l'utilisateur est le Chef DSS du service du template."""
        self.ensure_one()
        user = self.env.user
        return bool(
            user.has_group("dss_v2.group_dss_chef")
            and self.service_id.dss_chef_id == user
        )

    @api.multi
    def _dss_peut_gerer(self):
        """Vrai si l'utilisateur peut modifier ou supprimer ce template."""
        self.ensure_one()
        return bool(
            self._dss_is_admin()
            or self.create_uid == self.env.user
            or self._dss_est_chef_du_service()
        )

    @api.multi
    def _dss_check_droit_gerer(self, action):
        """Refuse une modification ou une suppression non autorisée."""
        libelle = u"modifier" if action == "modifier" else u"supprimer"
        for rec in self:
            if not rec._dss_peut_gerer():
                raise AccessError(
                    u"Seul le créateur de ce template, le Chef de son "
                    u"service ou un administrateur peut le %s." % libelle
                )

    @api.model
    def _dss_default_service(self):
        """Service de l'utilisateur, ou vide s'il n'en a aucun."""
        return self.env["dss.request"]._dss_service_for_user(
            self.env.user
        ).id or False

    @api.model
    def create(self, vals):
        """Force le service de l'utilisateur à la création.

        Tout utilisateur rattaché à un service peut créer un template :
        son service lui est imposé, il ne peut pas créer pour un autre.
        """
        vals = dict(vals)
        if not self._dss_is_admin():
            service = self._dss_default_service()
            if not service:
                raise ValidationError(
                    u"Vous n'êtes rattaché à aucun service : impossible de "
                    u"créer un template."
                )
            vals["service_id"] = service
        if not vals.get("service_id"):
            raise ValidationError(
                u"Un template doit appartenir à un service."
            )
        return super(DssTemplate, self).create(vals)

    @api.multi
    def write(self, vals):
        """Contrôle le droit de modifier, puis le changement de service."""
        vals = dict(vals)
        # Un administrateur garde la main (maintenance et tests).
        if not self._dss_is_admin():
            self._dss_check_droit_gerer("modifier")
        if "service_id" in vals and not self._dss_is_admin():
            for rec in self:
                if vals["service_id"] != rec.service_id.id:
                    raise AccessError(
                        u"Le service d'un template ne peut pas être modifié."
                    )
        return super(DssTemplate, self).write(vals)

    @api.constrains("location_id")
    def _check_location_for_lines(self):
        for template in self:
            template.line_ids._check_product_in_template_location()

    @api.multi
    def unlink(self):
        """Réserve la suppression au créateur, au Chef du service ou admin."""
        if not self._dss_is_admin():
            self._dss_check_droit_gerer("supprimer")
        return super(DssTemplate, self).unlink()


class DssTemplateLine(models.Model):
    """Ligne d'article d'un template de matériel."""

    _name = "dss.template.line"
    _description = "Ligne de template de materiel"
    _order = "template_id, id"

    template_id = fields.Many2one(
        "dss.template",
        string="Template",
        required=True,
        ondelete="cascade",
    )
    product_id = fields.Many2one(
        "product.product",
        string="Article",
        required=True,
        ondelete="restrict",
    )
    tracking = fields.Selection(
        related="product_id.tracking",
        string="Suivi",
        readonly=True,
    )
    quantity = fields.Float(
        string="Quantité",
        required=True,
        default=1.0,
        digits=(16, 2),
    )

    _sql_constraints = [
        (
            "dss_template_line_product_uniq",
            "unique(template_id, product_id)",
            u"Cet article est déjà présent dans le template.",
        ),
    ]

    # ------------------------------------------------------------------
    # DROITS : éditer les lignes d'un template est une modification du
    # template. Le même contrôle s'applique donc ici.
    # ------------------------------------------------------------------
    @api.multi
    def _dss_check_droit_lignes(self, action):
        for line in self:
            template = line.template_id
            if template and not template._dss_peut_gerer():
                template._dss_check_droit_gerer(action)

    @api.model
    def create(self, vals):
        line = super(DssTemplateLine, self).create(vals)
        line._dss_check_droit_lignes("modifier")
        return line

    @api.multi
    def write(self, vals):
        # Pas de self._dss_is_admin() : cette methode n'existe que sur
        # dss.template. _dss_check_droit_lignes la couvre deja, car
        # _dss_peut_gerer() autorise l'administrateur.
        self._dss_check_droit_lignes("modifier")
        return super(DssTemplateLine, self).write(vals)

    @api.multi
    def unlink(self):
        # La suppression en cascade du template supprime ses lignes :
        # template_id est alors vide, donc aucun controle n'est leve.
        self._dss_check_droit_lignes("modifier")
        return super(DssTemplateLine, self).unlink()

    @api.constrains("quantity")
    def _check_quantity_positive(self):
        """Une quantité strictement positive est obligatoire."""
        for line in self:
            if not line.quantity or float_compare(
                line.quantity, 0.0, precision_digits=2
            ) <= 0:
                raise ValidationError(
                    u"La quantité de l'article %s doit être supérieure à 0."
                    % (line.product_id.display_name or u"")
                )

    @api.constrains("quantity", "product_id")
    def _check_serial_quantity(self):
        """Un article à numéro de série exige une quantité entière."""
        for line in self:
            if not line.product_id or line.product_id.tracking != "serial":
                continue
            if not float_is_zero(
                line.quantity - round(line.quantity), precision_digits=6
            ):
                raise ValidationError(
                    u"L'article %s est suivi par numéro de série : la "
                    u"quantité doit être un entier."
                    % line.product_id.display_name
                )

    @api.multi
    def _check_product_in_template_location(self):
        Product = self.env["product.product"]
        for line in self:
            template = line.template_id
            if not template.location_id:
                raise ValidationError(
                    u"Veuillez sélectionner un emplacement avant d'ajouter "
                    u"un article au template."
                )
            product_ids = Product._dss_product_ids_at_location(
                template.location_id.id
            )
            if line.product_id.id not in product_ids:
                raise ValidationError(
                    u"L'article %s n'a pas de stock positif dans "
                    u"l'emplacement %s."
                    % (
                        line.product_id.display_name,
                        template.location_id.display_name,
                    )
                )

    @api.constrains("template_id", "product_id")
    def _check_product_location(self):
        self._check_product_in_template_location()
