# -*- coding: utf-8 -*-
"""Scénarios de preuve : numéros de série, mouvements, alerte et droits.

Chaque test est transactionnel : Odoo annule la transaction à la fin, la base
de travail n'est donc jamais modifiée durablement.
"""

import uuid

from odoo import api
from odoo.exceptions import AccessError, ValidationError
from odoo.tests import common

from odoo.addons.dss_v2.models.dss_request_stock import DssRequestStock


class TestDssSerialScenarios(common.TransactionCase):
    at_install = False
    post_install = True

    def setUp(self):
        super(TestDssSerialScenarios, self).setUp()
        self.Request = self.env["dss.request"]
        self.Line = self.env["dss.request.line"]
        self.Lot = self.env["stock.production.lot"]
        self.Quant = self.env["stock.quant"]

        self.source = self.env["stock.location"].create({
            "name": "SCN Source",
            "usage": "internal",
        })
        self.destination = self.env["stock.location"].create({
            "name": "SCN Destination",
            "usage": "internal",
        })
        self.customer = self.env.ref("stock.stock_location_customers")
        self.partner = self.env["res.partner"].create({"name": "SCN Client"})
        self.product = self.env["product.product"].create({
            "name": "SCN Article Serial",
            "type": "product",
            "tracking": "serial",
        })
        self.lots = []
        for index in range(1, 6):
            lot = self.Lot.create({
                "name": "SCN-SN-%03d" % index,
                "product_id": self.product.id,
            })
            self.Quant.create({
                "product_id": self.product.id,
                "location_id": self.source.id,
                "lot_id": lot.id,
                "qty": 1.0,
            })
            self.lots.append(lot)

        self.magasin = self._user(
            "SCN Magasin", [self.ref("dss_v2.group_dss_magasin")]
        )
        self.demandeur = self._user(
            "SCN Demandeur", [self.ref("dss_v2.group_dss_demandeur")]
        )
        self.outsider = self._user(
            "SCN Autre Service", [self.ref("dss_v2.group_dss_demandeur")]
        )

    # ------------------------------------------------------------------
    # Outils
    # ------------------------------------------------------------------
    def _user(self, name, groups):
        login = "%s.%s@example.invalid" % (
            name.lower().replace(" ", "."), uuid.uuid4().hex[:6]
        )
        partner = self.env["res.partner"].create({
            "name": name, "email": login,
        })
        return self.env["res.users"].create({
            "name": name,
            "login": login,
            "partner_id": partner.id,
            "groups_id": [(6, 0, [self.ref("base.group_user")] + list(groups))],
        })

    def _env_for(self, user):
        return api.Environment(self.cr, user.id, dict(self.env.context))

    def _request(self, type_intervention="nouvelle_installation", lots=None,
                 qty=3.0, state="valide_magasin", location=None):
        request = self.Request.create({
            "bci": "SCN-%s" % uuid.uuid4().hex[:10],
            "partner_id": self.partner.id,
            "location_id": (location or self.source).id,
            "location_dest_id": self.destination.id,
            "type_intervention": type_intervention,
        })
        line = self.Line.create({
            "request_id": request.id,
            "product_id": self.product.id,
            "qty_demandee": qty,
            "lot_ids": [(6, 0, [lot.id for lot in (lots or [])])],
        })
        request.sudo()._dss_set_state(state)
        return request, line

    def _quants(self, location, product=None):
        """Quantité réelle par numéro dans un emplacement (lecture SQL)."""
        self.env.cr.execute(
            """
            SELECT l.name, COALESCE(SUM(q.qty), 0)
              FROM stock_quant q
              JOIN stock_production_lot l ON l.id = q.lot_id
             WHERE q.product_id = %s AND q.location_id = %s
             GROUP BY l.name ORDER BY l.name
            """,
            ((product or self.product).id, location.id),
        )
        return dict(self.env.cr.fetchall())

    def _moves(self, request):
        return request.picking_id.move_lines

    def _names(self, lots):
        return sorted(lot.name for lot in lots)

    # ------------------------------------------------------------------
    # a. Mouvements : un stock.move par numéro, source et destination
    # ------------------------------------------------------------------
    def _check_sortie(self, type_intervention, destination):
        request, line = self._request(type_intervention, self.lots[:3], 3.0)
        avant_source = self._quants(self.source)
        avant_dest = self._quants(destination)
        self.assertEqual(avant_source.get("SCN-SN-001"), 1)
        self.assertEqual(avant_dest.get("SCN-SN-001", 0), 0)

        request.sudo().action_valider_magasin()

        apres_source = self._quants(self.source)
        apres_dest = self._quants(destination)
        # Seuls les trois numéros choisis bougent (Odoo supprime le quant
        # ramené à zéro : la valeur absente vaut 0).
        for nom in ("SCN-SN-001", "SCN-SN-002", "SCN-SN-003"):
            self.assertEqual(apres_source.get(nom) or 0, 0, nom)
            self.assertEqual(apres_dest.get(nom) or 0, 1, nom)
        for nom in ("SCN-SN-004", "SCN-SN-005"):
            self.assertEqual(apres_source.get(nom) or 0, 1, nom)
            self.assertEqual(apres_dest.get(nom) or 0, 0, nom)

        # Un seul stock.move par numéro, chacun avec son restrict_lot_id.
        moves = self._moves(request)
        self.assertEqual(len(moves), 3)
        self.assertEqual(self._names(moves.mapped("restrict_lot_id")),
                         ["SCN-SN-001", "SCN-SN-002", "SCN-SN-003"])
        for move in moves:
            self.assertEqual(move.product_uom_qty, 1.0)
        self.assertEqual(line.qty_sortie, 3.0)
        return request

    def test_a_sortie_moves(self):
        self._check_sortie("nouvelle_installation", self.customer)

    def test_a_transfert_moves(self):
        self._check_sortie("appro_distant", self.destination)

    def test_a_sortie_entree_moves(self):
        self._check_sortie("depannage", self.customer)

    def test_a_pack_lot_ids_contenu(self):
        """pack_lot_ids porte bien le numéro de chaque mouvement."""
        request, _line = self._request(
            "nouvelle_installation", self.lots[:3], 3.0
        )
        capture = {}
        original = DssRequestStock._dss_renseigner_lots_operations

        def spy(record, picking):
            resultat = original(record, picking)
            capture["packs"] = [
                [
                    (paquet.lot_id.name, paquet.qty)
                    for paquet in operation.pack_lot_ids
                ]
                for operation in picking.pack_operation_ids
            ]
            return resultat

        DssRequestStock._dss_renseigner_lots_operations = spy
        try:
            request.sudo().action_valider_magasin()
        finally:
            DssRequestStock._dss_renseigner_lots_operations = original

        paquets = [lot for bloc in capture.get("packs", []) for lot in bloc]
        self.assertEqual(
            sorted(paquets),
            [
                (u"SCN-SN-001", 1.0),
                (u"SCN-SN-002", 1.0),
                (u"SCN-SN-003", 1.0),
            ],
        )

    # ------------------------------------------------------------------
    # b. Plafond : le stock total ne tronque pas une ligne sérialisée
    # ------------------------------------------------------------------
    def test_b_plafond_ne_tronque_pas_une_ligne_serialisee(self):
        """5 numéros en stock, 2 retenus ailleurs, 3 choisis : rien n'est coupé."""
        holder, _line = self._request(
            "nouvelle_installation", self.lots[3:5], 2.0, state="valide_chef"
        )
        self.assertTrue(holder)

        request, line = self._request(
            "nouvelle_installation", self.lots[:3], 3.0
        )
        self.assertEqual(len(request._dss_lots_disponibles(self.product)), 3)

        request.sudo().action_valider_magasin()

        self.assertEqual(line.qty_sortie, 3.0)
        self.assertEqual(len(self._moves(request)), 3)

    def test_b_plafond_tronque_une_ligne_non_serialisee(self):
        """Le plafond reste actif pour une ligne sans numéro : 5 demande, 3 en stock."""
        libre = self.env["product.product"].create({
            "name": "SCN Article Simple",
            "type": "product",
            "tracking": "none",
        })
        self.Quant.create({
            "product_id": libre.id,
            "location_id": self.source.id,
            "qty": 3.0,
        })
        request = self.Request.create({
            "bci": "SCN-%s" % uuid.uuid4().hex[:10],
            "partner_id": self.partner.id,
            "location_id": self.source.id,
            "type_intervention": "nouvelle_installation",
        })
        line = self.Line.create({
            "request_id": request.id,
            "product_id": libre.id,
            "qty_demandee": 5.0,
        })
        request.sudo()._dss_set_state("valide_magasin")

        request.sudo().action_valider_magasin()

        self.assertEqual(line.qty_sortie, 3.0)

    # ------------------------------------------------------------------
    # d. Rétention des numéros
    # ------------------------------------------------------------------
    def test_d_retention_et_liberation(self):
        envoyee, _line = self._request(
            "nouvelle_installation", [self.lots[0]], 1.0, state="valide_chef"
        )
        brouillon = self.Request.create({
            "bci": "SCN-%s" % uuid.uuid4().hex[:10],
            "location_id": self.source.id,
            "type_intervention": "nouvelle_installation",
        })
        libres = brouillon._dss_lots_disponibles(self.product)
        self.assertNotIn(self.lots[0], libres)
        self.assertIn(self.lots[1], libres)

        # Deux brouillons peuvent partager un numéro...
        second = self.Request.create({
            "bci": "SCN-%s" % uuid.uuid4().hex[:10],
            "location_id": self.source.id,
            "type_intervention": "nouvelle_installation",
        })
        self.Line.create({
            "request_id": second.id,
            "product_id": self.product.id,
            "qty_demandee": 1.0,
            "lot_ids": [(6, 0, [self.lots[0].id])],
        })
        # ... mais l'envoi est refusé avec la référence de la DSS qui le retient.
        with self.assertRaisesRegexp(ValidationError, envoyee.name):
            second._dss_controles_avant_envoi()

        # Le rejet libère le numéro.
        envoyee.sudo()._dss_set_state("rejete")
        self.assertIn(
            self.lots[0],
            self.Request.create({
                "bci": "SCN-%s" % uuid.uuid4().hex[:10],
                "location_id": self.source.id,
                "type_intervention": "nouvelle_installation",
            })._dss_lots_disponibles(self.product),
        )
        # La clôture aussi.
        envoyee.sudo()._dss_set_state("valide_chef")
        envoyee.sudo()._dss_set_state("cloture")
        self.assertIn(
            self.lots[0],
            brouillon._dss_lots_disponibles(self.product),
        )

    # ------------------------------------------------------------------
    # e. Demandeur sans droits Inventory
    # ------------------------------------------------------------------
    def test_e_demandeur_sans_inventory(self):
        env = self._env_for(self.demandeur)
        request = self.Request.with_env(env).create({
            "bci": "SCN-%s" % uuid.uuid4().hex[:10],
            "location_id": self.source.id,
            "type_intervention": "nouvelle_installation",
        })
        # Lecture d'un numéro et name_search.
        self.assertIn("SCN-SN-001", request.with_env(env)
                      ._dss_lots_disponibles(self.product).mapped("name"))
        trouve = self.env["stock.production.lot"].with_env(env).name_search(
            "SCN-SN-00", limit=10,
        )
        self.assertTrue(trouve)

        line = self.Line.with_env(env).create({
            "request_id": request.id,
            "product_id": self.product.id,
            "qty_demandee": 2.0,
        })
        line.write({"lot_ids": [(6, 0, [self.lots[0].id, self.lots[1].id])]})
        self.assertEqual(len(line.lot_ids), 2)

        # Un utilisateur d'un autre service ne peut pas écrire cette ligne.
        with self.assertRaises(AccessError):
            line.with_env(self._env_for(self.outsider)).write({
                "lot_ids": [(6, 0, [self.lots[2].id])],
            })

    # ------------------------------------------------------------------
    # f. Template d'article sérialisé
    # ------------------------------------------------------------------
    def test_f_template_serialise_bloque_sans_numeros(self):
        service = self.env["dss.service"].create({
            "name": "SCN Service",
            "dss_chef_id": self.env.user.id,
        })
        template = self.env["dss.template"].create({
            "name": "SCN Template Serial",
            "service_id": service.id,
            "location_id": self.source.id,
            "line_ids": [(0, 0, {
                "product_id": self.product.id,
                "quantity": 3.0,
            })],
        })
        request = self.Request.create({
            "bci": "SCN-%s" % uuid.uuid4().hex[:10],
            "location_id": self.source.id,
            "type_intervention": "nouvelle_installation",
        })
        request.appliquer_template(template)

        self.assertEqual(len(request.line_ids), 1)
        ligne = request.line_ids
        self.assertEqual(ligne.qty_demandee, 3.0)
        self.assertFalse(ligne.lot_ids)

        # Motif ASCII : le message d'exception est compare a sa forme repr,
        # ou les accents sont echappes (\xe9).
        with self.assertRaisesRegexp(ValidationError, "3 num.*0 s"):
            request._dss_controles_avant_envoi()

        ligne.write({"qty_demandee": 3.0,
                     "lot_ids": [(6, 0, [lot.id for lot in self.lots[:3]])]})
        request._dss_controles_avant_envoi()
        self.assertEqual(len(ligne.lot_ids), 3)

    # ------------------------------------------------------------------
    # g. Alerte de stock AM-04 sur une ligne sérialisée
    # ------------------------------------------------------------------
    def test_g_alerte_utilise_les_numeros_libres(self):
        # 2 numéros retenus par une autre DSS : 3 libres sur 5 en stock.
        self._request(
            "nouvelle_installation", self.lots[3:5], 2.0, state="valide_chef"
        )
        request, line = self._request(
            "nouvelle_installation", [], 4.0, state="brouillon"
        )
        line.write({"qty_demandee": 4.0})

        self.assertEqual(line.qty_dispo, 3.0)
        self.assertEqual(line.manque_enreg, 1.0)
        self.assertTrue(request.a_manque_stock)
        # Entiers sans « .0 » dans le bandeau.
        self.assertIn(u"la quantité disponible est 3, il manque 1",
                      request.resume_alerte)
        self.assertNotIn(u"3.0", request.resume_alerte)
        # Le contrôle d'envoi lit la même valeur.
        with self.assertRaisesRegexp(ValidationError, "il manque 1"):
            request._dss_controles_avant_envoi()

        # Un numéro n'est plus libre : l'envoi est refusé.
        line.write({"qty_demandee": 3.0,
                    "lot_ids": [(6, 0, [lot.id for lot in self.lots[:3]])]})
        self._request(
            "nouvelle_installation", [self.lots[0]], 1.0, state="valide_chef"
        )
        with self.assertRaisesRegexp(
            ValidationError, "SCN-SN-001 est d.*retenu par la DSS"
        ):
            request._dss_controles_avant_envoi()

    # ------------------------------------------------------------------
    # h. Figement du stock
    # ------------------------------------------------------------------
    def test_h_figement_du_stock(self):
        request, line = self._request(
            "nouvelle_installation", self.lots[:3], 3.0
        )
        self.assertFalse(request.date_stock_fige)

        request.sudo().action_valider_magasin()

        self.assertTrue(request.date_stock_fige)
        # Au moment de la validation, les 5 numéros sont encore libres.
        self.assertEqual(line.qty_dispo_figee, 5.0)
        self.assertEqual(line.qty_dispo_affichee, 5.0)
        self.assertFalse(request.a_manque_stock)
        self.assertFalse(line.alerte_enreg)

    # ------------------------------------------------------------------
    # i. Le magasinier remplace un numéro, puis valide
    # ------------------------------------------------------------------
    def test_i_magasinier_remplace_le_numero(self):
        request, line = self._request(
            "nouvelle_installation", [self.lots[0]], 1.0
        )
        env = self._env_for(self.magasin)
        line.with_env(env).write({
            "lot_ids": [(6, 0, [self.lots[1].id])],
        })
        self.assertEqual(line.lot_ids, self.lots[1])
        trace = request.message_ids.filtered(
            lambda message: u"numéros de série" in (message.body or u"")
            and u"SCN-SN-001" in (message.body or u"")
        )
        self.assertTrue(trace)

        request.sudo().action_valider_magasin()

        source = self._quants(self.source)
        self.assertEqual(source.get("SCN-SN-001") or 0, 1)
        self.assertEqual(source.get("SCN-SN-002") or 0, 0)
        self.assertEqual(
            self._names(self._moves(request).mapped("restrict_lot_id")),
            ["SCN-SN-002"],
        )
