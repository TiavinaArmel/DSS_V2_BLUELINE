# -*- coding: utf-8 -*-

from odoo import SUPERUSER_ID, api, fields, models
from odoo.exceptions import AccessError, ValidationError


class DssDelegation(models.Model):
    """Délégation DSS : suppléance d'un Chef DSS ou d'un Chef Magasin.

    SPÉCIFICATION, DÉCISION 11 : UN SEUL mécanisme pour les deux rôles.
        Le titulaire (ou un administrateur) déclare un suppléant DÉSIGNÉ avec
        une période début/fin. Le contrôle d'accès réel est fait côté serveur
        par dss.request._dss_role_actor(), qui interroge _dss_active_delegation()
        ci-dessous. Aucune vue ne participe à la décision.

    POURQUOI LE SUPPLÉANT DOIT AUSSI PORTER LE GROUPE
        En Odoo 10, l'ACL est portée par les groupes : un utilisateur hors
        groupe DSS / Chef (ou DSS / Chef Magasin) ne peut ni ouvrir la demande
        ni lire ses lignes, quelle que soit la délégation. La contrainte
        _check_delegation impose donc le groupe au suppléant, pour que la
        délégation soit immédiatement utilisable.
    """

    _name = "dss.delegation"
    _description = u"Délégation DSS (suppléance)"
    _order = "date_debut desc, id desc"

    titulaire_id = fields.Many2one(
        "res.users",
        string=u"Titulaire absent",
        required=True,
        ondelete="cascade",
        default=lambda self: self.env.user,
    )
    suppleant_id = fields.Many2one(
        "res.users",
        string=u"Suppléant désigné",
        required=True,
        ondelete="cascade",
    )
    role = fields.Selection(
        [
            ("chef_service", u"Chef DSS"),
            ("chef_magasin", u"Chef Magasin"),
        ],
        string=u"Rôle délégué",
        required=True,
        default="chef_service",
    )
    service_id = fields.Many2one(
        "dss.service",
        string=u"Service concerné",
        help=u"Obligatoire pour une délégation de Chef DSS. Ignoré pour "
             u"une délégation de Chef Magasin.",
    )
    date_debut = fields.Datetime(
        string=u"Début",
        required=True,
        default=fields.Datetime.now,
    )
    date_fin = fields.Datetime(
        string=u"Fin",
        required=True,
    )
    motif = fields.Text(string=u"Motif de l'absence")
    active = fields.Boolean(string=u"Active", default=True)
    # Champ technique des vues : seul un administrateur choisit le titulaire.
    peut_choisir_titulaire = fields.Boolean(
        string=u"Choix du titulaire autorisé",
        compute="_compute_peut_choisir_titulaire",
    )
    # Champ technique des vues : porte le domaine du champ Suppléant.
    # Il est calculé à partir du titulaire, du rôle et du service, afin que
    # l'interface propose réellement les seuls suppléants autorisés, y compris
    # à l'ouverture d'un formulaire prérempli par default_get().
    suppleant_ids = fields.Many2many(
        "res.users",
        string=u"Suppléants possibles",
        compute="_compute_suppleant_ids",
    )

    @api.multi
    def _compute_peut_choisir_titulaire(self):
        """Vrai seulement pour l'administrateur (système ou superutilisateur)."""
        autorise = self._dss_is_admin()
        for rec in self:
            rec.peut_choisir_titulaire = autorise

    @api.multi
    @api.depends("titulaire_id", "role", "service_id")
    def _compute_suppleant_ids(self):
        """Restreint le champ Suppléant au périmètre du titulaire choisi."""
        for rec in self:
            rec.suppleant_ids = rec._dss_suppleant_candidates(
                rec.role, rec.service_id, rec.titulaire_id
            )

    # ------------------------------------------------------------------
    # LECTURE DE LA DÉLÉGATION ACTIVE (utilisée par la fonction centrale)
    # ------------------------------------------------------------------
    @api.model
    def _dss_active_delegation(
        self, role, suppleant, titulaire=None, service=None
    ):
        """Retourne la délégation active pour ce suppléant, ou un recordset vide.

        « Active » signifie : enregistrement actif, drapeau active coché et
        date du serveur comprise entre date_debut et date_fin. C'est le SEUL
        endroit où cette fenêtre de temps est évaluée.
        """
        if not suppleant:
            return self.browse()
        now = fields.Datetime.now()
        domain = [
            ("role", "=", role),
            ("suppleant_id", "=", suppleant.id),
            ("active", "=", True),
            ("date_debut", "<=", now),
            ("date_fin", ">=", now),
        ]
        if titulaire:
            domain.append(("titulaire_id", "=", titulaire.id))
        if service:
            # Une délégation peut couvrir tous les services (service vide).
            domain += [
                "|",
                ("service_id", "=", False),
                ("service_id", "=", service.id),
            ]
        return self.search(domain, limit=1)

    @api.model
    def _dss_active_delegation_as_titulaire(self, user=None):
        """Délégation active dont cet utilisateur est le TITULAIRE.

        Sert au verrouillage du titulaire pendant son absence : tant que la
        période court, il a délégué ses validations et ne doit plus les faire
        lui-même. Le suppléant est un autre utilisateur (contrainte du
        modèle), il n'est donc jamais bloqué par ce contrôle.
        """
        user = user or self.env.user
        if not user:
            return self.browse()
        now = fields.Datetime.now()
        return self.sudo().search(
            [
                ("titulaire_id", "=", user.id),
                ("active", "=", True),
                ("date_debut", "<=", now),
                ("date_fin", ">=", now),
            ],
            limit=1,
        )

    # ------------------------------------------------------------------
    # AIDE À LA SAISIE : TITULAIRE, RÔLE, SERVICE ET SUPPLÉANT
    # ------------------------------------------------------------------
    @api.model
    def _dss_is_admin(self):
        """Administrateur au sens de la règle 1 (système ou superutilisateur)."""
        return (
            self.env.uid == SUPERUSER_ID
            or self.env.user.has_group("base.group_system")
        )

    @api.model
    def _dss_role_service_for(self, user):
        """Déduit (rôle, service) du titulaire choisi.

        Le rôle est porté par les données, pas saisi au hasard : un Chef DSS
        est celui d'un service (dss_chef_id) ; le Chef Magasin, lui, n'est pas
        rattaché à un service (règle métier).
        """
        empty = self.env["dss.service"]
        if not user:
            return (False, empty)
        service = (
            self.env["dss.service"]
            .sudo()
            .search(
                [("active", "=", True), ("dss_chef_id", "=", user.id)],
                order="id",
                limit=1,
            )
        )
        if service:
            return ("chef_service", service)
        if user.has_group("dss_v2.group_dss_chef_magasin"):
            return ("chef_magasin", empty)
        return (False, empty)

    @api.model
    def _dss_suppleant_candidates(self, role, service, titulaire):
        """Utilisateurs proposables comme suppléants pour ce rôle.

        Chef DSS : membres du MÊME service (dss_demandeurs_ids) portant le
        groupe DSS / Chef. Chef Magasin : membres du groupe Chef Magasin, à
        l'exclusion des magasiniers (séparation des tâches). Le titulaire
        lui-même est toujours exclu : on ne se remplace pas soi-même.
        """
        Users = self.env["res.users"].sudo()
        domain = [("active", "=", True)]
        if titulaire:
            domain.append(("id", "!=", titulaire.id))
        if role == "chef_service":
            chef_group = self.env.ref("dss_v2.group_dss_chef")
            domain.append(("groups_id", "in", chef_group.ids))
            membres = service.sudo().dss_demandeurs_ids.ids if service else []
            domain.append(("id", "in", membres))
        elif role == "chef_magasin":
            cm_group = self.env.ref("dss_v2.group_dss_chef_magasin")
            magasin_group = self.env.ref("dss_v2.group_dss_magasin")
            domain.append(("groups_id", "in", cm_group.ids))
            magasiniers = Users.search(
                [("groups_id", "in", magasin_group.ids)]
            ).ids
            domain.append(("id", "not in", magasiniers))
        else:
            return Users.browse()
        return Users.search(domain)

    @api.model
    def _dss_suppleant_domain(self):
        """Domaine renvoyé au client pour le champ Suppléant."""
        candidats = self._dss_suppleant_candidates(
            self.role, self.service_id, self.titulaire_id
        )
        return {"domain": {"suppleant_id": [("id", "in", candidats.ids)]}}

    @api.model
    def default_get(self, fields_list):
        """Préremplit la délégation d'un utilisateur normal.

        Règle 2 : le titulaire est l'utilisateur lui-même et le rôle (avec le
        service pour un Chef DSS) est déduit de son affectation réelle.
        """
        values = super(DssDelegation, self).default_get(fields_list)
        if self._dss_is_admin():
            return values
        role, service = self._dss_role_service_for(self.env.user)
        if "titulaire_id" in fields_list:
            values["titulaire_id"] = self.env.user.id
        if role and "role" in fields_list:
            values["role"] = role
        if service and "service_id" in fields_list:
            values["service_id"] = service.id
        return values

    @api.onchange("titulaire_id")
    def _onchange_titulaire_id(self):
        """Administrateur : remplit rôle et service d'après le titulaire."""
        if not self.titulaire_id:
            return {"domain": {"suppleant_id": [("id", "in", [])]}}
        role, service = self._dss_role_service_for(self.titulaire_id)
        if role:
            self.role = role
            self.service_id = service.id if service else False
        return self._dss_suppleant_domain()

    @api.onchange("role", "service_id")
    def _onchange_role_service(self):
        """Rafraîchit la liste des suppléants proposés."""
        return self._dss_suppleant_domain()

    # ------------------------------------------------------------------
    # INTÉGRITÉ
    # ------------------------------------------------------------------
    @api.constrains(
        "titulaire_id",
        "suppleant_id",
        "role",
        "service_id",
        "date_debut",
        "date_fin",
    )
    def _check_delegation(self):
        for rec in self:
            if rec.titulaire_id == rec.suppleant_id:
                raise ValidationError(
                    u"Le suppléant doit être une autre personne que le "
                    u"titulaire : une délégation ne sert pas à se remplacer "
                    u"soi-même."
                )
            if rec.date_fin < rec.date_debut:
                raise ValidationError(
                    u"La fin de la délégation doit être postérieure à son "
                    u"début."
                )
            # Règle 4 : le suppléant doit appartenir au même service que le
            # titulaire. Contrôle serveur, car le domaine du champ n'est
            # qu'une aide à la saisie et ne protège pas un appel RPC.
            if (
                rec.service_id
                and rec.suppleant_id
                and rec.suppleant_id
                not in rec.service_id.sudo().dss_demandeurs_ids
            ):
                raise ValidationError(
                    u"Le suppléant doit appartenir au même service que le "
                    u"titulaire (%s)." % (rec.service_id.name or u"")
                )
            if rec.role == "chef_service":
                if not rec.service_id:
                    raise ValidationError(
                        u"Une délégation de Chef DSS doit préciser le "
                        u"service concerné."
                    )
                if rec.service_id.dss_chef_id != rec.titulaire_id:
                    raise ValidationError(
                        u"Le titulaire déclaré n'est pas le Chef DSS du "
                        u"service %s." % (rec.service_id.name or u"")
                    )
                if not rec.suppleant_id.has_group("dss_v2.group_dss_chef"):
                    raise ValidationError(
                        u"Le suppléant d'un Chef DSS doit appartenir au "
                        u"groupe DSS / Chef, sinon il ne peut pas ouvrir la "
                        u"demande."
                    )
                if (
                    rec.suppleant_id
                    not in rec.service_id.sudo().dss_demandeurs_ids
                ):
                    raise ValidationError(
                        u"Le suppléant doit appartenir au service %s : seuls "
                        u"les utilisateurs affiliés à ce service peuvent "
                        u"remplacer son Chef DSS."
                        % (rec.service_id.name or u"")
                    )
            else:
                if not rec.titulaire_id.has_group(
                    "dss_v2.group_dss_chef_magasin"
                ):
                    raise ValidationError(
                        u"Le titulaire d'une délégation de Chef Magasin doit "
                        u"appartenir au groupe DSS / Chef Magasin."
                    )
                if not rec.suppleant_id.has_group(
                    "dss_v2.group_dss_chef_magasin"
                ):
                    raise ValidationError(
                        u"Le suppléant d'un Chef Magasin doit appartenir au "
                        u"groupe DSS / Chef Magasin, sinon il ne peut pas "
                        u"ouvrir la demande."
                    )
                # Spécification, décision 11 : jamais le magasinier habituel.
                if rec.suppleant_id.has_group("dss_v2.group_dss_magasin"):
                    raise ValidationError(
                        u"Un magasinier ne peut pas être le suppléant du "
                        u"Chef Magasin : la validation finale doit rester "
                        u"séparée de la validation du stock."
                    )

    # ------------------------------------------------------------------
    # DÉCLARATION : LE TITULAIRE OU UN ADMINISTRATEUR
    # ------------------------------------------------------------------
    @api.model
    def _check_declaration_right(self, titulaire_id):
        """Refuse une déclaration faite pour le compte d'un autre titulaire."""
        if self.env.uid == SUPERUSER_ID:
            return
        if self.env.user.has_group("base.group_system"):
            return
        if not titulaire_id or titulaire_id != self.env.uid:
            raise AccessError(
                u"Seul le titulaire concerné ou un administrateur peut "
                u"déclarer une absence et désigner un suppléant."
            )

    @api.model
    def create(self, vals):
        # Règle 2 : hors administration, le titulaire est TOUJOURS l'auteur
        # et le rôle/service sont déduits de son affectation réelle, même si
        # un client RPC tente de fournir d'autres valeurs.
        if not self._dss_is_admin():
            vals["titulaire_id"] = self.env.user.id
            role, service = self._dss_role_service_for(self.env.user)
            if role:
                vals["role"] = role
                vals["service_id"] = service.id if service else False
        self._check_declaration_right(vals.get("titulaire_id"))
        record = super(DssDelegation, self).create(vals)
        self._dss_sync_suppleance_services(record.mapped("service_id"))
        return record

    @api.multi
    def write(self, vals):
        if "titulaire_id" in vals:
            self._check_declaration_right(vals["titulaire_id"])
        else:
            for rec in self:
                self._check_declaration_right(rec.titulaire_id.id)
        # Les deux extrémités doivent être resynchronisées : un changement de
        # service ou de suppléant doit mettre à jour les deux services.
        services = self.mapped("service_id")
        result = super(DssDelegation, self).write(vals)
        services |= self.mapped("service_id")
        self._dss_sync_suppleance_services(services)
        return result

    @api.multi
    def unlink(self):
        for rec in self:
            self._check_declaration_right(rec.titulaire_id.id)
        services = self.mapped("service_id")
        result = super(DssDelegation, self).unlink()
        self._dss_sync_suppleance_services(services)
        return result

    # ------------------------------------------------------------------
    # SYNCHRONISATION DE LA VISIBILITÉ (voir models/res_users.py)
    # ------------------------------------------------------------------
    @api.model
    def _dss_sync_suppleance_services(self, services):
        """Recalcule les suppléants actifs des services concernés.

        dss.service.dss_suppleants_ids porte la visibilité : la règle
        d'enregistrement traverse ce Many2many, donc Odoo la traduit en SQL.
        C'est indispensable : un domaine qui lirait un attribut Python de
        l'utilisateur (`user.mon_champ`) est mal évalué et mis en cache, ce qui
        rendait le suppléant invisible.

        Le champ est stocké et resynchronisé à chaque changement de délégation,
        plus une fois par jour par la tâche planifiée pour les expirations.
        """
        if not services:
            return
        now = fields.Datetime.now()
        for service in services:
            delegations = self.sudo().search([
                ("role", "=", "chef_service"),
                ("service_id", "=", service.id),
                ("active", "=", True),
                ("date_debut", "<=", now),
                ("date_fin", ">=", now),
            ])
            # sudo() : la visibilité est calculée pour d'autres utilisateurs
            # que l'auteur de la modification (administrateur, par exemple).
            service.sudo().write({
                "dss_suppleants_ids": [
                    (6, 0, delegations.mapped("suppleant_id").ids)
                ],
            })
        self.env["ir.rule"].clear_caches()

    @api.model
    def _dss_cron_sync_suppleances(self):
        """Retire la visibilité des délégations devenues expirées.

        Le droit d'agir, lui, est refusé immédiatement par _dss_role_actor() :
        cette tâche ne concerne que la liste des demandes visibles.
        """
        services = self.env["dss.service"].sudo().search([])
        self._dss_sync_suppleance_services(services)
        return len(services)


