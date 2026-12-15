# DSS — Fondations de la double validation (2.1 → 2.6), suivi jusqu'à la 2.35

Documentation de référence de ce qui a été posé entre `615b69b` et `f168bee`.
Périmètre : **données, sécurité, verrous uniquement**. Aucune logique de flux :
pas de bouton, pas de transition, pas d'assistant de validation finale.

Sources : `docs/DSS_SPEC_DOUBLE_VALIDATION.md` (spécification) ·
`docs/DSS_AUDIT.md` (état initial, instantané **avant** travaux).

## 1. Chronologie des commits

| commit | contenu |
|---|---|
| `615b69b` | 2.1 — groupe Chef Magasin indépendant, ACL, règles de visibilité |
| `06e597c` | 2.2 — indicateur sur `stock.location`, état `attente_validation_finale`, 8 champs |
| `7497d38` | 2.3 — modèle `dss.delegation` + fonction centrale `_dss_role_actor()` |
| `32e0ecb` | 2.4 — verrou des champs de validation et de `state` |
| `0235468` | 2.5 — `dss_chef_id` réservé à l'administrateur |
| `d7d7453` | 2.6 — nouvel état dans les vues, filtres et menus |
| `2307999` | 2.3 (correction) — visibilité du suppléant par Many2many stocké + tâche planifiée |
| `f168bee` | tests des fondations + ce journal |

<!-- dispatché vers : 10-historique-des-versions.md, 26/11/2026 -->

## 2. Noms définitifs

| élément | nom | fichier |
|---|---|---|
| groupe | `group_dss_chef_magasin` (« DSS / Chef Magasin »), **sans** `implied_ids` | `security/dss_security.xml` |
| état | `attente_validation_finale` (« Attente validation finale ») | `models/dss_request.py` (sélection `state`) |
| fonction centrale | `dss.request._dss_role_actor(role, user=None)` → `(acteur, titulaire remplacé ou False)` | `models/dss_delegation.py` |
| lookups | `_dss_active_delegation()`, `_dss_sync_suppleance_services()`, `_dss_cron_sync_suppleances()` | `models/dss_delegation.py` |
| modèle | `dss.delegation` (titulaire, suppléant, rôle, service, début, fin, actif, motif) | `models/dss_delegation.py` |
| tâche planifiée | « DSS - Synchro des suppléances » (quotidienne) | `data/dss_cron.xml` |

Champs ajoutés à `dss.request` (2.2) : `double_validation_requise` (stocké,
lecture seule), `signataire_validation_finale_id`, `date_validation_finale`,
`validation_finale_pour_id` (« pour le compte de »),
`retourne_par_validation_finale`, `nombre_retours_validation_finale`,
`motif_retour_validation_finale`, `auto_validee_chef`.
« Magasin validé par / date » réutilise les champs existants
`signataire_magasin_id` et `date_validation_magasin` (aucun doublon créé).

<!-- dispatché vers : 00-glossaire.md, 02-models/01-dss-request.md, 02-models/09-dss-delegation.md, 07-securite/00-groupes.md, 26/11/2026 -->

## 3. Détail par sous-étape

### 2.1 Groupe Chef Magasin et visibilité
- Groupe autonome : il **n'implique pas** `group_dss_magasin` (vérifié par test),
  donc aucune ACL, aucun menu et aucune règle du magasinier ne lui sont hérités.
- ACL (`security/ir.model.access.csv`) : `access_dss_request_chef_magasin`
  (lecture + écriture sur `dss.request`), `access_dss_request_line_chef_magasin`
  (lecture seule sur `dss.request.line`).
- Règles (`security/dss_record_rules.xml`), limitées aux emplacements marqués :
  - `rule_dss_request_chef_magasin` : `[('location_id.double_validation_requise', '=', True)]`
  - `rule_dss_request_line_chef_magasin` : `[('request_id.location_id.double_validation_requise', '=', True)]`
- Les règles existantes n'ont pas été modifiées : uniquement des ajouts.
- **Écart assumé** : aucune ACL d'assistant. Aucun assistant de validation finale
  n'existe avant l'étape 3, et une ligne ACL ne peut pas référencer un modèle
  inexistant (le module refuserait de se charger).

<!-- dispatché vers : 07-securite/00-groupes.md, 07-securite/01-droits-crud.md, 07-securite/02-regles-enregistrement.md, 26/11/2026 -->

### 2.2 Données
- `stock.location.double_validation_requise` (booléen) : affiché dans la fiche
  emplacement sous `groups="base.group_system"` **et** contrôlé côté serveur
  (`models/stock_location.py`) en `create()` et `write()` : refus si l'auteur
  n'est pas administrateur. Un gestionnaire de stock est donc refusé aussi.
- Nouvel état `attente_validation_finale` placé après `valide_magasin`.
- `dss.request.double_validation_requise` : stocké, recopié depuis
  emplacement ; `create()` ignore une valeur forcée par un non-administrateur.

<!-- dispatché vers : 02-models/01-dss-request.md, 02-models/00-vue-ensemble.md, 06-integrations/00-stock.md, 26/11/2026 -->

### 2.3 Délégation et fonction centrale
- `dss.delegation` : une seule table pour les deux rôles (`chef_service`,
  `chef_magasin`), avec fenêtre `date_debut` / `date_fin`, `active` et `motif`.
