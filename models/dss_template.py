# -*- coding: utf-8 -*-

from cgi import escape as html_escape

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
    # Resume pret a afficher dans une card (bloc 3). Non stocke : il suit
    # toujours les lignes du template.
    resume_articles = fields.Html(
        string="Articles",
        compute="_compute_resume_articles",
        store=False,
    )

    @api.depends("line_ids.product_id", "line_ids.quantity")
    def _compute_resume_articles(self):
        """Une ligne "Article x quantite" par article, 8 au maximum."""
        formateur = self.env["dss.request"]._dss_format_quantite
        for rec in self:
            lignes = rec.line_ids
            morceaux = []
            # Les noms viennent de la base : ils sont echappes avant d'entrer
            # dans le HTML, sinon un nom contenant du balisage casserait la card.
            for line in lignes[:8]:
                morceaux.append(
                    u"%s x %s"
                    % (
                        html_escape(line.product_id.display_name or u""),
                        formateur(line.quantity),
                    )
                )
            reste = len(lignes) - 8
            if reste > 0:
                morceaux.append(u"… et %d autres" % reste)
            rec.resume_articles = (
                u"<br/>".join(morceaux) if morceaux else False
            )

    @api.multi
    def action_utiliser(self):
        """Applique ce template a la DSS passee dans le contexte (dss_id)."""
        self.ensure_one()
        dss_id = self.env.context.get("dss_id")
        if not dss_id:
            # active_id vaut False tant que la DSS n'est pas enregistree.
            raise ValidationError(
                u"Enregistrez d'abord la DSS, puis utilisez le template."
            )
        request = self.env["dss.request"].browse(dss_id).exists()
        if not request:
            raise ValidationError(u"La DSS demandée est introuvable.")
        request.appliquer_template(self)
        # Recharge la DSS : lignes ajoutees et panneau relus.
        return request._dss_action_recharger()

    @api.multi
    def action_modifier(self):
        """Ouvre le formulaire du template courant."""
        self.ensure_one()
        return {
            "type": "ir.actions.act_window",
            "name": u"Modifier le template",
            "res_model": "dss.template",
            "res_id": self.id,
            "view_mode": "form",
            "target": "current",
        }

    @api.multi
    def action_demander_suppression(self):
        """Ouvre l'assistant de confirmation avant suppression.

        Odoo 10 n'honore pas l'attribut confirm sur un bouton de card
        kanban : la confirmation passe donc par ce petit assistant.
        """
        self.ensure_one()
        # La lecture du service est deja filtree par la regle d'acces.
        return {
            "type": "ir.actions.act_window",
            "name": u"Supprimer le template",
            "res_model": "dss.template.supprimer.wizard",
            "view_mode": "form",
            "target": "new",
            "context": {
                "default_template_id": self.id,
                "dss_id": self.env.context.get("dss_id") or False,
            },
        }

    @api.multi
    def action_supprimer(self):
        """Supprime le template apres controle de service."""
        self.ensure_one()
        if not self._dss_is_admin():
            service = self._dss_default_service()
            if not service or self.service_id.id != service:
                raise AccessError(
                    u"Ce template appartient à un autre service."
                )
        self.unlink()
        return True

    _sql_constraints = [
        (
            "dss_template_name_service_uniq",
            "unique(service_id, name)",
            u"Un template porte déjà ce titre dans ce service.",
        ),
    ]

    @api.model
    def _dss_is_admin(self):
        """Vrai pour le superutilisateur ou un membre de base.group_system."""
        return (
            self.env.uid == SUPERUSER_ID
            or self.env.user.has_group("base.group_system")
        )

    @api.model
    def _dss_default_service(self):
        """Service de l'utilisateur, ou vide s'il n'en a aucun."""
        return self.env["dss.request"]._dss_service_for_user(
            self.env.user
        ).id or False

    @api.model
    def create(self, vals):
        """Force le service de l'utilisateur à la création."""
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
        """Refuse le changement de service hors administrateur."""
        vals = dict(vals)
        if "service_id" in vals and not self._dss_is_admin():
            for rec in self:
                if vals["service_id"] != rec.service_id.id:
                    raise AccessError(
                        u"Le service d'un template ne peut pas être modifié."
                    )
        return super(DssTemplate, self).write(vals)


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
