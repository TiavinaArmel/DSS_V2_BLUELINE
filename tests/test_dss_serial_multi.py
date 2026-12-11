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