- Contraintes : le suppléant doit porter le groupe du rôle (l'ACL en dépend) ;
  un membre du groupe Magasin ne peut jamais être suppléant du Chef Magasin
  (« jamais le magasinier habituel ») ; la déclaration est réservée au titulaire
  (ou à l'administrateur).
- `_dss_role_actor(role, user=None)` répond à « cet utilisateur peut-il agir à
  cette étape, en titulaire ou suppléant actif ? » et applique la séparation des
  tâches de la spec (points 7 et 11) : personne ne valide sa propre demande,
  même en suppléance ; le validateur final n'est pas le magasinier qui a validé
  la sortie ; une même personne ne valide pas deux étapes.
- Visibilité du suppléant Chef DSS : `dss.service.dss_suppleants_ids`
  (Many2many stocké) + 2 règles de domaine
  `[('service_demandeur_id.dss_suppleants_ids', 'in', [user.id])]`
  (et via `request_id` pour les lignes).
- Visibilité du suppléant Chef Magasin : assurée par la règle de groupe du 2.1
  (pas de règle redondante, documenté).

<!-- dispatché vers : 02-models/09-dss-delegation.md, 07-securite/02-regles-enregistrement.md, 09-maintenance/00-depannage.md, 26/11/2026 -->

### 2.4 Verrous
- `dss.request._DSS_PROTECTED_FIELDS` (14 champs : signatures, dates,
  `double_validation_requise`, indicateurs de retour) + `write()` refuse toute
  écriture directe hors méthodes officielles et hors superutilisateur.
- `state` reste protégé par le garde-fou existant `_check_locked_state_write`,
  qui couvre désormais aussi le nouvel état.
- Les écritures légitimes du workflow passent par `_dss_write_workflow()`
  (soumission, validation Stock, chef) : plus aucune écriture de signature en
  direct.
- Lignes : `dss.request.line._check_locked_quantity_write` n'autorisait déjà
  que `brouillon` et `valide_magasin` ; `attente_validation_finale` est donc
  verrouillé sans modification de code (vérifié par test).

<!-- dispatché vers : 02-models/01-dss-request.md, 02-models/03-dss-request-workflow.md, 07-securite/02-regles-enregistrement.md, 08-tests/00-tests-notifications.md, 26/11/2026 -->

### 2.5 `dss.service`
- `write()` refuse la modification de `dss_chef_id` si l'auteur n'est pas
  administrateur, **sauf** s'il réécrit la valeur déjà en place (pas de
  régression sur les écritures d'écran qui renvoient le formulaire complet).
- Création inchangée. Aucun conflit détecté avec l'usage actuel.

<!-- dispatché vers : 07-securite/01-droits-crud.md, 08-tests/00-tests-notifications.md, 26/11/2026 -->

### 2.6 Vues
- État présent dans les **deux** barres d'état, dans la fiche (`valide_magasin`
  et `attente_validation_finale`), dans les champs de double validation, dans un
  filtre de recherche et dans un menu/action « À valider (validation finale) »
  pour le Chef Magasin (séquence 25).
- Le rapport s'appuie sur le libellé automatique de `state` : rien à ajouter.

<!-- dispatché vers : 03-views/01-vues-form.md, 03-views/03-vues-search.md, 03-views/04-menus.md, 04-workflow/00-cycle-de-vie.md, 05-rapports/00-vue-ensemble.md, 26/11/2026 -->

## 4. Pièges Odoo 10 rencontrés (à retenir pour l'étape 3)

1. **Domaine d'`ir.rule` et attributs Python.** Un `domain_force` qui lit un
   attribut de `user` autre que `user.id` (ex. `user.mon_champ.ids`) n'est pas
   fiable : observé en vérification, le domaine était évalué à `in []` alors que
   le champ valait `[36]` → suppléant invisible malgré une délégation active.
   Le domaine ne lit donc que `user.id` et traverse un Many2many **stocké** sur
   le modèle parent (`dss.service.dss_suppleants_ids`), traduit en SQL.
2. **Cache des domaines.** `ir.rule._compute_domain()` est mis en cache par
   utilisateur. Toute donnée qui change la visibilité doit être stockée et
   suivie d'un `self.env["ir.rule"].clear_caches()` (fait dans
   `_dss_sync_suppleance_services`) ; les expirations sont rattrapées par la
   tâche planifiée quotidienne. Le droit d'**agir** reste contrôlé en direct sur
   les dates : la visibilité peut avoir un jour de retard, jamais l'autorisation.
3. **ACL des TransientModel.** Odoo 10 n'applique pas les ACL aux
   `TransientModel` (`ir_model.py` : « TransientModel records have no access
   rights ») : la protection des assistants devra passer par leurs méthodes.
4. **Ordre des imports** dans `models/__init__.py` : `dss_delegation` (qui étend
   `dss.request`) doit venir **après** `dss_request_workflow`.
5. **`sudo()` ciblé** : `_dss_role_actor()` lit le service en `sudo()` pour
   répondre « autorisé / refusé » avec un message clair au lieu de laisser
   remonter un `AccessError` de lecture.

<!-- dispatché vers : 09-maintenance/00-depannage.md, 26/11/2026 -->

## 5. Tests

### Faits
- Mise à jour du module : `-u dss_v2 --stop-after-init` → code retour 0,
  **aucune** `ERROR` / `CRITICAL` au journal (tables, vues, règles, tâche
  planifiée créées), 37 modules chargés.
- Vérification à comptes **réels** (aucun superutilisateur dans les contrôles),
  script hors dépôt, transaction annulée : **43 contrôles, 43 réussis, 0 échec**.
  - 2.1 : groupe présent, sans `implied_ids` ; 2 ACL ; 2 règles ; aucune ACL
    d'assistant ; visibilité limitée aux emplacements à double validation
    (demande + lignes) ; création et suppression refusées.
  - 2.2 : indicateur d'emplacement modifiable par l'administrateur seulement
    (refusé au gestionnaire de stock) ; état et 8 champs présents ; indicateur
    forcé à la création ignoré.
  - 2.3 : déclaration réservée au titulaire ; tiers refusé ; magasinier jamais
    suppléant Chef Magasin ; suppléant actif autorisé et tracé (pour =
    titulaire) ; suppléant voit le service délégué ; délégation expirée → refus
    + visibilité perdue.
  - 2.4 : `write({'state'})` direct refusé ; champ de validation direct refusé ;
    écriture métier normale permise ; quantités et en-tête verrouillés en
    `attente_validation_finale`.
  - 2.5 : `dss_chef_id` refusé au Chef DSS (même valeur acceptée), permis à
    l'administrateur ; autres champs du service permis.
  - 2.6 : état présent dans les barres d'état, la fiche, le filtre et le menu.
