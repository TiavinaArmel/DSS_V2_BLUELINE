# -*- coding: utf-8 -*-

# AM-12 : surveillance du stock par article et emplacement.
# Bloc 1 : modele, champs, contrainte et parametres systeme.
# Bloc 2 : moteur de calcul des niveaux (aucun courriel ici).

# Journalise les erreurs isolees d'un couple sans interrompre le passage.
import logging
# datetime/timedelta servent a borner la fenetre de surveillance en jours.
from datetime import datetime, timedelta

# IntegrityError : deux passages qui creent le meme couple en parallele.
from psycopg2 import IntegrityError

from odoo import api, fields, models
# float_compare : comparaison avec la tolerance d'arrondi du reste du module.
from odoo.tools.float_utils import float_compare

_logger = logging.getLogger(__name__)

# Niveaux possibles d'un article surveille. L'ordre de la liste n'a pas
# d'importance : seul le code technique ('ok', 'bas', 'rupture') est stocke.
_DSS_NIVEAUX_STOCK = [
    ("ok", "OK"),
    ("bas", "Stock bas"),
    ("rupture", "Rupture"),
]

# Valeurs de repli si le parametre systeme est absent ou illisible.
_DSS_SEUIL_DEFAUT = 20.0
_DSS_JOURS_DEFAUT = 90


