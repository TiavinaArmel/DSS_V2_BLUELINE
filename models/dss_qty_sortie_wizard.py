# -*- coding: utf-8 -*-
from odoo import SUPERUSER_ID, models, fields, api
from odoo.exceptions import AccessError, ValidationError
from odoo.tools import html_escape
from odoo.tools.float_utils import float_compare

# motif proposé par défaut au magasinier lorsqu'une quantité diffère de
# la demande. Ce texte suffit à justifier l'écart : le magasinier n'a pas
# à le réécrire pour valider une simple correction de quantité.
MOTIF_ECART_DEFAUT = u"Stock insuffisant"

"""
Ce fichier permet au magasin d'ajuster les quantités avant la validation finale.

POURQUOI :
    Parce que le magasin peut constater que :
        - le stock réel diffère du stock demandé,
        - il faut sortir moins que demandé,
        - il faut retourner plus que prévu,
        - il faut tracer ces changements.
"""


class DssQtySortieWizard(models.TransientModel):

    _name = "dss.qty.sortie.wizard"
    _description = "Assistant de saisie des quantites"

    request_id = fields.Many2one(
        "dss.request", string="Demande DSS", required=True, readonly=True
    )
    line_ids = fields.One2many(
        "dss.qty.sortie.wizard.line", "wizard_id", string="Articles"
    )

    # One2many pointe vers dss.qty.sortie.wizard.line.
    # One2many permet au wizard d'accéder à plusieurs enregistrements
    # de dss.qty.sortie.wizard.line liés à ce wizard grâce au champ wizard_id.

    @api.model
    def default_get(self, fields_list):
        # self ici = DssQtySortieWizard.
        # fields_list = liste des champs demandés par Odoo à pré-remplir
        # (elle est fournie par Odoo, pas par dss.request).

        # Méthode appelée automatiquement par Odoo à l'ouverture du wizard.
        res = super(DssQtySortieWizard, self).default_get(fields_list)
        # Appel du modèle parent pour récupérer la structure de base
        # du pré-remplissage.

        request_id = self.env.context.get("default_request_id") or self.env.context.get(
            "active_id"
        )
        # Deux façons de récupérer l'id de la demande pour pré-remplir
        # les champs du wizard :
        #   - default_request_id : id passé par le bouton dans la vue
        #   - active_id          : enregistrement courant sélectionné

        if request_id:
            # Si l'id de la demande est trouvé
            request = self.env["dss.request"].browse(request_id)
            # On charge la DSS correspondante
            lines = []  # Liste vide pour contenir les lignes de la demande
            for line in request.line_ids:
                # Le Basculement diffère maintenant son retour après la sortie.
                # Les sorties pures et le dépannage conservent leur règle déjà
                # portée par is_sortie_only ; les autres types sont inchangés.
                retour_differe = (
                    line.is_sortie_only
                    or request.type_intervention == "basculement"
                )
                # AM-05 : le motif part du texte déjà saisi sur la ligne, sinon
                # du motif par défaut. Il est aussi mémorisé comme valeur
                # initiale : le seul préremplissage ne compte donc pas comme
                # une modification de la ligne.
                motif_ecart = (
                    line.motif_ecart or u""
                ).strip() or MOTIF_ECART_DEFAUT
                lines.append(
                    (
                        0,
                        0,
                        {
                            "request_line_id": line.id,
                            "product_id": line.product_id.id,
                            "qty_demandee": line.qty_demandee,
                            "qty_sortie": (
                                0.0 if line.is_retour_materiel else line.qty_sortie
                            ),
                            "qty_retour": (
                                0.0 if retour_differe else line.qty_retour
                            ),
                            "is_sortie_only": line.is_sortie_only,
                            "is_retour_materiel": line.is_retour_materiel,
                            "request_type_intervention": request.type_intervention,
                            "motif_ecart": motif_ecart,
                            "qty_sortie_initiale": (
                                0.0 if line.is_retour_materiel else line.qty_sortie
                            ),
                            "qty_retour_initiale": (
                                0.0 if retour_differe else line.qty_retour
                            ),
                            "motif_ecart_initial": motif_ecart,
                        },
                    )
                    # (0, 0, {...}) = créer une nouvelle ligne One2many
                )
            res["request_id"] = request_id
            res["line_ids"] = lines
        return res
        # Sinon, on retourne simplement le résultat du pré-remplissage
        # par défaut.

    @api.model
    def _motif_ecart_absent(self, motif):
        """Indique si aucun motif n'accompagne une modification de quantité.

        Le champ est prérempli avec MOTIF_ECART_DEFAUT et ce texte est accepté
        tel quel : corriger une quantité ne doit pas obliger à réécrire le
        motif. Seule une valeur vidée par le magasinier est refusée.
        """
        return not (motif or u"").strip()

    @api.multi
    def action_valider(self):
        # self ici = DssQtySortieWizard.
        # Cette méthode compare les anciennes valeurs aux nouvelles,
        # puis poste un message dans le chatter.

        self.ensure_one()  # S'assurer de ne traiter qu'un seul enregistrement
        # ------------------------------------------------------------------
        # CONTRÔLES SERVEUR AJOUTÉS (sécurité et intégrité)
        # L'ACL du modèle assistant limite déjà sa création au groupe Magasin,
        # mais l'ACL ne dit rien sur la DEMANDE ciblée : on revérifie donc
        # le rôle et l'étape avant toute écriture sur les lignes.
        # ------------------------------------------------------------------
        request = self.request_id
        # 1) Le rôle : le superutilisateur reste autorisé (scripts et tests).
        if self.env.uid != SUPERUSER_ID and not self.env.user.has_group(
            "dss_v2.group_dss_magasin"
        ):
            raise AccessError(
                u"Seul un utilisateur du groupe DSS / Magasin peut modifier "
                u"les quantités de stock."
            )
        # 2) L'étape : l'ajustement n'a de sens que pendant la préparation
        #    au Stock. Après approbation ou clôture, les mouvements sont déjà
        #    enregistrés : une modification fausserait l'historique.
        if request.state != "valide_magasin":
            raise ValidationError(
                u"Les quantités ne peuvent être modifiées qu'à l'étape "
                u"Validation Stock."
            )
        changements = []  # Pour stocker la liste des changements détectés
        lignes_modifiees = False
        for line in self.line_ids:
            request_line = line.request_line_id
            if request_line.is_retour_materiel:
                qty_retour_initiale = line.qty_retour_initiale
                qty_retour = line.qty_retour
                retour_modifie = float_compare(
                    qty_retour,
                    qty_retour_initiale,
                    precision_digits=2,
                ) != 0
                if float_compare(
                    qty_retour, 0.0, precision_digits=2
                ) < 0:
                    raise ValidationError(
                        u"La quantité retournée ne peut pas être négative "
                        u"pour l'article %s." % line.product_id.name
                    )
                # le motif par défaut suffit à justifier la
                # variation ; seul un champ vidé est refusé.
                if retour_modifie and self._motif_ecart_absent(
                    line.motif_ecart
                ):
                    raise ValidationError(
                        u"Le motif de modification de la quantité retournée "
                        u"est obligatoire pour l'article %s."
                        % line.product_id.name
                    )
                if retour_modifie:
                    request_line.with_context(
                        dss_workflow_write=True
                    ).write({
                        "qty_demandee": 0.0,
                        "qty_sortie": 0.0,
                        "qty_installee": 0.0,
                        "qty_retour": qty_retour,
                        "motif_ecart": line.motif_ecart,
                    })
                    lignes_modifiees = True
                    changements.append(
                        u"\u2022 Article %s : Quantité retour demandée : %s, "
                        u"Quantité retour validée : %s, Motif : %s"
                        % (
                            html_escape(line.product_id.name or u""),
                            qty_retour_initiale,
                            qty_retour,
                            html_escape(
                                line.motif_ecart or u""
                            ).replace("\n", "<br/>"),
                        )
                    )
                continue

            parties = []
            is_sortie_only = request_line.is_sortie_only
            # Comparaison entre l'ancienne et la nouvelle Quantité de sortie
            ancienne_sortie = request_line.qty_sortie
            nouvelle_sortie = line.qty_sortie
            if ancienne_sortie != nouvelle_sortie:
                parties.append(
                    u"Qté sortie %s \u2192 %s" % (ancienne_sortie, nouvelle_sortie)
                )
            # Comparaison entre l'ancienne et la nouvelle Quantité de retour
            ancienne_retour = request_line.qty_retour
            # Même règle côté serveur : une valeur qty_retour injectée par RPC
            # dans le wizard d'un Basculement ne doit pas créer de retour anticipé.
            nouvelle_retour = (
                0.0
                if (
                    is_sortie_only
                    or request.type_intervention == "basculement"
                )
                else line.qty_retour
            )
            if ancienne_retour != nouvelle_retour:
                parties.append(
                    u"Qté retour %s \u2192 %s" % (ancienne_retour, nouvelle_retour)
                )

            ligne_modifiee = (
                float_compare(
                    nouvelle_sortie,
                    line.qty_sortie_initiale,
                    precision_digits=2,
                ) != 0
                or float_compare(
                    nouvelle_retour,
                    line.qty_retour_initiale,
                    precision_digits=2,
                ) != 0
                or line.motif_ecart != line.motif_ecart_initial
            )

            # Une ligne non touchée suit automatiquement la demande initiale.
            if not ligne_modifiee:
                nouvelle_sortie = line.qty_demandee
                nouvelle_retour = 0.0
            else:
                lignes_modifiees = True

            # Toute sortie différente de la demande initiale doit être
            # justifiée avant l'écriture dans la ligne DSS.
            sortie_differente = float_compare(
                nouvelle_sortie,
                line.qty_demandee,
                precision_digits=2,
            ) != 0
            # AM-05 : le motif est prérempli pour éviter une saisie inutile.
            # Il est accepté tel quel ; seule une valeur vidée par le
            # magasinier est refusée.
            if sortie_differente and self._motif_ecart_absent(
                line.motif_ecart
            ):
                raise ValidationError(
                    u"Le motif de l'écart est obligatoire pour l'article %s."
                    % line.product_id.name
                )

            if ligne_modifiee and line.motif_ecart != request_line.motif_ecart:
                parties.append(u"Motif de l'écart modifié")

            valeurs = {
                "qty_sortie": nouvelle_sortie,
                "qty_retour": nouvelle_retour,
            }
            # Une ligne non modifiée ne doit pas hériter du motif prérempli :
            # il ne décrit qu'un écart réellement constaté.
            if ligne_modifiee:
                valeurs["motif_ecart"] = line.motif_ecart
            # Contexte du workflow : a Validation Stock, la ligne n'accepte
            # que les numeros de serie hors circuit (AM-03).
            request_line.with_context(dss_workflow_write=True).write(valeurs)
            # Si des changements ont été détectés
            if parties:  # parties n'est pas vide → il y a des changements
                details = (
                    u"Quantité demandée : %s, Quantité sortie : %s, "
                    u"Motif de modification : %s"
                    % (
                        line.qty_demandee,
                        nouvelle_sortie,
                        html_escape(line.motif_ecart or u"Non renseigné").replace(
                            "\n", "<br/>"
                        ),
                    )
                )
                if ancienne_retour != nouvelle_retour:
                    details += u", Quantité retournée : %s" % nouvelle_retour
                changements.append(
                    u"\u2022 Article %s : %s"
                    % (
                        html_escape(line.product_id.name or u""),
                        details,
                    )
                )  # On ajoute un message décrivant le changement
                # dans la liste changements[] 
                # On écrit les nouvelles valeurs dans la VRAIE ligne de la DSS

        # Pour un retour de matériel, seul un changement de quantité crée un
        # écart; une confirmation inchangée conserve l'indicateur existant.
        if self.request_id.type_intervention == "retour_materiel":
            self.request_id.is_qty_modified = (
                self.request_id.is_qty_modified or lignes_modifiees
            )
        else:
            self.request_id.is_qty_modified = lignes_modifiees

        if changements:
            # Si la liste des changements n'est pas vide
            message = (
                u"Le Responsable Stock %s a modifi\u00e9 les quantit\u00e9s.<br/><br/>%s"
                % (
                    html_escape(self.env.user.name or u""),
                    u"<br/>".join(changements),
                )
            )
            self.request_id.message_post(body=message, subtype="mail.mt_note")
            # On poste un message du type :
            # "Le Responsable Stock XXXX a modifié les quantités ..."
        return {"type": "ir.actions.act_window_close"}


