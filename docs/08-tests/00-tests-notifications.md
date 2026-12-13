# Tests des notifications

## 1. Fichier et périmètre

Le manifeste déclare des tests de notifications, d'emplacements, de services, de clôture, de quantités, de sécurité, de garde-fou, de retour Basculement et de double validation. Ils utilisent `odoo.tests.common.TransactionCase`. Les tests de notifications vérifient le routage, le journal et le rendu des courriels; les tests de quantités vérifient la validation directe, la modification par wizard, le motif obligatoire, la conservation de `qty_demandee` et la précision à deux décimales. Les tests de clôture vérifient l'accès, les motifs exceptionnels, le calcul des retours et leur transfert vers l'emplacement source. Les cas « Retour de matériel » couvrent aussi la correction motivée de `qty_retour`, sa conservation si elle est inchangée et la clôture sans réécriture ni nouveau mouvement. Aucun test automatique ne couvre les templates de matériel (AM-02) : les contrôles de ce lot ont été faits en shell, avec rollback, et ne sont pas dans la suite.

## 2. Cas couverts

| Test | Objet vérifié |
|---|---|
| `test_group_email_resolution_ignores_missing_email` | Le groupe Chef existe et les adresses retournées sont uniques. |
| `test_missing_recipient_does_not_create_mail_or_log` | Aucun destinataire ne produit ni mail ni journal. |
| `test_mail_is_queued_without_sending` | Mail en état `outgoing`, autonome du chatter, journal lié à la demande, URL du logo issue de `web.base.url` et absence de ligne motif pour une soumission. |
| `test_same_event_is_not_queued_twice` | Une même paire demande/événement n'est pas créée deux fois par la méthode. |
| `test_notification_event_keys_are_unique` | La contrainte SQL rejette un doublon demande/événement. |
| `test_approval_uses_one_event_for_both_entry_points` | Vérifie seulement l'absence initiale de journal `stock_approval`; il ne teste pas les deux points d'entrée annoncés par son nom. |
| `test_rejection_keeps_motif_in_notification_context` | Le motif fourni apparaît dans le corps rendu du mail de rejet. |
| `test_auto_validation_email_alerts_magasin_only` | L'auto-validation du Chef crée l'événement `chef_auto_validation`, destiné au seul groupe Magasin, dont le corps indique que le Chef a créé la DSS, auto-soumis sa validation, et que la demande attend validation et vérification. |
| `test_return_to_requester_email_contains_rejection_motif` | Destinataire demandeur et motif inclus dans le courriel de renvoi. |
| `test_security_is_not_notified_without_a_real_dss_security_transition` | L'action d'approbation Stock ne crée pas de clé d'événement `security`. |
| `test_stock_approval_email_contains_quantity_change_motif` | L'e-mail de validation Stock contient le motif d'écart et le nom de l'article dans une liste `<ul><li>`, sans `<br/>` dans le bloc des motifs. |
| `test_return_material_approval_email_uses_return_quantity` | Le courriel d'approbation affiche la quantité retournée validée, son motif et non la quantité demandée/sortie. |
| `test_sortie_closure_defaults_to_all_installed` | Une ligne de sortie laissée intacte est clôturée avec toute la quantité installée et aucun retour. |
| `test_sortie_closure_calculates_return_and_replenishes_origin` | Le retour calculé crée un picking entrant vers l'emplacement source et apparaît dans le chatter et l'e-mail. |
| `test_sortie_closure_can_use_return_as_the_input` | Saisir le retour calcule la quantité installée complémentaire. |
| `test_sortie_closure_onchange_updates_the_complementary_quantity` | Le wizard recalcule immédiatement l'autre quantité lorsque le mode ou la valeur saisie change. |
| `test_sortie_closure_rejects_quantity_above_stock_output` | Le serveur rejette une quantité installée supérieure à la quantité sortie. |
| `test_sortie_closure_rejects_negative_return` | Le serveur rejette une quantité retournée négative. |
| `test_other_movement_types_keep_manual_closure_quantities` | Les autres sens de mouvement conservent leur saisie antérieure. |
| `test_return_material_closure_only_confirms_validated_quantity` | La clôture de retour matériel conserve la quantité validée au Stock et ne crée pas de second transfert. |
| `test_requester_closure_can_create_the_return_picking` | Le demandeur peut fermer une sortie avec retour sans avoir les droits Stock nécessaires à la création du picking. |
| `test_sortie_only_return_is_deferred_to_closure` | Le wizard Stock ne peut pas enregistrer un retour pour les deux types de sortie seule. |
| `test_return_material_defaults_preserve_return_quantity` | Le wizard Stock préremplit la quantité de retour et conserve une ligne inchangée. |
| `test_return_material_quantity_change_requires_motif` | Une variation de quantité retournée sans motif est refusée. |
| `test_return_material_quantity_change_is_saved_and_traced` | Une variation motivée est enregistrée, notifiée dans le chatter et gardée séparée des autres quantités. |
| `test_return_material_rejects_negative_quantity` | Une quantité retournée négative est refusée côté serveur. |
| `test_rejection_mapping_is_explicit` | Vérifie seulement l'état brouillon par défaut et l'absence de motif initial. |
| `test_appro_distant_closure_defaults_to_all_installed` | Un approvisionnement distant clôturé sans modification préremplit `qty_installee = qty_sortie` et ne crée aucun retour. |
| `test_appro_distant_closure_return_is_an_internal_transfer` | Un retour positif crée un picking `internal` de `location_dest_id` vers `location_id`, terminé, avec la quantité retournée. |
| `test_appro_distant_closure_can_use_return_as_the_input` | Saisir le retour calcule la quantité installée complémentaire. |
| `test_appro_distant_closure_rejects_quantity_above_transfer` | Une quantité supérieure à `qty_sortie` est refusée et l'état reste `approuve`. |
| `test_appro_distant_stock_wizard_defers_return_to_closure` | Le wizard Stock met `qty_retour` à zéro pour un approvisionnement distant; le retour se décide à la clôture. |
| `test_depannage_stock_wizard_defers_return_to_closure` | Le wizard Stock met `qty_retour` à zéro pour un dépannage : l'entrée est reportée à la clôture. |
| `test_basculement_defers_return_until_after_stock` | Le Basculement ne saisit plus son retour dans le wizard de sortie ; le drapeau `is_sortie_only` reste faux. |
| `test_depannage_closure_defaults_to_all_installed` | Un dépannage clôturé sans modification préremplit `qty_installee = qty_sortie` et ne crée aucun retour. |
| `test_depannage_closure_return_creates_incoming_picking` | Un retour positif de dépannage crée un picking `incoming` vers `location_id`, terminé, avec la quantité retournée. |
| `test_depannage_closure_can_use_return_as_the_input` | Saisir le retour calcule la quantité installée complémentaire du dépannage. |
| `test_depannage_closure_rejects_quantity_above_output` | Une quantité supérieure à `qty_sortie` est refusée et l'état reste `approuve`. |
| `test_loopback_base_url_omits_broken_image_and_link` | Avec `web.base.url` sur `localhost`, le corps ne contient ni URL d'image ni lien `/web?db=`, affiche le nom de la société, et conserve le bouton sans adresse. |
| `test_lan_base_url_keeps_logo_and_button` | Une adresse du réseau interne (`192.168.1.50`) conserve l'URL du logo et le lien vers la demande. |
| `test_email_displays_readable_status_label` | La carte de référence affiche le libellé du statut (« Validation Chef ») et non le code technique (`valide_chef`). |
| `test_rejection_email_escapes_the_motif` | Un motif contenant `<script>` est rendu échappé (`&lt;script&gt;`) et aucune balise active n'est injectée. |
| `test_subject_contains_intervention_label` | Le sujet contient le numéro DSS et le libellé du type d'intervention. |

