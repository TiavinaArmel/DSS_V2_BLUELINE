# -*- coding: utf-8 -*-
"""Tests du retour différé propre au Basculement client."""

from odoo import api
from odoo.exceptions import AccessError, ValidationError
from odoo.tests import common


class TestDssBasculementRetour(common.TransactionCase):
    # Post-installation : tous les modules installes (dont purchase, charge
    # apres dss_v2) sont alors dans le registre. Sans cela, les champs
    # required de purchase (purchase_warn, NOT NULL) manquent a l'INSERT
    # d'un article ou d'un partenaire et la suite echoue en IntegrityError.
    at_install = False
    post_install = True

    """Vérifie le nouveau circuit sans changer les anciennes DSS."""

    def setUp(self):
        super(TestDssBasculementRetour, self).setUp()
        self.Request = self.env["dss.request"]
        self.Line = self.env["dss.request.line"]
        self.Picking = self.env["stock.picking"]
        self.partner = self.env.ref("base.res_partner_1")
        self.location = self.env["stock.location"].create({
            "name": "DSS Basculement - Stock test",
            "usage": "internal",
        })
        self.product = self.env["product.product"].create({
            "name": "DSS Basculement - Article initial",
            "type": "product",
        })
        self.extra_product = self.env["product.product"].create({
            "name": "DSS Basculement - Article supplémentaire",
            "type": "product",
        })

        demandeur_group = self.env.ref("dss_v2.group_dss_demandeur")
        chef_group = self.env.ref("dss_v2.group_dss_chef")
        magasin_group = self.env.ref("dss_v2.group_dss_magasin")
        user_group = self.env.ref("base.group_user")
        stock_group = self.env.ref("stock.group_stock_user")
        self.demandeur = self._create_user(
            "dss_basculement_demandeur",
            [user_group.id, demandeur_group.id],
        )
        self.chef = self._create_user(
            "dss_basculement_chef",
            [user_group.id, chef_group.id],
        )
        # Le mouvement de sortie existant n'utilise pas sudo() : comme dans
        # l'exploitation réelle, le magasinier reçoit aussi les droits Stock.
        self.magasin = self._create_user(
            "dss_basculement_magasin",
            [user_group.id, magasin_group.id, stock_group.id],
        )
        self.service = self.env["dss.service"].create({
            "name": "DSS Basculement - Service test",
            "dss_chef_id": self.chef.id,
            "dss_demandeurs_ids": [(6, 0, [self.demandeur.id])],
        })

    def _create_user(self, login, group_ids):
        """Crée un utilisateur de test avec des groupes explicites."""
        return self.env["res.users"].create({
            "name": login,
            "login": login,
            "email": "%s@example.invalid" % login,
            "groups_id": [(6, 0, group_ids)],
        })

    def _env_for(self, user):
        """Crée un environnement Odoo 10 pour tester le rôle réel."""
        return api.Environment(self.cr, user.id, {})

    def _request_with_line(self, state="attente_retour"):
        """Crée une ligne INITIALE avant d'atteindre le circuit de retour."""
        request = self.Request.with_context(
            dss_user_id=self.demandeur.id
        ).create({
            "name": "TEST-DSS-BASCULEMENT",
            "state": "valide_magasin",
            "type_intervention": "basculement",
            "partner_id": self.partner.id,
            "location_id": self.location.id,
            "bci": "TEST-BCI-BASCULEMENT",
        })
        line = self.Line.create({
            "request_id": request.id,
            "product_id": self.product.id,
            "qty_demandee": 10.0,
            "qty_sortie": 10.0,
            "qty_installee": 0.0,
            "qty_retour": 0.0,
        })
        request._dss_set_state(state)
        return request, line

    def _initial_picking(self, request):
        """Crée un lien de sortie à conserver pendant le retour."""
        picking_type = self.env["stock.picking.type"].search(
            [("code", "=", "outgoing")], limit=1
        )
        picking = self.Picking.create({
            "partner_id": request.partner_id.id,
            "picking_type_id": picking_type.id,
            "location_id": request.location_id.id,
            "location_dest_id": self.partner.property_stock_customer.id,
            "origin": request.name,
        })
        request.picking_id = picking.id
        return picking

    def test_initier_retour_opens_dedicated_view_once(self):
        """Initier change l'état ; rouvre ensuite la même saisie sans doublon."""
        request, line = self._request_with_line("attente_retour")
        magasin_request = request.with_env(self._env_for(self.magasin))

        action = magasin_request.action_initier_retour()

        self.assertEqual(magasin_request.state, "saisie_retour")
        expected_view = self.env.ref("dss_v2.view_dss_request_return_form")
        self.assertEqual(action["views"], [(expected_view.id, "form")])
        self.assertEqual(action["res_id"], request.id)
        self.assertEqual(
            action["context"]["form_view_initial_mode"],
            "edit",
        )
        message_count = len(magasin_request.message_ids)
        magasin_request.action_initier_retour()
        self.assertEqual(len(magasin_request.message_ids), message_count)

    def test_return_confirmation_creates_real_moves_and_preserves_output(self):
        """Le retour contient les deux articles et conserve le lien de sortie."""
        request, line = self._request_with_line("attente_retour")
        initial_picking = self._initial_picking(request)
        magasin_env = self._env_for(self.magasin)
        magasin_request = request.with_env(magasin_env)
        magasin_request.action_initier_retour()

        line.with_env(magasin_env).write({
            "qty_retour": 3.0,
            "observation": "Retour partiel du matériel initial",
        })
        # Utilise le même chemin que le client Web : une commande One2many sur
        # le parent. Cela vérifie à la fois le garde-fou d'en-tête et le sudo
        # strictement ciblé nécessaire à cause de l'ACL Magasin perm_create=0.
        magasin_request.write({
            "line_ids": [(0, 0, {
                "product_id": self.extra_product.id,
                # Ces valeurs volontairement incorrectes doivent être forcées à 0.
                "qty_demandee": 99.0,
                "qty_sortie": 99.0,
                "qty_installee": 99.0,
                # Aucun plafond sur une ligne supplémentaire, même au-delà de 10.
                "qty_retour": 25.0,
                "observation": "Matériel supplémentaire récupéré",
            })],
        })
        extra = magasin_request.line_ids.filtered(
            lambda candidate: candidate.is_retour_complement
        )

        self.assertTrue(extra.is_retour_complement)
        self.assertEqual(extra.qty_demandee, 0.0)
        self.assertEqual(extra.qty_sortie, 0.0)
        self.assertEqual(extra.qty_installee, 0.0)

        magasin_request.action_confirmer_retour()

        self.assertEqual(magasin_request.state, "retour_effectue")
        self.assertEqual(magasin_request.picking_id, initial_picking)
        self.assertEqual(magasin_request.signataire_retour_id, self.magasin)
        self.assertTrue(magasin_request.date_confirmation_retour)

        picking = magasin_request.picking_retour_id
        self.assertTrue(picking)
        self.assertNotEqual(picking, initial_picking)
        self.assertEqual(picking.state, "done")
        self.assertEqual(picking.picking_type_id.code, "incoming")
        self.assertEqual(picking.location_dest_id, request.location_id)
        quantities = dict(
            (move.product_id.id, move.product_uom_qty)
            for move in picking.move_lines
        )
        self.assertEqual(quantities[self.product.id], 3.0)
        self.assertEqual(quantities[self.extra_product.id], 25.0)
        self.assertEqual(len(picking.move_lines), 2)

        # Le rapport sépare les lignes initiales des deux lignes de retour.
        initial_lines = magasin_request._get_lines_sortie_basculement()
        return_lines = magasin_request._get_lines_retour_basculement()
        self.assertEqual(initial_lines.ids, line.ids)
        self.assertEqual(set(return_lines.ids), set((line.id, extra.id)))

    def test_confirmation_requires_positive_return(self):
        """Une confirmation entièrement à zéro est refusée."""
        request, line = self._request_with_line("saisie_retour")

        with self.assertRaises(ValidationError):
            request.action_confirmer_retour()

        self.assertEqual(request.state, "saisie_retour")
        self.assertFalse(request.picking_retour_id)

    def test_initial_return_cannot_exceed_output(self):
        """Une ligne initiale ne peut pas retourner plus que sa sortie."""
        request, line = self._request_with_line("saisie_retour")
        line.qty_retour = 11.0

        with self.assertRaises(ValidationError):
            request.action_confirmer_retour()

        self.assertEqual(request.state, "saisie_retour")
        self.assertFalse(request.picking_retour_id)

    def test_second_confirmation_cannot_duplicate_picking(self):
        """Le changement d'état empêche un second mouvement de retour."""
        request, line = self._request_with_line("saisie_retour")
        line.qty_retour = 2.0
        request.action_confirmer_retour()
        picking = request.picking_retour_id

        with self.assertRaises(ValidationError):
            request.action_confirmer_retour()

        self.assertEqual(request.picking_retour_id, picking)

    def test_requester_and_chef_cannot_manage_return_or_close(self):
        """Les rôles Demandeur et Chef sans Magasin sont refusés par le serveur."""
        request, line = self._request_with_line("attente_retour")
        for user in (self.demandeur, self.chef):
            with self.assertRaises(AccessError):
                request.with_env(self._env_for(user)).action_initier_retour()

        request._dss_set_state("saisie_retour")
        line.qty_retour = 2.0
        for user in (self.demandeur, self.chef):
            with self.assertRaises(AccessError):
                request.with_env(self._env_for(user)).action_confirmer_retour()

        request.action_confirmer_retour()
        for user in (self.demandeur, self.chef):
            with self.assertRaises(AccessError):
                request.with_env(
                    self._env_for(user)
                ).action_cloturer_basculement()

        self.assertEqual(request.state, "retour_effectue")

    def test_magasin_can_close_after_return_and_lines_stay_locked(self):
        """Le Magasin clôture après le retour ; les lignes sont ensuite figées."""
        request, line = self._request_with_line("saisie_retour")
        magasin_env = self._env_for(self.magasin)
        line.with_env(magasin_env).qty_retour = 2.0
        magasin_request = request.with_env(magasin_env)
        magasin_request.action_confirmer_retour()

        magasin_request.action_cloturer_basculement()

        self.assertEqual(magasin_request.state, "cloture")
        with self.assertRaises(AccessError):
            line.with_env(magasin_env).write({"observation": "Modification interdite"})
        with self.assertRaises(ValidationError):
            self.Line.with_env(magasin_env).create({
                "request_id": request.id,
                "product_id": self.extra_product.id,
                "qty_retour": 1.0,
            })

    def test_initial_quantities_are_server_protected_during_return(self):
        """Même un appel technique ne peut pas réécrire la sortie initiale."""
        request, line = self._request_with_line("saisie_retour")

        with self.assertRaises(AccessError):
            line.write({"qty_sortie": 99.0})

        line.write({"qty_retour": 1.0, "observation": "Valeurs autorisées"})
        self.assertEqual(line.qty_sortie, 10.0)
        self.assertEqual(line.qty_retour, 1.0)

    def test_return_header_is_readonly_but_one2many_save_works(self):
        """La vue peut sauver les lignes, mais pas modifier l'en-tête par RPC."""
        request, line = self._request_with_line("saisie_retour")
        magasin_request = request.with_env(self._env_for(self.magasin))
        magasin_request.write({
            "line_ids": [(1, line.id, {
                "qty_retour": 2.0,
                "observation": "Sauvegarde One2many autorisée",
            })],
        })
        line.invalidate_cache()
        self.assertEqual(line.qty_retour, 2.0)

        other_location = self.location.copy({"name": "DSS autre emplacement"})
        with self.assertRaises(AccessError):
            magasin_request.write({"location_id": other_location.id})
        with self.assertRaises(AccessError):
            request.with_env(self._env_for(self.demandeur)).write({
                "partner_id": self.partner.id,
            })
        with self.assertRaises(AccessError):
            request.with_env(self._env_for(self.demandeur)).write({
                "line_ids": [(1, line.id, {"qty_retour": 1.0})],
            })

    def test_return_complement_flag_cannot_be_falsified(self):
        """Un appel RPC ne peut pas transformer une ligne initiale en complément."""
        request, line = self._request_with_line("valide_magasin")
        crafted = self.Line.create({
            "request_id": request.id,
            "product_id": self.extra_product.id,
            "qty_demandee": 2.0,
            "is_retour_complement": True,
        })

        self.assertFalse(crafted.is_retour_complement)
        with self.assertRaises(AccessError):
            crafted.write({"is_retour_complement": True})

    def test_tiny_residual_quantity_does_not_create_a_move(self):
        """La précision métier est identique pour le récapitulatif et le stock."""
        request, line = self._request_with_line("saisie_retour")
        line.qty_retour = 1.0
        extra = self.Line.create({
            "request_id": request.id,
            "product_id": self.extra_product.id,
            "qty_retour": 0.001,
        })

        request.action_confirmer_retour()

        self.assertEqual(len(request.picking_retour_id.move_lines), 1)
        self.assertEqual(
            request.picking_retour_id.move_lines.product_id,
            self.product,
        )
        self.assertEqual(
            request._get_lines_retour_basculement().ids,
            line.ids,
        )
        self.assertTrue(extra.is_retour_complement)

    def test_qweb_report_has_both_sections_and_original_is_unchanged(self):
        """Le HTML combiné est réellement rendu, sans appeler wkhtmltopdf."""
        request, line = self._request_with_line("saisie_retour")
        line.write({
            "qty_retour": 2.0,
            "observation": "Observation du retour",
        })
        extra = self.Line.create({
            "request_id": request.id,
            "product_id": self.extra_product.id,
            "qty_retour": 5.0,
        })
        request.action_confirmer_retour()

        combined = self.env["report"].get_html(
            [request.id],
            "dss_v2.report_bon_retour_document",
        )
        original = self.env["report"].get_html(
            [request.id],
            "dss_v2.report_bon_livraison_document",
        )
        if not isinstance(combined, type(u"")):
            combined = combined.decode("utf-8")
        if not isinstance(original, type(u"")):
            original = original.decode("utf-8")

        self.assertIn(u"BON DE LIVRAISON ET DE RETOUR", combined)
        self.assertIn(u"SORTIE INITIALE", combined)
        self.assertIn(u"RETOUR DE MATÉRIEL", combined)
        self.assertIn(u"Article supplémentaire", combined)
        self.assertIn(self.extra_product.name, combined)
        self.assertIn(u"RETOUR CONFIRMÉ PAR", combined)
        self.assertIn(u"Observation du retour", combined)

        # Le template original ne reçoit ni le nouveau titre ni les sections
        # ajoutées par l'héritage autonome du rapport combiné.
        self.assertNotIn(u"BON DE LIVRAISON ET DE RETOUR", original)
        self.assertNotIn(u"RETOUR CONFIRMÉ PAR", original)

    def test_qweb_report_repeats_preconditions_on_direct_render(self):
        """L'accès direct au rapport ne contourne ni l'état ni le rôle."""
        request, line = self._request_with_line("attente_retour")
        with self.assertRaises(ValidationError):
            self.env["report"].get_html(
                [request.id],
                "dss_v2.report_bon_retour_document",
            )

        request._dss_set_state("saisie_retour")
        line.qty_retour = 1.0
        request.action_confirmer_retour()
        with self.assertRaises(AccessError):
            self.env["report"].with_env(
                self._env_for(self.demandeur)
            ).get_html(
                [request.id],
                "dss_v2.report_bon_retour_document",
            )

    def test_legacy_approved_basculement_keeps_old_closure(self):
        """Une ancienne DSS approuvée conserve le wizard du demandeur."""
        request, line = self._request_with_line("approuve")

        action = request.with_env(
            self._env_for(self.demandeur)
        ).action_open_wizard_cloture()

        self.assertEqual(action["res_model"], "dss.cloture.wizard")
        self.assertFalse(request.picking_retour_id)

    def test_stock_validation_defers_basculement_return(self):
        """La validation Stock crée la sortie puis passe en attente de retour."""
        request, line = self._request_with_line("valide_magasin")
        self.env["stock.quant"].create({
            "product_id": self.product.id,
            "location_id": self.location.id,
            "qty": 10.0,
        })
        # Le rendu PDF dépend de wkhtmltopdf sur le serveur. Ce test cible le
        # workflow, pas le moteur PDF : seule la génération du bon est neutralisée.
        model_class = type(self.Request)
        original_method = model_class._generer_bon_livraison
        original_function = getattr(
            original_method, "im_func", original_method
        )
        model_class._generer_bon_livraison = lambda self: False
        try:
            request.with_env(
                self._env_for(self.magasin)
            ).action_valider_magasin()
        finally:
            model_class._generer_bon_livraison = original_function

        # L'action a été exécutée dans l'environnement du magasinier : on
        # invalide le cache de l'environnement racine avant ses assertions.
        request.invalidate_cache()
        line.invalidate_cache()
        self.assertEqual(request.state, "attente_retour")
        self.assertEqual(line.qty_retour, 0.0)
        self.assertTrue(request.picking_id)
        self.assertEqual(request.picking_id.state, "done")
        self.assertEqual(request.picking_id.picking_type_id.code, "outgoing")
        self.assertFalse(request.picking_retour_id)
        pickings = self.Picking.search([("origin", "=", request.name)])
        self.assertEqual(len(pickings), 1)
