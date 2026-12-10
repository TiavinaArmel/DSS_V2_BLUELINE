# -*- coding: utf-8 -*-

from odoo import SUPERUSER_ID, models, fields, api
from odoo.exceptions import AccessError, ValidationError
from odoo.tools import html_escape
from odoo.tools.float_utils import float_compare


class DssRequestWorkflow(models.Model):
    """Regroupe les actions qui font avancer une demande DSS dans son workflow."""

    _inherit = "dss.request"

    def _normalize_return_material_lines(self, clear_motifs=False):
        for request in self:
            if request.type_intervention != "retour_materiel":
                continue
            for line in request.line_ids:
                if float_compare(
                    line.qty_retour, 0.0, precision_digits=2
                ) < 0:
                    raise ValidationError(
                        "La quantité retournée ne peut pas être négative "
                        "pour l'article %s." % line.product_id.name
                    )
                values = {
                    "qty_demandee": 0.0,
                    "qty_sortie": 0.0,
                    "qty_installee": 0.0,
                }
                if clear_motifs:
                    values["motif_ecart"] = False
                line.write(values)
            if clear_motifs:
                request.is_qty_modified = False
                request.has_ecart = False

    def _prepare_quantities_before_stock_validation(self):
        """Applique la règle métier avant la génération des mouvements."""
        self.ensure_one()
        if self.type_intervention == "retour_materiel":
            self._normalize_return_material_lines()
            self.has_ecart = bool(self.is_qty_modified)
            return

        if not self.is_qty_modified:
            for line in self.line_ids:
                line.write({
                    "qty_sortie": line.qty_demandee,
                    "qty_retour": 0.0,
                })

        # AM-04 : une sortie ne depasse jamais le stock reellement present.
        # Une demande normale est plafonnee (le reste part en reliquat) ; un
        # reliquat est refuse ici tant que le stock manque. Le controle est
        # fait AVANT le calcul de l'ecart pour que has_ecart reste juste.
        self._dss_check_stock_suffisant()

        self.has_ecart = any(
            float_compare(
                line.qty_sortie + line.qty_retour,
                line.qty_demandee,
                precision_digits=2,
            ) != 0
            for line in self.line_ids
        )

    def _detail_articles_html(self):
        """Construit le résumé HTML des quantités de chaque article pour le chatter."""
        # Cette méthode produit un texte unique et doit donc recevoir une seule demande.
        self.ensure_one()
        lignes_detail = []
        # Parcourt les articles liés et construit pour chacun une liste d'informations à afficher.
        for line in self.line_ids:
            parties = []
            # Le nom de l'article vient de la base : il est echappe avant
            # injection dans le HTML du chatter.
            nom_article = html_escape(line.product_id.name or "")
            if self.type_intervention == "retour_materiel":
                parties.append(u"Qté retour %s" % line.qty_retour)
                lignes_detail.append(
                    u"%s : %s" % (nom_article, u", ".join(parties))
                )
                continue
            # append() ajoute le texte à la fin de la liste sans remplacer les valeurs existantes.
            if line.qty_demandee:
                parties.append(u"Qté demandée %s" % line.qty_demandee)
            if line.qty_sortie:
                parties.append(u"Qté sortie %s" % line.qty_sortie)
            if line.qty_installee:
                parties.append(u"Qté installée %s" % line.qty_installee)
            if line.qty_retour:
                parties.append(u"Qté retour %s" % line.qty_retour)
            if not parties:
                # Si aucune quantité n'est renseignée, conserve malgré tout la quantité demandée dans le résumé.
                parties.append(u"Qté demandée %s" % line.qty_demandee)
            lignes_detail.append(
                u"%s : %s" % (nom_article, u", ".join(parties))
            )
        # join() assemble les articles avec une balise de saut de ligne HTML comme séparateur.
        return u"<br/>".join(lignes_detail)

    def _check_lines_have_positive_quantity(self):
        """Exige une quantité strictement positive sur chaque ligne soumise.

        POURQUOI ICI ET PAS DANS UNE CONTRAINTE ?
        La contrainte de la ligne (voir dss.request.line) se limite au signe
        (>= 0), car elle s'exécute dès la création d'une ligne vide. Le choix
        du champ à contrôler dépend du TYPE D'INTERVENTION, qui appartient à
        la demande, pas à la ligne. On effectue donc le contrôle au moment de
        la soumission, quand la demande est complète :

          - retour de matériel : la seule quantité métier est qty_retour ;
          - tous les autres types : c'est qty_demandee.

        Sans ce contrôle, une demande à quantité nulle serait validée par le
        Chef puis par le Magasin, sans créer le moindre mouvement de stock.
        """
        # Une demande à la fois : le contrôle porte sur ses propres lignes.
        self.ensure_one()
        # Le type d'intervention décide quel champ porte la quantité métier.
        is_return = self.type_intervention == "retour_materiel"
        field_name = "qty_retour" if is_return else "qty_demandee"
        # Parcours des lignes pour signaler l'article fautif nommément.
        for line in self.line_ids:
            value = line[field_name]
            # <= 0 : zéro n'est pas une quantité exploitable non plus.
            if float_compare(value, 0.0, precision_digits=2) <= 0:
                raise ValidationError(
                    u"Article %s : la quantité « %s » doit être strictement "
                    u"positive avant la soumission (valeur actuelle : %s)."
                    % (
                        line.product_id.name or u"sans article",
                        line._fields[field_name].string,
                        value,
                    )
                )

    @api.multi
    def action_soumettre(self):
        """
        Action déclenchée par le bouton "Soumettre".

        Étapes :
            1. Vérifie les champs obligatoires :
                - bci, partner_id, lieu_intervention, date_intervention,
                  type_intervention, location_id
            2. Vérifie la règle conditionnelle :
                - si type_intervention == "appro_distant", alors
                  location_dest_id est obligatoire
            3. Vérifie qu'au moins une ligne d'article existe (line_ids)
            4. Change le statut en 'valide_chef', ou directement en
               'valide_magasin' lorsque le demandeur est le Chef de son
               service (auto-validation)
            5. Poste un message dans le chatter avec le résumé HTML
               des articles (_detail_articles_html)

        :raises ValidationError: si un champ obligatoire est manquant
                                 ou si aucun article n'est renseigné.
        """
        # @api.multi autorise l'appel sur plusieurs demandes ; chacune est contrôlée dans cette boucle.
        for rec in self:
            # Les demandes créées avant la résolution du service par le rôle
            # Chef sont restées sans service : on les rattache ici, encore en
            # brouillon. write() réserve ce champ aux administrateurs, d'où
            # le sudo() limité à cette correction technique.
            if not rec.service_demandeur_id and rec.demandeur_id:
                service = rec._dss_service_for_user(rec.demandeur_id)
                if service:
                    rec.sudo().write({"service_demandeur_id": service.id})
                    # Le sudo() écrit dans un autre environnement : on vide le
                    # cache local pour relire le service rattaché.
                    rec.invalidate_cache(["service_demandeur_id"])
            if not rec.service_demandeur_id:
                raise ValidationError(
                    u"Veuillez contacter votre supérieur de département actuel "
                    u"pour vous donner l'accès à la création de demande DSS."
                )
            if not rec.demandeur_id:
                raise ValidationError(
                    u"Le demandeur de cette DSS n'est pas renseigné."
                )
            if self.env.uid != SUPERUSER_ID and self.env.user != rec.demandeur_id:
                raise AccessError(
                    u"Seul le demandeur de cette DSS ou le superuser peut la soumettre."
                )
            # Le Chef du service est un demandeur légitime même s'il ne figure
            # pas dans la liste d'affiliation : c'est le cas couvert par
            # l'auto-validation.
            if (
                rec.demandeur_id not in rec.service_demandeur_id.dss_demandeurs_ids
                and rec.demandeur_id != rec.service_demandeur_id.dss_chef_id
            ):
                raise AccessError(
                    u"Vous n'êtes pas dans la liste des demandeurs autorisés de ce service."
                )
            if not rec.service_demandeur_id.dss_chef_id:
                raise ValidationError(
                    u"Le service %s n'a pas de Chef DSS configuré, impossible de soumettre."
                    % rec.service_demandeur_id.name
                )
            if (
                not rec.service_demandeur_id.dss_chef_id.active
                or not rec.service_demandeur_id.dss_chef_id.has_group(
                    "dss_v2.group_dss_chef"
                )
            ):
                raise ValidationError(
                    u"Le Chef DSS du service %s doit être actif et appartenir au groupe DSS / Chef."
                    % rec.service_demandeur_id.name
                )

            # Chaque champ obligatoire est vérifié avant de changer l'état du dossier.
            if not rec.bci:
                raise ValidationError("Le champ BCI est obligatoire avant de soumettre.")
            if not rec.partner_id:
                raise ValidationError("Le champ Client est obligatoire avant de soumettre.")
            if not rec.lieu_intervention:
                raise ValidationError("Le champ Lieu d intervention est obligatoire avant de soumettre.")
            if not rec.date_intervention:
                raise ValidationError("Le champ Date d intervention est obligatoire avant de soumettre.")
            if not rec.type_intervention:
                raise ValidationError("Le champ Type d intervention est obligatoire avant de soumettre.")
            if not rec.location_id:
                raise ValidationError("Le champ Emplacement est obligatoire avant de soumettre.")
            if rec.type_intervention == "appro_distant" and not rec.location_dest_id:
                raise ValidationError("Le champ Emplacement destination est obligatoire pour un Transfert.")
            if not rec.line_ids:
                raise ValidationError("Vous devez ajouter au moins un article avant de soumettre.")
            # Contrôle des quantités : une ligne à zéro (ou négative) rendrait
            # la demande inexploitable côté stock. Le type d'intervention
            # détermine le champ contrôlé (voir la méthode).
            rec._check_lines_have_positive_quantity()
            if rec.type_intervention == "retour_materiel":
                rec._normalize_return_material_lines(clear_motifs=True)
            # Signature et date passent par le contexte du workflow : write()
            # refuse désormais toute écriture directe d'un champ de validation.
            rec._dss_write_workflow({
                "signataire_demandeur_id": self.env.user.id,
                "date_soumission": fields.Datetime.now(),
            })
            # Résumé HTML des articles, posté avant la transition d'état : le
            # message reste ainsi lisible dans l'ordre chronologique.
            detail = rec._detail_articles_html()
            # message_post() ajoute au chatter un message dont body peut contenir du HTML.
            rec.message_post(
                body=u"<b>%s</b> a soumis la demande.<br/>%s"
                % (html_escape(self.env.user.name), detail),
                subtype="mail.mt_note",
            )
            # Le Chef qui soumet sa propre demande ne peut pas la valider
            # ensuite : la séparation des tâches le lui refuse et l'assistant
            # d'auto-validation n'agit qu'en brouillon. Il passe donc
            # directement à Validation Stock, par le même chemin que
            # l'assistant, sans dupliquer la transition.
            if rec.can_auto_valider_chef:
                rec._dss_valider_par_chef_demandeur()
            else:
                rec._dss_set_state("valide_chef")
                rec._dss_notify_submission()

    @api.multi
    def action_valider_chef(self):
        """Enregistre la validation du Chef et transmet le dossier à l'étape Stock."""
        for rec in self:
            # Refuse la transition si l'état actuel ne correspond pas à l'étape attendue.
            if rec.state != "valide_chef":
                raise ValidationError("La demande doit etre en Validation Chef.")
            if not rec.service_demandeur_id:
                raise AccessError(
                    u"Aucun service DSS n'est défini pour cette demande."
                )
            # FILET DE SÉCURITÉ : une demande du Chef lui-même, soumise avant
            # que Soumettre ne déclenche l'auto-validation, est bloquée en
            # Validation Chef. On la termine par le même chemin, avec la même
            # trace, plutôt que de la laisser sans issue.
            if rec.can_auto_valider_chef:
                rec._dss_valider_par_chef_demandeur()
                continue
            # ------------------------------------------------------------------
            # IDENTITÉ ET SÉPARATION DES TÂCHES
            # _dss_role_actor("chef_service") accepte le Chef DSS assigné OU
            # son suppléant désigné par une délégation active, puis applique
            # la séparation des tâches (dont l'auto-validation). Il renvoie le
            # titulaire remplacé (pour) afin de tracer l'action dans l'historique.
            # ------------------------------------------------------------------
            # Verrou de l'absence : le titulaire qui a délégué ses tâches
            # pendant la période ne valide pas lui-même. Le suppléant est une
            # autre personne, il n'est donc pas concerné par ce contrôle.
            rec._dss_check_titulaire_delegue()
            acteur, pour = rec._dss_role_actor("chef_service")
            # Mémorise le nouvel état, le signataire et la date de validation.
            # _dss_set_state() est le passage obligé : write() refuse une
            # écriture directe du champ state.
            rec._dss_set_state("valide_magasin")
            # Signature et date sont écrites par le contexte du workflow :
            # la demande n'est plus en brouillon, donc le verrou d'état de
            # write() refuserait une écriture directe.
            rec._dss_write_workflow(
                {
                    "signataire_chef_id": acteur.id,
                    "date_validation_chef": fields.Datetime.now(),
                    "validation_chef_pour_id": pour.id if pour else False,
                }
            )
            # Le chatter garde une trace lisible de l'utilisateur ayant validé
            # la demande, en précisant la suppléance le cas échéant.
            message = (
                u"<b>%s</b> a validé la demande en tant que "
                u"<b>Responsable Chef</b>."
            ) % html_escape(acteur.name)
            if pour:
                message += (
                    u" (à la place de <b>%s</b>)" % html_escape(pour.name)
                )
            rec.message_post(body=message, subtype="mail.mt_note")
            rec._dss_notify_chef_validation()

    @api.multi
    def action_valider_magasin(self):
        """Crée les mouvements de stock correspondants puis approuve la demande."""
        # ------------------------------------------------------------------
        # CONTRÔLE DU RÔLE CÔTÉ SERVEUR
        # Le bouton de la vue porte bien groups="dss_v2.group_dss_magasin",
        # mais un attribut de vue ne protège RIEN : il masque seulement le
        # bouton. Un appel direct (RPC, import, script, console) contournerait
        # l'interface. On revérifie donc l'appartenance au groupe ici.
        # Le superutilisateur (uid = 1) reste autorisé pour les scripts.
        # ------------------------------------------------------------------
        if self.env.uid != SUPERUSER_ID and not self.env.user.has_group(
            "dss_v2.group_dss_magasin"
        ):
            raise AccessError(
                u"Seul un utilisateur du groupe DSS / Magasin peut valider "
                u"la sortie de stock."
            )
        for rec in self:
            # Le responsable Stock ne peut agir qu'après la validation du Chef.
            if rec.state != "valide_magasin":
                raise ValidationError("La demande doit etre en Validation Stock.")

            rec._dss_verifier_series_avant_validation()

            # Stock fige AVANT tout mouvement et dans la meme transaction :
            # la fiche gardera le stock d'avant la sortie, sans alerte.
            rec._dss_figer_stock_validation_magasin()

            # Même règle qu'à la soumission : la signature du magasinier est
            # un champ de validation, donc écrite via le contexte du workflow.
            rec._dss_write_workflow({
                "signataire_magasin_id": self.env.user.id,
                "date_validation_magasin": fields.Datetime.now(),
            })

            # Depuis le nouveau circuit Basculement, le retour est saisi après
            # la sortie. Une valeur éventuellement présente sur une ancienne
            # demande en préparation est donc remise à zéro AVANT le calcul des
            # écarts. L'état est encore valide_magasin : la protection des
            # lignes propres aux états de retour ne bloque pas cette écriture.
            if rec.type_intervention == "basculement":
                rec.line_ids.write({"qty_retour": 0.0})

            # Prépare les quantités et calcule l'écart avant le mouvement.
            rec._prepare_quantities_before_stock_validation()
            rec._dss_verifier_series_avant_validation(verifier_sortie=True)

            # ------------------------------------------------------------------
            # DOUBLE VALIDATION : le magasinier ne peut pas approuver seul
            # ------------------------------------------------------------------
            # L'emplacement choisi sur la demande décide du circuit. Les
            # quantités sont déjà préparées ci-dessus ; on mémorise ici la
            # règle sur la demande, car l'emplacement n'est plus modifiable
            # après cette étape. Aucun mouvement de stock et aucun bon de
            # livraison ne sont produits : ils attendent le Chef Magasin.
            if rec.location_id.double_validation_requise:
                rec._dss_write_workflow({"double_validation_requise": True})
                rec._dss_set_state("attente_validation_finale")
                rec.message_post(
                    body=(
                        u"<b>%s</b> a préparé la sortie en tant que "
                        u"<b>Responsable Stock</b>. L'emplacement <b>%s</b> "
                        u"exige une <b>validation finale</b> : aucun mouvement "
                        u"de stock n'est généré avant celle-ci."
                    ) % (
                        html_escape(self.env.user.name),
                        html_escape(rec.location_id.display_name or u""),
                    ),
                    subtype="mail.mt_note",
                )
                rec._dss_notify_final_validation_waiting()
                # Cette demande attend le Chef Magasin : passer à la suivante.
                continue

            # Un Basculement ne crée ici QUE sa sortie. Son entrée sera créée
            # par action_confirmer_retour(), après saisie effective du retour.
            # Tous les autres types conservent exactement le routage existant.
            rec._generer_mouvements_selon_sens()

            # _dss_set_state() est le passage obligé : write() refuse une
            # écriture directe du champ state. Le Basculement n'est pas encore
            # approuvé : son magasinier doit maintenant enregistrer le retour.
            is_basculement = rec.type_intervention == "basculement"
            rec._dss_set_state(
                "attente_retour" if is_basculement else "approuve"
            )
            if is_basculement:
                message = (
                    u"<b>%s</b> a validé la <b>sortie initiale</b> en tant que "
                    u"<b>Responsable Stock</b>. La demande est maintenant "
                    u"<b>en attente de retour</b>."
                ) % html_escape(self.env.user.name)
            else:
                message = (
                    u"<b>%s</b> a validé la demande en tant que "
                    u"<b>Responsable Stock</b> et l'a approuvée définitivement."
                ) % html_escape(self.env.user.name)
            rec.message_post(body=message, subtype="mail.mt_note")
            # Produit le bon de livraison initial avant toute saisie du retour.
            rec._generer_bon_livraison()
            # Pour un Basculement, l'ancien courriel « vous pouvez clôturer »
            # serait faux : il n'est donc pas envoyé à cette étape.
            if not is_basculement:
                rec._dss_notify_stock_approval()

    def _generer_mouvements_selon_sens(self):
        """Route la génération des mouvements de stock du sens de la demande.

        Méthode partagée par la validation du magasinier (circuit normal) et
        par la validation finale du Chef Magasin (emplacement à double
        validation) : le mouvement est identique, seule la personne qui le
        déclenche change.
        """
        self.ensure_one()
        if self.type_intervention == "basculement":
            self._generer_mouvement_sortie()
        elif self.sens_mouvement == "Sortie":
            self._generer_mouvement_sortie()
        elif self.sens_mouvement == "Entree":
            self._generer_mouvement_entree()
        elif self.sens_mouvement == "Sortie + Entree":
            self._generer_mouvement_sortie()
            self._generer_mouvement_entree()
        elif self.sens_mouvement == "Transfert":
            self._generer_mouvement_transfert()

    # ------------------------------------------------------------------
    # AM-04 : SCISSION DE LA DEMANDE EN CAS DE STOCK INSUFFISANT
    # ------------------------------------------------------------------
    def _dss_prochain_bci_reliquat(self):
        """Construit un BCI unique pour le reliquat, dérivé de l'original."""
        self.ensure_one()
        # (self.bci or self.name or u"DSS") : premiere valeur non vide ;
        # .strip() retire les espaces autour.
        base = (self.bci or self.name or u"DSS").strip()
        index = 1
        # Essaie -R1, -R2, etc. jusqu'a trouver un BCI libre.
        while index <= 999:
            # %s est remplace par les valeurs du tuple, dans l'ordre.
            candidat = u"%s-R%s" % (base, index)
            # search_count : compte les DSS qui portent deja ce BCI.
            # sudo() : on veut voir TOUTES les DSS, pas seulement celles
            # visibles par l'utilisateur qui clique.
            existe = (
                self.env["dss.request"]
                .sudo()
                .search_count([("bci", "=", candidat)])
            )
            if not existe:
                return candidat
            index += 1
        raise ValidationError(
            u"Impossible de générer un BCI unique pour le reliquat."
        )

    # @api.multi : en Odoo 10, obligatoire pour une methode appelee par un
    # bouton ; elle peut alors recevoir plusieurs demandes.
    @api.multi
    def action_scinder(self):
        """Reporte la quantité manquante sur une nouvelle DSS (reliquat).

        La scission n'est jamais bloquée : seule la validation Stock du
        reliquat attend le réapprovisionnement. La demande d'origine est
        ramenée à la quantité réellement disponible.
        """
        self.ensure_one()
        # Un retour de materiel fait ENTRER du stock : il n'y a rien a
        # scinder.
        if self.type_intervention == "retour_materiel":
            raise ValidationError(
                u"Un retour de matériel ne consomme pas de stock : "
                u"il ne peut pas être scindé."
            )
        if self.state not in ("brouillon", "valide_chef", "valide_magasin"):
            raise ValidationError(
                u"La demande ne peut être scindée qu'avant la sortie de stock."
            )
        # env.uid : identifiant de l'utilisateur connecte.
        # SUPERUSER_ID : l'administrateur technique, qui reste libre.
        # has_group : teste l'appartenance a un groupe de securite.
        # AccessError : erreur de droits (et non de donnees).
        if self.env.uid != SUPERUSER_ID:
            if not (
                self.env.user == self.demandeur_id
                or self.env.user.has_group("dss_v2.group_dss_chef")
                or self.env.user.has_group("dss_v2.group_dss_magasin")
            ):
                raise AccessError(
                    u"Seul le demandeur, le Chef DSS ou le Magasin peut "
                    u"scinder cette demande."
                )

        # Le stock est relu EN DIRECT au moment du clic : a_scinder n'est
        # qu'un signal d'affichage, jamais une preuve. Les lectures passent
        # en sudo() : un demandeur sans droits Inventory doit pouvoir
        # scinder sa demande sans AccessError.
        details = []
        for line in self.line_ids:
            if not line.product_id:
                continue
            if line.lot_id and line.product_id.tracking == "serial":
                # Numero de serie : seule compte la presence de CE numero,
                # libre, dans l'emplacement source. Un numero retire ou
                # reserve par un autre mouvement laisse donc la ligne non
                # servie, meme si l'article a du stock par ailleurs.
                disponible = self.sudo()._dss_qty_disponible_lot(line)
            else:
                disponible = self.sudo()._dss_qty_disponible(line.product_id)
            demandee = line.qty_demandee
            # reste = ce qui ne peut pas etre servi maintenant : c'est la
            # quantite qui part dans la nouvelle DSS.
            reste = demandee - disponible
            if float_compare(reste, 0.0, precision_digits=2) <= 0:
                continue
            servie = (
                disponible
                if float_compare(disponible, 0.0, precision_digits=2) > 0
                else 0.0
            )
            # L'identifiant et le nom de l'article sont figés ici : la ligne
            # peut etre supprimee plus bas (disponible nul), et un enregistrement
            # supprime n'est plus lisible ensuite.
            details.append(
                {
                    "line": line,
                    "product_id": line.product_id.id,
                    "nom": line.product_id.name or u"",
                    "observation": line.observation,
                    "demandee": demandee,
                    "servie": servie,
                    "reste": reste,
                    # Numero et article fixes ici : la ligne peut etre
                    # supprimee plus bas (disponible nul).
                    "lot": line.lot_id.name or u"",
                    "serie": bool(line.lot_id),
                }
            )
        if not details:
            raise ValidationError(
                u"Aucune quantité manquante : le stock disponible couvre "
                u"déjà cette demande."
            )
        # Toutes les lignes au disponible nul : la DSS d'origine serait
        # vide. On refuse AVANT toute ecriture, donc rien n'est cree.
        # Exception : une ligne a numero de serie dont le numero n'est plus
        # libre part en entier dans le reliquat, meme si l'origine devient
        # vide, sinon le demandeur ne peut pas choisir un autre numero.
        if not any(
            float_compare(item["servie"], 0.0, precision_digits=2) > 0
            for item in details
            if not item["serie"]
        ) and not any(item["serie"] for item in details):
            raise ValidationError(
                u"Aucun stock disponible pour les lignes en manque : la DSS "
                u"d'origine serait vide. Réapprovisionnez le stock, puis "
                u"scindez à nouveau."
            )

        valeurs = {
            "bci": self._dss_prochain_bci_reliquat(),
            "partner_id": self.partner_id.id,
            "lieu_intervention": self.lieu_intervention,
            "date_intervention": self.date_intervention,
            "location_id": self.location_id.id,
            "location_dest_id": self.location_dest_id.id,
            "type_intervention": self.type_intervention,
            "dss_origine_id": self.id,
            "is_reliquat": True,
            # Etat [SOUMIS] : le reliquat reprend le circuit a l'etape
            # « Validation Chef ». Sa validation Stock reste refusee tant
            # que le stock manque (voir _dss_check_stock_suffisant).
            "state": "valide_chef",
            "signataire_demandeur_id": self.demandeur_id.id or self.env.uid,
            "date_soumission": fields.Datetime.now(),
            # (0, 0, {...}) : commande Odoo 10 « creer une ligne » dans
            # un champ One2many. Le premier 0 = creation, le second 0 =
            # identifiant inexistant, le dictionnaire = valeurs.
            "line_ids": [
                (
                    0,
                    0,
                    {
                        "product_id": item["product_id"],
                        "qty_demandee": item["reste"],
                        # Le numero de serie n'est PAS recopie : il n'est
                        # plus disponible. Le demandeur en choisit un autre
                        # sur le reliquat, parmi ceux encore presents.
                        "lot_id": False,
                        # Quantite initialement demandee, conservee pour le
                        # message du chatter.
                        "qty_demandee_origine": item["demandee"],
                        "observation": item["observation"],
                    },
                )
                for item in details
            ],
        }
        # create() impose le demandeur et son service à l'utilisateur courant.
        # Le reliquat doit rester celui du demandeur d'origine : le contexte
        # dss_user_id, reconnu par create() sous le superutilisateur, le
        # conserve sans ouvrir la modification du demandeur aux non-admins.
        # sudo() : cree la DSS avec les droits du superutilisateur.
        # with_context(dss_user_id=...) : transmet le demandeur d'origine
        # a create(), qui le reprend sous le superutilisateur.
        # (self.demandeur_id.id or self.env.uid) : a defaut, l'utilisateur
        # courant, pour ne jamais passer un identifiant vide.
        reliquat = (
            self.env["dss.request"]
            .sudo()
            .with_context(dss_user_id=(self.demandeur_id.id or self.env.uid))
            .create(valeurs)
        )
        if not reliquat.service_demandeur_id and self.service_demandeur_id:
            reliquat.sudo().write(
                {"service_demandeur_id": self.service_demandeur_id.id}
            )

        # La demande d'origine ne garde que la quantite reellement servable :
        # les deux DSS ne peuvent donc jamais depasser ensemble le stock.
        # Ecritures techniques (role et etat deja controles plus haut) :
        # sudo(), et le contexte d'alerte evite un rafraichissement par ligne
        # puisque les deux demandes sont rafraichies une seule fois a la fin.
        for item in details:
            line = item["line"]
            line_ctx = line.sudo().with_context(
                dss_alerte_stock_refresh=True
            )
            # Quantite demandee d'origine, figee AVANT reduction : elle sert
            # au message « demande X, servi Y, reste Z ».
            line_ctx._dss_write_workflow(
                {"qty_demandee_origine": item["demandee"]}
            )
            if float_compare(item["servie"], 0.0, precision_digits=2) > 0:
                line_ctx._dss_write_workflow(
                    {"qty_demandee": item["servie"]}
                )
            else:
                # Disponible nul : la ligne entiere part dans le reliquat,
                # sinon la DSS d'origine garderait une ligne a zero.
                line_ctx.unlink()
        # Les lignes ont ete ecrites ou supprimees dans l'environnement
        # sudo() : le cache de l'environnement appelant contient encore
        # l'ancienne liste, dont les lignes supprimees. On le vide pour
        # qu'aucune lecture ulterieure ne porte sur un enregistrement
        # disparu (le rafraichissement d'alerte, lui, repart de la base).
        self.invalidate_cache(["line_ids"])

        # Reference cliquable vers l'autre DSS : data-oe-model / data-oe-id
        # sont reconnus par le chatter d'Odoo 10 et ouvrent la fiche.
        lien_reliquat = (
            u'<a href="#" data-oe-model="dss.request" data-oe-id="%s">%s</a>'
            % (reliquat.id, html_escape(reliquat.name or u""))
        )
        lien_origine = (
            u'<a href="#" data-oe-model="dss.request" data-oe-id="%s">%s</a>'
            % (self.id, html_escape(self.name or u""))
        )
        detail = u"<br/>".join(
            u"%s : demandé %s, servi %s, reste %s"
            % (
                html_escape(item["nom"]),
                self._dss_format_quantite(item["demandee"]),
                self._dss_format_quantite(item["servie"]),
                self._dss_format_quantite(item["reste"]),
            )
            for item in details
        )
        # Numeros retires : cites separement, avec leur article, pour que
        # l'historique de la DSS d'origine montre quel numero a ete perdu.
        numeros_retires = [
            u"%s (article %s)"
            % (html_escape(item["lot"]), html_escape(item["nom"]))
            for item in details
            if item["lot"]
        ]
        texte_numeros = (
            u"<br/><b>Numéros de série retirés :</b> %s. "
            u"Ils sont à choisir à nouveau sur le reliquat."
            % u", ".join(numeros_retires)
            if numeros_retires
            else u""
        )
        self.message_post(
            body=(
                u"<b>Cette DSS a été scindée faute de stock suffisant.</b>"
                u"<br/>Articles scindés :<br/>%s%s<br/>"
                u"Reste dans la DSS %s."
            )
            % (detail, texte_numeros, lien_reliquat),
            subtype="mail.mt_note",
        )
        reliquat.message_post(
            body=(
                u"<b>Cette DSS reprend le reste de la DSS %s.</b>"
                u"<br/>Articles scindés :<br/>%s<br/>"
                u"Sa validation Stock restera refusée tant que le stock "
                u"sera insuffisant."
            )
            % (lien_origine, detail),
            subtype="mail.mt_note",
        )
        # Le reliquat nait directement a l'etape Validation Chef : il ne
        # passe donc pas par action_soumettre(). Le Chef DSS doit malgre
        # tout recevoir le courriel de soumission. La notification ne touche
        # aucun champ de la DSS : l'etat n'est pas rejoue, et sa cle
        # d'evenement « submission » est propre a cette nouvelle demande.
        # La demande est relue dans un environnement neuf : le service
        # eventuellement rattache juste au-dessus a ete ecrit en sudo(), et
        # un cache perime ferait perdre le Chef DSS destinataire.
        self.env["dss.request"].sudo().browse(reliquat.id)._dss_notify_submission()
        # La DSS d'origine continue par le chemin NORMAL du workflow : en
        # brouillon, elle est soumise (action_soumettre, avec ses controles
        # et sa trace). Aux etapes suivantes, elle y reste : aucune
        # validation, dont celle reservee au Chef de magasin (AM-06), n'est
        # contournee.
        if self.state == "brouillon":
            # La scission est DEJA faite a ce stade : lignes reduites ou
            # deplacees, reliquat cree, courriel de soumission du reliquat
            # en file. Un echec de soumission ne doit donc pas annuler tout
            # cela. Le savepoint isole les seules ecritures de la
            # soumission : en cas d'echec, elles sont defaites, le reste
            # demeure, et l'echec est explique dans le chatter.
            try:
                with self.env.cr.savepoint():
                    # sudo(demandeur) : droits techniques du superutilisateur,
                    # mais environnement du DEMANDEUR, pour que la signature
                    # et le message restent les siens (un Chef ou le Magasin
                    # peut aussi cliquer).
                    self.sudo(
                        self.demandeur_id or self.env.user
                    ).action_soumettre()
            except (ValidationError, AccessError) as erreur:
                # Odoo 10 encapsule le message dans except_orm : str(erreur)
                # afficherait le tuple complet, d'ou value puis name.
                motif = (
                    getattr(erreur, "value", None)
                    or getattr(erreur, "name", None)
                    or u"erreur inconnue"
                )
                # Le rollback du savepoint ne vide pas le cache ORM : on
                # invalide les champs que la soumission avortee a pu ecrire.
                self.invalidate_cache(
                    ["state", "signataire_demandeur_id", "date_soumission"]
                )
                # Le courriel du reliquat a ete mis en file AVANT ce bloc,
                # donc hors du savepoint : il n'est pas annule.
                self.message_post(
                    body=(
                        u"<b>Scission effectuée, demande non soumise.</b>"
                        u"<br/>Les quantités ont été réduites au stock "
                        u"disponible et le reliquat %s a été créé ; le Chef "
                        u"DSS a reçu son courriel de soumission.<br/>"
                        u"En revanche, cette DSS n'a pas pu être soumise "
                        u"automatiquement : %s<br/>"
                        u"Elle reste en <b>brouillon</b> : complétez-la puis "
                        u"cliquez sur « Soumettre »."
                    )
                    % (lien_reliquat, html_escape(u"%s" % (motif,))),
                    subtype="mail.mt_note",
                )
        # Les deux demandes sont recontrolees une seule fois, apres toutes
        # les ecritures : a_scinder, manque_enreg, alerte_enreg et
        # resume_alerte refletent l'etat reel.
        self._rafraichir_alerte_stock()
        reliquat._rafraichir_alerte_stock()
        # env.ref("module.identifiant") : retrouve un enregistrement XML
        # par son identifiant externe (ici la vue formulaire).
        view = self.env.ref("dss_v2.view_dss_request_form")
        # Un dictionnaire renvoye par un bouton est lu par le client Web
        # comme une action : ici, ouvrir la nouvelle DSS.
        # res_model/res_id : modele et enregistrement a afficher.
        # views=[(id, "form")] : vue a utiliser.
        # target="current" : dans la meme fenetre.
        # form_view_initial_mode="edit" : ouvre directement en edition.
        return {
            "type": "ir.actions.act_window",
            "name": reliquat.name,
            "res_model": "dss.request",
            "view_mode": "form",
            "views": [(view.id, "form")],
            "res_id": reliquat.id,
            "target": "current",
            "context": {"form_view_initial_mode": "edit"},
        }

    # ------------------------------------------------------------------
    # DOUBLE VALIDATION : ACTIONS DU CHEF MAGASIN
    # ------------------------------------------------------------------
    def _check_validation_finale_access(self):
        """Contrôle l'état et l'identité pour les actions de validation finale.

        L'identité passe par _dss_role_actor("chef_magasin") : groupe Chef
        Magasin, délégation active éventuelle et séparation des tâches (ni le
        demandeur, ni le Chef DSS, ni le magasinier qui a validé la sortie).
        """
        self.ensure_one()
        if self.state != "attente_validation_finale":
            raise ValidationError(
                u"La demande doit être en Attente validation finale."
            )
        if not self.double_validation_requise:
            raise ValidationError(
                u"Cette demande n'a pas été soumise à une double validation."
            )
        return self._dss_role_actor("chef_magasin")

    @api.multi
    def action_valider_validation_finale(self):
        """Validation finale du Chef Magasin : mouvement de stock et PDF.

        C'est seulement ici que la sortie est réellement exécutée pour un
        emplacement à double validation. La signature et la date du Chef
        Magasin sont enregistrées, puis la demande passe à Approuvé (ou à
        l'attente du retour pour un Basculement client).
        """
        self.ensure_one()
        acteur, pour = self._check_validation_finale_access()

        self._dss_verifier_series_avant_validation(verifier_sortie=True)

        # Signature tracée avant la transition : elle appartient à l'étape
        # que l'on vient de franchir, comme pour le Chef et le Magasin.
        self._dss_write_workflow({
            "signataire_validation_finale_id": acteur.id,
            "date_validation_finale": fields.Datetime.now(),
            "validation_finale_pour_id": pour.id if pour else False,
        })

        # Les quantités ont été arrêtées par le magasinier : on ne les
        # recalcule pas ici (les lignes sont verrouillées dans cet état).
        #
        # sudo() est volontaire : le Chef Magasin est un groupe AUTONOME,
        # sans droits Inventory. Créer le transfert, ses mouvements et le PDF
        # avec ses propres droits lèverait une AccessError, alors que
        # l'identité et la séparation des tâches viennent d'être contrôlées
        # ci-dessus. Le message du chatter et la signature, eux, restent
        # écrits par l'utilisateur réel.
        self.sudo()._generer_mouvements_selon_sens()

        is_basculement = self.type_intervention == "basculement"
        self._dss_set_state(
            "attente_retour" if is_basculement else "approuve"
        )
        if is_basculement:
            message = (
                u"<b>%s</b> a effectué la <b>validation finale</b>. La "
                u"sortie initiale est générée et la demande est maintenant "
                u"<b>en attente de retour</b>."
            ) % html_escape(self.env.user.name)
        else:
            message = (
                u"<b>%s</b> a effectué la <b>validation finale</b> en tant "
                u"que <b>Chef Magasin</b> : mouvement de stock généré et "
                u"demande approuvée définitivement."
            ) % html_escape(self.env.user.name)
        if pour:
            message += u" (à la place de <b>%s</b>)" % html_escape(pour.name)
        self.message_post(body=message, subtype="mail.mt_note")

        # Même raison que pour les mouvements : le rendu du bon exige des
        # droits de lecture sur l'emplacement, que le Chef Magasin n'a pas.
        self.sudo()._generer_bon_livraison()
        if not is_basculement:
            self._dss_notify_stock_approval()

    @api.multi
    def action_retourner_magasin(self):
        """Retour du Chef Magasin : la demande revient au magasinier.

        Le motif est obligatoire : il est saisi dans l'assistant dédié et
        déjà écrit sur motif_retour_validation_finale avant cet appel.
        """
        self.ensure_one()
        self._check_validation_finale_access()
        motif = (self.motif_retour_validation_finale or u"").strip()
        if not motif:
            raise ValidationError(
                u"Un motif est obligatoire pour retourner la demande au "
                u"magasin."
            )

        self._dss_write_workflow({
            "retourne_par_validation_finale": True,
            "nombre_retours_validation_finale":
                self.nombre_retours_validation_finale + 1,
        })
        # Retour à l'étape Stock : le magasinier corrige puis revalide.
        self._dss_set_state("valide_magasin")
        # La demande est de nouveau AVANT la validation Magasin : le stock
        # fige n'a plus de sens, on le retire et on recalcule les alertes.
        self._dss_defiger_stock_validation_magasin()
        self.message_post(
            body=(
                u"<b>%s</b> a retourné la demande au magasin.<br/>"
                u"<b>Motif :</b> %s<br/>"
                u"<b>Nombre de retours :</b> %s"
            ) % (
                html_escape(self.env.user.name),
                html_escape(motif).replace("\n", "<br/>"),
                self.nombre_retours_validation_finale,
            ),
            subtype="mail.mt_note",
        )
        self._dss_notify_final_validation_return()

    @api.multi
    def action_open_wizard_validation_finale_retour(self):
        """Ouvre l'assistant qui recueille le motif du retour au magasin."""
        self.ensure_one()
        self._check_validation_finale_access()
        return {
            "type": "ir.actions.act_window",
            "name": u"Retourner au magasin",
            "res_model": "dss.validation.finale.retour.wizard",
            "view_mode": "form",
            "target": "new",
            "context": {"default_request_id": self.id},
        }

    # ------------------------------------------------------------------
    # RETOUR DE MATÉRIEL DU BASCULEMENT CLIENT
    # ------------------------------------------------------------------
    def _check_basculement_return_access(self, expected_states):
        """Contrôle le type, l'étape et le rôle pour le retour Basculement."""
        self.ensure_one()
        if self.type_intervention != "basculement":
            raise ValidationError(
                u"Cette action est réservée à une intervention de type "
                u"Basculement client."
            )
        if self.state not in expected_states:
            raise ValidationError(
                u"Le retour du Basculement ne peut pas être traité dans "
                u"l'état actuel de la demande."
            )
        # Le groupe est revérifié côté serveur : masquer le bouton dans la vue
        # ne protège pas contre un appel RPC direct à cette méthode.
        if self.env.uid != SUPERUSER_ID and not self.env.user.has_group(
            "dss_v2.group_dss_magasin"
        ):
            raise AccessError(
                u"Seul un utilisateur du groupe DSS / Magasin peut traiter "
                u"le retour d'un Basculement client."
            )

    def _action_open_main_form(self):
        """Rouvre la fiche DSS standard, sans conserver le mode édition."""
        self.ensure_one()
        view = self.env.ref("dss_v2.view_dss_request_form")
        context = dict(self.env.context)
        context["form_view_initial_mode"] = "view"
        return {
            "type": "ir.actions.act_window",
            "name": self.name,
            "res_model": "dss.request",
            "view_mode": "form",
            "views": [(view.id, "form")],
            "res_id": self.id,
            "target": "current",
            "context": context,
        }

    def _action_open_return_form(self):
        """Ouvre la vue dédiée où seules les données de retour sont éditables."""
        self.ensure_one()
        view = self.env.ref("dss_v2.view_dss_request_return_form")
        context = dict(self.env.context)
        # Cette clé de contexte demande au client Web Odoo 10 d'ouvrir le
        # formulaire en édition. La vue reste en lecture seule pour l'en-tête ;
        # seuls les champs autorisés des lignes sont modifiables.
        context["form_view_initial_mode"] = "edit"
        return {
            "type": "ir.actions.act_window",
            "name": u"Retour de matériel - %s" % self.name,
            "res_model": "dss.request",
            "view_mode": "form",
            "views": [(view.id, "form")],
            "res_id": self.id,
            "target": "current",
            "context": context,
        }

    @api.multi
    def action_initier_retour(self):
        """Passe en saisie du retour, ou rouvre une saisie déjà initiée."""
        self.ensure_one()
        self._check_basculement_return_access(
            ("attente_retour", "saisie_retour")
        )
        if self.state == "attente_retour":
            self._dss_set_state("saisie_retour")
            self.message_post(
                body=(
                    u"<b>%s</b> a initié le retour de matériel. La sortie "
                    u"initiale est verrouillée ; la quantité retournée et "
                    u"l'observation peuvent maintenant être renseignées."
                ) % html_escape(self.env.user.name),
                subtype="mail.mt_note",
            )
        # Un second appel à l'état saisie_retour ne change rien et ne crée
        # aucun doublon : il rouvre simplement l'écran de saisie.
        return self._action_open_return_form()

    @api.multi
    def action_confirmer_retour(self):
        """Valide les quantités et enregistre le vrai transfert de retour."""
        self.ensure_one()
        self._check_basculement_return_access(("saisie_retour",))

        lignes_retour = []
        for line in self.line_ids:
            # Les contraintes de ligne refusent déjà les nombres négatifs, mais
            # ce contrôle métier utilise la même précision que le reste du module.
            if float_compare(
                line.qty_retour, 0.0, precision_digits=2
            ) < 0:
                raise ValidationError(
                    u"La quantité retournée ne peut pas être négative pour %s."
                    % line.product_id.name
                )
            if float_compare(
                line.qty_retour, 0.0, precision_digits=2
            ) <= 0:
                # Une ligne laissée à zéro ne produit aucun mouvement.
                continue
            if (
                not line.is_retour_complement
                and float_compare(
                    line.qty_retour,
                    line.qty_sortie,
                    precision_digits=2,
                ) > 0
            ):
                raise ValidationError(
                    u"La quantité retournée pour %s (%s) ne peut pas dépasser "
                    u"la quantité sortie (%s)."
                    % (
                        line.product_id.name,
                        line.qty_retour,
                        line.qty_sortie,
                    )
                )
            # Une ligne supplémentaire n'a volontairement pas de plafond : elle
            # correspond à du matériel qui ne figurait pas dans la sortie.
            lignes_retour.append(line)

        if not lignes_retour:
            raise ValidationError(
                u"Veuillez renseigner au moins une quantité retournée "
                u"strictement positive avant de confirmer."
            )

        # Cette méthode crée et termine un stock.picking Odoo avec ses
        # stock.move. Elle ne modifie jamais directement les stock.quant.
        picking = self._generer_mouvement_retour_basculement(lignes_retour)
        # Le contexte identifie l'écriture technique autorisée après création
        # du picking ; l'en-tête reste readonly pour tout autre appel.
        self.with_context(dss_return_confirmation=True).write({
            "picking_retour_id": picking.id,
            "signataire_retour_id": self.env.user.id,
            "date_confirmation_retour": fields.Datetime.now(),
        })
        self._dss_set_state("retour_effectue")

        recap = []
        for line in lignes_retour:
            suffixe = (
                u" (article supplémentaire)"
                if line.is_retour_complement
                else u""
            )
            recap.append(
                u"\u2022 %s%s : quantité retournée %s"
                % (
                    html_escape(line.product_id.name or ""),
                    suffixe,
                    line.qty_retour,
                )
            )
        self.message_post(
            body=(
                u"<b>%s</b> a confirmé le retour de matériel.<br/>"
                u"Transfert Odoo : <b>%s</b><br/>%s"
            ) % (
                html_escape(self.env.user.name),
                html_escape(picking.name or ""),
                u"<br/>".join(recap),
            ),
            subtype="mail.mt_note",
        )
        return self._action_open_main_form()

    @api.multi
    def action_cloturer_basculement(self):
        """Clôture le Basculement, uniquement après son retour effectué."""
        self.ensure_one()
        self._check_basculement_return_access(("retour_effectue",))
        if (
            not self.picking_retour_id
            or self.picking_retour_id.state != "done"
        ):
            raise ValidationError(
                u"La clôture exige un mouvement de retour Odoo terminé."
            )

        self._dss_set_state("cloture")
        self.message_post(
            body=(
                u"<b>%s</b> a clôturé la demande de Basculement client "
                u"après confirmation du retour de matériel."
            ) % html_escape(self.env.user.name),
            subtype="mail.mt_note",
        )
        # Réutilise la notification de clôture existante, sans créer un second
        # circuit d'e-mails. Les anciens wizards restent réservés à approuve.
        self._dss_notify_closure()
        return self._action_open_main_form()

    @api.multi
    def action_rejeter(self):
        """Rejette la demande et ajoute le motif au chatter s'il a été saisi.

        Cas particulier de la double validation : un rejet du magasinier
        lorsqu'il attend la validation finale renvoie DIRECTEMENT la demande
        en brouillon (le circuit est terminé, le Chef Magasin n'a plus rien à
        valider). Le motif est conservé, l'indicateur de double validation
        est remis à zéro, le demandeur reçoit le courriel habituel et le Chef
        DSS une alerte purement informative. Le circuit de rejet normal, sans
        double validation, reste inchangé.
        """
        for rec in self:
            rec._check_rejet_access()
            previous_state = rec.state
            rejet_final = (
                previous_state == "attente_validation_finale"
                and rec.double_validation_requise
            )
            if rejet_final:
                # L'indicateur est protégé : seule une action du workflow
                # peut l'écrire. On l'efface AVANT de repasser en brouillon,
                # pour qu'une nouvelle soumission reparte d'un circuit propre.
                rec._dss_write_workflow({"double_validation_requise": False})
                rec._dss_set_state("brouillon")
                # Retour au brouillon : la demande redevient une DSS en
                # attente. Le figeage est efface et les alertes recalculees.
                rec._dss_defiger_stock_validation_magasin()
            else:
                # Passage obligé par _dss_set_state() : write() refuse
                # l'écriture directe du champ state.
                rec._dss_set_state("rejete")
            # Le motif est facultatif ; les deux branches produisent un message adapté.
            # Le motif vient d'une saisie libre : il est échappé avant l'injection
            # HTML, puis ses retours à la ligne deviennent des sauts de ligne.
            if rec.motif_rejet:
                rec.message_post(
                    body=(
                        u"<b>%s</b> a rejeté la demande.<br/>"
                        u"<b>Motif :</b> %s"
                    ) % (
                        html_escape(self.env.user.name),
                        html_escape(rec.motif_rejet).replace("\n", "<br/>"),
                    ),
                    subtype="mail.mt_note",
                )
            else:
                rec.message_post(
                    body=(
                        u"<b>%s</b> a rejeté la demande."
                    ) % html_escape(self.env.user.name),
                    subtype="mail.mt_note",
                )
            if rejet_final:
                # Message explicite sur le retour au brouillon.
                rec.message_post(
                    body=(
                        u"La demande est remise en <b>brouillon</b> : la "
                        u"validation finale n'est plus requise. Le motif de "
                        u"rejet est conservé."
                    ),
                    subtype="mail.mt_note",
                )
            # Courriel au demandeur (même routage que le rejet normal ;
            # l'étape finale a sa propre clé d'événement).
            rec._dss_notify_rejection(previous_state)
            if rejet_final:
                # Alerte informative au Chef DSS : il n'a aucune action à
                # faire, la demande est déjà revenue au demandeur.
                rec._dss_notify_final_rejection_alert()

    @api.multi
    def _check_rejet_access(self):
        """Vérifie le droit de rejet selon l'étape du workflow."""
        self.ensure_one()
        # Un titulaire en délégation active ne rejette pas lui-même : son
        # suppléant le fait. Le contrôle ne vise jamais le suppléant.
        self._dss_check_titulaire_delegue()
        if self.state == "valide_chef":
            # Même fonction centrale que la validation : Chef DSS assigné ou
            # son suppléant désigné par une délégation active, avec la
            # séparation des tâches.
            self._dss_role_actor("chef_service")
        elif self.state == "valide_magasin":
            if (
                self.env.uid != SUPERUSER_ID
                and not self.env.user.has_group("dss_v2.group_dss_magasin")
            ):
                raise AccessError(
                    u"Seul un utilisateur du groupe DSS / Magasin peut rejeter cette demande."
                )
        elif self.state == "attente_validation_finale":
            # Double validation : le magasinier qui a préparé la sortie peut
            # encore rejeter avant le passage du Chef Magasin.
            if not self.double_validation_requise:
                raise AccessError(
                    u"Cette demande n'a pas été soumise à une double "
                    u"validation : le rejet est impossible à cette étape."
                )
            if (
                self.env.uid != SUPERUSER_ID
                and not self.env.user.has_group("dss_v2.group_dss_magasin")
            ):
                raise AccessError(
                    u"Seul un utilisateur du groupe DSS / Magasin peut rejeter "
                    u"cette demande."
                )
        else:
            raise AccessError(
                u"La demande ne peut pas être rejetée dans cet état."
            )

    @api.multi
    def action_open_wizard_rejeter(self):
        """Ouvre le wizard temporaire utilisé pour saisir le motif de rejet."""
        # Une action fenêtre Odoo doit ici être liée à une seule demande.
        self.ensure_one()
        self._check_rejet_access()
        # Le dictionnaire retourné décrit au client Web le formulaire modal à ouvrir.
        return {
            "type": "ir.actions.act_window",
            "name": "Motif du rejet",
            "res_model": "dss.rejet.wizard",
            "view_mode": "form",
            "target": "new",
            "context": {"default_request_id": self.id},
        }

    @api.multi
    def action_renvoyer_demandeur(self):
        """Autorise le Chef à remettre au demandeur une demande précédemment rejetée."""
        for rec in self:
            # Seule une demande rejetée peut revenir au demandeur pour correction.
            if rec.state != "rejete":
                raise ValidationError(
                    "Seule une demande rejetee peut etre renvoyee au demandeur."
                )
            # Identité par la fonction centrale : Chef assigné au service ou
            # son suppléant actif. Le renvoi n'étant pas une validation, les
            # contrôles de séparation des tâches sont neutralisés.
            rec._dss_check_titulaire_delegue()
            acteur, pour = rec._dss_role_actor(
                "chef_service", check_separation=False
            )
            # Le destinataire du renvoi est le propriétaire de la demande.
            demandeur = rec.demandeur_id
            nom_demandeur = demandeur.name if demandeur else "demandeur"
            # Mémorise le motif du rejet : le champ est remis à zéro juste
            # après, mais le courriel de renvoi doit toujours le citer.
            motif_precedent = rec.motif_rejet
            # Réinitialise les traces du circuit précédent : sans cela, la
            # demande renvoyée en brouillon conserve l'écart, le motif de rejet
            # et les signatures des étapes déjà franchies (point 14.2).
            # Écriture via le contexte du workflow : la demande est encore
            # rejetée, donc verrouillée pour une écriture directe.
            rec._dss_write_workflow(
                {
                    "has_ecart": False,
                    "is_qty_modified": False,
                    "motif_rejet": False,
                    "signataire_chef_id": False,
                    "date_validation_chef": False,
                    "validation_chef_pour_id": False,
                    "signataire_magasin_id": False,
                    "date_validation_magasin": False,
                }
            )
            # Remet la demande en brouillon avant d'ajouter la trace du renvoi au chatter.
            # _dss_set_state() est le passage obligé : write() refuse une
            # écriture directe du champ state.
            rec._dss_set_state("brouillon")
            message = (
                u"<b>%s</b> a renvoyé la demande au demandeur <b>%s</b>."
            ) % (
                html_escape(acteur.name),
                html_escape(nom_demandeur),
            )
            if pour:
                message += (
                    u" (renvoi effectué à la place de <b>%s</b>, absent)"
                ) % html_escape(pour.name)
            rec.message_post(body=message, subtype="mail.mt_note")
            rec._dss_notify_return_to_requester(motif_precedent)

    @api.multi
    def action_open_wizard_auto_validation(self):
        """Ouvre l'assistant d'auto-validation du Chef demandeur."""
        self.ensure_one()
        return {
            "type": "ir.actions.act_window",
            "name": "Valider ma propre demande",
            "res_model": "dss.auto_validation.wizard",
            "view_mode": "form",
            "target": "new",
            "context": {"default_request_id": self.id},
        }

    @api.multi
    def _dss_valider_par_chef_demandeur(self):
        """Applique la validation par le Chef de sa propre demande.

        Point unique de la transition d'auto-validation, partagé par
        action_auto_valider_chef() (assistant, depuis le brouillon),
        action_soumettre() (le Chef soumet sa demande) et le filet de
        action_valider_chef() (demande déjà bloquée en Validation Chef).
        L'appelant a déjà vérifié que l'utilisateur est bien le Chef
        demandeur.
        """
        self.ensure_one()
        user = self.env.user
        # Passage obligé par _dss_set_state(), puis signature et indicateur
        # via le contexte du workflow.
        self._dss_set_state("valide_magasin")
        now = fields.Datetime.now()
        vals = {
            "signataire_chef_id": user.id,
            "date_validation_chef": now,
            "auto_validee_chef": True,
        }
        # L'assistant part du brouillon : aucune soumission n'a rempli la case
        # DEMANDEUR du bon. Le Chef y signe donc sa propre demande. Une demande
        # déjà soumise (Soumettre, filet de action_valider_chef) garde sa
        # signature et sa date d'origine.
        if not self.signataire_demandeur_id:
            vals["signataire_demandeur_id"] = user.id
            vals["date_soumission"] = now
        self._dss_write_workflow(vals)
        self.message_post(
            body=(
                u"<b>%s</b> a créé et validé sa propre demande "
                u"(auto-validation) : elle passe directement à l'étape "
                u"<b>Validation Stock</b>."
            ) % html_escape(user.name),
            subtype="mail.mt_note",
        )
        # Evenement dedie : le Magasin doit savoir que le demandeur et le
        # validateur sont le meme Chef, et qu'aucune validation hierarchique
        # n'a precede son propre controle.
        self._dss_notify_auto_validation()

    @api.multi
    def action_auto_valider_chef(self):
        """Validation par le Chef de sa propre demande (specification, 12).

        Seul point d'entree qui contourne la separation des taches de
        _dss_role_actor() : l'appel vient de l'assistant dedie, et les
        controles ci-dessous verifient que l'utilisateur est bien le Chef du
        service ET le demandeur. La demande passe directement en
        Validation Stock, avec l'indicateur auto_validee_chef.
        """
        for rec in self:
            if rec.state != "brouillon":
                raise ValidationError(
                    u"Seule une demande en brouillon peut être auto-validée "
                    u"par son Chef."
                )
            if not rec.line_ids:
                raise ValidationError(
                    u"Ajoutez au moins un article avant d'auto-valider la demande."
                )
            user = self.env.user
            chef_user = (
                rec.service_demandeur_id.dss_chef_id
                if rec.service_demandeur_id
                else False
            )
            if self.env.uid != SUPERUSER_ID:
                if (
                    not chef_user
                    or chef_user != user
                    or rec.demandeur_id != user
                ):
                    raise AccessError(
                        u"Seul le Chef du service concerné, lorsque la demande "
                        u"est la sienne, peut utiliser l'auto-validation."
                    )
                if not user.has_group("dss_v2.group_dss_chef"):
                    raise AccessError(
                        u"L'auto-validation est réservée au groupe DSS / Chef."
                    )
                # Un Chef qui a delegue ses taches pendant la periode ne
                # valide pas davantage sa propre demande.
                rec._dss_check_titulaire_delegue()
            # Transition commune aux trois chemins (assistant, Soumettre,
            # filet de Valider Chef).
            rec._dss_valider_par_chef_demandeur()

    @api.multi
    def action_open_modifier_qte_sortie(self):
        """Ouvre le wizard temporaire de modification des quantités de stock."""
        self.ensure_one()
        # Contrôle du rôle : voir le commentaire de action_valider_magasin().
        if self.env.uid != SUPERUSER_ID and not self.env.user.has_group(
            "dss_v2.group_dss_magasin"
        ):
            raise AccessError(
                u"Seul un utilisateur du groupe DSS / Magasin peut modifier "
                u"les quantités de stock."
            )
        # Contrôle de l'étape : le magasin ajuste les quantités uniquement
        # lorsqu'il prépare la sortie, donc à l'état valide_magasin.
        # Avant, il n'a rien à ajuster ; après (approuve / cloture), l'ajustement
        # fausserait l'historique et les mouvements déjà enregistrés.
        if self.state != "valide_magasin":
            raise ValidationError(
                u"Les quantités ne peuvent être modifiées qu'à l'étape "
                u"Validation Stock."
            )
        return {
            "type": "ir.actions.act_window",
            "name": "Modifier Qte",
            "res_model": "dss.qty.sortie.wizard",
            "view_mode": "form",
            "target": "new",
            "context": {"default_request_id": self.id},
        }

    @api.multi
    def action_open_wizard_cloture(self):
        """Ouvre le wizard de clôture normale réservé au demandeur d'origine."""
        self.ensure_one()
        if self.state != "approuve":
            raise ValidationError(
                u"Seule une demande approuvée peut être clôturée."
            )
        demandeur = (
            self.demandeur_id
            or self.signataire_demandeur_id
            or self.create_uid
        )
        if self.env.uid != SUPERUSER_ID and self.env.user != demandeur:
            raise AccessError(
                "Seul le demandeur d'origine peut clôturer cette DSS."
            )
        return {
            "type": "ir.actions.act_window",
            "name": "Cloturer la demande",
            "res_model": "dss.cloture.wizard",
            "view_mode": "form",
            "target": "new",
            "context": {
                "default_request_id": self.id,
                "default_is_exception": False,
            },
        }

    @api.multi
    def action_open_wizard_cloture_exception(self):
        """Ouvre le wizard de clôture exceptionnelle réservé au groupe Chef."""
        self.ensure_one()
        # Le groupe est vérifié côté serveur, pas uniquement dans la vue XML.
        if not self.env.user.has_group("dss_v2.group_dss_chef"):
            raise AccessError(
                "Seul un utilisateur du groupe DSS / Chef peut effectuer une clôture exceptionnelle."
            )
        if self.state != "approuve":
            raise ValidationError("Seule une DSS approuvée peut être clôturée.")
        return {
            "type": "ir.actions.act_window",
            "name": "Clôture exceptionnelle",
            "res_model": "dss.cloture.wizard",
            "view_mode": "form",
            "target": "new",
            "context": {
                "default_request_id": self.id,
                "default_is_exception": True,
            },
        }

    @api.multi
    def action_open_wizard_chef(self):
        """Ouvre le wizard de confirmation de la validation Chef."""
        self.ensure_one()
        return {
            "type": "ir.actions.act_window",
            "name": "Confirmation de validation",
            "res_model": "dss.validation.chef.wizard",
            "view_mode": "form",
            "target": "new",
            "context": {"default_request_id": self.id},
        }

    @api.multi
    def action_open_wizard_stock(self):
        """Ouvre le wizard de confirmation de la validation Stock."""
        self.ensure_one()
        return {
            "type": "ir.actions.act_window",
            "name": "Confirmation de validation",
            "res_model": "dss.validation.stock.wizard",
            "view_mode": "form",
            "target": "new",
            "context": {"default_request_id": self.id},
        }