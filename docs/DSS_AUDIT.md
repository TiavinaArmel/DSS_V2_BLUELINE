# Audit lecture seule — dss_v2 (Odoo 10 / Python 2.7)

Base : `docs/DSS_SPEC_DOUBLE_VALIDATION.md` · Module v2.22 · **aucun fichier métier modifié**. Rien de la double validation n'existe encore : aucun champ « double validation » sur `stock.location`, aucun état `attente_validation_finale`, aucun groupe Chef Magasin.

> **Instantané.** Cet audit décrit l'état du module **avant** les fondations (commit `615b69b`). Il reste la référence de l'existant (workflow, rejet, notifications, verrous). Pour l'état courant — ce qui a été ajouté en 2.1 → 2.6, les corrections et les tests — voir `docs/DSS_PROGRESS.md`.

## A. Modèles, états, actions, groupes

Modèles : `dss.request` (`models/dss_request.py`), `dss.request.line`, `dss.service`, `dss.notification.log` (`dss_notification.py`) ; assistants : `dss.rejet.wizard`, `dss.qty.sortie.wizard(+.line)`, `dss.cloture.wizard(+.line)`, `dss.validation.chef.wizard`, `dss.validation.stock.wizard` ; extension additive `product.product.name_search`. `state` = 9 valeurs (`dss_request.py::state`, l.50) : `brouillon`, `valide_chef`, `valide_magasin`, `attente_retour`, `saisie_retour`, `retour_effectue`, `approuve`, `cloture`, `rejete`. Défaut `brouillon`.
Actions (`dss_request_workflow.py`) : `action_soumettre`, `action_valider_chef`, `action_valider_magasin`, `action_rejeter` + `_check_rejet_access`, `action_open_wizard_rejeter`, `action_renvoyer_demandeur`, `action_open_modifier_qte_sortie`, `action_open_wizard_cloture`, `action_open_wizard_cloture_exception`, `action_open_wizard_chef`, `action_open_wizard_stock`, `action_initier_retour`, `action_confirmer_retour`, `action_cloturer_basculement`. Techniques : `_dss_set_state`, `_dss_write_workflow`, `_check_locked_state_write`, `_check_basculement_return_readonly`, `_dss_write_is_workflow` (`dss_request.py`) ; `_prepare_quantities_before_stock_validation`, `_check_lines_have_positive_quantity`, `_check_basculement_return_access`.
Groupes (`security/dss_security.xml`, **aucun `implied_ids`**) : `group_dss_demandeur`, `group_dss_chef`, `group_dss_magasin`, `group_dss_securite`. ACL `ir.model.access.csv` : `dss.request` R/W/C Demandeur, R/W Chef, R/W Magasin, R Securite ; `dss.service` R/W/C/D Chef ; `dss.notification.log` système seulement.

## B. Rejet

`action_rejeter` : `_check_rejet_access` → `_dss_set_state("rejete")` → chatter → `_dss_notify_rejection(previous_state)`.

| état précédent | destinataire | clé (event) | méthode d'envoi |
|---|---|---|---|
| `valide_chef` | demandeur seul (`_dss_requester_emails`) | `chef_rejection` | `_dss_notify_rejection` → `_dss_notify_workflow` → `_dss_notify_once` |
| `valide_magasin` | demandeur + groupe `group_dss_chef` (`_dss_group_emails`) | `stock_rejection` | idem |
| tout autre | aucun | — | branche par défaut : `_logger.warning` puis `continue` (état déjà passé à `rejete`, aucun mail, aucun message chatter) |

`_check_rejet_access` : `valide_chef` = chef assigné uniquement (`service_demandeur_id.dss_chef_id`, **sans** `has_group`) ; `valide_magasin` = groupe Magasin ; sinon `AccessError`.
Template : **un seul** `mail.template` (`dss_v2.mail_template_dss_workflow`) ; différenciation par `dss_event_key` en contexte.
`dss.notification.log` est écrit **avec sudo** : `Log = self.env["dss.notification.log"].sudo()` (`_dss_notify_once`), `mail.mail` créé en `sudo()`, le tout dans `self.env.cr.savepoint()` avec exception avalée ; contrainte `unique(request_id, event_key)` = anti-doublon (donc un événement n'est notifié qu'**une fois** par demande).

## C. Validation du magasin (`action_valider_magasin`)

