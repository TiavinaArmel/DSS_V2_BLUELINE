# -*- coding: utf-8 -*-
"""Tests des FONDATIONS de la double validation DSS (étapes 2.1 à 2.6).

Deux principes :
  - les droits sont évalués avec de VRAIS comptes (api.Environment), jamais en
    superutilisateur, pour que l'ACL et les règles d'enregistrement s'appliquent
    comme en production ;
  - seules les fondations sont testées : aucun flux n'existe encore à cette
    étape (pas de bouton, pas de transition), donc aucun test de circuit.
"""

from datetime import timedelta

from odoo import api, fields
from odoo.exceptions import AccessError, ValidationError
from odoo.tests import common


class TestDssDoubleValidation(common.TransactionCase):
    # Post-installation : tous les modules installes (dont purchase, charge
    # apres dss_v2) sont alors dans le registre. Sans cela, les champs
    # required de purchase (purchase_warn, NOT NULL) manquent a l'INSERT
    # d'un article ou d'un partenaire et la suite echoue en IntegrityError.
    at_install = False
    post_install = True

    """Fondations 2.1 à 2.6 : groupe, données, délégation, verrous."""

    def setUp(self):
        super(TestDssDoubleValidation, self).setUp()
        self.Request = self.env["dss.request"]
        self.RequestLine = self.env["dss.request.line"]
        self.Service = self.env["dss.service"]
        self.Delegation = self.env["dss.delegation"]
        self.Location = self.env["stock.location"]

        self.group_demandeur = self.ref("dss_v2.group_dss_demandeur")
        self.group_chef = self.ref("dss_v2.group_dss_chef")
        self.group_magasin = self.ref("dss_v2.group_dss_magasin")
        self.group_chef_magasin = self.ref("dss_v2.group_dss_chef_magasin")

        self.requester = self._user("DSS DV Demandeur", [self.group_demandeur])
        self.chef_a = self._user("DSS DV Chef A", [self.group_chef])
        self.chef_b = self._user("DSS DV Chef B", [self.group_chef])
        self.magasinier = self._user("DSS DV Magasin", [self.group_magasin])
        self.chef_magasin = self._user(
            "DSS DV Chef Magasin", [self.group_chef_magasin]
        )
        self.chef_magasin_et_magasin = self._user(
            "DSS DV Chef Magasin Magasinier",
            [self.group_chef_magasin, self.group_magasin],
        )
        # Administrateur : le groupe Système ouvre les garde-fous du module,
        # le groupe Stock reste nécessaire pour écrire un emplacement (ACL
        # Inventory / Manager, indépendante de dss_v2).
        self.admin = self._user(
            "DSS DV Admin",
            [
                self.env.ref("base.group_system").id,
                self.env.ref("stock.group_stock_manager").id,
            ],
        )
        self.stock_manager = self._user(
            "DSS DV Stock Manager",
            [self.env.ref("stock.group_stock_manager").id],
        )

        self.service_a = self.Service.create({
            "name": "DSS DV Service A",
            "dss_chef_id": self.chef_a.id,
            "dss_demandeurs_ids": [(6, 0, [self.requester.id])],
        })
        self.service_b = self.Service.create({
            "name": "DSS DV Service B",
            "dss_chef_id": self.chef_b.id,
        })

        # Deux emplacements : un normal, un à double validation.
        self.loc_dv = self.Location.create({
            "name": "DSS DV Emplacement",
            "usage": "internal",
            "double_validation_requise": True,
        })
        self.loc_normal = self.Location.create({
            "name": "DSS DV Emplacement Normal",
            "usage": "internal",
        })

    # ------------------------------------------------------------------
    # Outils
    # ------------------------------------------------------------------

    def _product(self):
        """Réutilise un article existant, sinon en crée un.

        La base de développement de ce poste refuse la création d'articles
        (colonne `purchase_line_warn` NOT NULL héritée du module purchase),
        ce qui n'a aucun rapport avec dss_v2 : réutiliser un article existant
        garde ces tests exécutables sans masquer le problème d'environnement.
        """
        product = self.env["product.product"].search([], limit=1)
        if not product:
            product = self.env["product.product"].create({
                "name": "DSS DV Produit",
                "type": "product",
            })
        return product

    def _user(self, name, groups):
        login = "%s@example.invalid" % name.lower().replace(" ", ".")
        partner = self.env["res.partner"].create({"name": name, "email": login})
        return self.env["res.users"].create({
            "name": name,
            "login": login,
            "partner_id": partner.id,
            "groups_id": [
                (6, 0, [self.ref("base.group_user")] + list(groups or [])),
            ],
        })

    def _env_for(self, user):
        return api.Environment(self.cr, user.id, dict(self.env.context))

    def _request_as(self, user, location=None):
        return self.Request.with_env(self._env_for(user)).create({
            "location_id": (location or self.loc_dv).id,
        })

    def _state(self, request, state):
        """Positionne un état sans passer par le workflow (superutilisateur)."""
        request.sudo().write({"state": state})

    # ------------------------------------------------------------------
    # 2.1 Groupe indépendant, ACL et visibilité
    # ------------------------------------------------------------------

    def test_group_is_independent_from_magasin(self):
        """Le groupe Chef Magasin n'hérite pas du groupe Magasin."""
        group = self.env.ref("dss_v2.group_dss_chef_magasin")
        self.assertFalse(group.implied_ids)
        self.assertTrue(self.chef_magasin.has_group("dss_v2.group_dss_chef_magasin"))
        self.assertFalse(self.chef_magasin.has_group("dss_v2.group_dss_magasin"))

    def test_chef_magasin_sees_only_double_validation_requests(self):
        """La visibilité est limitée aux emplacements à double validation."""
        dv = self._request_as(self.requester, self.loc_dv)
        normal = self._request_as(self.requester, self.loc_normal)

        visible = self.Request.with_env(
            self._env_for(self.chef_magasin)
        ).search([])

        self.assertIn(dv, visible)
        self.assertNotIn(normal, visible)

    def test_chef_magasin_has_no_create_nor_unlink(self):
        """Lecture/écriture seulement : pas de création, pas de suppression."""
        dv = self._request_as(self.requester)
        with self.assertRaises(AccessError):
            self.Request.with_env(self._env_for(self.chef_magasin)).create({
                "location_id": self.loc_dv.id,
            })
        with self.assertRaises(AccessError):
            dv.with_env(self._env_for(self.chef_magasin)).unlink()

    def test_chef_magasin_has_no_stock_wizard_acl(self):
        """Aucune ACL d'assistant de quantités / validation Stock pour lui.

        Odoo 10 n'applique PAS les ACL des TransientModel (ir_model.py :
        « TransientModel records have no access rights ») : la garantie réelle
        vient des contrôles de groupe dans les actions des assistants
        (dss.qty.sortie.wizard.action_valider, action_valider_magasin) et des
        attributs groups des boutons. Ce test verrouille donc la configuration
        d'ACL, pas un refus d'exécution qui n'existe pas dans la plateforme.
        """
        models = ("dss.qty.sortie.wizard", "dss.validation.stock.wizard")
        acl = self.env["ir.model.access"].search([
            ("group_id", "=", self.group_chef_magasin.id),
            ("model_id.model", "in", models),
        ])
        self.assertFalse(acl)

    # ------------------------------------------------------------------
    # 2.2 Données : emplacement, état, champs
    # ------------------------------------------------------------------

    def test_new_state_exists(self):
        """L'état de validation finale est déclaré sur la demande."""
        selection = dict(self.Request._fields["state"].selection)
        self.assertIn("attente_validation_finale", selection)

    def test_location_flag_is_admin_only(self):
        """Le booléen d'emplacement ne s'écrit pas hors administration."""
        # Un gestionnaire de stock a bien l'ACL d'écriture sur les emplacements,
        # mais pas le droit de changer le circuit d'une demande DSS.
        with self.assertRaisesRegexp(AccessError, "administrateur"):
            self.loc_dv.with_env(
                self._env_for(self.stock_manager)
            ).write({"double_validation_requise": False})
        # Les autres champs de l'emplacement restent modifiables.
        self.loc_dv.with_env(
            self._env_for(self.stock_manager)
        ).write({"name": "DSS DV Emplacement renomme"})
        # Un administrateur, lui, peut le faire.
        self.loc_dv.with_env(
            self._env_for(self.admin)
        ).write({"double_validation_requise": False})
        self.assertFalse(self.loc_dv.double_validation_requise)

    def test_double_validation_requise_cannot_be_set_at_creation(self):
        """Un demandeur ne peut pas forcer l'indicateur mémorisé."""
        request = self.Request.with_env(self._env_for(self.requester)).create({
            "location_id": self.loc_dv.id,
            "double_validation_requise": True,
        })
        self.assertFalse(request.double_validation_requise)

    # ------------------------------------------------------------------
    # 2.4 Verrous d'écriture
    # ------------------------------------------------------------------

    def test_state_cannot_be_written_directly(self):
        """Un write({'state': ...}) direct reste refusé (magasin compris)."""
        request = self._request_as(self.requester)
        self._state(request, "valide_magasin")
        with self.assertRaises(AccessError):
            request.with_env(self._env_for(self.magasinier)).write({
                "state": "approuve",
            })

    def test_validation_fields_cannot_be_written_directly(self):
        """Les champs de validation ne s'écrivent pas par appel RPC."""
        request = self._request_as(self.requester)
        self._state(request, "valide_magasin")
        env = self._env_for(self.magasinier)
        with self.assertRaisesRegexp(AccessError, "champs de validation"):
            request.with_env(env).write({
                "signataire_validation_finale_id": self.magasinier.id,
            })
        with self.assertRaisesRegexp(AccessError, "champs de validation"):
            request.with_env(env).write({
                "retourne_par_validation_finale": True,
            })
        # Une écriture métier normale à cette étape reste possible : le verrou
        # ne casse pas le travail du magasinier.
        request.with_env(env).write({"lieu_intervention": "Chantier DSS"})
        self.assertEqual(request.lieu_intervention, "Chantier DSS")

    def test_quantities_and_header_locked_in_final_state(self):
        """En attente de validation finale, plus rien ne s'écrit côté demande."""
        request = self._request_as(self.requester)
        line = self.RequestLine.with_env(
            self._env_for(self.requester)
        ).create({
            "request_id": request.id,
            "product_id": self._product().id,
            "qty_demandee": 5.0,
            "qty_sortie": 5.0,
        })
        self._state(request, "attente_validation_finale")
        env = self._env_for(self.requester)

        with self.assertRaises(AccessError):
            line.with_env(env).write({"qty_sortie": 2.0})
        with self.assertRaises(AccessError):
            request.with_env(env).write({"lieu_intervention": "Tentative"})
        # Les quantités mémorisées par le magasinier sont intactes.
        self.assertEqual(line.qty_sortie, 5.0)

    # ------------------------------------------------------------------
    # 2.5 dss.service
    # ------------------------------------------------------------------

    def test_service_chef_change_requires_admin(self):
        """Un Chef ne peut pas réaffecter le Chef DSS de son service."""
        env_chef = self._env_for(self.chef_a)
        with self.assertRaisesRegexp(AccessError, "administrateur"):
            self.service_a.with_env(env_chef).write({
                "dss_chef_id": self.chef_b.id,
            })
        # Le reste du service reste modifiable par son Chef.
        self.service_a.with_env(env_chef).write({"name": "DSS DV Service A2"})
        # La même valeur reste acceptée (les formulaires renvoient le champ).
        self.service_a.with_env(env_chef).write({
            "dss_chef_id": self.chef_a.id,
        })
        # Un administrateur peut réaffecter.
        self.service_a.with_env(
            self._env_for(self.admin)
        ).write({"dss_chef_id": self.chef_b.id})
        self.assertEqual(self.service_a.dss_chef_id, self.chef_b)

    # ------------------------------------------------------------------
    # 2.3 Délégation et fonction centrale
    # ------------------------------------------------------------------

    def _delegation(self, role, titulaire, suppleant, service=None, days=1):
        now = fields.Datetime.from_string(fields.Datetime.now())
        return self.Delegation.create({
            "role": role,
            "titulaire_id": titulaire.id,
            "suppleant_id": suppleant.id,
            "service_id": service.id if service else False,
            "date_debut": fields.Datetime.to_string(now - timedelta(hours=1)),
            "date_fin": fields.Datetime.to_string(
                now + timedelta(days=days)
            ),
            "motif": "Test",
        })

    def test_delegation_declaration_rights(self):
        """Seul le titulaire (ou un administrateur) déclare l'absence."""
        delegation = self._delegation(
            "chef_service", self.chef_a, self.chef_b, self.service_a
        )
        self.assertTrue(delegation.id)

        # Un tiers ne peut pas déclarer l'absence d'un autre Chef.
        with self.assertRaisesRegexp(AccessError, "titulaire"):
            self.Delegation.with_env(self._env_for(self.chef_b)).create({
                "role": "chef_service",
                "titulaire_id": self.chef_a.id,
                "suppleant_id": self.chef_b.id,
                "service_id": self.service_a.id,
                "date_debut": delegation.date_debut,
                "date_fin": delegation.date_fin,
            })

    def test_magasinier_cannot_be_chef_magasin_suppleant(self):
        """Le magasinier habituel n'est jamais suppléant du Chef Magasin."""
        with self.assertRaisesRegexp(ValidationError, "magasinier"):
            self._delegation(
                "chef_magasin",
                self.chef_magasin,
                self.chef_magasin_et_magasin,
            )

    def test_role_actor_chef_service(self):
        """Titulaire, suppléant actif, puis expiration de la délégation."""
        request = self._request_as(self.requester)
        self._state(request, "valide_chef")

        acteur, pour = request.with_env(
            self._env_for(self.chef_a)
        )._dss_role_actor("chef_service")
        self.assertEqual(acteur, self.chef_a)
        self.assertFalse(pour)

        # Sans délégation, un autre Chef n'a aucun droit sur ce service.
        with self.assertRaises(AccessError):
            request.with_env(
                self._env_for(self.chef_b)
            )._dss_role_actor("chef_service")

        delegation = self._delegation(
            "chef_service", self.chef_a, self.chef_b, self.service_a
        )
        acteur, pour = request.with_env(
            self._env_for(self.chef_b)
        )._dss_role_actor("chef_service")
        self.assertEqual(acteur, self.chef_b)
        self.assertEqual(pour, self.chef_a)

        # Délégation expirée : le suppléant perd son droit.
        now = fields.Datetime.from_string(fields.Datetime.now())
        delegation.sudo().write({
            "date_debut": fields.Datetime.to_string(now - timedelta(days=3)),
            "date_fin": fields.Datetime.to_string(now - timedelta(days=1)),
        })
        with self.assertRaises(AccessError):
            request.with_env(
                self._env_for(self.chef_b)
            )._dss_role_actor("chef_service")

    def test_suppleant_sees_delegated_service_requests(self):
        """La visibilité du suppléant suit la délégation active."""
        request = self._request_as(self.requester)
        env_b = self._env_for(self.chef_b)
        self.assertNotIn(request, self.Request.with_env(env_b).search([]))

        delegation = self._delegation(
            "chef_service", self.chef_a, self.chef_b, self.service_a
        )
        self.assertIn(request, self.Request.with_env(env_b).search([]))

        now = fields.Datetime.from_string(fields.Datetime.now())
        delegation.sudo().write({
            "date_fin": fields.Datetime.to_string(now - timedelta(minutes=5)),
        })
        self.assertNotIn(request, self.Request.with_env(env_b).search([]))

    def test_role_actor_chef_magasin_separation(self):
        """Le validateur final est distinct du magasinier et du demandeur."""
        request = self._request_as(self.requester)
        self._state(request, "attente_validation_finale")
        request.sudo().write({"signataire_magasin_id": self.magasinier.id})

        acteur, pour = request.with_env(
            self._env_for(self.chef_magasin)
        )._dss_role_actor("chef_magasin")
        self.assertEqual(acteur, self.chef_magasin)
        self.assertFalse(pour)

        # Le magasinier n'a pas le groupe : refus.
        with self.assertRaises(AccessError):
            request.with_env(
                self._env_for(self.magasinier)
            )._dss_role_actor("chef_magasin")

        # Celui qui a validé au magasin ne peut pas valider la finale.
        request.sudo().write({"signataire_magasin_id": self.chef_magasin.id})
        with self.assertRaises(AccessError):
            request.with_env(
                self._env_for(self.chef_magasin)
            )._dss_role_actor("chef_magasin")

        # Personne ne valide sa propre demande, même comme Chef Magasin.
        request.sudo().write({"signataire_magasin_id": self.magasinier.id})
        own = self.Request.with_context(
            dss_user_id=self.chef_magasin.id
        ).create({"location_id": self.loc_dv.id})
        self.assertEqual(own.demandeur_id, self.chef_magasin)
        with self.assertRaisesRegexp(AccessError, "propre demande"):
            own.with_env(
                self._env_for(self.chef_magasin)
            )._dss_role_actor("chef_magasin")

    def test_role_actor_chef_magasin_delegation(self):
        """Une délégation active trace l'action « à la place de »."""
        request = self._request_as(self.requester)
        self._state(request, "attente_validation_finale")
        request.sudo().write({"signataire_magasin_id": self.magasinier.id})

        self._delegation("chef_magasin", self.chef_magasin, self.stock_manager_chef_magasin())
        acteur, pour = request.with_env(
            self._env_for(self.stock_manager_chef_magasin())
        )._dss_role_actor("chef_magasin")
        self.assertEqual(pour, self.chef_magasin)

    def stock_manager_chef_magasin(self):
        """Suppléant Chef Magasin (créé à la demande, hors du setUp)."""
        if not getattr(self, "_suppleant_cm", False):
            self._suppleant_cm = self._user(
                "DSS DV Chef Magasin Suppleant", [self.group_chef_magasin]
            )
        return self._suppleant_cm