Les deux tests signalés avec « seulement » ont des assertions plus étroites que leur nom ne le suggère.

## 2 bis. Tests de sécurité (version 2.14)

Le fichier [`tests/test_dss_security.py`](../../tests/test_dss_security.py) vérifie les contrôles d'accès. Il crée quatre utilisateurs, chacun avec un rôle distinct, deux services indépendants, puis construit un environnement Odoo par utilisateur avec `api.Environment(cr, uid, context)` — indispensable puisque la suite de tests s'exécute en superutilisateur.

| Test | Contrôle vérifié |
|---|---|
| `test_outsider_has_no_access_to_requests` | Un utilisateur sans groupe DSS ne peut pas lire les demandes (ACL). |
| `test_requester_cannot_read_request_of_another_service` | Règle d'enregistrement : un demandeur ne voit que ses demandes. |
| `test_chef_sees_only_his_service` | Règle d'enregistrement : un Chef ne voit que les demandes de son service. |
| `test_magasin_sees_all_requests` | Le Magasin voit bien toutes les demandes. |
| `test_state_cannot_be_written_directly` | Un `write({'state': ...})` hors workflow lève `AccessError`. |
| `test_workflow_still_changes_state` | `_dss_set_state()` continue de faire avancer la demande. |
| `test_stock_validation_requires_magasin_group` | Un non-magasinier est refusé sur son rôle, avant le contrôle d'étape. |
| `test_magasinier_passes_the_role_check` | Le magasinier franchit le contrôle de rôle et bute sur le contrôle d'étape. |
| `test_quantity_wizard_requires_stock_stage` | L'ajustement des quantités est refusé hors de l'état `valide_magasin`. |
| `test_chef_cannot_validate_his_own_request` | Un Chef demandeur ne peut pas valider sa propre demande. |
| `test_validation_wizards_are_open_to_their_groups` | Les assistants de confirmation Chef et Stock sont accessibles à leur groupe. |