class DssStockAlert(models.Model):
    """Etat de stock constate et notifie pour un article et un emplacement."""

    _name = "dss.stock.alert"
    _description = "Surveillance du stock par article et emplacement"
    # Tri par quantite croissante : le niveau decoulant de la quantite, les
    # ruptures (0) passent avant les stocks bas, puis les stocks sains. Le
    # second critere `id` rend l'ordre stable entre deux passages.
    _order = "qty_actuelle asc, id"

    # Article surveille. La suppression de l'article supprime sa surveillance :
    # un etat sans article n'a aucun sens.
    product_id = fields.Many2one(
        "product.product",
        string="Article",
        required=True,
        ondelete="cascade",
    )
    # Emplacement exact dont le stock est surveille (pas les sous-emplacements).
    location_id = fields.Many2one(
        "stock.location",
        string="Emplacement",
        required=True,
        ondelete="cascade",
    )
    # Niveau constate au dernier passage du cron. Champ d'etat : jamais copie
    # lors d'une duplication, sinon le nouveau couple naitrait avec l'alerte
    # d'un autre emplacement.
    niveau = fields.Selection(
        _DSS_NIVEAUX_STOCK,
        string="Niveau constate",
        default="ok",
        required=True,
        copy=False,
    )
    # Dernier niveau pour lequel un courriel a REELLEMENT ete mis en file (ou
    # acquitte sans courriel). Le separer de `niveau` evite de perdre l'alerte
    # quand aucun destinataire n'est joignable : le niveau constate reste
    # `bas`, le niveau notifie reste `ok`, et le passage suivant reessaie.
    niveau_notifie = fields.Selection(
        _DSS_NIVEAUX_STOCK,
        string="Niveau notifie",
        default="ok",
        required=True,
        copy=False,
    )
    # Stock disponible au dernier passage, pour l'affichage et le tri.
    qty_actuelle = fields.Float(
        string="Quantite actuelle",
        digits=(16, 2),
        copy=False,
    )
    # Seuil applique lors du dernier passage : il est recopie pour garder une
    # trace lisible meme si le parametre systeme change ensuite.
    seuil = fields.Float(
        string="Seuil applique",
        digits=(16, 2),
        copy=False,
    )
    # Nombre de DSS engagees qui attendent cet article (information de lecture).
    nb_dss_attente = fields.Integer(
        string="DSS en attente",
        copy=False,
    )
    # Date du dernier courriel (ou du dernier acquittement) pour cet etat.
    date_derniere_alerte = fields.Datetime(
        string="Derniere alerte",
        copy=False,
    )

    # Un seul etat par couple article/emplacement : la contrainte protege
    # aussi contre deux cron qui creeraient la ligne en parallele.
    _sql_constraints = [
        (
            "dss_stock_alert_unique",
            "unique(product_id, location_id)",
            "Une seule surveillance de stock est autorisee par article et "
            "emplacement.",
        ),
    ]

    @api.model
    def _get_seuil(self):
        """Seuil de « stock bas », lu dans les parametres systeme.

        Repli sur 20 si le parametre est absent, vide ou non numerique, afin
        qu'aucune valeur en dur ne soit necessaire ailleurs.
        """
        valeur = (
            self.env["ir.config_parameter"]
            .sudo()
            .get_param("dss.seuil_stock_bas", "20")
        )
        try:
            seuil = float(valeur)
        except (TypeError, ValueError):
            return _DSS_SEUIL_DEFAUT
        # Un seuil negatif n'a pas de sens et rendrait toute alerte impossible.
        if seuil < 0:
            return _DSS_SEUIL_DEFAUT
        return seuil

    @api.model
    def _get_jours(self):
        """Fenetre de surveillance, en jours, lue dans les parametres systeme.

        Ce n'est PAS un delai de rappel : seuls les articles utilises dans des
        DSS creees durant les N derniers jours sont surveilles. Repli sur 90
        si le parametre est absent, vide, non numerique ou nul (une fenetre
        nulle ne surveillerait plus rien).
        """
        valeur = (
            self.env["ir.config_parameter"]
            .sudo()
            .get_param("dss.alerte_stock_jours", "90")
        )
        try:
            jours = int(float(valeur))
        except (TypeError, ValueError):
            return _DSS_JOURS_DEFAUT
        if jours <= 0:
            return _DSS_JOURS_DEFAUT
        return jours

    # ------------------------------------------------------------------
    # BLOC 2 - MOTEUR DE CALCUL DES NIVEAUX (aucun courriel)
    # ------------------------------------------------------------------

    @api.model
    def _perimetre_couples(self):
        """Couples (emplacement, article) a surveiller.

        Issus des lignes de DSS creees durant les `_get_jours()` derniers
        jours, pour un article de type 'product', une DSS qui consomme du
        stock et n'est pas rejetee, et un emplacement source interne.
        Une seule requete SQL : jamais une requete par article.
        """
        # Sens qui retirent du stock : meme constante que le reste du module.
        sens = list(self.env["dss.request"]._DSS_SENS_QUI_CONSOMMENT)
        if not sens:
            return []
        date_limite = fields.Datetime.to_string(
            datetime.utcnow() - timedelta(days=self._get_jours())
        )
        self.env.cr.execute(
            """
            SELECT DISTINCT r.location_id, l.product_id
              FROM dss_request_line l
              JOIN dss_request r ON r.id = l.request_id
              JOIN product_product p ON p.id = l.product_id
              JOIN product_template t ON t.id = p.product_tmpl_id
              JOIN stock_location s ON s.id = r.location_id
             WHERE r.create_date >= %s
               AND r.state <> 'rejete'
               AND r.sens_mouvement IN %s
               AND r.location_id IS NOT NULL
               AND s.usage = 'internal'
               AND t.type = 'product'
             ORDER BY r.location_id, l.product_id
            """,
            (date_limite, tuple(sens)),
        )
        return [(row[0], row[1]) for row in self.env.cr.fetchall()]

    @api.model
    def _calculer_stocks(self, couples):
        """Quantite disponible de chaque couple, en un seul read_group sudo.

        Meme regle que le reste du module : emplacement exact de la DSS, sans
        ses sous-emplacements. Un couple sans quant vaut 0.0.
        """
        couples = list(couples)
        if not couples:
            return {}
        emplacements = sorted(set(couple[0] for couple in couples))
        articles = sorted(set(couple[1] for couple in couples))
        groupes = (
            self.env["stock.quant"]
            .sudo()
            .read_group(
                [
                    ("location_id", "in", emplacements),
                    ("product_id", "in", articles),
                ],
                # Odoo 10 exige que les champs de regroupement figurent
                # aussi dans la liste des champs lus.
                ["qty", "location_id", "product_id"],
                ["location_id", "product_id"],
                lazy=False,
            )
        )
        stocks = {}
        for groupe in groupes:
            stocks[(groupe["location_id"][0], groupe["product_id"][0])] = (
                groupe["qty"] or 0.0
            )
        return dict((couple, stocks.get(couple, 0.0)) for couple in couples)

    @api.model
    def _niveau(self, qty, seuil):
        """Niveau d'un article : rupture, bas ou ok.

        Comparaison avec la tolerance d'arrondi a 2 decimales utilisee
        ailleurs (float_compare), pour ignorer les ecarts de float.
        """
        if float_compare(qty, 0.0, precision_digits=2) <= 0:
            return "rupture"
        if float_compare(qty, seuil, precision_digits=2) <= 0:
            return "bas"
        return "ok"

    @api.model
    def _dss_en_attente(self, couples):
        """DSS engagees en attente de chaque couple, en une seule requete.

        Retourne {(emplacement, article): [references DSS]}. Le perimetre est
        celui du reste du module : tout etat sauf brouillon, cloture, rejete,
        et un sens qui consomme du stock. Les reliquats sont des DSS comme les
        autres : ils sont donc comptes.
        """
        couples = list(couples)
        if not couples:
            return {}
        perimetre = set(couples)
        emplacements = sorted(set(couple[0] for couple in couples))
        articles = sorted(set(couple[1] for couple in couples))
        request_model = self.env["dss.request"]
        etats_exclus = list(request_model._DSS_STATES_SANS_ALERTE_RUPTURE)
        # Les DSS deja validees par le Magasin n'attendent plus de stock :
        # leur sortie est faite (ou attend la validation finale).
        for etat in request_model._DSS_STATES_APRES_VALIDATION_MAGASIN:
            if etat not in etats_exclus:
                etats_exclus.append(etat)
        sens = list(request_model._DSS_SENS_QUI_CONSOMMENT)
        self.env.cr.execute(
            """
            SELECT r.location_id, l.product_id, r.name
              FROM dss_request_line l
              JOIN dss_request r ON r.id = l.request_id
             WHERE r.location_id IN %s
               AND l.product_id IN %s
               AND r.state NOT IN %s
               AND r.sens_mouvement IN %s
             ORDER BY r.id
            """,
            (
                tuple(emplacements),
                tuple(articles),
                tuple(etats_exclus),
                tuple(sens),
            ),
        )
        attentes = {}
        for location_id, product_id, name in self.env.cr.fetchall():
            couple = (location_id, product_id)
            if couple not in perimetre:
                continue
            references = attentes.setdefault(couple, [])
            if name not in references:
                references.append(name)
        return attentes

    @api.model
    def _traiter_couple(self, couple, qty, seuil, dss_refs, alerte=None, noms=None):
        """Met a jour l'alerte d'un couple. Retourne (niveau, ligne) ou rien.

        `alerte` vient du dictionnaire pre-construit par `run_check()` : plus
        aucun `search` par couple. `noms` fournit les libelles article et
        emplacement deja lus en une fois. `ligne` n'est remplie que si le
        couple est « a signaler » : le bloc 3 se charge du courriel.
        """
        location_id, product_id = couple
        domaine = [("location_id", "=", location_id), ("product_id", "=", product_id)]
        if not alerte:
            # Couple absent du dictionnaire : soit cree entre-temps par un
            # autre passage, soit absent de la base. Un seul search ici.
            alerte = self.sudo().search(domaine, limit=1)
        if not alerte:
            Alertes = self.sudo()
            # Creation concurrente : l'IntegrityError est absorbee par le
            # savepoint, puis le couple existant est relu.
            try:
                with self.env.cr.savepoint():
                    alerte = Alertes.create(
                        {
                            "location_id": location_id,
                            "product_id": product_id,
                        }
                    )
            except IntegrityError:
                _logger.info(
                    "AM-12 : alerte deja creee par un autre passage pour %s",
                    couple,
                )
                alerte = Alertes.search(domaine, limit=1)
            if not alerte:
                return (False, None)
        niveau = self._niveau(qty, seuil)
        nb_dss = len(dss_refs)
        vals = {}
        # Ecriture seulement si une valeur change : pas d'UPDATE inutile a
        # chaque passage horaire.
        if float_compare(alerte.qty_actuelle, qty, precision_digits=2) != 0:
            vals["qty_actuelle"] = qty
        if float_compare(alerte.seuil, seuil, precision_digits=2) != 0:
            vals["seuil"] = seuil
        if alerte.nb_dss_attente != nb_dss:
            vals["nb_dss_attente"] = nb_dss
        if alerte.niveau != niveau:
            vals["niveau"] = niveau
        a_signaler = False
        if niveau == "ok":
            # Retour a la normale : on rearme, une nouvelle baisse alertera.
            if alerte.niveau_notifie != "ok":
                vals["niveau_notifie"] = "ok"
        elif niveau == "bas":
            # Rupture -> stock bas : aucun courriel, acquittement direct.
            if alerte.niveau_notifie == "rupture":
                vals["niveau_notifie"] = "bas"
            elif alerte.niveau_notifie != "bas":
                a_signaler = True
        else:
            # Rupture : signaler tant que ce niveau n'a pas ete notifie.
            if alerte.niveau_notifie != "rupture":
                a_signaler = True
        if vals:
            alerte.write(vals)
        if not a_signaler:
            return (False, None)
        noms = noms or {}
        produit = (noms.get("product") or {}).get(product_id)
        emplacement = (noms.get("location") or {}).get(location_id)
        return (
            niveau,
            {
                "alert": alerte,
                "product": produit or alerte.product_id.display_name,
                "location": emplacement or alerte.location_id.display_name,
                "qty": qty,
                "seuil": seuil,
                "dss_refs": list(dss_refs),
                "nb_dss": nb_dss,
            },
        )

    @api.model
    def run_check(self):
        """Recalcule tous les niveaux et retourne les couples a signaler.

        Aucun courriel n'est envoye : le resultat alimente le bloc 3.
        Retourne {'bas': [lignes], 'rupture': [lignes]}.
        """
        couples = self._perimetre_couples()
        stocks = self._calculer_stocks(couples)
        attentes = self._dss_en_attente(couples)
        seuil = self._get_seuil()
        perimetre = set(couples)
        resultat = {"bas": [], "rupture": []}
        Alertes = self.sudo()
        # Une seule lecture de toutes les alertes : le dictionnaire sert a la
        # fois aux couples hors perimetre et a _traiter_couple(), qui ne fait
        # donc plus de search par couple.
        existantes = {}
        for alerte in Alertes.search([]):
            existantes[(alerte.location_id.id, alerte.product_id.id)] = alerte
        # Libelles lus en une fois (prefetch) et non article par article.
        noms = {
            "product": dict(
                (p.id, p.display_name)
                for p in self.env["product.product"].sudo().browse(
                    sorted(set(couple[1] for couple in couples))
                )
            ),
            "location": dict(
                (l.id, l.display_name)
                for l in self.env["stock.location"].sudo().browse(
                    sorted(set(couple[0] for couple in couples))
                )
            ),
        }
        # Couples sortis de la fenetre de surveillance : remis a 'ok' sans
        # courriel, pour qu'une future baisse reparte d'un etat vierge.
        for couple, alerte in existantes.items():
            if couple in perimetre:
                continue
            try:
                with self.env.cr.savepoint():
                    if alerte.niveau != "ok" or alerte.niveau_notifie != "ok":
                        alerte.write({"niveau": "ok", "niveau_notifie": "ok"})
            except Exception:
                _logger.exception(
                    "AM-12 : remise a zero impossible pour %s", couple
                )
        for couple in couples:
            try:
                # savepoint : l'erreur d'un couple ne bloque pas les autres.
                with self.env.cr.savepoint():
                    niveau, ligne = self._traiter_couple(
                        couple,
                        stocks.get(couple, 0.0),
                        seuil,
                        attentes.get(couple, []),
                        alerte=existantes.get(couple),
                        noms=noms,
                    )
                if ligne:
                    resultat[niveau].append(ligne)
            except Exception:
                _logger.exception("AM-12 : couple %s ignore apres erreur", couple)
        return resultat

    # ------------------------------------------------------------------
    # BLOC 3 - COURRIELS GROUPES (un seul courriel logique par niveau)
    # ------------------------------------------------------------------

    @api.model
    def _destinataires(self):
        """Adresses actives du Magasin et du Chef Magasin, sans doublon.

        Reutilise la regle existante du module : adresse du contact, repli sur
        l'adresse du compte, utilisateurs actifs seulement, adresse vide
        ignoree.
        """
        demandes = self.env["dss.request"].sudo()
        adresses = demandes._dss_group_emails("dss_v2.group_dss_magasin")
        adresses += demandes._dss_group_emails("dss_v2.group_dss_chef_magasin")
        uniques = []
        for adresse in adresses:
            adresse = (adresse or "").strip()
            if adresse and adresse not in uniques:
                uniques.append(adresse)
        return uniques

    @api.model
    def _render_body(self, niveau, lignes):
        """Rend le corps HTML d'un niveau avec le template QWeb dedie.

        Le QWeb echappe lui-meme (`t-esc`) les noms venant de la base :
        aucun HTML saisi dans un nom d'article ou d'emplacement n'est rendu.
        """
        xmlid = "dss_v2.stock_alert_mail_body_%s" % niveau
        if niveau == "bas":
            valeurs = {
                "lignes": [
                    {
                        "article": ligne["product"],
                        "emplacement": ligne["location"],
                        "stock": ligne["qty"],
                        "seuil": ligne["seuil"],
                    }
                    for ligne in lignes
                ],
                "nb": len(lignes),
            }
        else:
            valeurs = {
                "lignes": [
                    {
                        "article": ligne["product"],
                        "emplacement": ligne["location"],
                        "stock": ligne["qty"],
                        # Dix references au maximum, puis un compteur
                        # « et N autres » pour garder le tableau lisible.
                        "refs": list(ligne["dss_refs"])[:10],
                        "autres": max(len(ligne["dss_refs"]) - 10, 0),
                        "nb_dss": ligne["nb_dss"],
                    }
                    for ligne in lignes
                ],
                "nb": len(lignes),
                "dss_attend": any(ligne["nb_dss"] for ligne in lignes),
            }
        corps = self.env["ir.ui.view"].sudo().render_template(xmlid, valeurs)
        if isinstance(corps, str):
            corps = corps.decode("utf-8")
        return unicode(corps)

    @api.model
    def _envoyer_courriels(self, resultat):
        """Met en file au plus un courriel par niveau. Retourne le nombre cree.

        L'etat n'est avance qu'apres une mise en file reelle, dans le meme
        savepoint que la creation du mail : un echec laisse `niveau_notifie`
        intact pour que le passage suivant reessaie.
        """
        emails = self._destinataires()
        demandes = self.env["dss.request"]
        email_from = demandes._dss_user_email(self.env.user)
        if not email_from:
            email_from = (self.env.user.email or "").strip()
        if not email_from:
            email_from = (self.env.user.company_id.email or "").strip()
        crees = 0
        avertissement = False
        for niveau in ("bas", "rupture"):
            lignes = (resultat or {}).get(niveau) or []
            if not lignes:
                continue
            if not email_from:
                if not avertissement:
                    _logger.warning(
                        "AM-12 : aucun expéditeur valide (adresse du contact, "
                        "du compte ou de la société) ; le niveau %s ne sera "
                        "pas acquitté et le prochain passage réessaiera.",
                        niveau,
                    )
                    avertissement = True
                continue
            if not emails:
                if not avertissement:
                    _logger.warning(
                        "AM-12 : aucun destinataire joignable, %s article(s) "
                        "non signale(s) ; le prochain passage reessaiera.",
                        len(lignes),
                    )
                    avertissement = True
                continue
            if niveau == "bas":
                sujet = u"Stock faible - %s article(s)" % len(lignes)
            else:
                sujet = u"Rupture de stock - %s article(s)" % len(lignes)
            try:
                with self.env.cr.savepoint():
                    corps = self._render_body(niveau, lignes)
                    self.env["mail.mail"].sudo().create(
                        {
                            "subject": sujet,
                            "body_html": corps,
                            "email_to": ",".join(emails),
                            "email_from": email_from,
                            # Aucun modele metier : le mail n'apparait pas
                            # dans le chatter d'une DSS.
                            "model": False,
                            "res_id": False,
                            # Conserve le courriel apres envoi pour le suivi.
                            "auto_delete": False,
                        }
                    )
                    maintenant = fields.Datetime.now()
                    for ligne in lignes:
                        ligne["alert"].sudo().write(
                            {
                                "niveau_notifie": niveau,
                                "date_derniere_alerte": maintenant,
                            }
                        )
                crees += 1
            except Exception as erreur:
                # Une erreur sur un niveau ne doit pas empecher l'autre
                # niveau, et le cron ne doit jamais planter.
                if not avertissement:
                    _logger.warning(
                        "AM-12 : courriel %s non cree (%s) ; le prochain "
                        "passage reessaiera.",
                        niveau,
                        erreur,
                    )
                    avertissement = True
                else:
                    _logger.debug(
                        "AM-12 : courriel %s non cree (%s).", niveau, erreur
                    )
        return crees

    @api.model
    def cron_check_stock(self):
        """Point d'entree du cron : calcule puis notifie. Aucun envoi SQL."""
        resultat = self.run_check()
        nb_bas = len((resultat or {}).get("bas") or [])
        nb_rupture = len((resultat or {}).get("rupture") or [])
        crees = self._envoyer_courriels(resultat)
        _logger.info(
            "AM-12 : %s article(s) en stock bas, %s en rupture, "
            "%s courriel(s) mis en file.",
            nb_bas,
            nb_rupture,
            crees,
        )
        return {"bas": nb_bas, "rupture": nb_rupture, "mails": crees}