class DssQtySortieWizardLine(models.TransientModel):
    # Ligne du wizard de saisie des quantités.
    # Représente une COPIE d'une ligne de la DSS, manipulable dans la popup.
    _name = "dss.qty.sortie.wizard.line"
    _description = "Ligne de assistant de saisie des quantites"

    # Champ de relation Many2one qui pointe vers le modèle
    # "dss.qty.sortie.wizard" (clé étrangère).
    # ondelete='cascade' : si le wizard est supprimé, ses lignes le sont aussi.
    wizard_id = fields.Many2one(
        "dss.qty.sortie.wizard", string="Assistant", ondelete="cascade"
    )

    # Clé étrangère provenant du modèle dss.request.line.
    # readonly=True : l'utilisateur ne peut pas changer la ligne DSS liée.
    # required=True : obligatoire.
    request_line_id = fields.Many2one(
        "dss.request.line", string="Ligne DSS", readonly=True, required=True
    )

    # Clé étrangère par référence au modèle standard Odoo product.product.
    # readonly=True : l'article ne peut pas être modifié dans le wizard.
    product_id = fields.Many2one("product.product", string="Article", readonly=True)

    # Quantité demandée (non modifiable dans le wizard).
    qty_demandee = fields.Float(string="Qte Demandee", readonly=True)

    # Quantité de sortie (modifiable par le Magasin).
    qty_sortie = fields.Float(string="Qte Sortie")

    # Quantité de retour (modifiable par le Magasin).
    qty_retour = fields.Float(string="Qte Retour")

    # Motif propre à la ligne lorsque la quantité sortie diffère de la
    # quantité demandée.
    #  motif proposé d'emblée; il reste modifiable par le magasinier.
    motif_ecart = fields.Text(
        string="Motif de l'écart", default=MOTIF_ECART_DEFAUT
    )
    qty_sortie_initiale = fields.Float(string="Qte Sortie initiale")
    qty_retour_initiale = fields.Float(string="Qte Retour initiale")
    motif_ecart_initial = fields.Text(string="Motif initial")
    # Aide AM-03 : nombre de numeros deja coches sur la ligne DSS. Le
    # magasinier voit combien de numeros ajuster s'il change la quantite a
    # sortir, sans quitter l'assistant.
    serie_count = fields.Integer(
        string=u"N° de série sélectionnés",
        compute="_compute_serie_count",
        readonly=True,
    )

    @api.depends("request_line_id.lot_ids")
    def _compute_serie_count(self):
        for line in self:
            line.serie_count = len(line.request_line_id.lot_ids)
    is_sortie_only = fields.Boolean(
        related="request_line_id.is_sortie_only",
        readonly=True,
    )
    is_retour_materiel = fields.Boolean(
        related="request_line_id.is_retour_materiel",
        readonly=True,
    )
    # Champ technique masqué dans la vue : il permet de masquer la quantité
    # retournée uniquement pour le Basculement, sans changer les autres types.
    request_type_intervention = fields.Selection(
        related="request_line_id.request_id.type_intervention",
        readonly=True,
    )
