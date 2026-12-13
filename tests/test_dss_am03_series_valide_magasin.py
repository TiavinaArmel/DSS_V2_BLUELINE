# -*- coding: utf-8 -*-
"""Tests AM-03 : numeros de serie a l'etape Validation Stock.

Ce fichier prouve, avec de vrais utilisateurs Odoo (api.Environment), qu'a
l'etat ``valide_magasin`` :

    1. le Magasin peut changer les numeros de serie d'une ligne ;
    2. le Chef Magasin peut aussi les changer ;
    3. la quantite de la ligne est refusee ;
    4. l'ajout d'une ligne est refuse ;
    5. la suppression d'une ligne est refusee ;
    6. le demandeur ne peut pas changer les numeros de serie ;
    7. un numero retire est libere et un numero pose est retenu.

Les etapes du circuit ne sont pas rejouees ici : seule l'etape visee compte.
L'etat est donc pose par ``_dss_set_state``, le chemin reserve au workflow.
"""

# api permet de construire un environnement Odoo pour un autre utilisateur.
from odoo import api
# AccessError : droit refuse. Les garde-fous AM-03 en levent un.
from odoo.exceptions import AccessError
from odoo.tests import common


class TestDssAm03SeriesValideMagasin(common.TransactionCase):
    # Post-installation : tous les modules charges sont dans le registre.
    at_install = False
    post_install = True

    def setUp(self):
        super(TestDssAm03SeriesValideMagasin, self).setUp()
        self.Request = self.env["dss.request"]
        self.Line = self.env["dss.request.line"]
        self.Product = self.env["product.product"]
        self.Lot = self.env["stock.production.lot"]

        # Emplacement source a double validation : le Chef Magasin ne voit
        # que les demandes de ces emplacements (regle d'enregistrement).
        self.source = self.env["stock.location"].create({
            "name": "DSS AM03 Source",
            "usage": "internal",
            "double_validation_requise": True,
        })
        # Article suivi par numero de serie.
        self.product = self.Product.create({
            "name": "DSS AM03 Produit Serial",
            "type": "product",
            "tracking": "serial",
        })

        # Trois numeros en stock, chacun avec une quantite de 1 a la source.
        self.lot_001 = self._lot("DSS-AM03-SN-001")
        self.lot_002 = self._lot("DSS-AM03-SN-002")
        self.lot_003 = self._lot("DSS-AM03-SN-003")

        # Utilisateurs reels, chacun avec son role DSS.
        self.demandeur = self._create_user(
            "DSS AM03 Demandeur", [self.ref("dss_v2.group_dss_demandeur")]
        )
        self.magasin = self._create_user(
            "DSS AM03 Magasin", [self.ref("dss_v2.group_dss_magasin")]
        )
        self.chef_magasin = self._create_user(
            "DSS AM03 Chef Magasin",
            [self.ref("dss_v2.group_dss_chef_magasin")],
        )

    # ------------------------------------------------------------------
    # Outils de test
    # ------------------------------------------------------------------

    def _lot(self, name):
        """Cree un numero de serie et son quant a l'emplacement source."""
        lot = self.Lot.create({
            "name": name,
            "product_id": self.product.id,
        })
        self.env["stock.quant"].create({
            "product_id": self.product.id,
            "location_id": self.source.id,
            "lot_id": lot.id,
            "qty": 1.0,
        })
        return lot

    def _create_user(self, name, dss_groups):
        """Cree un utilisateur interne avec les groupes DSS demandes."""
        login = "%s@example.invalid" % name.lower().replace(" ", ".")
        partner = self.env["res.partner"].create({
            "name": name,
            "email": login,
        })
        return self.env["res.users"].create({
            "name": name,
            "login": login,
            "partner_id": partner.id,
            "groups_id": [(6, 0, [
                self.ref("base.group_user"),
            ] + list(dss_groups))],
        })

    def _env_for(self, user):
        """Environnement Odoo agissant en tant qu'utilisateur reel."""
        return api.Environment(self.cr, user.id, dict(self.env.context))

    def _request_at_stock_stage(self, lot):
        """Demande du demandeur, avec une ligne et un numero, a Validation Stock.

        La demande et sa ligne sont creees par le demandeur, puis l'etat est
        pose par le chemin du workflow. Les droits sont donc ceux de la
        production, pas ceux du superutilisateur.
        """
        env = self._env_for(self.demandeur)
        request = self.Request.with_env(env).create({
            "location_id": self.source.id,
            "type_intervention": "nouvelle_installation",
        })
        line = self.Line.with_env(env).create({
            "request_id": request.id,
            "product_id": self.product.id,
            "qty_demandee": 1.0,
            "lot_ids": [(6, 0, [lot.id])],
        })
        # Chemin reserve au workflow : aucun bouton n'est rejoue ici.
        request.sudo()._dss_set_state("valide_magasin")
        self.assertEqual(request.state, "valide_magasin")
        return request, line

    def _draft_lots(self, request):
        """Numeros proposes par une demande brouillon pour cet article."""
        return request._dss_lots_disponibles(self.product)

    # ------------------------------------------------------------------
    # 1 et 2. Magasin et Chef Magasin peuvent changer les numeros
    # ------------------------------------------------------------------

    def test_magasin_can_change_serial_numbers(self):
        """Le magasinier remplace le numero a l'etape Validation Stock."""
        request, line = self._request_at_stock_stage(self.lot_001)
        env = self._env_for(self.magasin)

        line.with_env(env).write({"lot_ids": [(6, 0, [self.lot_002.id])]})

        self.assertEqual(line.lot_ids, self.lot_002)
        # L'historique cite l'auteur, l'ancien et le nouveau numero.
        messages = request.message_ids.filtered(
            lambda m: u"numéros de série" in (m.body or u"")
        )
        self.assertTrue(messages, u"aucune trace du changement de numéros")
        message = messages[0]
        self.assertEqual(message.author_id, self.magasin.partner_id)
        self.assertIn(u"DSS-AM03-SN-001", message.body)
        self.assertIn(u"DSS-AM03-SN-002", message.body)

    def test_chef_magasin_can_change_serial_numbers(self):
        """Le Chef Magasin remplace aussi le numero, sans autre droit."""
        request, line = self._request_at_stock_stage(self.lot_001)
        env = self._env_for(self.chef_magasin)

        line.with_env(env).write({"lot_ids": [(6, 0, [self.lot_003.id])]})

        self.assertEqual(line.lot_ids, self.lot_003)

    def test_chef_magasin_cannot_write_a_line_outside_stock_stage(self):
        """Hors Validation Stock, aucune ligne ne s'ecrit pour lui.

        L'ACL donne l'ecriture sur le modele, pas sur lot_ids seulement.
        Sans ce controle, le Chef Magasin pourrait changer l'article ou
        l'observation d'une ligne en brouillon ou a Validation Chef.
        """
        request, line = self._request_at_stock_stage(self.lot_001)
        env = self._env_for(self.chef_magasin)
        request.sudo()._dss_set_state("valide_chef")

        with self.assertRaisesRegexp(AccessError, "Chef Magasin"):
            line.with_env(env).write({"observation": "Modifie hors etape"})
        with self.assertRaises(AccessError):
            line.with_env(env).write({"lot_ids": [(6, 0, [self.lot_002.id])]})
        self.assertFalse(line.observation)
        self.assertEqual(line.lot_ids, self.lot_001)

        # Meme regle en brouillon : le role ne donne aucun droit de saisie.
        request.sudo()._dss_set_state("brouillon")
        with self.assertRaisesRegexp(AccessError, "Chef Magasin"):
            line.with_env(env).write({"observation": "Modifie en brouillon"})

    # ------------------------------------------------------------------
    # 3, 4 et 5. Quantite, ajout et suppression sont refuses
    # ------------------------------------------------------------------

    def test_magasin_cannot_change_quantity(self):
        """La quantite reste refusee : le message renvoie a Modifier Qte."""
        request, line = self._request_at_stock_stage(self.lot_001)
        env = self._env_for(self.magasin)

        with self.assertRaisesRegexp(AccessError, "Modifier Qte"):
            line.with_env(env).write({"qty_demandee": 2.0})
        self.assertEqual(line.qty_demandee, 1.0)

    def test_magasin_cannot_add_a_line(self):
        """Aucun article ne s'ajoute a Validation Stock."""
        request, line = self._request_at_stock_stage(self.lot_001)
        env = self._env_for(self.magasin)

        with self.assertRaisesRegexp(AccessError, "Aucun article"):
            self.Line.with_env(env).create({
                "request_id": request.id,
                "product_id": self.product.id,
                "qty_demandee": 1.0,
            })
        self.assertEqual(len(request.line_ids), 1)

    def test_magasin_cannot_delete_a_line(self):
        """Aucune ligne ne se supprime a Validation Stock."""
        request, line = self._request_at_stock_stage(self.lot_001)
        env = self._env_for(self.magasin)

        # L'ACL refuse deja la suppression ; le garde-fou serveur la refuse
        # aussi. Le test ne depend donc pas du libelle exact du message.
        with self.assertRaises(AccessError):
            line.with_env(env).unlink()
        self.assertTrue(line.exists())

    # ------------------------------------------------------------------
    # 6. Le demandeur ne peut pas changer les numeros
    # ------------------------------------------------------------------

    def test_demandeur_cannot_change_serial_numbers(self):
        """Le role Magasin est exige, meme sur sa propre demande."""
        request, line = self._request_at_stock_stage(self.lot_001)
        env = self._env_for(self.demandeur)

        with self.assertRaisesRegexp(AccessError, "Magasin"):
            line.with_env(env).write({"lot_ids": [(6, 0, [self.lot_002.id])]})
        self.assertEqual(line.lot_ids, self.lot_001)

    # ------------------------------------------------------------------
    # 7. Numeros liberes et retenus
    # ------------------------------------------------------------------

    def test_replaced_number_is_released_and_new_one_is_held(self):
        """Le numero retire redevient libre, le nouveau est retenu."""
        request, line = self._request_at_stock_stage(self.lot_001)
        # Demande brouillon qui sert de sonde : elle voit les numeros libres.
        probe = self.Request.create({
            "location_id": self.source.id,
            "type_intervention": "nouvelle_installation",
            "demandeur_id": self.demandeur.id,
        })

        # Avant le changement : SN-001 est retenu par la DSS en Validation
        # Stock, SN-002 est encore libre.
        libres = self._draft_lots(probe)
        self.assertNotIn(self.lot_001, libres)
        self.assertIn(self.lot_002, libres)

        line.with_env(self._env_for(self.magasin)).write({
            "lot_ids": [(6, 0, [self.lot_002.id])],
        })

        # Apres le changement : SN-001 est libere, SN-002 est retenu.
        libres = self._draft_lots(probe)
        self.assertIn(self.lot_001, libres)
        self.assertNotIn(self.lot_002, libres)
        self.assertIn(self.lot_003, libres)
