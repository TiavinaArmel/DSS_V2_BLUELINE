# -*- coding: utf-8 -*-

from cgi import escape as html_escape

from odoo import api, fields, models
from odoo.exceptions import AccessError, ValidationError


class DssRequestTemplate(models.Model):
    """Application d'un template de materiel sur une demande DSS (AM-02)."""

    _inherit = "dss.request"

    # Panneau de cards de l'onglet Articles. Non stocke : la liste est relue
    # a chaque affichage, et la regle d'acces limite deja les services.
    template_ids = fields.Many2many(
        "dss.template",
        string="Templates du service",
        compute="_compute_template_ids",
        store=False,
    )
    # Sert a afficher le message "aucun service" a la place des cards.
    # Champ stocke avec une valeur par defaut : la vue doit pouvoir le lire
    # aussi sur une DSS non encore enregistree.
    dss_a_un_service = fields.Boolean(
        string="Service rattache",
        default=lambda self: bool(
            self._dss_service_for_user(self.env.user)
        ),
    )
    # Sert a afficher « Aucun template pour votre service. » quand la liste
    # lue par _compute_template_ids est vide.
    # Le default sert aux DSS non enregistrees : default_get ne calcule pas
    # un champ non stocke. Sur une DSS enregistree, le compute repond.
    dss_a_des_templates = fields.Boolean(
        string="Des templates existent",
        compute="_compute_dss_a_des_templates",
        default=lambda self: bool(
            self.env["dss.template"].search([], limit=1)
        ),
    )

    @api.multi
    def _compute_template_ids(self):
        """Templates visibles par l'utilisateur, tries par sequence."""
        templates = self.env["dss.template"].search(
            [], order="sequence, name, id"
        )
        for rec in self:
            rec.template_ids = templates

    @api.depends("template_ids")
    def _compute_dss_a_des_templates(self):
        """Vrai des qu'au moins un template est visible par l'utilisateur."""
        for rec in self:
            rec.dss_a_des_templates = bool(rec.template_ids)

    @api.multi
    def _dss_action_recharger(self):
        """Reouvre la DSS pour recharger les lignes et le panneau."""
        self.ensure_one()
        return {
            "type": "ir.actions.act_window",
            "name": self.display_name,
            "res_model": "dss.request",
            "res_id": self.id,
            "view_mode": "form",
            "target": "current",
        }

    @api.multi
    def appliquer_template(self, template):
        """Ajoute les lignes d'un template a cette DSS (methode metier).

        Aucun lien n'est conserve vers le template : les lignes creees sont
        des copies. Modifier ou supprimer le template ensuite ne touche pas
        la DSS.

        Retourne un dictionnaire de compte rendu, utile aux tests :
        lignes ajoutees, lignes fusionnees, articles ignores.
        """
        self.ensure_one()
        # Seul le brouillon est modifiable dans le module : la vue rend les
        # lignes en lecture seule des la soumission, et write() refuse toute
        # ecriture hors brouillon (verrou d'etat).
        if self.state != "brouillon":
            raise ValidationError(
                u"Ce template ne peut être appliqué que sur une DSS en "
                u"brouillon, avant la validation Magasin."
            )
        if not self._dss_sortie_consomme_stock():
            raise ValidationError(
                u"Ce template ne s'applique pas à un retour de matériel : "
                u"cette DSS ne consomme pas de stock."
            )
        if not template:
            raise ValidationError(u"Aucun template n'a été fourni.")

        # Controle serveur, en plus de la regle d'acces. L'administrateur
        # reste libre (maintenance et tests).
        is_admin = (
            self.env.user.has_group("base.group_system")
            or self.env.uid == 1
        )
        if not is_admin:
            service = self._dss_service_for_user(self.env.user)
            if not service or template.service_id.id != service.id:
                raise AccessError(
                    u"Ce template appartient à un autre service que le vôtre."
                )

        if not template.line_ids:
            raise ValidationError(
                u"Le template « %s » ne contient aucune ligne."
                % (template.name or u"")
            )

        commandes = []
        ajoutees = 0
        fusionnees = 0
        ignores = []
        # Quantites cumulees par article, pour un seul write a la fin :
        # dss.request.write() rafraichit alors les alertes AM-04 une seule fois.
        cumul = {}
        for ligne_template in template.line_ids:
            product = ligne_template.product_id
            if not product or not product.active or product.type == "service":
                ignores.append(
                    product.display_name if product else u"article supprimé"
                )
                continue
            quantite = ligne_template.quantity
            if product.tracking == "serial":
                # AM-03 : une ligne par unite, sans numero choisi.
                unites = int(round(quantite)) if quantite > 0 else 0
                for _unite in range(unites):
                    commandes.append(
                        (0, 0, {"product_id": product.id, "qty_demandee": 1.0})
                    )
                    ajoutees += 1
                continue
            # Article non serialise : une ligne existante recoit la quantite.
            existante = self.line_ids.filtered(
                lambda l: l.product_id == product and not l.lot_id
            )[:1]
            if existante:
                cumul[existante.id] = (
                    cumul.get(existante.id, existante.qty_demandee) + quantite
                )
                fusionnees += 1
            else:
                commandes.append(
                    (0, 0, {"product_id": product.id, "qty_demandee": quantite})
                )
                ajoutees += 1

        for line_id, quantite in cumul.items():
            commandes.append((1, line_id, {"qty_demandee": quantite}))

        if not commandes:
            raise ValidationError(
                u"Aucun article du template « %s » ne peut être ajouté à "
                u"cette DSS." % (template.name or u"")
            )

        vals = {"line_ids": commandes}
        if not self.location_id and template.location_id:
            # R5 : l'emplacement du template ne remplit qu'un champ vide.
            vals["location_id"] = template.location_id.id
        self.write(vals)

        # R10 : trace dans l'historique. Les noms sont echappes : le corps du
        # message est du HTML.
        corps = (
            u"Template <b>%s</b> utilisé : %s ligne(s) ajoutée(s)"
            % (html_escape(template.name or u""), ajoutees)
        )
        if fusionnees:
            corps += u", %s article(s) déjà présent(s) additionné(s)" % fusionnees
        corps += u"."
        if ignores:
            corps += u"<br/>Articles ignorés : %s." % u", ".join(
                html_escape(nom or u"") for nom in ignores
            )
        self.message_post(body=corps, subtype="mail.mt_note")

        return {
            "ajoutees": ajoutees,
            "fusionnees": fusionnees,
            "ignores": ignores,
        }

    @api.multi
    def action_nouveau_template(self):
        """Ouvre un formulaire de template prerempli (service et emplacement)."""
        self.ensure_one()
        service = self._dss_service_for_user(self.env.user)
        return {
            "type": "ir.actions.act_window",
            "name": u"Nouveau template",
            "res_model": "dss.template",
            "view_mode": "form",
            "target": "new",
            "context": {
                "default_service_id": service.id or False,
                "default_location_id": self.location_id.id or False,
                "dss_id": self.id or False,
            },
        }