class DssRequestRoleActor(models.Model):
    """Fonction centrale d'identité du circuit DSS.

    Spécification, décision 11 : « Contrôle SERVEUR via UNE fonction centrale
    utilisée par valider, rejeter, renvoyer, retourner. » C'est exactement le
    rôle de _dss_role_actor() ci-dessous : les actions du circuit l'appelleront
    au lieu de tester elles-mêmes les groupes et les utilisateurs.
    """

    _inherit = "dss.request"

    _DSS_ROLES = ("chef_service", "chef_magasin")

    @api.multi
    def _dss_role_actor(self, role, user=None, check_separation=True):
        """Retourne (utilisateur qui agit, titulaire remplacé ou False).

        Contrôles effectués, dans cet ordre :
          1. rôle connu ;
          2. identité : titulaire assigné, ou suppléant DÉSIGNÉ par une
             délégation active (début/fin comprises) ;
          3. groupe requis par le rôle (l'ACL en dépend) ;
          4. séparation des tâches (décision 7) : personne ne valide sa propre
             demande, même en suppléance ; le validateur final n'est pas le
             magasinier qui a validé la sortie ; une même personne ne valide
             pas deux étapes.

        Lève AccessError si l'utilisateur ne peut pas agir à cette étape.
        Le second élément du couple permet d'écrire la traçabilité
        « validé par X à la place de Y » sans recalculer la délégation.
        """
        self.ensure_one()
        user = user or self.env.user
        if role not in self._DSS_ROLES:
            raise ValidationError(u"Rôle DSS inconnu : %s." % role)
        # Le superutilisateur garde l'accès complet (maintenance et tests),
        # comme dans tous les garde-fous du module.
        if self.env.uid == SUPERUSER_ID:
            return (user, False)

        Delegation = self.env["dss.delegation"]
        # sudo() : ce contrôle doit dépendre de l'identité, pas de la
        # visibilité de l'appelant sur l'enregistrement. Un suppléant dont la
        # règle d'enregistrement n'a pas encore été recalculée doit pouvoir
        # obtenir une réponse claire (autorisé / refusé), pas un AccessError
        # de lecture.
        service = self.sudo().service_demandeur_id

        if role == "chef_service":
            titulaire = service.dss_chef_id if service else False
            if (
                not titulaire
                or not titulaire.active
                or not titulaire.has_group("dss_v2.group_dss_chef")
            ):
                raise AccessError(
                    u"Aucun Chef DSS actif n'est assigné au service de cette "
                    u"demande : la validation est impossible."
                )
            if user == titulaire:
                pour = False
            else:
                delegation = Delegation._dss_active_delegation(
                    "chef_service",
                    user,
                    titulaire=titulaire,
                    service=service,
                )
                if not delegation:
                    raise AccessError(
                        u"Seul le Chef DSS assigné à ce service, ou son "
                        u"suppléant désigné pendant son absence, peut agir "
                        u"sur cette demande."
                    )
                pour = titulaire
        else:
            # Chef Magasin : le groupe porte l'ACL, il est donc exigé même
            # pour un suppléant (voir la contrainte du modèle de délégation).
            if not user.has_group("dss_v2.group_dss_chef_magasin"):
                raise AccessError(
                    u"Seul un utilisateur du groupe DSS / Chef Magasin peut "
                    u"effectuer la validation finale d'une demande."
                )
            delegation = Delegation._dss_active_delegation(
                "chef_magasin", user
            )
            if not delegation:
                # Un SUPPLEANT désigné n'agit que pendant sa période : la
                # délégation expirée (ou pas encore commencée) retire donc
                # immédiatement le droit d'agir. Un Chef Magasin qui n'est
                # suppléant d'aucune délégation conserve les droits de son
                # groupe : c'est un titulaire du rôle.
                substitut = Delegation.sudo().search(
                    [
                        ("role", "=", "chef_magasin"),
                        ("suppleant_id", "=", user.id),
                    ],
                    limit=1,
                )
                if substitut:
                    raise AccessError(
                        u"Votre délégation de Chef Magasin n'est pas active "
                        u"(période d'absence terminée ou pas encore "
                        u"commencée) : vous ne pouvez pas valider cette "
                        u"demande."
                    )
            # S'il existe une délégation active, l'action est tracée comme
            # faite « à la place de » son titulaire.
            pour = delegation.titulaire_id if delegation else False

        # --- Séparation des tâches (spécification, décision 7) ----------
        # Le renvoi au demandeur n'est pas une validation : il peut appeler la
        # fonction centrale sans les contrôles de séparation, qui bloqueraient
        # a tort un Chef ayant déjà signé une étape de la même demande.
        if not check_separation:
            return (user, pour)
        if self.demandeur_id and user == self.demandeur_id:
            raise AccessError(
                u"Vous ne pouvez pas valider votre propre demande DSS, y "
                u"compris en tant que suppléant."
            )
        if self.signataire_magasin_id and user == self.signataire_magasin_id:
            raise AccessError(
                u"Le validateur final doit être une autre personne que le "
                u"magasinier qui a validé la sortie : une même personne ne "
                u"valide pas deux étapes."
            )
        if self.signataire_chef_id and user == self.signataire_chef_id:
            raise AccessError(
                u"Une même personne ne valide pas deux étapes de la même "
                u"demande DSS."
            )
        if (
            role == "chef_magasin"
            and self.signataire_validation_finale_id
            and user == self.signataire_validation_finale_id
        ):
            raise AccessError(
                u"Cette demande a déjà été validée par vous à l'étape de "
                u"validation finale."
            )
        return (user, pour)

    @api.multi
    def _dss_check_titulaire_delegue(self):
        """Interdit au titulaire d'agir pendant sa propre absence.

        Le titulaire qui a une délégation active a transféré ses validations
        à son suppléant : c'est le pendant du droit accordé au suppléant. Le
        contrôle ne vise QUE le titulaire ; le suppléant est une autre
        personne (contrainte du modèle) et n'est donc jamais bloqué ici.
        """
        self.ensure_one()
        # Le superutilisateur garde l'accès complet (maintenance et tests).
        if self.env.uid == SUPERUSER_ID:
            return
        delegation = self.env[
            "dss.delegation"
        ]._dss_active_delegation_as_titulaire(self.env.user)
        if delegation and delegation.suppleant_id != self.env.user:
            raise AccessError(
                u"Vous avez délégué vos tâches à %s pendant cette période. "
                u"Seul votre suppléant peut valider cette demande."
                % (delegation.suppleant_id.name or u"votre suppléant")
            )
