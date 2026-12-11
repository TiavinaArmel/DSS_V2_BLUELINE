# -*- coding: utf-8 -*-
"""Tests de la disponibilité des articles par emplacement DSS."""

from odoo.exceptions import ValidationError
from odoo.tests import common


class TestDssStockLocation(common.TransactionCase):
    # Post-installation : tous les modules installes (dont purchase, charge
    # apres dss_v2) sont alors dans le registre. Sans cela, les champs
    # required de purchase (purchase_warn, NOT NULL) manquent a l'INSERT
    # d'un article ou d'un partenaire et la suite echoue en IntegrityError.
    at_install = False
    post_install = True

    """Vérifie que DSS utilise uniquement l'emplacement sélectionné."""

    def setUp(self):
        super(TestDssStockLocation, self).setUp()
        self.Location = self.env["stock.location"]
        self.Product = self.env["product.product"]
        self.Quant = self.env["stock.quant"]
        self.Request = self.env["dss.request"]
        self.Line = self.env["dss.request.line"]
        self.Template = self.env["dss.template"]
        self.TemplateLine = self.env["dss.template.line"]

        self.source = self.Location.create({
            "name": "DSS Test Source",
            "usage": "internal",
        })
        self.child = self.Location.create({
            "name": "DSS Test Child",
            "usage": "internal",
            "location_id": self.source.id,
        })
        self.product = self.Product.create({
            "name": "DSS Test Product",
            "type": "product",
        })
        chef_partner = self.env["res.partner"].create({
            "name": "DSS Template Test Chef",
        })
        chef = self.env["res.users"].create({
            "name": "DSS Template Test Chef",
            "login": "dss.template.chef.%s" % self.id(),
            "partner_id": chef_partner.id,
            "groups_id": [(6, 0, [
                self.ref("base.group_user"),
                self.ref("dss_v2.group_dss_chef"),
            ])],
        })
        self.service = self.env["dss.service"].create({
            "name": "DSS Template Test Service",
            "dss_chef_id": chef.id,
        })

    def test_qty_standard_uses_exact_location_only(self):
        """La quantité directe est utilisée sans inclure l'enfant."""
        self.Quant.create({
            "product_id": self.product.id,
            "location_id": self.source.id,
            "qty": 7.0,
        })
        self.Quant.create({
            "product_id": self.product.id,
            "location_id": self.child.id,
            "qty": 13.0,
        })
        request = self.Request.create({"location_id": self.source.id})
        line = self.Line.create({
            "request_id": request.id,
            "product_id": self.product.id,
        })

        self.assertEqual(line.qty_standard, 7.0)

    def test_qty_standard_is_zero_without_location(self):
        """Sans emplacement source, aucune quantité globale n'est affichée."""
        request = self.Request.create({})
        line = self.Line.create({
            "request_id": request.id,
            "product_id": self.product.id,
        })

        self.assertEqual(line.qty_standard, 0.0)

    def test_name_search_returns_no_product_without_dss_location(self):
        """Le contexte DSS sans emplacement ne propose aucun article."""
        result = self.Product.with_context(dss_location_id=False).name_search(
            name="DSS Test Product"
        )

        self.assertFalse(result)

    def test_name_search_for_template_uses_exact_location(self):
        """Le choix du template ne propose que le stock de son emplacement."""
        other_product = self.Product.create({
            "name": "DSS Test Product At Child",
            "type": "product",
        })
        self.Quant.create({
            "product_id": self.product.id,
            "location_id": self.source.id,
            "qty": 2.0,
        })
        self.Quant.create({
            "product_id": other_product.id,
            "location_id": self.child.id,
            "qty": 3.0,
        })

        result = self.Product.with_context(
            dss_location_id=self.source.id
        ).name_search(name="DSS Test")

        self.assertIn(self.product.id, [product[0] for product in result])
        self.assertNotIn(other_product.id, [product[0] for product in result])

    def test_template_line_rejects_product_outside_template_location(self):
        """Une ligne ne peut pas contourner le filtre de stock du template."""
        self.Quant.create({
            "product_id": self.product.id,
            "location_id": self.child.id,
            "qty": 1.0,
        })
        template = self.Template.create({
            "name": "DSS Test Template",
            "service_id": self.service.id,
            "location_id": self.source.id,
        })

        with self.assertRaisesRegexp(ValidationError, "stock positif"):
            self.TemplateLine.create({
                "template_id": template.id,
                "product_id": self.product.id,
            })