## 2 ter. Tests de fiabilité des quantités et de purge (version 2.15)

| Test | Contrôle vérifié |
|---|---|
| `test_negative_quantity_is_refused_on_create` | Une quantité négative est refusée dès la création de la ligne (contrainte `@api.constrains`). |
| `test_negative_quantity_is_refused_on_write` | Une quantité négative est refusée lors d'une modification. Odoo 10 écrit la valeur avant de lancer la contrainte : le test encadre l'écriture d'un point de sauvegarde et vérifie qu'après ce retour en arrière la ligne garde sa valeur d'origine. |
| `test_zero_quantity_is_accepted_to_allow_empty_line` | Le zéro reste autorisé : on peut ajouter une ligne vide puis la remplir. |
| `test_submission_requires_positive_demanded_quantity` | Une ligne à quantité demandée nulle bloque la soumission. |
| `test_submission_requires_positive_return_for_return_material` | Un retour de matériel exige une quantité retournée strictement positive. |
| `test_submission_accepts_positive_quantities` | Une quantité positive passe le contrôle. |
| `test_cron_purges_old_sent_mails_and_keeps_log` | Le cron supprime un courriel de plus de 60 jours à l'état `sent`, mais conserve le journal. |
| `test_cron_keeps_recent_mails` | Un courriel récent n'est jamais purgé. |
| `test_cron_keeps_pending_mails_even_when_old` | Un courriel encore en file (`outgoing`) n'est pas purgé, même ancien. |

## 2 quater. Tests de garde-fou (versions 2.16 et 2.17)

[`tests/test_dss_no_parallel_circuit.py`](../../tests/test_dss_no_parallel_circuit.py) empêche la réintroduction du code retiré.

| Test | Contrôle vérifié |
|---|---|
| `test_stock_picking_has_no_dss_fields` | `stock.picking` ne porte plus `dss_number`, `dss_validation_state`, `dss_justification` ni `dss_movement_type` (2.16). |
| `test_product_template_has_no_standard_quantity` | `product.template` ne porte plus `dss_standard_qty` (2.16). |
| `test_stock_picking_keeps_eccart_method_removed` | La méthode `check_dss_ecart()` a disparu du modèle (2.16). |
| `test_approval_wizard_method_is_removed` | `action_open_wizard_approuver()` a disparu de `dss.request` (2.17). |
| `test_approval_wizard_model_is_still_absent` | Le modèle `dss.validation.approuver.wizard`, jamais écrit, n'est pas réapparu (2.17). |

## 2 quinquies. Tests du retour Basculement (version 2.19)

[`tests/test_dss_basculement_retour.py`](../../tests/test_dss_basculement_retour.py) couvre le nouveau circuit sans modifier les anciennes DSS.