1. Contrôle serveur `has_group("dss_v2.group_dss_magasin")` (sauf `SUPERUSER_ID`).
2. `state == "valide_magasin"` exigé, sinon `ValidationError`.
3. Écriture directe `signataire_magasin_id` + `date_validation_magasin` (autorisée par la branche « magasin + valide_magasin » de `_check_locked_state_write`).
4. Si `basculement` : `line_ids.write({"qty_retour": 0.0})`.
5. `_prepare_quantities_before_stock_validation` : si `is_qty_modified` faux → `qty_sortie = qty_demandee`, `qty_retour = 0` ; puis `has_ecart` = écart `qty_sortie + qty_retour` vs `qty_demandee`.
6. Routage des mouvements sur `sens_mouvement` (`Sortie`, `Entree`, `Sortie + Entree`, `Transfert`) ; `basculement` = sortie seule.
7. `_dss_set_state("approuve")` — ou `attente_retour` pour un basculement — puis `message_post`, `_generer_bon_livraison()` (PDF + pièce jointe) et `_dss_notify_stock_approval()` sauf basculement.

Création des mouvements (`dss_request_stock.py`) : `_generer_mouvement_sortie` / `_generer_mouvement_entree` / `_generer_mouvement_transfert` utilisent **`self.env` → droits de l'utilisateur, pas de sudo** : contrôle `stock.quant.read_group` (erreur « Quantite insuffisante »), `stock.picking.create`, `stock.move.create`, puis `action_confirm()` / `action_assign()` / `action_done()`. Les retours (`_generer_mouvement_retour_cloture`, `_generer_mouvement_retour_basculement`) utilisent `self.sudo()`.

## D. Quantités sorties

**Oui, enregistrées sur `dss.request.line`** par `dss.qty.sortie.wizard.action_valider` (`request_line.write({...})`) : champs `qty_sortie`, `qty_retour`, `motif_ecart` (+ `qty_demandee` remise à 0 pour un retour matériel) ; sur la demande : `is_qty_modified`, `has_ecart`. Verrou existant : `dss.request.line._check_locked_quantity_write` n'autorise que `brouillon` et `valide_magasin` (+ `saisie_retour` pour `qty_retour`) → tout nouvel état est verrouillé par défaut (bon point pour la spec §5).

## E. Renvoi au demandeur (`action_renvoyer_demandeur`)

Seuls contrôles : `has_group("dss_v2.group_dss_chef")` **et** `state == "rejete"`. **Pas de contrôle du chef assigné au service** (contredit la spec §13) : le filtrage par service ne vient que de la record rule `rule_dss_request_chef`. Aucun `sudo()` ; réinitialisations via `_dss_write_workflow` (`with_context`), motif mémorisé avant remise à zéro, mail `_dss_notify_return_to_requester(motif_precedent)`.

## F. `write()` / `create()` et champ `state`

