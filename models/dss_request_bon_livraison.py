# -*- coding: utf-8 -*-

import base64

from odoo import models, api
from odoo.tools.float_utils import float_compare


class DssRequestBonLivraison(models.Model):
    """Ajoute à la demande DSS la génération et l'impression du bon PDF."""

    _inherit = "dss.request"

    def _generer_bon_livraison(self):
        """
    Génère le PDF du bon de livraison et l'attache au chatter.

    Utilise le rapport QWeb 'dss_v2.report_bon_livraison_document'
    avec un paperformat explicite pour éviter le bug d'Odoo 10
    où Report.get_pdf() ignore le paperformat du rapport.
        """
        # ensure_one() garantit qu'un seul bon PDF est généré pour cet appel.
        self.ensure_one()

        # L'identifiant externe peut manquer lors d'une installation ou d'une migration incomplète.
        paperformat = self.env.ref(
            "dss_v2.paperformat_dss_a5",
            raise_if_not_found=False,
        )

        # Copie le contexte Odoo pour ajouter une option sans modifier celui de l'appelant.
        ctx = dict(self.env.context)
        if paperformat:
            # Le moteur de rapport lit cet identifiant pour choisir le format de page.
            ctx["paperformat_id"] = paperformat.id

        # get_pdf() rend le rapport QWeb en PDF pour l'identifiant de demande fourni.
        pdf_content = self.env["report"].with_context(ctx).get_pdf(
            [self.id],
            "dss_v2.report_bon_livraison_document",
        )

        # Les valeurs associent le contenu binaire au modèle et à son enregistrement.
        attachment_name = "Bon_Livraison_%s.pdf" % self.name
        attachment_values = {
            "name": "Bon_Livraison_%s.pdf" % self.name,
            "type": "binary",
            "datas": base64.b64encode(pdf_content),
            "datas_fname": attachment_name,
            "res_model": "dss.request",
            "res_id": self.id,
        }
        # Recherche un ancien PDF du même nom pour le remplacer au lieu de le dupliquer.
        attachment_model = self.env["ir.attachment"]
        attachment = attachment_model.search(
            [
                ("name", "=", attachment_name),
                ("res_model", "=", "dss.request"),
                ("res_id", "=", self.id),
            ],
            limit=1,
        )
        if attachment:
            # write() met à jour l'attachement existant avec le nouveau fichier.
            attachment.write(attachment_values)
        else:
            # create() enregistre le PDF ; message_post() le rend visible dans le chatter.
            attachment = attachment_model.create(attachment_values)
            self.message_post(
                body=u"Bon de livraison généré automatiquement.",
                attachment_ids=[attachment.id],
                subtype="mail.mt_note",
            )

    @api.multi
    def action_imprimer_bon_livraison(self):
        """Régénère le bon si la demande est approuvée, puis retourne l'action d'impression."""
        self.ensure_one()
        # Le PDF n'est produit que pour une demande ayant atteint l'état approuvé.
        if self.state == "approuve":
            self._generer_bon_livraison()
        # get_action() fournit au client Odoo l'action qui ouvre ou télécharge le rapport.
        return self.env['report'].get_action(
            self, 'dss_v2.report_bon_livraison_document')

    # ------------------------------------------------------------------
    # BON COMBINÉ SORTIE INITIALE + RETOUR DU BASCULEMENT
    # ------------------------------------------------------------------
    def _dss_cle_tri_serie(self, line):
        """Place les lignes à numéro de série avant les autres."""
        return 0 if (line.tracking == "serial" and line.lot_ids) else 1

    def _get_lines_bon_livraison(self):
        """Lignes du bon : numéros de série d'abord, ordre d'origine ensuite."""
        self.ensure_one()
        # sorted() est stable : l'ordre existant est conservé dans chaque groupe.
        return self.line_ids.sorted(key=self._dss_cle_tri_serie)

    def _get_lines_sortie_basculement(self):
        """Retourne uniquement les lignes présentes lors de la sortie."""
        self.ensure_one()
        return self.line_ids.filtered(
            lambda line: not line.is_retour_complement
        ).sorted(key=self._dss_cle_tri_serie)

    def _get_lines_retour_basculement(self):
        """Retourne toutes les lignes ayant une quantité réellement retournée."""
        self.ensure_one()
        # Utilise la même précision que action_confirmer_retour() : une valeur
        # résiduelle considérée comme zéro ne doit pas réapparaître dans le PDF.
        return self.line_ids.filtered(
            lambda line: float_compare(
                line.qty_retour, 0.0, precision_digits=2
            ) > 0
        )

    def _generer_bon_retour(self):
        """Attache un PDF combiné distinct, sans remplacer le bon initial."""
        self.ensure_one()
        self._check_basculement_return_access(
            ("retour_effectue", "cloture")
        )
        paperformat = self.env.ref(
            "dss_v2.paperformat_dss_a5",
            raise_if_not_found=False,
        )
        ctx = dict(self.env.context)
        if paperformat:
            ctx["paperformat_id"] = paperformat.id

        pdf_content = self.env["report"].with_context(ctx).get_pdf(
            [self.id],
            "dss_v2.report_bon_retour_document",
        )
        attachment_name = "Bon_Retour_%s.pdf" % self.name
        attachment_values = {
            "name": attachment_name,
            "type": "binary",
            "datas": base64.b64encode(pdf_content),
            "datas_fname": attachment_name,
            "res_model": "dss.request",
            "res_id": self.id,
        }
        attachment_model = self.env["ir.attachment"]
        # Un nouveau clic met à jour le MÊME bon de retour. Le fichier
        # Bon_Livraison_* n'est jamais inclus dans cette recherche ni remplacé.
        attachment = attachment_model.search(
            [
                ("name", "=", attachment_name),
                ("res_model", "=", "dss.request"),
                ("res_id", "=", self.id),
            ],
            limit=1,
        )
        if attachment:
            attachment.write(attachment_values)
        else:
            attachment = attachment_model.create(attachment_values)
            self.message_post(
                body=u"Bon de retour généré.",
                attachment_ids=[attachment.id],
                subtype="mail.mt_note",
            )
        return attachment

    @api.multi
    def action_imprimer_bon_retour(self):
        """Génère puis ouvre le rapport combiné après confirmation du retour."""
        self.ensure_one()
        self._check_basculement_return_access(
            ("retour_effectue", "cloture")
        )
        self._generer_bon_retour()
        return self.env["report"].get_action(
            self,
            "dss_v2.report_bon_retour_document",
        )


class DssBonRetourReport(models.AbstractModel):
    """Protège aussi le rendu direct du rapport, hors du bouton DSS."""

    # Odoo 10 recherche automatiquement ce nom technique avant son rendu
    # générique : « report. » + le report_name complet déclaré dans le XML.
    _name = "report.dss_v2.report_bon_retour_document"

    @api.model
    def render_html(self, docids, data=None):
        """Répète type, état et groupe avant tout rendu HTML ou PDF."""
        report_name = "dss_v2.report_bon_retour_document"
        report = self.env["report"]._get_report_from_name(report_name)
        docs = self.env[report.model].browse(docids)
        for request in docs:
            # Une URL /report ou un appel direct à get_html() ne passe pas par
            # action_imprimer_bon_retour(). Le contrôle doit donc être ici aussi.
            request._check_basculement_return_access(
                ("retour_effectue", "cloture")
            )
        docargs = {
            "doc_ids": docids,
            "doc_model": report.model,
            "docs": docs,
        }
        return self.env["report"].render(report.report_name, docargs)