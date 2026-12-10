# -*- coding: utf-8 -*-
"""Tests automatiques de la surveillance du stock AM-12 (dss.stock.alert).

Ces tests utilisent la base temporaire geree par Odoo : chaque test s'execute
dans un savepoint annule a la fin. Aucun courriel n'est envoye ; seuls des
enregistrements mail.mail « outgoing » sont verifies.
"""

from odoo.tests import common


class TestDssStockAlert(common.TransactionCase):
    # Post-installation : tous les modules installes (dont purchase, charge
    # apres dss_v2) sont alors dans le registre. Sans cela, les champs
    # required de purchase (purchase_warn, NOT NULL) manquent a l'INSERT
    # d'un article ou d'un partenaire et la suite echoue en IntegrityError.
    at_install = False
    post_install = True

    """Verifie les niveaux, le regroupement et le reessai des alertes AM-12."""

    def setUp(self):
        super(TestDssStockAlert, self).setUp()
        self.Alert = self.env["dss.stock.alert"]
        self.Location = self.env["stock.location"]
        self.Product = self.env["product.product"]
        self.Quant = self.env["stock.quant"]
        self.Mail = self.env["mail.mail"]

        # Emplacement interne exact surveille par les tests.
        self.source = self.Location.create(
            {"name": "DSS Alerte Source", "usage": "internal"}
        )
        # Deux articles en stock bas (quantite positive <= seuil 20).
        self.product_bas = self.Product.create(
            {"name": "Article stock bas", "type": "product"}
        )
        self.product_bas2 = self.Product.create(
            {"name": "Article stock bas 2", "type": "product"}
        )
        # Un article en rupture : aucun quant, donc une quantite de 0.
        self.product_rupture = self.Product.create(
            {"name": "Article rupture", "type": "product"}
        )
        self.Quant.create(
            {
                "product_id": self.product_bas.id,
                "location_id": self.source.id,
                "qty": 5.0,
            }
        )
        self.Quant.create(
            {
                "product_id": self.product_bas2.id,
                "location_id": self.source.id,
                "qty": 12.0,
            }
        )

        # Seuil fixe et adresse d'expediteur de repli, pour ne pas dependre de
        # la configuration de la base de test.
        self.env["ir.config_parameter"].sudo().set_param(
            "dss.seuil_stock_bas", "20"
        )
        self.env.user.company_id.write(
            {"email": "dss.expediteur@example.invalid"}
        )
        self.magasin_email = "dss.magasin.alert@example.invalid"

        # Isole le perimetre : seuls les couples crees ici sont surveilles.
        couples = [
            (self.source.id, self.product_bas.id),
            (self.source.id, self.product_bas2.id),
            (self.source.id, self.product_rupture.id),
        ]
        self._patch("_perimetre_couples", lambda model: list(couples))
        # Isole les destinataires : aucun utilisateur reel n'est contacte.
        self._patch("_destinataires", lambda model: [self.magasin_email])

    def _patch(self, name, function):
        """Remplace une methode du modele et la restaure apres le test."""
        model_class = type(self.Alert)
        original = getattr(model_class, name)
        setattr(model_class, name, function)
        self.addCleanup(setattr, model_class, name, original)

    def _mails_du_test(self):
        """Courriels adresses au destinataire propre a ce test."""
        return self.Mail.sudo().search(
            [("email_to", "ilike", self.magasin_email)]
        )

    def _alerte(self, product):
        """Ligne de surveillance du couple source/article demande."""
        return self.Alert.sudo().search(
            [
                ("location_id", "=", self.source.id),
                ("product_id", "=", product.id),
            ],
            limit=1,
        )

    def test_niveaux_bas_et_rupture_un_seul_courriel_par_niveau(self):
        """Deux articles bas donnent un mail, la rupture un autre."""
        # Premier passage : le moteur classe les trois couples.
        resultat = self.Alert.run_check()
        self.assertEqual(len(resultat["bas"]), 2)
        self.assertEqual(len(resultat["rupture"]), 1)

        # Un seul courriel logique par niveau, quel que soit le nombre
        # d'articles : deux mails au total, pas trois.
        mails = self.Alert._envoyer_courriels(resultat)
        self.assertEqual(mails, 2)

        # Les deux courriels sont en file, jamais envoyes par le test.
        courriels = self._mails_du_test()
        self.assertEqual(len(courriels), 2)
        self.assertEqual(
            sorted(courriels.mapped("subject")),
            [
                "Rupture de stock - 1 article(s)",
                "Stock faible - 2 article(s)",
            ],
        )
        for courriel in courriels:
            self.assertEqual(courriel.email_to, self.magasin_email)
            self.assertEqual(courriel.state, "outgoing")

        # Le niveau constate et le niveau notifie sont enregistres.
        alerte_bas = self._alerte(self.product_bas)
        self.assertEqual(alerte_bas.niveau, "bas")
        self.assertEqual(alerte_bas.niveau_notifie, "bas")
        self.assertEqual(alerte_bas.qty_actuelle, 5.0)
        self.assertEqual(alerte_bas.seuil, 20.0)
        self.assertTrue(alerte_bas.date_derniere_alerte)

        alerte_rupture = self._alerte(self.product_rupture)
        self.assertEqual(alerte_rupture.niveau, "rupture")
        self.assertEqual(alerte_rupture.niveau_notifie, "rupture")
        self.assertEqual(alerte_rupture.qty_actuelle, 0.0)
        self.assertTrue(alerte_rupture.date_derniere_alerte)

    def test_deuxieme_passage_ne_cree_pas_de_doublon(self):
        """Un niveau inchange ne renvoie pas le meme courriel."""
        premier = self.Alert.cron_check_stock()
        self.assertEqual(premier["mails"], 2)
        self.assertEqual(len(self._mails_du_test()), 2)

        # Deuxieme passage, sans changement de stock.
        second = self.Alert.cron_check_stock()
        self.assertEqual(second["bas"], 0)
        self.assertEqual(second["rupture"], 0)
        self.assertEqual(second["mails"], 0)
        self.assertEqual(len(self._mails_du_test()), 2)

    def test_reessai_quand_aucun_destinataire(self):
        """Sans destinataire, le niveau reste a signaler pour le passage suivant."""
        # Aucune adresse joignable : aucun courriel ne doit etre cree.
        self._patch("_destinataires", lambda model: [])
        premier = self.Alert.cron_check_stock()
        self.assertEqual(premier["mails"], 0)
        self.assertFalse(self._mails_du_test())

        # Le niveau constate est garde, mais rien n'est acquitte.
        alerte_bas = self._alerte(self.product_bas)
        self.assertEqual(alerte_bas.niveau, "bas")
        self.assertEqual(alerte_bas.niveau_notifie, "ok")
        self.assertFalse(alerte_bas.date_derniere_alerte)
        alerte_rupture = self._alerte(self.product_rupture)
        self.assertEqual(alerte_rupture.niveau, "rupture")
        self.assertEqual(alerte_rupture.niveau_notifie, "ok")

        # Un destinataire redevient joignable : le passage suivant reessaie.
        self._patch("_destinataires", lambda model: [self.magasin_email])
        second = self.Alert.cron_check_stock()
        self.assertEqual(second["mails"], 2)
        self.assertEqual(len(self._mails_du_test()), 2)
        self.assertEqual(self._alerte(self.product_bas).niveau_notifie, "bas")
        self.assertEqual(
            self._alerte(self.product_rupture).niveau_notifie, "rupture"
        )
