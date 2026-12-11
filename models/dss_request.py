# -*- coding: utf-8 -*-

from odoo import SUPERUSER_ID, api, fields, models
from odoo.exceptions import AccessError, ValidationError
from odoo.tools import html_escape
from odoo.tools.float_utils import float_compare, float_round


class DssRequest(models.Model):
    _name = "dss.request"
    _description = "Demande de Sortie de Stock"
    _inherit = "mail.thread"

    service_demandeur_id = fields.Many2one(
        "dss.service",
        string="Service Demandeur",
        default=lambda model: model._default_service_demandeur(),
    )
    demandeur_id = fields.Many2one(
        "res.users",
        string="Demandeur",
        required=True,
        readonly=True,
        copy=False,
        default=lambda model: model.env.user,
    )
    is_current_user_chef = fields.Boolean(
        compute="_compute_is_current_user_chef",
        store=False,
    )
    # Vrai lorsque l'utilisateur courant a délégué ses tâches par une
    # délégation active : il ne doit plus voir les boutons Chef, car le
    # serveur lui refuse l'action (voir _dss_check_titulaire_delegue()).
    current_user_titulaire_absent = fields.Boolean(
        compute="_compute_current_user_titulaire_absent",
        store=False,
    )

    # La contrainte SQL protège aussi contre les doublons créés en parallèle.
    _sql_constraints = [
        (
            "dss_request_bci_unique",
            "unique(bci)",
            "Le BCI doit être unique. Une demande DSS existe déjà avec ce BCI.",
        ),
    ]

    name = fields.Char(
        string="Numero DSS",
        copy=False,
        readonly=True,
        default="/",
    )
    # Les libellés accentués sont écrits en chaînes Unicode explicites u"...".
    # Pourquoi : le module tourne sous Python 2 (Odoo 10) et ces libellés sont
    # envoyés au navigateur en JSON. Une chaîne d'octets contenant des accents
    # provoquerait une UnicodeDecodeError à la sérialisation. u"..." l'évite.
    state = fields.Selection(
        [
            ("brouillon", "Brouillon"),
            ("valide_chef", "Validation Chef"),
            ("valide_magasin", "Validation Stock"),
            # Étape ajoutée par la double validation : le magasinier a validé
            # la sortie, le Chef Magasin doit encore la valider. Cet état n'est
            # atteint que si la demande a mémorisé une double validation
            # requise (voir double_validation_requise ci-dessous).
            ("attente_validation_finale", u"Attente validation finale"),
            # Ces trois états ne sont utilisés que par le nouveau circuit
            # « Basculement client ». Les autres interventions continuent de
            # passer directement de valide_magasin à approuve.
            ("attente_retour", u"En attente de retour"),
            ("saisie_retour", u"Saisie du retour"),
            ("retour_effectue", u"Retour effectué"),
            ("approuve", u"Approuvé"),
            ("cloture", u"Clôturé"),
            ("rejete", u"Rejeté"),
        ],
        string="Statut",
        default="brouillon",
    )
    bci = fields.Char(string="BCI", required=False)
    partner_id = fields.Many2one("res.partner", string="Client")
    lieu_intervention = fields.Char(string="Lieu d intervention")
    date_intervention = fields.Date(
        string="Date d intervention",
        default=fields.Date.today,
    )
    location_id = fields.Many2one(
        "stock.location",
        string="Emplacement",
        domain=[("usage", "=", "internal")],
    )
    location_dest_id = fields.Many2one(
        "stock.location",
        string="Emplacement destination",
        domain=[("usage", "=", "internal")],
    )
    # Libellés accentués en Unicode explicite, pour la même raison que « state ».
    type_intervention = fields.Selection(
        [
            ("nouvelle_installation", "Nouvelle installation client"),
            ("basculement", "Basculement client"),
            ("depannage", u"Dépannage"),
            ("appro_distant", "Approvisionnement de stock distant"),
            ("installation_interne", "Installation interne (relais, infrastructure)"),
            ("retour_materiel", u"Retour de matériel (désinstallation)"),
        ],
        string="Type d intervention",
    )
    sens_mouvement = fields.Char(
        string="Sens du mouvement",
        compute="_compute_sens_mouvement",
        store=True,
        readonly=True,
    )
    picking_id = fields.Many2one(
        "stock.picking",
        string="Mouvement de stock Odoo",
        readonly=True,
    )
    picking_retour_cloture_id = fields.Many2one(
        "stock.picking",
        string="Mouvement de retour à la clôture",
        readonly=True,
        copy=False,
    )
    # Le Basculement possède un lien distinct pour son retour intermédiaire.
    # picking_id conserve ainsi le transfert de sortie initiale : l'ancienne
    # méthode _generer_mouvement_entree() l'écrasait avec le transfert entrant.
    picking_retour_id = fields.Many2one(
        "stock.picking",
        string="Mouvement de retour du basculement",
        readonly=True,
        copy=False,
    )
    # Identité et horodatage exigés pour la zone de signature du bon de retour.
    signataire_retour_id = fields.Many2one(
        "res.users",
        string="Retour confirmé par",
        readonly=True,
        copy=False,
    )
    date_confirmation_retour = fields.Datetime(
        string="Date de confirmation du retour",
        readonly=True,
        copy=False,
    )
    has_ecart = fields.Boolean(string="Ecart detecte", readonly=True)
    # Indique que le magasinier a confirmé le wizard de modification des
    # quantités. Il distingue une valeur zéro volontaire d'une valeur non
    # encore initialisée avant la validation Stock.
    is_qty_modified = fields.Boolean(
        string="Quantites modifiees",
        default=False,
        readonly=True,
        copy=False,
    )
    # champ de texte contenant le motif du rejet de la demande, rempli via
    # le wizard DssRejetWizard tout en bas de ce fichier
    motif_rejet = fields.Text(string="Motif de rejet")
    line_ids = fields.One2many(
        "dss.request.line",
        "request_id",
        string="Lignes",
    )
    has_duplicate_lines = fields.Boolean(
        string=u"Articles en doublon",
        compute="_compute_has_duplicate_lines",
        store=False,
    )
    # Seconde vue, en lecture seule, des memes lignes : elle alimente
    # l'onglet « Stock à la validation », affiche seulement apres la
    # validation Magasin.
    line_stock_validation_ids = fields.One2many(
        "dss.request.line",
        "request_id",
        string=u"Stock à la validation",
        readonly=True,
        copy=False,
    )
    # ------------------------------------------------------------------
    # AM-04 : STOCK INSUFFISANT, SCISSION ET RELIQUAT
    # ------------------------------------------------------------------
    # Une demande trop ambitieuse pour le stock disponible peut être scindée :
    # le reliquat est une nouvelle DSS rattachée à la demande d'origine.
    # Many2one("dss.request") : pointeur vers UNE autre DSS (relation
    # plusieurs-a-un). readonly : rempli par le code, jamais a la main.
    # copy=False : dupliquer une DSS ne recopie pas ce lien.
    # ondelete="set null" : si l'origine est supprimee, le champ est vide
    # au lieu de bloquer la suppression.
    dss_origine_id = fields.Many2one(
        "dss.request",
        string=u"DSS d'origine",
        readonly=True,
        copy=False,
        ondelete="set null",
        help=u"Renseigné sur une DSS créée pour la quantité qui manquait.",
    )
    # One2many : relation inverse. Le 2e argument est le champ Many2one
    # d'en face (dss_origine_id) : Odoo retrouve ainsi tous les reliquats.
    reliquat_ids = fields.One2many(
        "dss.request",
        "dss_origine_id",
        string="Reliquats",
        readonly=True,
    )
    is_reliquat = fields.Boolean(
        string=u"Reliquat",
        default=False,
        readonly=True,
        copy=False,
        help=u"Vrai sur une DSS créée par « Scinder la demande ».",
    )
    notifie_stock = fields.Boolean(
        string=u"Notification stock envoyée",
        default=False,
        readonly=True,
        copy=False,
        help=u"Évite de répéter au Chef de magasin l'alerte de "
             u"réapprovisionnement d'un même reliquat.",
    )
    # compute + store=False : champ calcule, jamais ecrit en base.
    # search="_search_stock_suffisant" : autorise un filtre dans la
    # recherche. Odoo appelle alors cette methode avec (operator, value)
    # pour traduire le critere, puisqu'il n'existe aucune colonne a lire.
    stock_suffisant = fields.Boolean(
        string=u"Stock disponible",
        compute="_compute_stock_suffisant",
        search="_search_stock_suffisant",
        store=False,
    )
    stock_alert = fields.Char(
        string=u"Alerte stock",
        compute="_compute_stock_alert",
        store=False,
    )
    # AM-04 : resultat ECRIT a la sauvegarde (et non plus calcule a la
    # lecture). Vrai des qu'une ligne enregistree manque de stock : c'est
    # cette valeur, et elle seule, qui affiche le bandeau et le bouton
    # « Scinder la demande ». Non modifiable a la main, non copie.
    a_scinder = fields.Boolean(
        string=u"Scission proposée",
        default=False,
        readonly=True,
        copy=False,
        help=u"Vrai si au moins une ligne enregistrée manque de stock.",
    )
    # Resume des alertes de lignes, ecrit a la sauvegarde : le bandeau
    # affiche ainsi un detail par ligne sans relire de champ calcule.
    resume_alerte = fields.Text(
        string=u"Résumé alerte stock",
        readonly=True,
        copy=False,
    )
    signataire_demandeur_id = fields.Many2one(
        "res.users",
        string="Soumis par",
        readonly=True,
        copy=False,
    )
    date_soumission = fields.Datetime(
        string="Date de soumission",
        readonly=True,
        copy=False,
    )
    signataire_chef_id = fields.Many2one(
        "res.users",
        string="Valide par Chef",
        readonly=True,
    )
    date_validation_chef = fields.Datetime(
        string="Date validation Chef",
        readonly=True,
    )
    # Titulaire remplace lorsque la validation Chef a ete faite par son
    # suppleant : permet la mention « Valide par X a la place de Y » du PDF.
    validation_chef_pour_id = fields.Many2one(
        "res.users",
        string=u"Validation Chef à la place de",
        readonly=True,
        copy=False,
    )
    # Vrai lorsque l'utilisateur courant est a la fois le demandeur et le
    # Chef du service : seul cas ou l'auto-validation est proposee.
    can_auto_valider_chef = fields.Boolean(
        compute="_compute_can_auto_valider_chef",
        store=False,
    )
    signataire_magasin_id = fields.Many2one(
        "res.users",
        string="Valide par Stock",
        readonly=True,
    )
    date_validation_magasin = fields.Datetime(
        string="Date validation Stock",
        readonly=True,
    )
    # Instantane du stock pris au moment de la validation Magasin, AVANT le
    # mouvement de sortie. Renseigne une seule fois : a partir de cet instant,
    # la fiche n'est plus comparee au stock actuel (deja consomme par elle).
    date_stock_fige = fields.Datetime(
        string=u"Date de figeage du stock",
        readonly=True,
        copy=False,
    )

    # ------------------------------------------------------------------
    # DOUBLE VALIDATION (validation finale par le Chef Magasin)
    # ------------------------------------------------------------------
    # La validation du magasinier reste portée par signataire_magasin_id et
    # date_validation_magasin ci-dessus : aucun champ « magasin validé par"
    # / date » n'a donc été dupliqué.
    #
    # double_validation_requise est MÉMORISÉ au moment de la validation du
    # magasinier (spécification, décision 8) : après cette étape, la demande ne
    # dépend plus de l'emplacement, qui n'est de toute façon plus modifiable.
    double_validation_requise = fields.Boolean(
        string=u"Double validation requise",
        default=False,
        readonly=True,
        copy=False,
        help=u"Mémorisé à la validation du magasinier : vrai si l'emplacement "
             u"choisi exigeait une validation finale.",
    )
    signataire_validation_finale_id = fields.Many2one(
        "res.users",
        string=u"Validé par Chef Magasin",
        readonly=True,
        copy=False,
    )
    date_validation_finale = fields.Datetime(
        string=u"Date validation finale",
        readonly=True,
        copy=False,
    )
    # Renseigné seulement quand le validateur final agit en suppléance :
    # « validé par X à la place de Y » (spécification, décision 11).
    validation_finale_pour_id = fields.Many2one(
        "res.users",
        string=u"Validation finale à la place de",
        readonly=True,
        copy=False,
    )
    # Indicateur « retournée par la validation finale » (décision 9) et son
    # compteur, remis à zéro dès que le magasinier revalide (décision 10).
    retourne_par_validation_finale = fields.Boolean(
        string=u"Retournée par la validation finale",
        default=False,
        readonly=True,
        copy=False,
    )
    nombre_retours_validation_finale = fields.Integer(
        string=u"Nombre de retours validation finale",
        default=0,
        readonly=True,
        copy=False,
    )
    motif_retour_validation_finale = fields.Text(
        string=u"Motif du retour validation finale",
        readonly=True,
        copy=False,
    )
    # Indicateur « auto-validée » du chef qui soumet sa propre demande
    # (spécification, décision 12).
    auto_validee_chef = fields.Boolean(
        string=u"Validée par le chef demandeur",
        default=False,
        readonly=True,
        copy=False,
    )

    @api.model
    def _default_service_demandeur(self):
        """Retourne le service actif de l'utilisateur lorsqu'il en a un."""
        return self._dss_service_for_user(self.env.user).id or False

    @api.model
    def _dss_service_for_user(self, user):
        """Résout le service DSS d'un utilisateur, par son rôle.

        L'affiliation explicite (`dss_demandeurs_ids`) prime ; à défaut, le
        service dont l'utilisateur est le Chef DSS est retenu. Un Chef est en
        effet un demandeur légitime, et sans ce repli ses demandes naissaient
        orphelines (service vide), donc non soumettables.
        """
        Service = self.env["dss.service"].sudo()
        service = Service.search(
            [
                ("active", "=", True),
                ("dss_demandeurs_ids", "in", user.id),
            ],
            order="id",
            limit=1,
        )
        if not service:
            service = Service.search(
                [
                    ("active", "=", True),
                    ("dss_chef_id", "=", user.id),
                ],
                order="id",
                limit=1,
            )
        return service

    @api.depends("service_demandeur_id.dss_chef_id")
    def _compute_is_current_user_chef(self):
        """Indique si l'utilisateur courant peut valider l'étape Chef.

        C'est le Chef DSS assigné au service, ou son suppléant désigné par une
        délégation ACTIVE (date du jour comprise entre début et fin). La
        délégation est relue à chaque calcul : le bouton de validation
        disparaît dès que la délégation expire, sans attendre la tâche
        planifiée.
        """
        user = self.env.user
        Delegation = self.env["dss.delegation"]
        for rec in self:
            chef_user = (
                rec.service_demandeur_id.dss_chef_id
                if rec.service_demandeur_id
                else False
            )
            if (
                not chef_user
                or not chef_user.active
                or not chef_user.has_group("dss_v2.group_dss_chef")
            ):
                rec.is_current_user_chef = False
                continue
            if chef_user == user:
                rec.is_current_user_chef = True
                continue
            delegation = Delegation.sudo()._dss_active_delegation(
                "chef_service",
                user,
                titulaire=chef_user,
                service=rec.service_demandeur_id,
            )
            rec.is_current_user_chef = bool(delegation)

    @api.depends("demandeur_id", "service_demandeur_id.dss_chef_id")
    def _compute_can_auto_valider_chef(self):
        """Indique si le bouton d'auto-validation doit etre propose.

        Trois conditions : l'utilisateur courant est le demandeur, il est le
        Chef DSS assigne a son service, et il n'a pas delegue ses taches. Le
        serveur revérifie tout dans action_auto_valider_chef().
        """
        user = self.env.user
        Delegation = self.env["dss.delegation"]
        for rec in self:
            chef_user = (
                rec.service_demandeur_id.dss_chef_id
                if rec.service_demandeur_id
                else False
            )
            if (
                not chef_user
                or not chef_user.active
                or not chef_user.has_group("dss_v2.group_dss_chef")
                or chef_user != user
                or rec.demandeur_id != user
            ):
                rec.can_auto_valider_chef = False
                continue
            delegation = Delegation.sudo()._dss_active_delegation_as_titulaire(
                user
            )
            rec.can_auto_valider_chef = not bool(delegation)

    @api.depends()
    def _compute_current_user_titulaire_absent(self):
        """Indique si l'utilisateur courant est en délégation active.

        Le calcul est refait à chaque lecture (champ non stocké) : dès que la
        période se termine, les boutons Chef réapparaissent sans attendre une
        quelconque synchronisation.
        """
        Delegation = self.env["dss.delegation"]
        delegation = Delegation.sudo()._dss_active_delegation_as_titulaire(
            self.env.user
        )
        valeur = bool(delegation)
        for rec in self:
            rec.current_user_titulaire_absent = valeur

    @api.depends("type_intervention")
    def _compute_sens_mouvement(self):
        mapping = {
            "nouvelle_installation": "Sortie",
            "basculement": "Sortie + Entree",
            "depannage": "Sortie + Entree",
            "appro_distant": "Transfert",
            "installation_interne": "Sortie",
            "retour_materiel": "Entree",
        }
        for rec in self:
            rec.sens_mouvement = mapping.get(rec.type_intervention, "")

    @api.depends("line_ids.dss_doublon")
    def _compute_has_duplicate_lines(self):
        for rec in self:
            rec.has_duplicate_lines = any(
                rec.line_ids.mapped("dss_doublon")
            )

    @api.onchange("line_ids")
    def _onchange_line_ids_duplicates(self):
        self._compute_has_duplicate_lines()

    @api.onchange("type_intervention")
    def _onchange_type_intervention_lines(self):
        for line in self.line_ids:
            line.qty_demandee_readonly = self.type_intervention == "retour_materiel"

    def _closure_uses_complement_quantities(self):
        """Indique si la clôture calcule une quantité à partir de l'autre.

        C'est le cas des interventions dont le retour se décide uniquement à
        la clôture, après l'intervention sur site :
            - nouvelle installation et installation interne (sens Sortie) ;
            - approvisionnement distant (sens Transfert) ;
            - dépannage, dont l'entrée est enregistrée à la clôture.

        `basculement`, de même sens que le dépannage, conserve pour l'instant
        sa saisie manuelle et n'est donc pas inclus ici.
        """
        self.ensure_one()
        return (
            self.sens_mouvement in ("Sortie", "Transfert")
            or self.type_intervention == "depannage"
        )

    @api.onchange("location_id")
    def _onchange_location_id_qty_standard(self):
        for line in self.line_ids:
            line._compute_qty_standard()

    @api.onchange("location_id")
    def _onchange_location_id_lot_id(self):
        """Vide les lots absents du nouvel emplacement source."""
        for line in self.line_ids:
            if line.lot_id and not line._dss_lot_est_disponible(line.lot_id):
                line.lot_id = False

    # ------------------------------------------------------------------
    # AM-04 : ALERTE STOCK INSUFFISANT ET SUIVI DU RELIQUAT
    # ------------------------------------------------------------------
    @api.model
    def _dss_format_quantite(self, qty):
        """Formate une quantité sans décimale inutile (64.0 -> « 64 »)."""
        # qty or 0.0 : si qty vaut None ou False, on prend 0.
        # float_round arrondit a 2 decimales, comme les quantites Odoo.
        valeur = float_round(qty or 0.0, precision_digits=2)
        # int(valeur) donne la partie entiere : si les deux sont egales,
        # le nombre est entier, on l'affiche sans « .0 » grace a %d.
        # Sinon, %s affiche la valeur telle quelle.
        if valeur == int(valeur):
            return u"%d" % int(valeur)
        return u"%s" % valeur

    # Sens de mouvement qui retirent reellement du stock : source unique de
    # verite, partagee par _dss_sortie_consomme_stock() et par le filtre SQL
    # de stock_suffisant.
    _DSS_SENS_QUI_CONSOMMENT = ("Sortie", "Transfert", "Sortie + Entree")
    # Etats ou la demande n'a pas encore retire son stock : son besoin est
    # donc encore present dans les quants de l'emplacement source.
    _DSS_STATES_SANS_SORTIE = ("brouillon", "valide_chef", "valide_magasin")
    # Derniere rupture de stock notifiee au magasin, sous la forme
    # « article:manque|article:manque », triee. Remise a vide des que le
    # manque disparait : une nouvelle rupture identique est alors un nouvel
    # evenement, tandis qu'une resauvegarde sans changement ne renvoie rien.
    rupture_signature = fields.Char(
        string="Signature de la rupture notifiée",
        readonly=True,
        copy=False,
    )
    # Etats ou une rupture de stock ne demande plus rien au magasin : un
    # brouillon n'est pas encore soumis, une demande cloturee ou rejetee n'a
    # plus de sortie a preparer. Ailleurs, le manque est signale par courriel
    # (voir _dss_notify_rupture_stock()).
    _DSS_STATES_SANS_ALERTE_RUPTURE = ("brouillon", "cloture", "rejete")
    # Etats atteints a partir de la validation Magasin : le stock a deja ete
    # fige par action_valider_magasin(). Une demande dans ces etats ne doit
    # plus etre comparee au stock actuel.
    _DSS_STATES_APRES_VALIDATION_MAGASIN = (
        "attente_validation_finale",
        "attente_retour",
        "saisie_retour",
        "retour_effectue",
        "approuve",
        "cloture",
    )

    def _dss_stock_fige(self):
        """Vrai si le stock de cette demande est fige par la validation Magasin.

        La date couvre l'instant entre le figeage et le changement d'etat :
        les ecritures de cette courte periode ne doivent pas recalculer les
        alertes. L'etat couvre les DSS validees avant l'ajout de la date.
        """
        self.ensure_one()
        return bool(
            self.date_stock_fige
            or self.state in self._DSS_STATES_APRES_VALIDATION_MAGASIN
        )

    def _dss_qty_attendue_origine(self):
        """Quantite que les DSS d'origine doivent encore sortir, par article.

        Un reliquat ne peut pas compter le stock deja promis a la demande
        dont il provient : tant que celle-ci n'a pas valide sa sortie, les
        quants de l'emplacement contiennent encore la quantite qu'elle va
        consommer. Sans cette deduction, le reliquat affichait « 0 manquant »
        alors qu'il EST la quantite manquante, et sa validation Stock pouvait
        passer avec le stock de l'origine.

        Toute la chaine est remontee (un reliquat de reliquat additionne les
        besoins de ses ancetres) et s'arrete des qu'un ancetre a sorti son
        stock, change d'emplacement ou quitte le circuit.

        Retourne un dictionnaire {id article: quantite} ; vide (aucune
        reservation) pour une demande ordinaire.
        """
        self.ensure_one()
        if not self.is_reliquat:
            return {}
        attendues = {}
        origine = self.dss_origine_id
        visites = set()
        while origine and origine.id not in visites:
            visites.add(origine.id)
            if (
                origine.location_id != self.location_id
                or not origine._dss_sortie_consomme_stock()
                or origine.state not in self._DSS_STATES_SANS_SORTIE
            ):
                break
            for line in origine.line_ids:
                if not line.product_id:
                    continue
                attendues[line.product_id.id] = (
                    attendues.get(line.product_id.id, 0.0)
                    + line.qty_demandee
                )
            origine = origine.dss_origine_id
        return attendues

    def _dss_lignes_en_manque(self):
        """Lignes dont la quantité demandée dépasse le stock disponible."""
        self.ensure_one()
        # filtered(lambda ...) : garde les lignes ou la condition est vraie
        # et renvoie un recordset (pas une simple liste Python).
        return self.line_ids.filtered(
            lambda line: float_compare(
                line.qty_manquante, 0.0, precision_digits=2
            ) > 0
        )

    @api.depends(
        "line_ids.qty_dispo",
        "line_ids.qty_demandee",
        "line_ids.product_id",
        "location_id",
        "state",
        "date_stock_fige",
    )
    def _compute_stock_suffisant(self):
        """Vrai si chaque ligne dispose de sa quantité demandée.

        Les quants sont agrégés en UNE requête pour tout le recordset :
        afficher la liste des DSS ne déclenche donc pas une requête par
        ligne. La lecture est sudo() : la disponibilité est une donnée
        d'affichage déjà présente sur la fiche, et un demandeur sans droits
        Inventory ne doit pas provoquer d'AccessError en ouvrant la liste.

        Une demande SANS AUCUNE ligne vaut False : il n'y a rien à servir,
        donc rien de « disponible » à confirmer.
        """
        # mapped("line_ids") : rassemble les lignes de TOUTES les demandes
        # du recordset en une seule collection, pour un seul read_group.
        # .ids transforme une collection d'enregistrements en liste d'ids.
        Quant = self.env["stock.quant"].sudo()
        lignes = self.mapped("line_ids")
        locations = lignes.mapped("request_id.location_id").ids
        products = lignes.mapped("product_id").ids
        # Dictionnaire Python : cle = (id emplacement, id article).
        disponible = {}
        if locations and products:
            # read_group(domaine, champs a lire, champs de groupe).
            # Odoo 10 (contrairement aux versions recentes) exige que les
            # champs de groupe figurent AUSSI dans la liste des champs a
            # lire, sinon il leve : « Fields in 'groupby' must appear in the
            # list of fields to read ». D'ou location_id et product_id ici.
            # lazy=False : renvoie un dictionnaire par groupe, et non un
            # resultat imbrique. Un Many2one y apparait comme (id, nom).
            groupes = Quant.read_group(
                [
                    ("location_id", "in", locations),
                    ("product_id", "in", products),
                ],
                ["qty", "location_id", "product_id"],
                ["location_id", "product_id"],
                lazy=False,
            )
            for groupe in groupes:
                # groupe["location_id"] vaut (id, nom) : [0] prend l'id.
                disponible[
                    (groupe["location_id"][0], groupe["product_id"][0])
                ] = groupe["qty"]
        # Lignes a numero de serie : le stock total de l'article ne prouve
        # rien. On relit en UNE requete les quants LIBRES de ces lots ; une
        # ligne vaut alors 1 si son numero est present, sinon 0. Un numero
        # reserve par un autre mouvement est donc traite comme absent,
        # exactement comme a la validation Stock.
        lots = lignes.mapped("lot_id").ids
        disponible_lots = set()
        if locations and lots:
            groupes_lots = Quant.read_group(
                [
                    ("location_id", "in", locations),
                    ("lot_id", "in", lots),
                    ("qty", ">", 0),
                    ("reservation_id", "=", False),
                ],
                ["qty", "location_id", "lot_id"],
                ["location_id", "lot_id"],
                lazy=False,
            )
            disponible_lots = set(
                (groupe["location_id"][0], groupe["lot_id"][0])
                for groupe in groupes_lots
                if float_compare(
                    groupe.get("qty") or 0.0, 0.0, precision_digits=2
                ) > 0
            )
        for rec in self:
            # Stock fige : aucune comparaison au stock actuel. La demande a
            # deja servi (ou attend la validation finale) : elle n'est plus
            # « en manque » et la decoration verte de la liste est limitee
            # aux etats d'attente dans la vue.
            if rec._dss_stock_fige():
                rec.stock_suffisant = True
                continue
            # Une DSS sans ligne n'a rien a servir : elle est consideree
            # comme « stock insuffisant » (False). Cela evite aussi le piege
            # de all([]) qui vaut True sur une liste vide.
            if not rec.line_ids:
                rec.stock_suffisant = False
                continue
            # AM-04 : sur un reliquat, le stock encore promis a la DSS
            # d'origine ne compte pas pour lui. Meme regle que
            # _dss_qty_attendue_origine() et que le filtre SQL.
            reserve = rec._dss_qty_attendue_origine()
            # all(...) : vrai seulement si la condition est vraie pour
            # toutes les lignes. .get(cle, 0.0) : 0.0 par defaut si
            # l'article n'a aucun quant.
            # Meme regle que qty_dispo : le numero de serie s'il est
            # renseigne (1 ou 0, sans reserve de reliquat), sinon le stock
            # total de l'article diminue de la reserve du reliquat.
            def dispo_ligne(line):
                if line.lot_id:
                    return (
                        1.0
                        if (rec.location_id.id, line.lot_id.id)
                        in disponible_lots
                        else 0.0
                    )
                return disponible.get(
                    (rec.location_id.id, line.product_id.id), 0.0
                ) - reserve.get(line.product_id.id, 0.0)

            rec.stock_suffisant = all(
                float_compare(
                    dispo_ligne(line), line.qty_demandee, precision_digits=2
                )
                >= 0
                for line in rec.line_ids
            )

    @api.model
    def _search_stock_suffisant(self, operator, value):
        """Filtre « Stock disponible », calculé en une seule requête SQL.

        POURQUOI PAS UN PARCOURS PYTHON
        Un search([]) suivi d'une lecture des quants ligne par ligne chargeait
        toutes les DSS de la base et déclenchait une requête par ligne (N+1).
        Il exposait aussi un demandeur sans droits Inventory à une AccessError
        sur stock.quant, puisque la lecture passait par l'ORM.

        APPROCHE RETENUE
        Le stock est agrégé une seule fois par couple (emplacement, article),
        et uniquement pour les emplacements réellement utilisés par une DSS.
        Une sous-requête EXISTS compare ensuite chaque ligne à son stock ; la
        requête renvoie directement les identifiants demandés, sans jamais
        charger un enregistrement. Le SQL ne passe pas par les ACL : aucun
        AccessError possible.

        Une DSS sans ligne est exclue du filtre « = True » et incluse dans
        le filtre « = False » : la condition exige au moins une ligne, puis
        aucune ligne en manque. Ce filtre arrondit les quantités à
        2 décimales comme float_compare(precision_digits=2) du champ calculé.

        Les règles d'enregistrement ne sont pas court-circuitées : le domaine
        renvoyé est combiné par search() avec celui de l'appelant et avec les
        ir.rule, qui écartent les DSS non visibles.
        """
        # @api.model : methode du modele, appelee sans enregistrement precis.
        # Odoo impose la signature (operator, value) : l'operateur du
        # domaine (=, !=, ...) et la valeur cherchee.
        if operator not in ("=", "!="):
            raise ValidationError(
                u"Opérateur non supporté pour le filtre de stock disponible."
            )
        # bool(value) : True pour une recherche « = True ».
        # Pour « != », on inverse : on cherche les DSS non suffisantes.
        suffisant = bool(value) if operator == "=" else not bool(value)
        # _table donne le nom SQL de la table du modele (dss_request).
        request_table = self._table
        line_table = self.env["dss.request.line"]._table
        quant_table = self.env["stock.quant"]._table
        # Sous-requete commune « au moins une ligne de la DSS manque de
        # stock », ecrite une seule fois puis reutilisee dans les deux
        # conditions ci-dessous.
        # ROUND(...::numeric, 2) : les colonnes Float d'Odoo 10 sont des
        # double precision, sur lesquelles ROUND(champ, 2) n'existe pas en
        # PostgreSQL ; le cast ::numeric le rend possible. Cet arrondi a
        # 2 decimales reproduit float_compare(precision_digits=2) utilise
        # par _compute_stock_suffisant : le champ calcule et le filtre de
        # recherche donnent donc exactement le meme resultat.
        # LEFT JOIN : associe la ligne a son stock ; NULL si aucun quant.
        # COALESCE(x, 0) remplace alors NULL par 0.
        # Attention : AUCUN commentaire SQL (--) ne doit rester dans cette
        # chaine. Elle est injectee dans la requete finale par .format(), et
        # un -- place apres un placeholder commenterait tout le reste de la
        # ligne generee. Les explications sont donc en commentaires Python.
        # Meme regle que _dss_qty_attendue_origine() : le stock deja promis
        # aux DSS d'origine (toute la chaine) est retire avant comparaison.
        # Les listes viennent des constantes du modele, donc le filtre et le
        # champ calcule ne peuvent pas diverger.
        sens_sql = ", ".join(
            "'%s'" % valeur for valeur in self._DSS_SENS_QUI_CONSOMMENT
        )
        etats_sql = ", ".join(
            "'%s'" % valeur for valeur in self._DSS_STATES_SANS_SORTIE
        )
        # Demandes dont le stock est fige : hors du filtre, qui ne concerne
        # que les demandes encore en attente de stock.
        non_fige = "r.state NOT IN (%s)" % ", ".join(
            "'%s'" % valeur
            for valeur in self._DSS_STATES_APRES_VALIDATION_MAGASIN
        )
        # Une ligne a numero de serie manque quand son quant libre n'existe
        # pas (ou quand elle demande plus d'une unite). Le stock total de
        # l'article et la reserve du reliquat ne la concernent pas : c'est
        # la meme regle que _dss_disponibilites_lignes() et que le champ
        # calcule. Les autres lignes gardent la comparaison au stock total.
        manque = """
                   SELECT 1
                     FROM {line} l
                LEFT JOIN quant_dispo qd
                       ON qd.location_id = r.location_id
                      AND qd.product_id = l.product_id
                LEFT JOIN reserve rs
                       ON rs.reliquat_id = r.id
                      AND rs.product_id = l.product_id
                    WHERE l.request_id = r.id
                      AND (
                           (l.lot_id IS NOT NULL
                            AND (ROUND(COALESCE(l.qty_demandee, 0)::numeric, 2) > 1
                                 OR NOT EXISTS (
                                     SELECT 1
                                       FROM {quant} ql
                                      WHERE ql.location_id = r.location_id
                                        AND ql.lot_id = l.lot_id
                                        AND ql.qty > 0
                                        AND ql.reservation_id IS NULL)))
                           OR
                           (l.lot_id IS NULL
                            AND ROUND(COALESCE(qd.qty, 0)::numeric, 2)
                              - ROUND(COALESCE(rs.qty, 0)::numeric, 2)
                              < ROUND(COALESCE(l.qty_demandee, 0)::numeric, 2))
                      )""".format(
            line=line_table, quant=quant_table
        )
        # EXISTS sur les lignes : une DSS sans aucune ligne n'est PAS
        # « suffisante ». Les deux branches sont l'exacte negation l'une de
        # l'autre, comme dans _compute_stock_suffisant.
        if suffisant:
            filtre = (
                "{non_fige}"
                " AND EXISTS (SELECT 1 FROM {line} lx WHERE lx.request_id = r.id)"
                " AND NOT EXISTS ({manque})"
            )
        else:
            filtre = (
                "{non_fige}"
                " AND (NOT EXISTS (SELECT 1 FROM {line} lx"
                " WHERE lx.request_id = r.id)"
                " OR EXISTS ({manque}))"
            )
        # Les placeholders de la condition sont remplaces maintenant :
        # la sous-requete « manque » est deja formatee juste au-dessus.
        filtre = filtre.format(
            non_fige=non_fige, line=line_table, manque=manque
        )
        # Cr.execute : execute du SQL brut. Les {noms} sont remplaces par
        # .format(...) avec des NOMS DE TABLES, jamais des valeurs saisies
        # par l'utilisateur : aucun risque d'injection ici.
        # Contenu de la requete :
        #   - WITH ... AS (...) : « CTE », une sous-table temporaire nommee
        #     quant_dispo, calculee une seule fois ;
        #   - SUM(q.qty) : stock total par emplacement + article, limite aux
        #     emplacements reellement utilises par une DSS ;
        #   - {filtre} : la condition complete (presence de lignes puis
        #     comparaison du stock), deja construite en Python au-dessus.
        # Aucun commentaire SQL (--) ici : {filtre} est multi-lignes, un --
        # ne commenterait que la premiere ligne du filtre injecte et le reste
        # deviendrait du SQL invalide.
        self.env.cr.execute(
            """
            WITH RECURSIVE quant_dispo AS (
                SELECT q.location_id, q.product_id, SUM(q.qty) AS qty
                  FROM {quant} q
                 WHERE q.location_id IN (
                       SELECT DISTINCT r.location_id
                         FROM {request} r
                        WHERE r.location_id IS NOT NULL)
              GROUP BY q.location_id, q.product_id
            ),
            arbre AS (
                SELECT r.id AS reliquat_id, r.dss_origine_id AS origine_id,
                       1 AS niveau
                  FROM {request} r
                 WHERE r.dss_origine_id IS NOT NULL
                UNION ALL
                SELECT a.reliquat_id, o.dss_origine_id, a.niveau + 1
                  FROM arbre a
                  JOIN {request} o ON o.id = a.origine_id
                 WHERE o.dss_origine_id IS NOT NULL
                   AND a.niveau < 20
            ),
            reserve AS (
                SELECT a.reliquat_id, ol.product_id, SUM(ol.qty_demandee) AS qty
                  FROM arbre a
                  JOIN {request} o ON o.id = a.origine_id
                  JOIN {request} rr ON rr.id = a.reliquat_id
                  JOIN {line} ol ON ol.request_id = o.id
                 WHERE o.location_id = rr.location_id
                   AND o.sens_mouvement IN ({sens})
                   AND o.state IN ({etats})
              GROUP BY a.reliquat_id, ol.product_id
            )
            SELECT r.id
              FROM {request} r
             WHERE {filtre}
            """.format(
                quant=quant_table,
                request=request_table,
                line=line_table,
                filtre=filtre,
                sens=sens_sql,
                etats=etats_sql,
            )
        )
        # fetchall() : liste de tuples ; row[0] est l'id de la demande.
        ids = [row[0] for row in self.env.cr.fetchall()]
        # Domaine renvoye : « id dans cette liste ». C'est search() qui le
        # combine ensuite avec les droits et les ir.rule de l'utilisateur.
        return [("id", "in", ids)]

    @api.depends(
        "line_ids.stock_alert",
        "line_ids.qty_demandee",
        "line_ids.qty_dispo",
        "location_id",
    )
    def _compute_stock_alert(self):
        """Regroupe les alertes de lignes pour le bandeau du formulaire."""
        for rec in self:
            # Liste en comprehension : on ne garde que les alertes non vides.
            # " | ".join(...) colle les messages avec un separateur lisible.
            messages = [line.stock_alert for line in rec.line_ids if line.stock_alert]
            rec.stock_alert = u" | ".join(messages) if messages else False

    def _rafraichir_alerte_stock(self):
        """Ecrit le resultat du controle de stock APRES la sauvegarde.

        Appelee a la fin de create() et de write() de dss.request et de
        dss.request.line. Aucun calcul n'a lieu pendant la saisie :
        manque_enreg, alerte_enreg et a_scinder ne changent qu'ici, donc
        l'alerte, les lignes rouges et le bouton « Scinder la demande »
        n'apparaissent qu'apres l'enregistrement.

        La cle de contexte dss_alerte_stock_refresh evite la recursion : les
        write() ci-dessous repassent par dss.request.write() et
        dss.request.line.write(), qui rappelleraient cette methode.
        """
        if self.env.context.get("dss_alerte_stock_refresh"):
            return
        # Meme formateur que l'ancien champ calcule : « 64 » et non « 64.0 ».
        formateur = self.env["dss.request"]._dss_format_quantite
        for record in self:
            # La demande et ses lignes sont relues dans un environnement
            # sudo() NEUF, donc depuis la base. Un rafraichissement peut
            # suivre une suppression ou une reduction faite en sudo()
            # (action_scinder) : l'environnement appelant garde de son cote
            # son propre cache, ou la ligne supprimee serait encore
            # presente. En repartant d'une lecture SQL, aucune ecriture ne
            # peut porter sur un enregistrement qui n'existe plus.
            request = (
                self.env["dss.request"]
                .sudo()
                .search([("id", "=", record.id)], limit=1)
            )
            if not request:
                continue
            # Stock fige par la validation Magasin : ne rien recalculer ni
            # ecrire. Les champs d'alerte ont ete remis a zero a cet instant.
            if request._dss_stock_fige():
                continue
            lines = (
                self.env["dss.request.line"]
                .sudo()
                .search([("request_id", "=", request.id)])
            )
            a_scinder = False
            resumes = []
            # Articles dont le stock manque : envoyes au magasin dans le
            # courriel de rupture, apres les ecritures ci-dessous.
            ruptures = []
            # Une seule lecture groupee pour toutes les lignes, meme regle
            # que qty_dispo : numero de serie present et libre (1 ou 0), ou
            # stock total de l'article. Le calcul est relu en direct : il
            # couvre aussi le changement d'emplacement de la DSS.
            disponibles = request._dss_disponibilites_lignes(lines)
            for line in lines:
                dispo = disponibles.get(line.id, 0.0)
                manque = line.qty_demandee - dispo
                # Meme tolerance d'arrondi que _compute_qty_manquante. Sans
                # emplacement source ou sans article, aucune disponibilite
                # ne peut etre annoncee : aucun manque non plus.
                if (
                    not request.location_id
                    or not line.product_id
                    or float_compare(manque, 0.0, precision_digits=2) <= 0
                ):
                    manque = 0.0
                alerte = False
                if float_compare(manque, 0.0, precision_digits=2) > 0:
                    alerte = (
                        u"Seulement %s dispo. Veuillez créer une nouvelle DSS "
                        u"pour le reste (%s)"
                        % (formateur(dispo), formateur(manque))
                    )
                    # La scission n'est proposee que si quelque chose peut
                    # etre servi tout de suite. A disponible nul, l'origine
                    # serait vide : action_scinder() refuse, et un reliquat
                    # qui attend son reapprovisionnement ne doit pas afficher
                    # un bouton inutilisable. Exception : une ligne a numero
                    # de serie disparu part EN ENTIER dans le reliquat, meme
                    # a disponible nul, pour liberer son numero.
                    if (
                        float_compare(dispo, 0.0, precision_digits=2) > 0
                        or line.lot_id
                    ):
                        a_scinder = True
                    resumes.append(
                        u"%s : %s"
                        % (line.product_id.display_name or u"", alerte)
                    )
                    # Valeurs deja formatees : le template les affiche telles
                    # quelles, sans « 5.0 » ni arrondi flottant.
                    ruptures.append(
                        {
                            "product_id": line.product_id.id,
                            "nom": line.product_id.display_name or u"",
                            "demandee": formateur(line.qty_demandee),
                            "dispo": formateur(dispo),
                            "manque": formateur(manque),
                            "rupture": float_compare(
                                dispo, 0.0, precision_digits=2
                            ) <= 0,
                        }
                    )
                # sudo() : ecriture technique d'un champ d'affichage, sans
                # dependre des droits de l'utilisateur. Le contexte interdit
                # tout rafraichissement en cascade : cette ecriture ne
                # relance ni line.write() ni request.write().
                line.sudo().with_context(dss_alerte_stock_refresh=True).write(
                    {
                        "manque_enreg": manque,
                        "alerte_enreg": alerte,
                    }
                )
            request.with_context(dss_alerte_stock_refresh=True).write(
                {
                    "a_scinder": a_scinder,
                    # Resume lisible par le bandeau : un detail par ligne.
                    "resume_alerte": u"\n".join(resumes) if resumes else False,
                }
            )
            # Le magasin doit preparer un reapprovisionnement des qu'une
            # demande engagee manque de stock. Un brouillon est ignore : rien
            # n'est encore demande. Le courriel est dedouble par article et
            # quantite manquante, donc une simple resauvegarde ne renvoie
            # rien (voir _dss_notify_rupture_stock()).
            if (
                ruptures
                and request.state not in self._DSS_STATES_SANS_ALERTE_RUPTURE
                and request._dss_sortie_consomme_stock()
            ):
                request._dss_notify_rupture_stock(ruptures)
            elif request.rupture_signature:
                # Le manque a disparu (reapprovisionnement ou quantites
                # servies) : l'etat notifie est oublie pour qu'une future
                # rupture, meme identique, soit signalee a nouveau.
                request._dss_notify_rupture_stock([])
            # Les ecritures ci-dessus ont eu lieu dans l'environnement sudo(),
            # pas dans celui de l'utilisateur : on vide le cache appelant sur
            # ces deux champs pour que la suite de la transaction relise les
            # valeurs reelles au lieu des anciennes.
            record.invalidate_cache(
                ["a_scinder", "resume_alerte", "rupture_signature"]
            )

    @api.model
    def create(self, vals):
        """
        Surcharge de create() pour attribuer automatiquement un numéro
        à chaque nouvelle demande DSS.

        - Si 'name' est vide ou absent (égal à "/"), on récupère le
          prochain numéro de la séquence 'dss.request'.
        - Sinon, la valeur fournie dans vals est conservée telle quelle
          (en pratique, ce cas n'arrive jamais depuis l'interface,
          puisque le champ est readonly dans la vue).
        """
        vals = dict(vals)
        if "bci" in vals:
            vals["bci"] = (vals["bci"] or "").strip() or False

        # L'indicateur de double validation est MÉMORISÉ par la validation du
        # magasinier : il ne se saisit pas à la création. Le superutilisateur
        # et l'administrateur restent libres (maintenance, tests, migration).
        if self.env.uid != SUPERUSER_ID and not self.env.user.has_group(
            "base.group_system"
        ):
            vals.pop("double_validation_requise", None)

        if self.env.uid == SUPERUSER_ID:
            target_user_id = self.env.context.get("dss_user_id", self.env.uid)
            target_user = self.env["res.users"].sudo().browse(target_user_id).exists()
            if not target_user:
                raise ValidationError(
                    "L'utilisateur cible de la demande DSS est introuvable."
                )
        else:
            target_user = self.env.user

        # Le propriétaire et son service sont déterminés côté serveur.
        vals["demandeur_id"] = target_user.id
        # Le service se résout par le rôle : affiliation demandeur, sinon
        # service dont l'utilisateur est le Chef DSS. Sans ce second cas, une
        # demande créée par un Chef restait sans service et ne pouvait plus
        # être soumise.
        vals["service_demandeur_id"] = (
            self._dss_service_for_user(target_user).id or False
        )

        if vals.get("name", "/") == "/":
            vals["name"] = self.env["ir.sequence"].next_by_code("dss.request") or "/"
        # La cle de contexte evite un rafraichissement par ligne creee par le
        # champ line_ids : le controle a lieu UNE fois, demande et lignes
        # enregistrees.
        created = super(
            DssRequest, self.with_context(dss_alerte_stock_refresh=True)
        ).create(vals)
        # Le recordset renvoye par super() porte le contexte
        # dss_alerte_stock_refresh pose pour lui : sans repartir de
        # l'environnement d'origine, le rafraichissement ci-dessous (comme
        # ceux des appelants, par exemple action_scinder) trouverait la cle
        # anti-recursion et sortirait sans rien ecrire. L'alerte ne serait
        # alors jamais calculee a la creation.
        request = self.browse(created.id)
        request._rafraichir_alerte_stock()
        return request

    def _dss_set_state(self, new_state):
        """Change l'état de la demande depuis une action du workflow.

        Le champ state est volontairement protégé contre une écriture directe
        (voir write() plus bas) : un simple write({'state': ...}) ne doit pas
        permettre de sauter les validations, les signatures et les mouvements
        de stock. Cette méthode est le SEUL chemin autorisé : elle ajoute la
        clé de contexte 'dss_workflow_write' que write() reconnaît.

        with_context() crée une copie de l'environnement Odoo avec une valeur
        de contexte supplémentaire, sans modifier l'environnement d'origine.
        """
        # Une seule demande à la fois : évite d'écrire l'état sur un lot.
        self.ensure_one()
        # Le contexte est la "clé" qui autorise l'écriture du champ state.
        return self.with_context(dss_workflow_write=True).write(
            {"state": new_state}
        )

    def _check_basculement_return_readonly(self, vals):
        """Protège l'en-tête DSS pendant le nouveau retour Basculement.

        La vue est readonly, mais un appel RPC pourrait sinon modifier le
        client, l'emplacement ou le type après la sortie. Seuls les chemins
        techniques du workflow et la saisie des lignes sont autorisés.
        """
        # Le superutilisateur reste disponible pour maintenance et tests.
        if self.env.uid == SUPERUSER_ID:
            return
        protected_states = (
            "attente_retour",
            "saisie_retour",
            "retour_effectue",
            "cloture",
        )
        for request in self:
            if (
                request.type_intervention != "basculement"
                or request.state not in protected_states
            ):
                continue

            # _dss_set_state() ajoute cette clé uniquement pour les transitions
            # du workflow. Le garde-fou state existant est appliqué ensuite.
            if set(vals) == set(("state",)) and self.env.context.get(
                "dss_workflow_write"
            ):
                continue
            # Odoo peut enregistrer la date du dernier message du chatter.
            if set(vals) <= set(("message_last_post",)):
                continue
            if (
                request.state == "saisie_retour"
                and self.env.user.has_group("dss_v2.group_dss_magasin")
            ):
                # C'est le chemin utilisé par la vue de retour lors de Save.
                # Les commandes de ligne sont ensuite contrôlées une par une
                # dans dss.request.line.create()/write().
                if set(vals) <= set(("line_ids",)):
                    continue
                # Seule action_confirmer_retour() ajoute ce contexte après ses
                # contrôles de quantités et la création du picking.
                if self.env.context.get("dss_return_confirmation") and set(
                    vals
                ) <= set((
                    "picking_retour_id",
                    "signataire_retour_id",
                    "date_confirmation_retour",
                )):
                    continue
            raise AccessError(
                u"Pendant le retour d'un Basculement, la fiche principale est "
                u"en lecture seule. Seules les données de retour autorisées "
                u"peuvent être modifiées par le Magasin."
            )

    # ------------------------------------------------------------------
    # VERROU D'ÉTAT DE LA DEMANDE (faille S1)
    # Les vues rendent l'en-tête en lecture seule hors brouillon, mais un
    # appel RPC, un import ou un script pouvaient encore écrire n'importe quel
    # champ (client, emplacement, quantités de référence…). Le contrôle est
    # donc répété côté serveur, ici et dans le modèle de ligne.
    # ------------------------------------------------------------------

    def _dss_write_is_workflow(self):
        """Indique si l'écriture courante vient d'une action interne du circuit.

        `dss_workflow_write` est posé par _dss_set_state() et par
        _dss_write_workflow() ; `dss_return_confirmation` l'est par
        action_confirmer_retour(), après ses propres contrôles de rôle et de
        quantités. Ces deux clés ne sont jamais fournies par le client Web.
        """
        return bool(
            self.env.context.get("dss_workflow_write")
            or self.env.context.get("dss_return_confirmation")
        )

    def _dss_write_workflow(self, vals):
        """Écrit des champs techniques depuis une action du workflow.

        À utiliser uniquement dans les méthodes métier qui ont déjà contrôlé
        l'acteur et l'état : signatures, motif de rejet, réinitialisations.
        """
        return self.with_context(dss_workflow_write=True).write(vals)

    # ------------------------------------------------------------------
    # CHAMPS DE VALIDATION (spécification, section Sécurité)
    # Le champ state est déjà protégé par write(). Les signatures, dates et
    # indicateurs de validation le sont ici : sans ce verrou, un utilisateur
    # disposant de l'écriture ACL (Demandeur, Magasin, Chef Magasin) pouvait
    # écrire signataire_validation_finale_id = lui-même par un appel RPC.
    # ------------------------------------------------------------------
    _DSS_PROTECTED_FIELDS = (
        "double_validation_requise",
        "signataire_demandeur_id",
        "date_soumission",
        "signataire_chef_id",
        "date_validation_chef",
        "validation_chef_pour_id",
        "signataire_magasin_id",
        "date_validation_magasin",
        "signataire_validation_finale_id",
        "date_validation_finale",
        "validation_finale_pour_id",
        "retourne_par_validation_finale",
        "nombre_retours_validation_finale",
        "motif_retour_validation_finale",
        "auto_validee_chef",
        "signataire_retour_id",
        "date_confirmation_retour",
    )

    def _check_protected_validation_fields(self, vals):
        """Refuse l'écriture directe des champs de validation.

        Seuls passent : une action du circuit (contexte dss_workflow_write),
        le superutilisateur et l'administrateur système. Le contrôle couvre
        tous les états, y compris le brouillon : une demande ne doit pas
        pouvoir être créée ou modifiée avec un indicateur de validation déjà
        positionné.
        """
        if not vals:
            return
        if not (set(vals) & set(self._DSS_PROTECTED_FIELDS)):
            return
        if self.env.uid == SUPERUSER_ID:
            return
        if self.env.user.has_group("base.group_system"):
            return
        if self._dss_write_is_workflow():
            return
        raise AccessError(
            u"Les champs de validation d'une demande DSS (signatures, dates, "
            u"indicateurs) ne peuvent pas être modifiés directement. "
            u"Utilisez les boutons du circuit."
        )

    def _check_locked_state_write(self, vals):
        """Refuse toute écriture hors brouillon, sauf acteurs autorisés.

        Règles appliquées :
          - le superutilisateur reste libre (maintenance et tests) ;
          - une action du workflow écrit avec `dss_workflow_write` ;
          - les compteurs techniques du chatter (`message_*`) restent mis à
            jour automatiquement, sans donnée métier ;
          - le Magasin peut travailler à l'étape Validation Stock, ainsi que
            saisir les lignes du retour Basculement à l'étape dédiée.

        Toute autre écriture sur une demande soumise lève une AccessError.
        """
        # Le superutilisateur garde l'accès complet.
        if self.env.uid == SUPERUSER_ID:
            return
        # Un administrateur système conserve ses corrections d'affectation
        # (demandeur, service), déjà contrôlées et tracées plus bas. Le champ
        # state reste protégé par le garde-fou du workflow ci-dessus.
        if self.env.user.has_group("base.group_system"):
            return
        # Les transitions et écritures techniques du module sont déjà contrôlées.
        if self._dss_write_is_workflow():
            return
        # Odoo met à jour les compteurs du chatter sans intervention métier.
        if vals and all(key.startswith("message_") for key in vals):
            return

        is_magasinier = self.env.user.has_group("dss_v2.group_dss_magasin")
        for request in self:
            # Le brouillon est l'étape de saisie du demandeur : rien à verrouiller.
            if request.state == "brouillon":
                continue
            # Le Magasin prépare la sortie : il complète la fiche et signe.
            if is_magasinier and request.state == "valide_magasin":
                continue
            # Retour Basculement : la vue dédiée enregistre les lignes via le
            # champ line_ids. Le détail de chaque ligne est contrôlé ensuite
            # par dss.request.line.write().
            if (
                is_magasinier
                and request.state == "saisie_retour"
                and set(vals) <= set(("line_ids",))
            ):
                continue
            raise AccessError(
                u"Cette demande est verrouillée dans son état actuel : seuls "
                u"les boutons du circuit peuvent la faire évoluer. Repassez la "
                u"demande en brouillon pour corriger ses informations."
            )

    @api.multi
    def write(self, vals):
        """Réserve le service aux admins et trace les corrections après soumission."""
        vals = dict(vals)
        # Ecriture interne du rafraichissement d'alerte stock (a_scinder
        # uniquement) : elle doit passer quel que soit l'etat et ne doit pas
        # rappeler cette methode. Les verrous ci-dessous ne la concernent pas.
        if self.env.context.get("dss_alerte_stock_refresh"):
            return super(DssRequest, self).write(vals)
        # Avant toute écriture métier, verrouille l'en-tête des nouveaux
        # Basculements pendant leur retour. Les autres types ne sont pas filtrés.
        self._check_basculement_return_readonly(vals)
        # Puis les champs de validation (signatures, dates, indicateurs) :
        # eux aussi réservés aux méthodes du circuit.
        self._check_protected_validation_fields(vals)
        # Puis refuse toute modification d'une demande déjà soumise, hors
        # acteurs autorisés (verrou d'état, faille S1).
        self._check_locked_state_write(vals)
        # ------------------------------------------------------------------
        # GARDE-FOU DU WORKFLOW
        # L'état d'une demande ne se modifie que par les boutons du circuit.
        # Sans ce contrôle, un appel technique (RPC, import, script) pourrait
        # écrire state = 'cloture' et contourner toutes les étapes.
        # Exceptions acceptées :
        #   - le superutilisateur (uid = 1) : scripts d'administration et
        #     tests automatiques ;
        #   - le contexte 'dss_workflow_write', posé uniquement par
        #     _dss_set_state() ci-dessus.
        # Odoo 10 : sudo() bascule l'environnement sur l'utilisateur 1, d'où
        # le test sur self.env.uid plutôt que sur un attribut « su ».
        # ------------------------------------------------------------------
        if "state" in vals and not (
            self.env.uid == SUPERUSER_ID
            or self.env.context.get("dss_workflow_write")
        ):
            raise AccessError(
                u"L'état d'une demande ne peut pas être modifié directement. "
                u"Utilisez les boutons du circuit : Soumettre, Valider Chef, "
                u"Valider Stock, Rejeter, Renvoyer au demandeur ou Clôturer."
            )
        if "bci" in vals:
            vals["bci"] = (vals["bci"] or "").strip() or False
        is_admin = self.env.uid == SUPERUSER_ID or self.env.user.has_group(
            "base.group_system"
        )
        service_changes = []
        requester_changes = []
        if "demandeur_id" in vals:
            if not is_admin:
                raise AccessError(
                    "Seul un administrateur peut modifier le demandeur de la DSS."
                )
            new_requester = (
                self.env["res.users"].sudo().browse(vals["demandeur_id"]).exists()
                if vals["demandeur_id"]
                else self.env["res.users"]
            )
            new_requester_name = new_requester.name if new_requester else "Aucun"
            for request in self:
                if request.demandeur_id.id != vals["demandeur_id"]:
                    requester_changes.append(
                        (
                            request,
                            (
                                request.demandeur_id.name
                                if request.demandeur_id
                                else "Aucun"
                            ),
                            new_requester_name,
                        )
                    )

        if "service_demandeur_id" in vals:
            if not is_admin:
                raise AccessError(
                    "Seul un administrateur peut modifier le service demandeur."
                )

            new_service = (
                self.env["dss.service"]
                .sudo()
                .browse(vals["service_demandeur_id"])
                .exists()
                if vals["service_demandeur_id"]
                else self.env["dss.service"]
            )
            new_service_name = new_service.name if new_service else "Aucun"
            for request in self:
                if (
                    request.state != "brouillon"
                    and request.service_demandeur_id.id != vals["service_demandeur_id"]
                ):
                    old_service_name = (
                        request.service_demandeur_id.name
                        if request.service_demandeur_id
                        else "Aucun"
                    )
                    service_changes.append(
                        (request, old_service_name, new_service_name)
                    )

        result = super(
            DssRequest, self.with_context(dss_alerte_stock_refresh=True)
        ).write(vals)
        for request, old_name, new_name in service_changes:
            request.message_post(
                body=(
                    "L'administrateur a modifié le service demandeur : "
                    "%s -> %s." % (html_escape(old_name), html_escape(new_name))
                ),
                subtype="mail.mt_note",
            )
        for request, old_name, new_name in requester_changes:
            request.message_post(
                body=(
                    "L'administrateur a modifié le demandeur : %s -> %s."
                    % (html_escape(old_name), html_escape(new_name))
                ),
                subtype="mail.mt_note",
            )
        # Stock recontrole APRES l'enregistrement : seule source de
        # manque_enreg, alerte_enreg et a_scinder.
        self._rafraichir_alerte_stock()
        return result

    @api.constrains("bci")
    def _check_unique_bci(self):
        """Refuse qu'un BCI non vide soit utilisé par une autre demande DSS."""
        for rec in self:
            if not rec.bci:
                continue
            duplicate = self.search(
                [("bci", "=", rec.bci), ("id", "!=", rec.id)],
                limit=1,
            )
            if duplicate:
                raise ValidationError(
                    "Le BCI %s est déjà utilisé par une autre demande DSS." % rec.bci
                )