- `tests/test_dss_double_validation.py` : 17 tests couvrant les mêmes points
  (écrits, **non exécutables** ici, voir ci-dessous).

### À faire
- Suite `--test-enable` du module : **bloquée dans cet environnement**, hors
  périmètre du code. Tous les `setUp` (y compris les 7 fichiers de tests
  antérieurs) échouent sur `IntegrityError: null value in column "purchase_warn"`
  (`res.partner`) / `"purchase_line_warn"` (`product.template`) : dans ce
  registre, `dss_v2` est chargé en 33/37 et exécute ses tests **avant**
  `purchase` (37/37), donc les colonnes NOT NULL laissées par `purchase` n'ont
  pas de champ ORM correspondant. Correctif = migration de schéma de la base,
  non appliqué (données de l'utilisateur).
- Rejouer la suite dans une base où `purchase` est chargé avant `dss_v2`.
- Étape 3 : assistants, transitions, rapports (non commencés).

<!-- dispatché vers : 08-tests/00-tests-notifications.md, 26/11/2026 -->

## 6. Phase 3.5 et Phase 4 — terminées (version 2.26)

| Bloc | Contenu livré | Fichiers |
|---|---|---|
| 3.5 — Rejet final | Un rejet du magasinier à l'état `attente_validation_finale` (double validation active) renvoie DIRECTEMENT la demande en `brouillon` : motif conservé, `double_validation_requise` remis à zéro, message au chatter, courriel au demandeur et alerte informative au Chef DSS. Le rejet normal (sans double validation) est inchangé : il passe toujours par `rejete`. | `models/dss_request_workflow.py`, `models/dss_notification.py` |
| 4 — Création des délégations | Réservée aux groupes Chef DSS, Chef Magasin et administrateur (ACL + menu). Hors administration, `create()` force le titulaire à l'auteur et déduit rôle/service ; le champ Suppléant est limité par un domaine calculé (`suppleant_ids`) au même service et au même rôle. Contrainte serveur : suppléant affilié au service du titulaire. | `models/dss_delegation.py`, `views/dss_delegation_views.xml` |
| 4 — Verrou du titulaire | `_dss_check_titulaire_delegue()` refuse `action_valider_chef()` et `action_rejeter()` au titulaire d'une délégation active (« Vous avez délégué vos tâches à … »). Le suppléant n'est jamais visé. La vue masque les deux boutons via `current_user_titulaire_absent`. | `models/dss_delegation.py`, `models/dss_request.py`, `models/dss_request_workflow.py`, `views/dss_request_views.xml` |

Vérifications : `py_compile` des modèles et analyse XML des deux vues ; mise à jour `-u dss_v2` sans erreur. La suite `--test-enable` reste bloquée par le schéma `purchase_warn` décrit au § 5.

## 7. Phase 4 — câblage des quatre manques (version 2.27)

L'audit de fin de Phase 4 avait relevé trois manques et un point partiel : les briques de données existaient, mais aucun flux ne les utilisait.

| Bloc | Contenu livré | Fichiers |
|---|---|---|
| Renvoi au demandeur | Suppression du seul contrôle de groupe : `action_renvoyer_demandeur()` applique `_dss_check_titulaire_delegue()` puis `_dss_role_actor("chef_service", check_separation=False)`. Chef assigné ou suppléant actif uniquement, titulaire en délégation refusé. Le chatter ajoute « (renvoi effectué à la place de X, absent) » en suppléance. | `models/dss_request_workflow.py`, `models/dss_delegation.py` |
| Auto-validation | Assistant `dss.auto_validation.wizard` + bouton « Valider ma propre demande » (Chef du service **et** demandeur, brouillon, hors délégation active). `action_auto_valider_chef()` contrôle l'identité puis `_dss_valider_par_chef_demandeur()` passe en `valide_magasin`, renseigne signature, date et `auto_validee_chef`, poste le message et appelle `_dss_notify_auto_validation()`, l'événement `chef_auto_validation` réservé au groupe Magasin. Le contournement de la séparation des tâches est limité à ce chemin : `_dss_role_actor()` continue de refuser l'auto-validation. | `models/dss_auto_validation_wizard.py`, `models/dss_request_workflow.py`, `models/dss_request.py`, `views/dss_auto_validation_wizard_views.xml` |
| PDF | Champ protégé `validation_chef_pour_id`, renseigné lors d'une validation Chef par suppléant, et mention « Validé par X à la place de Y » dans la colonne CHEF DSS ; mention équivalente pour la validation finale. | `report/dss_report.xml`, `models/dss_request.py` |
| Vues | Filtres « Retournées » et « Auto-validées », décorations `warning` (retournée) et `info` (auto-validée) dans la liste, champ de délégation Chef dans le formulaire. | `views/dss_request_search_views.xml`, `views/dss_request_views.xml` |

Correction de la soumission du Chef demandeur (même version 2.27) : `create()` résout le service par `_dss_service_for_user()` — affiliation `dss_demandeurs_ids` d'abord, puis service dont l'utilisateur est `dss_chef_id` — au lieu de la seule affiliation, qui laissait les demandes du Chef sans service et donc insoumises. `action_soumettre()` rattache un brouillon hérité sans service, accepte le Chef comme demandeur du service, et enchaîne `_dss_valider_par_chef_demandeur()` quand `can_auto_valider_chef` est vrai (le bouton « Soumettre » est alors masqué). `action_valider_chef()` termine par le même chemin une demande du Chef déjà bloquée en `valide_chef`.

Courriel dédié à l'auto-validation (même version 2.27) : `_dss_valider_par_chef_demandeur()` n'envoie plus le courriel `chef_validation` générique. `_dss_notify_auto_validation()` émet l'événement `chef_auto_validation` vers les seuls utilisateurs actifs du groupe Magasin, avec le texte « L'utilisateur X, Chef DSS du service Y, a créé une DSS et a auto-soumis sa validation. Cette demande attend votre validation et vérification. ». Le demandeur (le Chef lui-même) n'est pas destinataire ; le chatter conserve la trace. Vérifications : `py_compile` et XML OK, `-u dss_v2` EXIT=0 sans erreur, script shell transactionnel 4/4 (demande 362 auto-validée avec service rattaché, nouvelle demande du Chef auto-validée, filet en `valide_chef` OK, demandeur ordinaire toujours en `valide_chef`) et rendu de courriel contrôlé (destinataire Magasin uniquement, sujet « Auto-validation Chef », corps attendu, aucun `chef_validation`, chatter présent), transaction annulée.

Vérifications : `py_compile` des modèles et analyse XML des vues et du rapport ; mise à jour `-u dss_v2` sans erreur ; script shell transactionnel **16 contrôles sur 17** (refus du Chef non assigné, renvoi du Chef assigné, titulaire délégué bloqué, suppléant autorisé et tracé, auto-validation complète avec signature et indicateur, filtres/décorations/bouton/ACL présents). Le rendu PDF n'a pas pu être exécuté : le moteur de rapport Odoo 10 lève une erreur d'encodage Python 2 (`ascii codec`, octet `0xfe`) indépendante du template ; la vue QWeb chargée en base contient bien la condition et la mention. La suite `--test-enable` reste bloquée par le schéma `purchase_warn` décrit au § 5.

## 8. Points ouverts
- Visibilité du suppléant Chef Magasin : repose sur le groupe, pas sur une
  règle dédiée — à confirmer avec le métier si un Chef Magasin peut cumuler
  plusieurs emplacements à double validation.
- Les expirations de délégation ne retirent la visibilité qu'à la tâche
  quotidienne (le refus d'agir, lui, est immédiat).
- Reste de la chaîne (état `attente_validation_finale` → actions, retours,
  notifications) : traité en 2.24 pour le circuit nominal et en 2.26 pour le
  rejet final.

## 9. AM-04 — stock insuffisant, scission et reliquat (version 2.28, révisée en 2.29) — historique, remplacé en 2.34

Le blocage à la validation Stock est remplacé par une alerte non bloquante, une scission en reliquat et un suivi du réapprovisionnement.

| Bloc | Contenu livré | Fichiers |
|---|---|---|
| Alerte ligne | `qty_dispo` (quants relus à chaque calcul), `qty_manquante` (`max(0, demandée - dispo)`) et `stock_alert` (calculés, non stockés); `@api.onchange('qty_demandee')` retourne `{'warning': {...}}` sans refuser l'enregistrement. Lecture de disponibilité en `sudo()` read-only. | `models/dss_request_line.py` |
| Alerte demande | `stock_alert` agrégé pour le bandeau; `stock_suffisant` calculé (une agrégation `read_group` par lot) et filtrable. | `models/dss_request.py` |
| Scission | `action_scinder()` crée un reliquat brouillon (`dss_origine_id`, `is_reliquat`), BCI suffixé `-R1`, `-R2`…, ramène l'origine à `qty_dispo` par `_dss_write_workflow()`, trace les deux chats et ouvre la nouvelle DSS. Comportement remplacé en 2.29 : reliquat en `valide_chef` et stock relu au clic (voir § 9 bis). | `models/dss_request_workflow.py` |
| Validation Stock | `_dss_check_stock_suffisant()` appelée par `_prepare_quantities_before_stock_validation()` avant le calcul de `has_ecart` : reliquat insuffisant refusé (« Stock insuffisant : en attente de réapprovisionnement. »), demande ordinaire plafonnée. Les générateurs de mouvements rejouent le plafond (aucun stock négatif). | `models/dss_request_stock.py` |
| Filtre | `_search_stock_suffisant()` : requête SQL unique (CTE sur `stock_quant` limitée aux emplacements DSS + `EXISTS` / `NOT EXISTS` corrélé). Remplace un `search([])` Python qui parcourait toute la base et lisait `stock.quant` par l'ORM. | `models/dss_request.py` |
| Tâche planifiée | « DSS - Notification des reliquats réapprovisionnés », quotidienne : `_dss_cron_notifier_reliquats()`, du plus ancien au plus récent, message « Le stock est disponible pour la DSS X », e-mail `reliquat_stock_disponible`, `notifie_stock` pour ne pas répéter. | `data/dss_cron.xml`, `models/dss_request_stock.py`, `models/dss_notification.py` |
| Vues | Bandeau `alert alert-danger`, bouton « Scinder la demande », onglet « Reliquats », `decoration-danger` sur les lignes en manque, `decoration-success` / `decoration-danger` dans la liste, filtres « Reliquats en attente » et « Stock disponible ». | `views/dss_request_views.xml`, `views/dss_request_search_views.xml` |

Écart assumé par rapport à la lettre de la spécification : le refus « en attente de réapprovisionnement » ne s'applique qu'aux reliquats. `stock_suffisant` se calcule sur `qty_demandee`; un refus général aurait rendu inutilisable l'ajustement « Modifier Qte » de l'AM-05, où le magasinier corrige `qty_sortie` sans modifier la demande. Une demande ordinaire insuffisante est donc plafonnée au disponible, avec une note de chatter.

Vérifications : `py_compile` des modèles concernés et analyse XML des vues, du cron et du template (OK). Aucune exécution de la suite `--test-enable` pour les raisons de schéma décrites au § 5; le filtre SQL n'a pas été mesuré par `EXPLAIN` sur une base réelle.

## 9 bis. AM-04 — alerte écrite à la sauvegarde, scission relue et reliquat soumis (version 2.29) — historique

L'alerte ne s'affiche plus pendant la saisie : elle est écrite à la sauvegarde, et le reliquat entre dans le circuit à l'étape Validation Chef.

| Bloc | Contenu livré | Fichiers |
|---|---|---|
| Alerte écrite | Plus aucun `@api.onchange` sur `qty_demandee`. `_rafraichir_alerte_stock()` écrit `manque_enreg` et `alerte_enreg` (ligne) puis `a_scinder` et `resume_alerte` (demande), en `sudo()`, sous la clé `dss_alerte_stock_refresh`. Déclencheurs : `create()` / `write()` des deux modèles, `unlink()` d'une ligne. | `models/dss_request.py`, `models/dss_request_line.py` |
| Scission | Stock relu au clic par `_dss_qty_disponible()`; ligne partiellement servie réduite à `servie` (avec `qty_demandee_origine`), ligne au disponible nul déplacée; refus si l'origine serait vide. | `models/dss_request_workflow.py` |
| Reliquat | Créé en `valide_chef` (`dss_origine_id`, `is_reliquat`, signature et date de soumission) et reçoit `_dss_notify_submission()` : le Chef DSS est prévenu sans rejouer la transition. Validation Stock toujours refusée tant que `stock_suffisant` est faux. | `models/dss_request_workflow.py`, `models/dss_notification.py` |
| Origine | Soumise par le chemin normal (`action_soumettre()` dans l'environnement du demandeur) si elle était en brouillon; sinon état conservé, validation finale du Chef Magasin intacte. | `models/dss_request_workflow.py` |
| Vues | Bandeau sur `a_scinder` + `resume_alerte`, lignes rouges sur `manque_enreg > 0`, bouton « Scinder la demande » sur `a_scinder` et état modifiable; `qty_manquante` / `stock_alert` retirés de l'affichage. | `views/dss_request_views.xml` |
| Migration | `-u dss_v2` crée les cinq nouvelles colonnes; les DSS existantes restent sans alerte jusqu'à leur prochaine sauvegarde. | `__manifest__.py` |

Vérifications : `py_compile` des trois modèles et analyse XML de la vue (OK). Rien n'a été exécuté dans une instance Odoo (pas de base disponible pour `-u dss_v2`) : rendu du bandeau, absence de récursion et envoi du courriel restent à confirmer.

## 9 ter. AM-04 — réserve du stock de l'origine (version 2.30) — historique

| Élément | Comportement | Fichier |
|---|---|---|
| Réserve | `_dss_qty_attendue_origine()` additionne, par article, la `qty_demandee` des DSS d'origine encore en `brouillon`, `valide_chef` ou `valide_magasin`, sur le même emplacement, quand leur sens consomme du stock, et sur toute la chaîne des reliquats. | `models/dss_request.py` |
| Disponibilité | `_dss_qty_disponible()` retire cette réserve sur un reliquat : `qty_dispo`, `qty_manquante`, `manque_enreg`, `stock_suffisant` et le plafond des sorties en découlent. Après scission, le reliquat affiche donc le reste transféré comme manquant au lieu de `0`. | `models/dss_request_stock.py`, `models/dss_request_line.py` |
| Scission | `a_scinder` exige désormais une ligne servable (`dispo > 0`) : un reliquat non réapprovisionné n'affiche ni bandeau ni bouton, la scission y échouait de toute façon. | `models/dss_request.py` |
| Filtre | `_search_stock_suffisant()` ajoute les CTE récursive `arbre` et `reserve` ; le filtre « Stock disponible » donne le même résultat que le champ calculé. | `models/dss_request.py` |
| Vue | La liste des articles affiche `qty_dispo` (disponibilité réelle) au lieu de `qty_standard` (stock physique mémorisé), pour rester cohérente avec `manque_enreg`. | `views/dss_request_views.xml` |

## 9 quater. AM-04 — courriel de rupture de stock (version 2.31)

Le manque de stock n'est plus seulement visible dans le bandeau : le magasin reçoit un courriel qui nomme les articles à commander.

| Bloc | Contenu livré | Fichiers |
|---|---|---|
| Déclencheur | `_rafraichir_alerte_stock()` collecte les lignes en manque (article, demandée, disponible, manque) et appelle `_dss_notify_rupture_stock()` une fois les champs d'alerte écrits. | `models/dss_request.py` |
| Périmètre | Aucun courriel pour un brouillon non soumis, une demande clôturée ou rejetée, ni pour un sens qui ne consomme pas de stock (retour de matériel). | `models/dss_request.py` |
| Destinataires | Groupes Magasin et Chef Magasin actifs. | `models/dss_notification.py` |
| Anti-doublon | Clé `rupture_stock_<rang>_<empreinte>` calculée sur les articles et leur manque : resauvegarder sans changement n'envoie rien, modifier le manque envoie un courriel à jour. | `models/dss_notification.py` |
| Résolution | `rupture_signature` mémorise la rupture notifiée ; elle est effacée dès qu'une sauvegarde ne trouve plus de manque. Une rupture réelle ultérieure, même identique, repart avec un rang supérieur et prévient de nouveau le magasin. | `models/dss_request.py`, `models/dss_notification.py` |
| Contenu | Introduction « un réapprovisionnement est nécessaire », tableau Article / Demandé / Disponible / Manque, mention « Rupture de stock » à disponible nul, consigne de réapprovisionner l'emplacement source. | `data/dss_mail_templates.xml` |
| Migration | `-u dss_v2` crée `rupture_signature` (vide sur les DSS existantes) et recharge le template. | `__manifest__.py` |

## 9 quinquies. AM-12 — alertes de stock (version 2.32)

| Bloc | Contenu livré | Fichiers |
|---|---|---|
| Cron | « DSS : alertes de stock », actif chaque heure, sans limite d’exécutions et sous `base.user_root`. La définition est `noupdate="1"` afin de conserver un intervalle modifié manuellement lors d’un `-u`. | `data/dss_stock_alert_cron.xml` |
| Consultation | Liste et formulaire en lecture seule, filtres « Faible », « Rupture », « Tous sauf OK », groupement par niveau et décorations des niveaux bas/rupture. Le menu sous DSS est réservé à Magasin et Chef Magasin; les ACL de lecture existaient déjà. | `views/dss_stock_alert_views.xml`, `security/ir.model.access.csv` |
| Courriels | L’expéditeur est résolu depuis le contact ou le compte, puis l’adresse de la société. Sans adresse disponible, un avertissement est journalisé et `niveau_notifie` n’avance pas. Le rendu HTML est converti en Unicode avant création du mail. | `models/dss_stock_alert.py` |
| Mise à jour et cron | `-u dss_v2` a terminé avec `Modules loaded.`. Exécution manuelle sous le super-utilisateur : `{'bas': 5, 'rupture': 8, 'mails': 2}`. Les deux mails AM-12 ont été envoyés (`sent`); la file traitée est vide et aucune exception mail n’est restée. | `__manifest__.py`, `data/dss_stock_alert_cron.xml` |
| Vérifications | Vues chargées par l’ORM; un utilisateur hors groupes n’a ni menu ni ACL de lecture; rendu Unicode vérifié avec un article et un emplacement accentués. La suite lancée a exécuté 29 tests, dont 7 échecs et 6 erreurs : elle n’est donc pas verte. | `views/dss_stock_alert_views.xml`, `models/dss_stock_alert.py` |

Le manifeste est passé en version `2.35` avec AM-03 (assistant et sélection rapide). Le courriel de rupture 2.31 reste en place; la suite de régression des courriels doit être réexaminée avant de la déclarer validée. La fiche du modèle est dans [10-dss-stock-alert.md](02-models/10-dss-stock-alert.md).

## 9 sexies. AM-04 (2/2) — alerte et blocage de l'envoi (version 2.34)

La scission et le reliquat sont supprimés : le stock insuffisant est signalé après enregistrement, et l'envoi est refusé tant que le stock manque.

| Bloc | Contenu livré | Fichiers |
|---|---|---|
| Calcul | `_dss_qty_disponible_ligne()` (stock de l'emplacement exact, `sudo()`), `_dss_lignes_en_manque()` (manque et disponible par ligne) et `_dss_message_manque()` (une phrase par article, puis un conseil unique au singulier ou au pluriel). | `models/dss_request_stock.py` |
| Envoi | `_dss_controles_avant_envoi()` appelée par `action_soumettre()` : `ValidationError` avec le message exact du bandeau, stock relu au clic, demande laissée en `brouillon`. | `models/dss_request_workflow.py`, `models/dss_request_stock.py` |
| Alerte | `_rafraichir_alerte_stock()` réécrit `manque_enreg` / `alerte_enreg` et `a_manque_stock` / `resume_alerte` ; recalcul après l'envoi conservé jusqu'au figeage Magasin pour le courriel de rupture 2.31. | `models/dss_request.py` |
| Suppressions | `action_scinder()`, `_dss_check_stock_suffisant()`, `_compute_stock_suffisant()`, `_search_stock_suffisant()`, `_dss_qty_attendue_origine()`, `_dss_cron_notifier_reliquats()`, `_dss_notify_reliquat_disponible()`, le cron `ir.cron` et la branche `reliquat_stock_disponible` du template. | `models/`, `data/` |
| Champs | Supprimés : `qty_manquante`, `stock_alert` (ligne et demande), `qty_demandee_origine`, `stock_suffisant`, `notifie_stock`, `reliquat_ids`, `line_stock_validation_ids`, `qty_dispo_figee_label`. Ajouté : `qty_dispo_affichee`. `dss_origine_id` et `is_reliquat` conservés en lecture seule et masqués (4 DSS de reste en base). | `models/dss_request.py`, `models/dss_request_line.py` |
| Vues | Onglet Articles unique, huit colonnes (dont Qté retour et Observation), bandeau `resume_alerte` sur `a_manque_stock`, `decoration-danger="manque_enreg > 0 and not stock_fige"`. Bouton « Scinder la demande », onglet « Stock à la validation », onglet « Reliquats » et filtres « Reliquats en attente » / « Stock disponible » retirés. | `views/dss_request_views.xml`, `views/dss_request_search_views.xml` |
| Base | Le record `ir.cron` id 8 (« DSS - Notification des reliquats réapprovisionnés ») a été supprimé en base : la définition XML en `noupdate="1"` ne le retire pas à la mise à jour. | `DSS_V2_DB` |

Écart assumé sur D5 : le recalcul après envoi est conservé jusqu'au figeage Magasin, parce que le courriel de rupture de la tâche 1 en dépend ; il s'arrête au figement.

Vérifications : `-u dss_v2` terminé (`Modules loaded.`), `fields_view_get` renvoie une seule page `Articles` avec les huit colonnes, scénarios en shell avec `rollback()` (demande 19 pour 18 en stock → bandeau exact et envoi refusé avec le même message ; correction à 18 → envoi accepté en `valide_magasin` ; deux articles → deux phrases et conseil « de ces articles » ; DSS `approuve` → aucun bandeau ; plafond Magasin à 18 ; utilisateur sans droits Inventory sans `AccessError`). Preuve web lue dans le code : `execute_action()` appelle `recursive_save()` avant l'action. La suite complète donne 38 échecs, exactement les mêmes qu'avant (pré-existants). Le rendu navigateur n'a pas été revu, et aucune modification n'a été commitée.

## 10. Points ouverts après la 2.34
- Vérifier dans le navigateur le bandeau, le rouge des lignes, le message de refus à l'envoi et l'absence des boutons/onglets retirés : seuls `fields_view_get` et des scénarios en shell ont été contrôlés.
- Confirmer que `_rafraichir_alerte_stock()` ne se rappelle pas (clé `dss_alerte_stock_refresh`) sur les cas limites : ajout de ligne, suppression, changement d'emplacement.
- Confirmer la réception du courriel de rupture 2.31 après un envoi refusé puis corrigé.
- Décider du sort des 4 DSS de reste en base : `dss_origine_id` et `is_reliquat` sont conservés en lecture seule, sans règle, et n'apparaissent plus à l'écran.
- La suite de tests reste rouge sur 38 cas pré-existants (Unicode/assertions), sans lien avec AM-04.

## 11. AM-03 — numéros de série (version 2.33)

AM-03 est terminé et commité (`54c6cd6`, `c8a5e25`, puis le bloc 3). Le
manifeste est passé en `2.33` avec ce lot.

| Point | État |
|---|---|
| Champs `tracking` et `lot_ids` Many2many sur `dss.request.line` | Terminé (2.35) |
| Filtrage des numéros par emplacement source | Terminé |
| Quatre contraintes serveur | Terminé |
| Contrôle des numéros à la validation Magasin et à la validation finale | Terminé |
| Un `stock.move` et une opération par numéro (`restrict_lot_id`, `pack_lot_ids`) | Terminé (2.35) |
| Disponibilité par numéro dans `qty_dispo` et le refus d'envoi | Terminé |
| Scission d'une ligne à numéro indisponible | Terminé |
| Colonne « N° SÉRIE » sur le bon de livraison et tri des lignes | Terminé |
| Cinq ACL de lecture sur `stock.production.lot` | Terminé |
| Tests déplacés en post-installation | Terminé ; suite exécutable, pas verte (24 erreurs, 14 échecs hors AM-03) |

Non vérifié : validations simultanées sur le même numéro (verrou lu, pas
testé à deux transactions), rendu navigateur de la liste et de la colonne,
PDF/BL avec un numéro, absence de test automatique dédié. Documentation :
[le guide AM-03](04-workflow/fonctionnement_am03_numeros_de_serie.md).

<!-- dispatché vers : 09-maintenance/00-depannage.md, 04-workflow/00-cycle-de-vie.md, 26/11/2026 -->

## 12. AM-02 — templates de matériel (simplification du 11/12/2026)

Décision de l'encadreur : le panneau de cartes est supprimé. Les templates
deviennent un champ déroulant `template_id` sur la DSS ; choisir un titre
ajoute ses lignes. La création, la modification et la suppression d'un
template se font uniquement dans le menu DSS › Templates.

| Point | État |
|---|---|
| `dss.template` et `dss.template.line`, contraintes et règles par service | Conservés, terminés |
| Champ `template_id` (Many2one, `copy=False`) avec `no_create` et `no_open` | Terminé |
| Masquage hors brouillon et pour `retour_materiel` | Terminé |
| `@api.onchange('template_id')` : ajout, addition, séries, emplacement, vidage | Terminé |
| Articles archivés ignorés avec avertissement qui les liste | Terminé |
| `appliquer_template()` réutilisé, sans duplication | Terminé |
| Création libre pour tout utilisateur du service | Terminé |
| Modification et suppression : créateur, Chef du même service ou administrateur | Terminé |
| Panneau, cards, `template_ids`, `dss_a_un_service`, `dss_a_des_templates` | Supprimés |
| `resume_articles`, `action_utiliser`, `action_nouveau_template` et actions de card | Supprimés |
| Assistant `dss.template.supprimer.wizard` et sa vue | Supprimés |
| CSS de la disposition 60 % / 40 % (`dss_articles_split`) | Supprimé |
| Menu « Templates » et onglet Articles à pleine largeur | Conservés |

Contrôles exécutés : `-u dss_v2` sans erreur (« Modules loaded. »),
`fields_view_get` de la DSS sans erreur, et un test shell de 30 contrôles avec
de vrais utilisateurs (deux services, un Chef, un créateur, un autre
utilisateur du service, un utilisateur sans service), puis `rollback`.
Résultats : 30 OK, 0 échec. Le test couvre la visibilité par service,
l'onchange (addition 5 + 2, lignes sérialisées sans numéro, article archivé,
emplacement vide rempli et emplacement rempli non écrasé, champ vidé),
les droits de modification et de suppression, et l'absence de règle comparée
à un service vide. Le cas d'une DSS non enregistrée a aussi été vérifié :
Odoo 10 refuse `write()` sur un `NewId`, l'onchange écrit donc dans le cache
du formulaire.

Non vérifié : rendu navigateur du champ déroulant et de son masquage,
clic réel dans l'interface, tests automatiques (aucun test livré pour AM-02).
Documentation : [la fiche des templates](02-models/11-dss-template.md) et
[la vue formulaire](03-views/01-vues-form.md).

## 13. AM-03 — assistant de sélection, widget et sélection rapide (2.35, 13-14/12/2026)

| Bloc | Contenu livré | Fichiers |
|---|---|---|
| Assistant | `dss.serie.wizard` (demandeur en brouillon, Magasin à `valide_magasin`) et `dss.serie.wizard.candidat` (un numéro par ligne, `selected`, `selectable`, `retenu_par`, `lot_state`). Le sélecteur `line_a_traiter_id` limite la liste à l'article de la ligne. `default_get` ouvre la ligne demandée (`default_line_a_traiter_id`) ou la première ligne sérialisée. | `models/dss_serie_wizard.py`, `views/dss_serie_wizard_views.xml` |
| Sélection à l'ouverture | Un numéro déjà coché mais retenu par une autre DSS envoyée est décoché et annoncé (`serie_retires_info`). `candidats_modifies` vaut vrai si l'ouverture retire un numéro. | `models/dss_serie_wizard.py` |
| Mémoire par ligne | La sélection affichée est écrite dans `line_ids.lot_ids` (ligne mémoire) au changement de ligne, puis restituée au retour ; `line_affichee_id` désigne la ligne affichée. | `models/dss_serie_wizard.py` |
| Compteur et plafond | Widget JavaScript `dss_serie_check` sur `selected` : compteur et état mis à jour sans aller-retour, refus de la case N+1, mise à jour du DOM différée (`setTimeout`) pour survivre au re-rendu. Repli sur une case booléenne ordinaire si le script n'est pas chargé. Le serveur reste maître : `_onchange_candidats` avertit, `action_valider` refuse le surplus et revalide chaque numéro. | `static/src/js/dss_serie_check.js`, `models/dss_serie_wizard.py` |
| Sélection rapide | Case d'en-tête du tableau (`selection_rapide`) : l'onchange coche les numéros disponibles jusqu'à la quantité cible, en conservant les choix déjà faits, sans dépasser la cible. Le tableau est sans création ni suppression (`create="0" delete="0"`). | `models/dss_serie_wizard.py`, `static/src/js/dss_serie_check.js`, `views/dss_serie_wizard_views.xml` |
| Bouton et résumé | La fiche DSS affiche le bouton « Sélectionner les numéros de série » dès qu'une ligne d'article sérialisé est ajoutée (`dss_a_des_series`, `peut_choisir_series`) et un résumé (`dss_series_resume`). Le bouton Magasin « Modifier N° série » est masqué sans ligne sérialisée. | `models/dss_request.py`, `views/dss_request_views.xml` |

Vérifications de la session : `node --check` sur le script, `py_compile` sur le modèle, mise à jour `-u dss_v2` sans erreur, vue `dss_v2.assets_backend` héritant de `web.assets_backend` avec le script. Suite complète sur `dss_v2_test` : `test_dss_serial_scenarios` 14/14 OK (dont `TestDssSerieWizardB1`), `test_dss_am03_series_valide_magasin` 8 OK, `test_dss_serial_multi` 3 OK, `test_dss_serie_demandeur` 6 OK. La suite complète reste rouge sur des cas hérités d'autres modules, sans lien avec ces fichiers.

Non vérifié : comportement réel dans le navigateur (compteur en direct, refus N+1, case d'en-tête, résumé, 300 numéros).

## 14. Tableau AM-01 à AM-12 — état et preuve

| Réf. | Sujet | État | Preuve |
|---|---|---|---|
| AM-01 | Saisie de la DSS (BCI, type d'intervention, champs) | Terminé à vérifier dans l'interface | `attrs` du BCI dans `views/dss_request_views.xml` ; §6 bis. Aucun test automatique dédié au rendu. |
| AM-02 | Templates de matériel par service | Terminé à vérifier dans l'interface | `models/dss_template.py`, `models/dss_request_template.py`, `security/dss_template_rules.xml` ; contrôles shell 30/30 (§12). Aucun test automatique. |
| AM-03 | Numéros de série (sélection multiple, assistant, widget) | Terminé (tests serveur ; navigateur non vérifié) | `tests/test_dss_serial_multi.py`, `test_dss_am03_series_valide_magasin.py`, `test_dss_serial_scenarios.py` (dont `TestDssSerieWizardB1`), `test_dss_serie_demandeur.py` ; §11 et §13. |
| AM-04 | Stock insuffisant, alerte et blocage de l'envoi | Terminé (tests serveur ; navigateur non vérifié) | `tests/test_dss_serial_scenarios.py` (scénarios b et g) ; §9 sexies ; `fonctionnement_am04_stock_insuffisant.md`. |
| AM-05 | « Modifier Qte » et motif d'écart | Terminé | `tests/test_dss_quantities.py` ; `models/dss_qty_sortie_wizard.py` ; §6 bis/ter. |
| AM-06 | Double validation et délégations | Terminé (tests serveur) | `tests/test_dss_double_validation.py`, `test_dss_basculement_retour.py` ; §6 quater/quinquies. |
| AM-07 | Validation Sécurité et techniciens par code (Elecrow ESP32, API) | Pas fait — « Prévu, non réalisé : phase suivante » | Seul le groupe `group_dss_securite` (lecture seule) existe ; aucun contrôleur API, aucun champ code. Voir [Feuille de route](11-feuille-de-route.md). |
| AM-08 | Clôture dès la sortie, retour en DSS distincte liée, Bon final | Pas fait — « Prévu, non réalisé : phase suivante » | Le circuit Basculement en vigueur (`attente_retour`, `saisie_retour`, `retour_effectue`) reste actif ; aucune DSS de retour liée, aucun Bon final. Voir [Feuille de route](11-feuille-de-route.md). |
| AM-09 | Fiche de retour | Pas fait — « Prévu, non réalisé : phase suivante » | Le bon de retour PDF existant sert au circuit Basculement (`report_bon_retour_document`), ce n'est pas une fiche de retour AM-09. Voir [Feuille de route](11-feuille-de-route.md). |
| AM-10 | Numéro de la DSS dans la fiche | Pas fait — « Prévu, non réalisé : phase suivante » | Le nom séquentiel de la DSS existe (`ir.sequence`, champ `name`) et figure sur les rapports ; aucune fiche de retour AM-10. Voir [Feuille de route](11-feuille-de-route.md). |
| AM-11 | Champ « Retournée » alimenté et cumulé | Pas fait — « Prévu, non réalisé : phase suivante » | `qty_retour` existe sur la ligne et dans le wizard de clôture ; le filtre « Retournées » repose sur `retourne_par_validation_finale` (retour au magasin) et non sur une quantité cumulative. Voir [Feuille de route](11-feuille-de-route.md). |
| AM-12 | Alertes de stock bas et de rupture par article | Terminé (tests serveur ; navigateur non vérifié) | `tests/test_dss_stock_alert.py`, `models/dss_stock_alert.py`, cron horaire `data/dss_stock_alert_cron.xml` ; §9 quinquies. |

## 15. Feuille de route (phase suivante)

AM-07, AM-08, AM-09, AM-10 et AM-11 ne sont pas réalisés. Ils sont décrits
comme « Prévu, non réalisé : phase suivante » dans
[11-feuille-de-route.md](11-feuille-de-route.md), avec le périmètre, ce qui
existe déjà et ce qui manque. AM-07, AM-09 et AM-10 n'ont aucun code partiel
hors éléments cités ; aucun n'est à documenter comme fait.

## 16. Anomalies constatées (non corrigées, mission documentaire)

| # | Anomalie | Détail |
|---|---|---|
| 1 | Test absent du manifeste | `tests/test_dss_serie_demandeur.py` existe et est exécuté par la suite, mais ne figure pas dans la liste `tests` de `__manifest__.py`. |
| 2 | Version d'index en retard | `docs/README.md` annonçait `2.34` alors que `__manifest__.py` est en `2.35` (corrigé dans cette mise à jour). |
| 3 | Libellé « Retournées » ambigu | Le filtre `filter_retournees` de `views/dss_request_search_views.xml` teste `retourne_par_validation_finale` (demande retournée au magasin). Il ne doit pas être confondu avec le futur champ « Retournée » d'AM-11. |
| 4 | Fiche « Version actuelle » en retard | La fiche de mémorisation de `10-historique-des-versions.md` indiquait `2.31` (corrigé en `2.35`). |
