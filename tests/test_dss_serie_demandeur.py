# -*- coding: utf-8 -*-
"""Assistant des numéros de série ouvert au demandeur (brouillon).

Les tests créent de vrais utilisateurs (demandeur, autre service, chef) et
passent par l'assistant dss.serie.wizard, comme le bouton de la fiche DSS.
Chaque test est transactionnel : Odoo annule la transaction à la fin.
"""

import uuid

from odoo import api, fields
from odoo.exceptions import AccessError, ValidationError
from odoo.tests import common


class TestDssSerieDemandeur(common.TransactionCase):
    at_install = False
    post_install = True

    NB_LOTS = 21

    def setUp(self):
        super(TestDssSerieDemandeur, self).setUp()
        self.Lot = self.env["stock.production.lot"]
        self.Quant = self.env["stock.quant"]
        self.Partner = self.env["res.partner"]

        self.chef_1 = self._user("SER Chef1", "group_dss_chef")
        self.chef_2 = self._user("SER Chef2", "group_dss_chef")
        self.demandeur = self._user("SER Demandeur", "group_dss_demandeur")
        self.magasin = self._user("SER Magasin", "group_dss_magasin")
        self.autre_service = self._user(
            "SER AutreService", "group_dss_demandeur"
        )
        self.collegue = self._user("SER Collegue", "group_dss_demandeur")

        self.service = self.env["dss.service"].create({
            "name": "SER Service %s" % uuid.uuid4().hex[:6],
            "dss_chef_id": self.chef_1.id,
            "dss_demandeurs_ids": [
                (6, 0, [self.demandeur.id, self.collegue.id])
            ],
        })
        self.service_autre = self.env["dss.service"].create({
            "name": "SER Service Autre %s" % uuid.uuid4().hex[:6],
            "dss_chef_id": self.chef_2.id,
            "dss_demandeurs_ids": [(6, 0, [self.autre_service.id])],
        })

        self.source = self.env["stock.location"].create({
            "name": "SER Source", "usage": "internal",
        })
        self.product = self.env["product.product"].create({
            "name": "SER Article Serial",
            "type": "product",
            "tracking": "serial",
        })
        # Le code produit s'affiche « [ref] nom » : on garde le nom pour les
        # contrôles de message.
        self.lots = []
        for index in range(1, self.NB_LOTS + 1):
            lot = self.Lot.create({
                "name": "SER-SN-%02d" % index,
                "product_id": self.product.id,
            })
            self.Quant.create({
                "product_id": self.product.id,
                "location_id": self.source.id,
                "lot_id": lot.id,
                "qty": 1.0,
            })
            self.lots.append(lot)

        self.partner = self.Partner.create({"name": "SER Client"})
        self.env_demandeur = self._env_for(self.demandeur)

    # ------------------------------------------------------------------
    # Outils
    # ------------------------------------------------------------------
    def _user(self, name, group_xmlid):
        login = "%s.%s@example.invalid" % (
            name.lower().replace(" ", "."), uuid.uuid4().hex[:6]
        )
        partner = self.Partner.create({"name": name, "email": login})
        return self.env["res.users"].create({
            "name": name,
            "login": login,
            "partner_id": partner.id,
            "groups_id": [(6, 0, [
                self.ref("base.group_user"),
                self.ref("dss_v2.%s" % group_xmlid),
            ])],
        })

    def _env_for(self, user):
        return api.Environment(self.cr, user.id, {})

    def _request(self, qty=20.0):
        """Crée une DSS brouillon pour le demandeur, avec ses champs requis."""
        env = self.env_demandeur
        request = env["dss.request"].create({
            "bci": "SER-%s" % uuid.uuid4().hex[:8],
            "partner_id": self.partner.id,
            "location_id": self.source.id,
            "lieu_intervention": "SER lieu",
            "date_intervention": fields.Date.today(),
            "type_intervention": "nouvelle_installation",
        })
        line = env["dss.request.line"].create({
            "request_id": request.id,
            "product_id": self.product.id,
            "qty_demandee": qty,
        })
        return request, line

    def _wizard(self, request, user_env=None):
        env = user_env or self.env_demandeur
        return env["dss.serie.wizard"].with_context(
            default_request_id=request.id
        ).create({})

    def _select(self, wizard, lots):
        ligne = wizard.line_ids[:1]
        ligne.lot_ids = [(6, 0, [lot.id for lot in lots])]
        return ligne

    # ------------------------------------------------------------------
    # 1. 20 numéros pour une quantité de 20 : acceptés
    # ------------------------------------------------------------------
    def test_demandeur_20_numeros_acceptes(self):
        request, line = self._request(20.0)
        wizard = self._wizard(request)
        ligne = self._select(wizard, self.lots[:20])

        self.assertEqual(ligne.serie_compteur, u"20 / 20")
        self.assertEqual(ligne.serie_etat, u"Complet")

        wizard.action_valider()
        line.invalidate_cache()

        self.assertEqual(len(line.lot_ids), 20)
        self.assertEqual(
            sorted(line.lot_ids.mapped("name")),
            sorted(lot.name for lot in self.lots[:20]),
        )
        self.assertEqual(request.state, "brouillon")
        # Sélection complète : aucun message d'incomplétude.
        self.assertFalse(request.message_ids.filtered(
            lambda message: u"incompl" in (message.body or u"")
        ))

    # ------------------------------------------------------------------
    # 2. 21 numéros pour une quantité de 20 : refus
    # ------------------------------------------------------------------
    def test_demandeur_21_numeros_refuses(self):
        request, line = self._request(20.0)
        wizard = self._wizard(request)
        ligne = self._select(wizard, self.lots)

        self.assertEqual(ligne.serie_compteur, u"21 / 20")
        self.assertIn(u"Trop de num", ligne.serie_etat)

        with self.assertRaisesRegexp(
            ValidationError, "21 num.*choisis pour 20 attendus"
        ):
            wizard.action_valider()

        line.invalidate_cache()
        self.assertEqual(len(line.lot_ids), 0)

    # ------------------------------------------------------------------
    # 3. 18 numéros pour 20 : accepté, message, envoi bloqué
    # ------------------------------------------------------------------
    def test_demandeur_18_numeros_acceptes_message_et_envoi_bloque(self):
        request, line = self._request(20.0)
        wizard = self._wizard(request)
        ligne = self._select(wizard, self.lots[:18])

        self.assertEqual(ligne.serie_compteur, u"18 / 20")
        self.assertIn(u"Il manque 2 num", ligne.serie_etat)

        wizard.action_valider()
        line.invalidate_cache()

        self.assertEqual(len(line.lot_ids), 18)
        # Le manque est écrit dans le suivi de la DSS.
        avis = request.message_ids.filtered(
            lambda message: u"incompl" in (message.body or u"")
            and u"il manque 2 num" in (message.body or u"")
        )
        self.assertTrue(avis)

        # L'envoi reste bloqué : la DSS ne change pas d'état.
        with self.assertRaises(ValidationError):
            request.action_soumettre()
        request.invalidate_cache()
        self.assertEqual(request.state, "brouillon")

    # ------------------------------------------------------------------
    # 4. Numéro retenu par une autre DSS : absent des proposés
    # ------------------------------------------------------------------
    def test_numero_retenu_par_autre_dss_absent_des_proposes(self):
        retenu = self.lots[0]
        request_autre, line_autre = self._request(1.0)
        line_autre.write({"lot_ids": [(6, 0, [retenu.id])]})
        request_autre.action_soumettre()
        self.assertNotEqual(request_autre.state, "brouillon")

        request, _line = self._request(2.0)
        wizard = self._wizard(request)
        ligne = wizard.line_ids[:1]

        self.assertNotIn(retenu, ligne.lot_proposes)
        self.assertIn(self.lots[1], ligne.lot_proposes)
        self.assertIn(retenu.name, ligne.serie_retenus_info)
        self.assertIn(request_autre.name, ligne.serie_retenus_info)

        # Le serveur refuse aussi ce numéro s'il est forcé dans la sélection.
        ligne.lot_ids = [(6, 0, [retenu.id])]
        with self.assertRaisesRegexp(ValidationError, "n'est pas disponible"):
            wizard.action_valider()

    # ------------------------------------------------------------------
    # 5. Demandeur sans droits Inventory : l'assistant fonctionne
    # ------------------------------------------------------------------
    def test_demandeur_sans_droit_inventory_choisit_ses_numeros(self):
        self.assertFalse(
            self.demandeur.has_group("stock.group_stock_user"),
            "le demandeur du test ne doit pas avoir les droits Inventory",
        )
        request, line = self._request(3.0)
        wizard = self._wizard(request)
        ligne = self._select(wizard, self.lots[10:13])
        self.assertEqual(ligne.serie_compteur, u"3 / 3")

        wizard.action_valider()
        line.invalidate_cache()

        self.assertEqual(
            sorted(line.lot_ids.mapped("name")),
            [u"SER-SN-11", u"SER-SN-12", u"SER-SN-13"],
        )

    # ------------------------------------------------------------------
    # 6. Demandeur d'un autre service : refusé
    # ------------------------------------------------------------------
    def test_autre_service_ne_peut_pas_ouvrir_l_assistant(self):
        request, _line = self._request(3.0)
        env_autre = self._env_for(self.autre_service)

        with self.assertRaises(AccessError):
            request.with_env(env_autre).action_open_modifier_series()

        # Même en forçant la création de l'assistant, la confirmation refuse.
        wizard = self.env["dss.serie.wizard"].with_context(
            default_request_id=request.id
        ).sudo().create({})
        wizard = wizard.with_env(env_autre)
        with self.assertRaises(AccessError):
            wizard.action_valider()

        # Un collègue du même service n'est pas le demandeur : refus aussi.
        env_collegue = self._env_for(self.collegue)
        with self.assertRaises(AccessError):
            request.with_env(env_collegue).action_open_modifier_series()

        request.invalidate_cache()
        self.assertEqual(len(request.line_ids.lot_ids), 0)