`dss.request.create()` : force `demandeur_id = env.user` (ou `dss_user_id` si uid=1), service via `sudo().search` sur `dss_demandeurs_ids`, numéro de séquence ; aucun contrôle de groupe (l'ACL limite la création au Demandeur/système).
`dss.request.write()` : `_check_basculement_return_readonly` → `_check_locked_state_write` (bypass `SUPERUSER_ID`, `base.group_system`, contexte workflow, clés `message_*`) → garde-fou `state` (`AccessError` sauf uid=1 ou contexte `dss_workflow_write`) → `bci` nettoyé → `demandeur_id` / `service_demandeur_id` réservés admin + trace chatter.
`dss.request.line.write()` : `_check_locked_quantity_write` + restrictions basculement.
Champs de validation (`signataire_chef_id`, `date_validation_chef`, `signataire_magasin_id`, `date_validation_magasin`, `signataire_retour_id`, …) : `readonly=True` en Python, **aucun attribut `states=`** nulle part ; `state` n'est **pas** `readonly=True` en Python, et la vue l'affiche en `statusbar` sans `readonly`.
Un utilisateur avec ACL write peut-il changer `state` par RPC direct ? Pas par un `write({'state': ...})` simple (garde-fou), **mais** : (a) `uid=1` et `base.group_system` passent ; (b) le garde-fou repose sur la seule clé de contexte non signée `dss_workflow_write` → tout code qui contrôle le contexte (action serveur, `with_context` d'un autre module, contexte RPC selon déploiement) contourne ; (c) n'importe quel `sudo()` force uid=1. À confirmer sur le déploiement réel.

## G. Blocage « service sans chef » (existe, hors périmètre — description)

1. `action_soumettre` : refuse si `service_demandeur_id` vide, si `dss_chef_id` vide, ou si le chef est inactif / hors `group_dss_chef` (« Veuillez contacter votre supérieur… »).
2. `dss.service._check_dss_chef` (contrainte) : un service **doit** avoir un chef actif du groupe Chef.
3. `action_valider_chef` : refuse si le chef assigné n'est pas l'utilisateur courant. Aucun de ces contrôles ne concerne un Chef Magasin : la validation finale n'a aujourd'hui aucune règle « validateur manquant ».

## H. PDF / rapports

- `dss_v2.report_bon_livraison_document` (action `action_report_bon_livraison`, `qweb-pdf`, `paperformat_dss_a5` A5 paysage) — généré par `_generer_bon_livraison` (`dss_request_bon_livraison.py`), appelé depuis `action_valider_magasin` et `action_imprimer_bon_livraison` (uniquement si `state == "approuve"`). Pièce jointe `Bon_Livraison_<name>.pdf` sur `dss.request`, remplacée si elle existe, chatter seulement à la première création. Second rapport : `dss_v2.report_bon_retour_document` (Bon de retour, `groups_id` Magasin) — `_generer_bon_retour` + `action_imprimer_bon_retour`, rendu protégé par `report.dss_v2.report_bon_retour_document.render_html`, pièce jointe `Bon_Retour_<name>.pdf`.
- Données de validation : colonnes **LE DEMANDEUR / CHEF DSS / MAGASINIER** (nom + date, cases cochées si signataire) puis **SECURITE** et **RECU PAR** = simples lignes de signature vierges ; enfin « Etat DSS » (`t-field="o.state"`). Aucune colonne « validation finale » : le bloc SECURITE est le point d'ancrage naturel de la nouvelle signature.

## I. Où les états sont listés

1. `dss_request.py::state` (source unique des libellés) ; `views/dss_request_views.xml` : `statusbar_visible` (formulaire principal **et** `view_dss_request_return_form`) + `attrs` de tous les boutons ; `views/dss_request_search_views.xml` : filtres `chef_filter_a_valider` (`valide_chef`), `chef_filter_a_cloturer`/`magasin_filter_approuvees_a_remettre` (`approuve`), `chef_filter_rejetees` (`rejete`), `magasin_filter_a_valider_stock` (`valide_magasin`), `group_by_state`.
2. `views/dss_group_menus.xml` : domaine `[('state','=','approuve')]` du menu Sécurité.
3. Garde-fous Python : `_check_locked_state_write` (`brouillon`, `valide_magasin`, `saisie_retour`), `_check_basculement_return_readonly` (4 états de retour), `dss.request.line._check_locked_quantity_write`, `dss.request.line.create`, `_check_basculement_return_access`.
4. `report/dss_report.xml` : `t-field="o.state"` ; aucune condition d'état dans le QWeb.
5. Cron : aucun état — `data/dss_cron.xml` ne contient que la purge des mails.
6. `dss_notification._dss_selection_label("state", …)` : libellé repris automatiquement dans les mails.

## J. Un chef peut-il créer une demande ?

**Non, pas en l'état** : aucun `implied_ids` (Chef n'implique pas Demandeur), ACL `dss.request` create = Demandeur seulement (Chef = `1,1,0,0`), record rule Chef limitée à son service, et `create()` / `action_soumettre` exigent que l'utilisateur figure dans `dss.service.dss_demandeurs_ids`. Un chef non inscrit obtient « Veuillez contacter votre supérieur de département… » à la soumission. La spec §12 demandera donc d'accorder création + groupe Demandeur au chef concerné.

## K. Templates de mail et vues/menus à adapter

- Mails : **un seul** template `dss_v2.mail_template_dss_workflow` (`data/dss_mail_templates.xml`), sujet `DSS <name> - <action> - <type>`, corps piloté par `dss_event_key` (`submission`, `chef_validation`, `chef_auto_validation`, `chef_rejection`, `stock_rejection`, `stock_approval`, `return_to_requester`, `closure`). Tout nouveau mail = nouvelle clé d'événement + ligne `dss.notification.log` (contrainte d'unicité par événement).
- Vues/menus : `dss_request_views.xml` (statusbar, boutons, bannière rejet, vue retour), `dss_request_search_views.xml` (filtres + `search_default_*`), `dss_group_menus.xml` (+ actions « À valider Chef Magasin »), `dss_request_display_views.xml` (indicateur `is_magasin_user` masqué), `dss_validation_wizard_views.xml` (+ wizard validation finale), `dss_qty_sortie_wizard_views.xml`, `report/dss_report.xml` (colonne validation finale + mention délégation), `security/dss_security.xml` + `ir.model.access.csv` + `dss_record_rules.xml` (nouveau groupe + ACL + règle), `data/dss_mail_templates.xml`, `views/dss_menu.xml` si un menu dédié est voulu.
