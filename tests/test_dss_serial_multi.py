# -*- coding: utf-8 -*-
"""Tests ciblés pour les numéros de série multiples par ligne."""

from odoo.exceptions import ValidationError
from odoo.tests import common


class TestDssSerialMulti(common.TransactionCase):
    at_install = False
    post_install = True

    def setUp(self):
        super(TestDssSerialMulti, self).setUp()
        self.Request = self.env["dss.request"]
        self.Line = self.env["dss.request.line"]
        self.Product = self.env["product.product"]
        self.Lot = self.env["stock.production.lot"]
        self.product = self.Product.create(
            {
                "name": "DSS Multi Serial Test Product",
                "type": "product",
                "tracking": "serial",
            }
        )
        self.lot = self.Lot.create(
            {
                "name": "DSS-MULTI-SN-001",
                "product_id": self.product.id,
            }
        )

    def _request(self):
        return self.Request.create(
            {
                "state": "brouillon",
                "type_intervention": "nouvelle_installation",
            }
        )

    def _line(self, request, lots=None, quantity=1.0):
        return self.Line.create(
            {
                "request_id": request.id,
                "product_id": self.product.id,
                "qty_demandee": quantity,
                "lot_ids": [(6, 0, lots or [])],
            }
        )

    def test_serial_quantity_requires_positive_integer(self):
        request = self._request()
        with self.assertRaises(ValidationError):
            self._line(request, quantity=1.5)
        line = self._line(request, quantity=2.0)
        self.assertEqual(line.qty_demandee, 2.0)

    def test_serial_button_fields_view_loads(self):
        view = self.Request.fields_view_get(view_type="form")
        self.assertIn("dss_a_des_series", view["arch"])
        self.assertIn("peut_choisir_series", view["arch"])
        self.assertIn("dss_series_resume", view["arch"])

    def test_serial_number_can_be_reused_in_drafts_only(self):
        first_request = self._request()
        second_request = self._request()
        self._line(first_request, [self.lot.id])
        self._line(second_request, [self.lot.id])
        with self.assertRaises(ValidationError):
            self._line(first_request, [self.lot.id])

    def test_mismatch_is_shown_and_blocks_submission_control(self):
        request = self._request()
        self._line(request, quantity=2.0)
        issues = request._dss_lignes_en_manque()
        self.assertEqual(len(issues), 1)
        self.assertIn(
            u"2 numéros demandés, 0 sélectionnés.", issues[0]["message"]
        )
        with self.assertRaises(ValidationError):
            request._dss_controles_avant_envoi()

    def test_serial_summary_updates_on_unsaved_request(self):
        serial_request = self.Request.new(
            {
                "state": "brouillon",
                "type_intervention": "nouvelle_installation",
                "line_ids": [
                    (
                        0,
                        0,
                        {
                            "product_id": self.product.id,
                            "qty_demandee": 3.0,
                        },
                    )
                ],
            }
        )
        self.assertTrue(serial_request.dss_a_des_series)
        self.assertEqual(
            serial_request.dss_series_resume,
            u"1 article(s) suivi(s) par numéro de série : "
            u"0 numéro(s) sélectionné(s) sur 3.",
        )

        ordinary_product = self.Product.create(
            {
                "name": "DSS Multi Non Serial Test Product",
                "type": "product",
                "tracking": "none",
            }
        )
        ordinary_request = self.Request.new(
            {
                "state": "brouillon",
                "type_intervention": "nouvelle_installation",
                "line_ids": [
                    (
                        0,
                        0,
                        {
                            "product_id": ordinary_product.id,
                            "qty_demandee": 3.0,
                        },
                    )
                ],
            }
        )
        self.assertFalse(ordinary_request.dss_a_des_series)
        self.assertFalse(ordinary_request.dss_series_resume)

        return_request = self.Request.new(
            {
                "state": "brouillon",
                "type_intervention": "retour_materiel",
                "line_ids": [
                    (
                        0,
                        0,
                        {
                            "product_id": self.product.id,
                            "qty_demandee": 3.0,
                        },
                    )
                ],
            }
        )
        self.assertFalse(return_request.dss_a_des_series)
        self.assertFalse(return_request.dss_series_resume)

        complement_request = self.Request.new(
            {
                "state": "brouillon",
                "type_intervention": "basculement",
                "line_ids": [
                    (
                        0,
                        0,
                        {
                            "product_id": self.product.id,
                            "qty_demandee": 3.0,
                            "is_retour_complement": True,
                        },
                    )
                ],
            }
        )
        self.assertFalse(complement_request.dss_a_des_series)
        self.assertFalse(complement_request.dss_series_resume)

        second_lot = self.Lot.create(
            {
                "name": "DSS-MULTI-SN-002",
                "product_id": self.product.id,
            }
        )
        third_lot = self.Lot.create(
            {
                "name": "DSS-MULTI-SN-003",
                "product_id": self.product.id,
            }
        )
        complete_request = self.Request.new(
            {
                "state": "brouillon",
                "type_intervention": "nouvelle_installation",
                "line_ids": [
                    (
                        0,
                        0,
                        {
                            "product_id": self.product.id,
                            "qty_demandee": 3.0,
                            "lot_ids": [
                                (
                                    6,
                                    0,
                                    [self.lot.id, second_lot.id, third_lot.id],
                                )
                            ],
                        },
                    )
                ],
            }
        )
        self.assertTrue(complete_request.dss_a_des_series)
        self.assertEqual(
            complete_request.dss_series_resume,
            u"Tous les numéros sont sélectionnés.",
        )

        stock_request = self.Request.new(
            {
                "state": "valide_magasin",
                "is_qty_modified": True,
                "type_intervention": "nouvelle_installation",
                "line_ids": [
                    (
                        0,
                        0,
                        {
                            "product_id": self.product.id,
                            "qty_demandee": 3.0,
                            "qty_sortie": 2.0,
                            "lot_ids": [
                                (
                                    6,
                                    0,
                                    [self.lot.id, second_lot.id],
                                )
                            ],
                        },
                    )
                ],
            }
        )
        self.assertEqual(
            stock_request.dss_series_resume,
            u"Tous les numéros sont sélectionnés.",
        )
