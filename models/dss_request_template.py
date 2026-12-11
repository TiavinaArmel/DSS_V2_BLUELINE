# -*- coding: utf-8 -*-

from cgi import escape as html_escape

from odoo import api, fields, models
from odoo.exceptions import AccessError, ValidationError


class DssRequestTemplate(models.Model):
    """Application d'un template de materiel sur une demande DSS (AM-02)."""

    _inherit = "dss.request"

    # Champ deroulant de l'onglet Articles. La liste est filtree par la
    # regle d'acces dss.template : seuls les templates du service de
    # l'utilisateur sont proposes. copy=False : une DSS dupliquee ne doit
    # pas heriter du template.
    template_id = fields.Many2one(
        "dss.template",
        string="Template",
        copy=False,
    )

    @api.onchange("template_id")
    def _onchange_template_id(self):
        """Ajoute les lignes du template choisi, puis vide le champ.

        Reutilise appliquer_template() : aucune regle metier n'est
        dupliquee entre le bouton (supprime) et l'onchange.
        """
        template = self.template_id
        if not template:
            return
        resultat = self.appliquer_template(template)
        # R2 : vider le champ permet de reutiliser le meme template.
        self.template_id = False
        if resultat["ignores"]:
            return {
                "warning": {
                    "title": u"Articles ignorés",
                    "message": (
                        u"Ces articles archivés ou supprimés n'ont pas été "
                        u"ajoutés : %s."
                        % u", ".join(resultat["ignores"])
                    ),
                }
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
        if self.type_intervention == "retour_materiel":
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
                # AM-03 : un article serialise se sort a l'unite, une ligne
                # par unite, sans numero choisi. Ces lignes ne fusionnent
                # JAMAIS avec une ligne existante.
                unites = int(round(quantite)) if quantite > 0 else 0
                for _unite in range(unites):
                    commandes.append(
                        (0, 0, {
                            "product_id": product.id,
                            "qty_demandee": 1.0,
                            "lot_id": False,
                        })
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
            if isinstance(line_id, models.NewId):
                # Ligne non enregistree (saisie en cours) : la commande
                # (1, NewId, vals) est ignoree par l'ORM d'Odoo 10. On ecrit
                # directement la quantite dans le cache du formulaire.
                self.line_ids.filtered(
                    lambda l: l.id == line_id
                ).qty_demandee = quantite
            else:
                commandes.append((1, line_id, {"qty_demandee": quantite}))

        vals = {}
        if commandes:
            vals["line_ids"] = commandes
            if not self.location_id and template.location_id:
                # L'emplacement du template ne remplit qu'un champ vide :
                # un emplacement deja saisi n'est jamais ecrase.
                vals["location_id"] = template.location_id.id
        if vals and not isinstance(self.id, models.NewId):
            self.write(vals)
        elif vals:
            # DSS non enregistree (onchange sur une fiche neuve) : write()
            # ne peut pas s'executer sur un NewId. L'affectation de champ
            # alimente le cache du formulaire, comme le fait Odoo.
            for nom, valeur in vals.items():
                self[nom] = valeur

        # Trace dans l'historique. Un onchange sur une DSS non enregistree
        # n'a pas de fil de discussion : message_post est alors impossible.
        if not isinstance(self.id, models.NewId):
            corps = (
                u"Template <b>%s</b> utilisé : %s ligne(s) ajoutée(s)"
                % (html_escape(template.name or u""), ajoutees)
            )
            if fusionnees:
                corps += (
                    u", %s article(s) déjà présent(s) additionné(s)"
                    % fusionnees
                )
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