| Test | Contrôle vérifié |
|---|---|
| `test_stock_validation_defers_basculement_return` | La validation Stock crée uniquement la sortie et passe à `attente_retour` |
| `test_initier_retour_opens_dedicated_view_once` | L'initiation ouvre la vue dédiée et sa répétition ne duplique pas la trace |
| `test_return_confirmation_creates_real_moves_and_preserves_output` | Le picking entrant est terminé, contient les deux articles, conserve la sortie et enregistre le signataire/date |
| `test_confirmation_requires_positive_return` | Au moins une quantité positive est obligatoire |
| `test_initial_return_cannot_exceed_output` | Une ligne initiale est plafonnée par `qty_sortie` |
| `test_second_confirmation_cannot_duplicate_picking` | Une seconde confirmation est refusée |
| `test_requester_and_chef_cannot_manage_return_or_close` | Demandeur et Chef sans groupe Magasin sont refusés |
| `test_magasin_can_close_after_return_and_lines_stay_locked` | La clôture Magasin et le verrouillage final fonctionnent |
| `test_initial_quantities_are_server_protected_during_return` | La sortie initiale ne peut pas être réécrite pendant le retour |
| `test_legacy_approved_basculement_keeps_old_closure` | Une ancienne DSS `approuve` conserve le wizard du demandeur |
| `test_return_header_is_readonly_but_one2many_save_works` | La sauvegarde One2many fonctionne, mais l'en-tête reste protégé contre les écritures RPC |
| `test_return_complement_flag_cannot_be_falsified` | Le marqueur de complément est forcé/refusé contre les appels RPC |
| `test_tiny_residual_quantity_does_not_create_a_move` | La même précision écarte un résidu de 0.001 du stock et du rapport |
| `test_qweb_report_has_both_sections_and_original_is_unchanged` | `get_html` rend réellement les deux sections sans modifier le template original |
| `test_qweb_report_repeats_preconditions_on_direct_render` | Le rendu direct répète les contrôles d'état et de rôle |

Le test de validation Stock neutralise uniquement la génération PDF, car `wkhtmltopdf` n'est pas une dépendance du scénario de workflow. Le test du transfert de retour utilise de vrais `stock.picking` et `stock.move`, sans écriture directe de `stock.quant`.

## 2 sexies. Tests des fondations de la double validation (version 2.23)

[`tests/test_dss_double_validation.py`](../../tests/test_dss_double_validation.py) contient 17 tests couvrant les contrôles ci-dessous.

| Vérification | Contrôles |
|---|---|
| Groupes et ACL | Groupe Chef Magasin présent et sans `implied_ids`; 2 ACL; 2 règles; aucune ACL d'assistant; création et suppression refusées. |
| Visibilité | Limitée aux emplacements à double validation, pour la demande et ses lignes. |
| Indicateur d'emplacement | Modifiable par l'administrateur seulement, refusé au gestionnaire de stock; valeur forcée à la création ignorée. |
| État et champs | État et 8 champs présents. |
| Délégations | Déclaration réservée au titulaire; tiers refusé; magasinier jamais suppléant Chef Magasin; suppléant actif autorisé et tracé (pour = titulaire); suppléant voit le service délégué; délégation expirée refusée et visibilité perdue. |
| Verrous | `write({'state'})` direct refusé; champ de validation direct refusé; écriture métier normale permise; quantités et en-tête verrouillés en `attente_validation_finale`. |
| `dss.service` | `dss_chef_id` refusé au Chef DSS (même valeur acceptée), permis à l'administrateur; autres champs du service permis. |
| Vues | État présent dans les barres d'état, la fiche, le filtre et le menu. |

### Exécution réelle et blocage de l'environnement

| Contrôle | Résultat |
|---|---|
| `-u dss_v2 --stop-after-init` | Code retour 0, aucune `ERROR`/`CRITICAL` au journal, 37 modules chargés. |
| Vérification à comptes réels (aucun superutilisateur), script hors dépôt, transaction annulée | 43 contrôles, 43 réussis, 0 échec. |
| Suite `--test-enable` | **Exécutable depuis 2.33** : les effets de bord ne viennent pas de la suite mais de son horaire. Les classes de test portent `at_install = False` et `post_install = True`; elles s'exécutent une seule fois, après le chargement de tous les modules. |
| Cause de l'ancien blocage | `dss_v2` était chargé en 33/37 et exécutait ses tests avant `purchase` (37/37) : les colonnes NOT NULL `purchase_warn` (`res.partner`) et `purchase_line_warn` (`product.template`) n'avaient pas de champ ORM correspondant. Aucune migration de schéma n'a été nécessaire. |
| Résultat courant | 155 tests, 0 erreur `purchase_warn`, mais 24 erreurs et 14 échecs sur d'autres sujets (service, délégation, clôture, courriels). La suite n'est pas verte. |

## 2 septies. Numéros de série (version 2.33)

Aucun test automatique ne couvre AM-03. Les scénarios ci-dessous ont été
vérifiés en shell Odoo, dans une transaction annulée à la fin :

| Scénario | Résultat |
|---|---|
| Numéro libre dans l'emplacement source | `qty_dispo = 1.0`, aucune alerte. |
| Numéro retiré du stock, puis sauvegarde | `manque_enreg = 1.0`, alerte écrite, `a_manque_stock = True` (2.34 : envoi refusé). |
| Numéro seulement réservé (`reservation_id` renseigné) | Même résultat que le retrait. |
| Scission avec un numéro absent (avant 2.34) | Reliquat d'une ligne, `lot_id` vide, quantité `1` ; origine vide ; message citant le numéro et l'article. Fonction supprimée en 2.34. |
| Reliquat avec un numéro, validation Stock (avant 2.34) | Quant `1.0 → 0.0`, `restrict_lot_id` renseigné, `qty_dispo_figee = 1.0`, état `approuve`. |
| Article sans numéro | Disponibilité `3.0`, aucune alerte, comportement inchangé. |
| DSS déjà validée | Aucune alerte réécrite (figement). |
| Figeage groupé | Numéro libre : `1.0` ; article simple : `3.0`. |
| ACL par groupe | Les cinq groupes DSS lisent un numéro sans `stock.group_stock_user`. |

Non vérifié : validations simultanées sur le même numéro (le verrou `FOR
UPDATE` est lu dans le code, pas testé à deux transactions), rendu navigateur
du menu déroulant et de la colonne, PDF/BL avec un numéro.

## 3. Mode opératoire d'exécution

### 3.1 Préparer une base de test

Les tests créent des utilisateurs, des services et parfois des emplacements de stock. Ils ne doivent **jamais** être lancés sur la base de production.

```bash
# Copie de la base de production vers une base de test
sudo -u postgres createdb DSS_V2_TEST -T DSS_V2_DB
```

### 3.2 Lancer les tests

Utiliser l'interpréteur **de l'instance Odoo 10** (Python 2.7) et son fichier de configuration :

```bash
python odoo-bin -c odoo.conf -d DSS_V2_TEST -u dss_v2 --test-enable --stop-after-init
```

### 3.3 Lire le résultat

| Signal dans la sortie | Signification |
|---|---|
| `Ran N tests` puis `OK` | Tous les tests passent |
| `FAIL` | Assertion métier fausse : le comportement ne correspond plus à la documentation |
| `ERROR` | Exception pendant le test (souvent un modèle ou un champ manquant) |
| `AccessError` inattendu | Un droit ou une règle d'enregistrement bloque le scénario testé |
| Aucun test exécuté | Le module n'a pas été mis à jour (`-u dss_v2`), ou le dossier `tests/` n'est pas découvert |

### 3.4 Portée réelle de l'exécution

- Les tests couvrent les notifications, la sécurité, les quantités, la clôture, les services, les emplacements, les garde-fous et le nouveau retour Basculement. Ils **ne certifient pas** le rendu visuel PDF, les e-mails réellement envoyés ni toutes les interactions du client Web.
- Aucun courriel réel n'est envoyé : toutes les adresses utilisent le domaine réservé `.invalid`.
- La clé `"tests"` du manifeste est **informative**. Sous Odoo 10, les suites doivent aussi être importées dans [`tests/__init__.py`](../../tests/__init__.py) pour être découvertes par le chargeur Python ; les tests Basculement, sécurité et garde-fous y sont désormais importés.
- Le résultat n'est valable que pour l'environnement ciblé : une exécution locale ne certifie pas la base de production.

## 3 bis. Incident Unicode du wizard de quantités

Un `UnicodeDecodeError: 'ascii' codec can't decode byte 0xc3` a été observé dans `dss_qty_sortie_wizard.py`, dans `action_valider()`, lors de la construction d'un message contenant le nom d'un article ou d'un utilisateur. La cause était l'interpolation d'une valeur Unicode dans une chaîne `str` Python 2. La correction consiste à utiliser des chaînes Unicode `u"..."` pour les messages et les séparateurs construits par cette méthode. Le scénario à rejouer sur Odoo 10 doit inclure un article, un utilisateur et un motif comportant des accents.

## 4. Fiche de mémorisation

| Repère | À retenir |
|---|---|
| Couverture | Les tests portent sur les notifications, pas sur l'ensemble du workflow, des mouvements ou des PDF. |
| SMTP | Aucun e-mail réel n'est envoyé par ces tests. |
| Résultat | Toujours lire le résultat du test runner de l'environnement ciblé. |
| Source | [`tests/test_dss_notifications.py`](../../tests/test_dss_notifications.py), entrée dans [`__manifest__.py`](../../__manifest__.py). |