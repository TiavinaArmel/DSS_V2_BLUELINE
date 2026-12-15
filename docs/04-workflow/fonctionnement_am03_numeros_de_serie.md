# Fonctionnement AM-03 : numéros de série sur une ligne de DSS

Ce guide décrit le circuit des numéros de série depuis la version `2.35`. Il
s'adresse à une personne qui découvre le module : il part du besoin, suit une
demande de bout en bout, puis donne le détail technique et les limites.

## 1. En 30 secondes

1. Une ligne sérialisée porte une quantité entière positive et autant de
   numéros dans `lot_ids`.
2. L'égalité stricte est vérifiée à l'envoi puis avec `qty_sortie` avant le
   mouvement.
3. Les numéros proposés sont dans la source, non réservés et non retenus par
   une autre DSS envoyée.
4. Les brouillons peuvent partager un numéro; l'envoi du second est refusé avec
   la référence de la DSS qui l'a retenu.
5. Un `stock.move` distinct sort chaque numéro sélectionné.
6. L'assistant `dss.serie.wizard` aide à cocher les numéros (compteur en direct, plafond local, case d'en-tête de sélection rapide). Le serveur reste maître des contrôles.

La rétention par une DSS envoyée est un blocage logique du module, pas une
réservation Odoo. Un rejet libère automatiquement les numéros.

Les produits sans suivi et les produits suivis par lot ne changent pas de
comportement.

## 2. Quand la règle s'applique

| Situation | Règle appliquée |
|---|---|
| `product_id.tracking == 'serial'` | La ligne porte `lot_ids`; le compte doit égaler `qty_demandee` à l'envoi et `qty_sortie` à la validation Stock. |
| Sens `Sortie`, `Transfert` ou `Sortie + Entree` (`_DSS_SENS_QUI_CONSOMMENT`) | Le numéro est contrôlé et sorti. |
| Type `retour_materiel` (sens `Entree`) | Aucune règle de numéro : `_dss_lignes_series_sortie()` renvoie un ensemble vide. |
| Ligne `is_retour_complement` (supplément du retour Basculement) | Exclue des contrôles de sortie ; le numéro n'est pas repris par le mouvement de retour. |
| `product_id.tracking == 'none'` ou `'lot'` | Comportement antérieur : aucune colonne de numéro, aucun contrôle. |

`_dss_sortie_consomme_stock()` décide si la demande retire du stock. C'est la
même liste de sens pour AM-04, les alertes et les numéros de série.

## 3. Règles de gestion

1. **Quantité entière positive.** Chaque ligne sérialisée demandant du stock
   exige une quantité entière supérieure à zéro.
2. **Égalité stricte.** Le bandeau et l'envoi signalent « Article X : N numéros
   demandés, M sélectionnés » si les comptes diffèrent. L'envoi est bloqué.
3. **Disponibilité.** Chaque numéro doit avoir un quant positif non réservé à
   l'emplacement source; les numéros retenus par d'autres DSS envoyées sont
   exclus.
4. **Unicité dans la demande.** Le même numéro peut exister sur plusieurs
   brouillons, mais pas deux fois dans une même DSS.
5. **Revalidation avant écriture.** Le Magasin revérifie chaque numéro, son
   produit, sa rétention et ses quants verrouillés avant de créer un picking.
6. **Mouvement exact.** Chaque numéro retenu a son propre `stock.move` avec
   `restrict_lot_id`; les opérations portent un numéro chacune.

## 4. Parcours, étape par étape

### 4.1 Saisie et enregistrement

| Moment | Contrôle ou effet |
|---|---|
| Choix de l'article | `_onchange_product_id_lot_ids()` vide les numéros incompatibles et renvoie le domaine; la ligne peut utiliser `many2many_tags`. |
| Liste des numéros | `_dss_lots_disponibles()` lit les quants positifs non réservés de la source et retire ceux retenus par une autre DSS envoyée. |
| Nombre coché | `_onchange_lot_ids_qty_demandee()` peut aligner la quantité sur le nombre de numéros sélectionnés. |
| Changement d'emplacement source | `dss.request._onchange_location_id_lot_ids()` retire les numéros absents du nouvel emplacement. |
| Enregistrement | Les contraintes vérifient quantité entière positive, article, suivi sérial et unicité dans la DSS; l'égalité de nombre est une alerte, pas une contrainte bloquant la sauvegarde. |

Les `onchange` agissent dans le formulaire seulement. Les contraintes et les
contrôles de validation sont côté serveur.

### 4.2 Validation Chef

Aucun contrôle de numéro. La validation Chef ne vérifie ni la présence du
numéro en stock ni sa réservation : le stock peut changer avant le Magasin.

### 4.3 Validation Magasin

`action_valider_magasin()` exécute les étapes dans cet ordre :

1. contrôle du rôle Magasin et de l'état `valide_magasin` ;
2. `_dss_verifier_series_avant_validation(verifier_sortie=True)` : compte
   exact des numéros, produit, rétention, quants non réservés et verrouillage
   `FOR UPDATE` ;
3. `_dss_figer_stock_validation_magasin()` : `qty_dispo_figee` par ligne
   (voir § 8) ;
4. signature et date du magasinier ;
5. `_prepare_quantities_before_stock_validation()` : reprise des quantités,
   contrôle de stock AM-04, calcul de l'écart ;
6. emplacement sans double validation : `_generer_mouvements_selon_sens()` ;
   emplacement à double validation : état `attente_validation_finale`, aucun
   mouvement.

### 4.4 Validation finale du Chef Magasin

`action_valider_validation_finale()` appelle de nouveau
`_dss_verifier_series_avant_validation(verifier_sortie=True)` avant de créer
les mouvements. Le numéro peut avoir été pris entre-temps : la validation est
alors refusée. Le figeage, lui, a déjà eu lieu à la validation du magasinier.

### 4.5 Mouvement de stock

| Élément | Effet |
|---|---|
| `stock.move.restrict_lot_id` | Reçoit un seul numéro de `line.lot_ids` sur chaque mouvement. |
| `stock.move` créé | Un mouvement de quantité 1 par numéro retenu, en Sortie et Transfert. |
| `action_confirm()` puis `action_assign()` | Réserve le stock standard Odoo. |
| `_dss_renseigner_lots_operations(picking)` | Reporte les numéros réservés sur `pack_operation_ids` (`pack_lot_ids`) et renseigne `qty_done`. |
| `action_done()` | Termine le transfert : le quant du numéro quitte l'emplacement source. |

Les mouvements de retour (clôture, Basculement) ne portent pas de
`restrict_lot_id` : le numéro est choisi à la sortie, pas au retour.

### 4.6 Figeage du stock

À la validation Magasin, `_dss_disponibilites_lignes()` calcule le stock avant
le mouvement. Une ligne sérialisée reçoit le nombre de numéros disponibles
pour l'article (y compris ceux retenus par cette DSS). La valeur est écrite
dans `qty_dispo_figee` et les alertes sont remises à zéro. Voir
[le figeage du stock](05-stock-fige-validation-magasin.md).

### 4.7 Assistant de sélection des numéros (`dss.serie.wizard`)

L'assistant est ouvert par le bouton « Sélectionner les numéros de série »
(demandeur, brouillon) ou « Modifier N° série » (Magasin, `valide_magasin`).
Il sert les mêmes règles serveur que la fiche : il ne crée aucune réservation
et réécrit `lot_ids` à la confirmation.

| Élément | Comportement |
|---|---|
| Sélecteur de ligne | `line_a_traiter_id` limite la liste à l'article de la ligne (`domain` sur `tracking = serial`, hors retours). `default_get` ouvre la ligne demandée (`default_line_a_traiter_id`) ou la première ligne sérialisée. |
| Candidats | `dss.serie.wizard.candidat` : un numéro par ligne (`selected`, `selectable`, `retenu_par`, `lot_state`). Un numéro retenu par une autre DSS envoyée reste visible, sans case (`selectable = False`). |
| Ouverture | Un numéro déjà coché mais retenu ailleurs est décoché et annoncé (`serie_retires_info`). `candidats_modifies` passe à vrai si l'ouverture retire un numéro. |
| Mémoire de ligne | La sélection affichée est écrite dans la ligne mémoire `line_ids.lot_ids` au changement de ligne, puis restituée au retour (`line_affichee_id`). |
| Compteur et plafond | Le widget JavaScript `dss_serie_check` (case `selected`) met à jour le compteur et l'état sans aller-retour et refuse la case N+1. Sans script, la case redevient une case booléenne ordinaire ; le plafond est alors bloqué par `action_valider`. |
| Sélection rapide | La case d'en-tête du tableau (`selection_rapide`) coche les numéros disponibles jusqu'à la quantité cible, en conservant les choix déjà faits, sans dépasser la cible. |
| Filtre | `search_lot` reconstruit les candidats sans perdre les cases cochées. |
| Confirmation | `action_valider()` refuse le surplus, revalide chaque numéro (`_dss_lots_selectionnables()`) puis écrit `lot_ids` sur la ligne DSS. Une sélection incomplète reste bloquante à l'envoi. |
| Tableau | `candidat_ids` est en `create="0" delete="0"` : aucune ligne ne peut être ajoutée ni supprimée. |

La fiche DSS affiche le bouton dès qu'une ligne sérialisée est ajoutée
(`dss_a_des_series`, `peut_choisir_series`) et un résumé (`dss_series_resume`).

## 5. Schémas

### 5.1 Flux global

```text
Saisie de la ligne
  |  article serial -> numéro proposé parmi les quants libres de la source
  |  qty_demandee = 1
  v
Enregistrement
  |  4 contraintes : unité, article du numéro, suivi, unicité DSS ouverte
  v
Validation Chef (aucun contrôle de numéro)
  v
Validation Magasin
  |  1. numéro présent et libre ?  -- non --> refus
  |  2. quant verrouillé (FOR UPDATE)
  |  3. qty_dispo_figee = 1 ou 0
  |  4. quantités préparées, contrôle de stock
  v
Double validation ? -- oui --> attente_validation_finale
  |                              |  Chef Magasin : nouveau contrôle du numéro
  |                              v
  +-------------------------> mouvement : restrict_lot_id = numéro
                                 |  pack operations + action_done
                                 v
                              sortie du numéro
```

### 5.2 Suite des contrôles à la validation

```text
action_valider_magasin()
  |
  +-- 1. rôle Magasin + état valide_magasin            -- refus : AccessError / ValidationError
  |
  +-- 2. _dss_verifier_series_avant_validation()
  |      +-- emplacement source présent ?              -- refus
  |      +-- numéro renseigné ?                        -- refus
  |      +-- qty_demandee == 1 ?                       -- refus
  |      +-- numéro du bon article ?                   -- refus
  |      +-- numéro libre sur les autres DSS ?         -- refus
  |      +-- quant libre à la source (FOR UPDATE) ?    -- refus
  |
  +-- 3. _dss_figer_stock_validation_magasin()         (qty_dispo_figee)
  |
  +-- 4. _prepare_quantities_before_stock_validation() (stock AM-04, écart)
  |
  +-- 5. _dss_verifier_series_avant_validation(verifier_sortie=True)
  |      +-- numéro présent, qty_demandee == 1, qty_sortie == 1, article,
  |          unicité, quant libre                        -- refus
  |
  +-- 6. double validation ? -- oui --> attente_validation_finale (aucun mouvement)
  |
  +-- 7. mouvement + pack operations + action_done
```

## 6. Disponibilité d'une ligne à numéro dans les alertes AM-04

La règle est unique et donne le même résultat partout : `qty_dispo`, le manque
enregistré, le message du bandeau et le refus d'envoi.

| Élément | Calcul pour une ligne à numéro |
|---|---|
| Disponibilité | Nombre de numéros distincts présents à la source, avec `qty > 0` et `reservation_id = False`, moins ceux retenus par une autre DSS envoyée. |
| `qty_dispo` et `qty_dispo_affichee` | Nombre de numéros disponibles; les numéros retenus par la DSS courante restent comptés. |
| `manque_enreg` et `a_manque_stock` | `_rafraichir_alerte_stock()` persiste le manque de stock et le message d'égalité; le bandeau apparaît aussi si le compte sélectionné diffère. |
| Message et refus d'envoi | `_dss_lignes_en_manque()` produit le message de stock et/ou « Article X : N numéros demandés, M sélectionnés »; `_dss_controles_avant_envoi()` refuse le même résultat. |

Un quant réservé par un autre mouvement est donc traité comme indisponible;
la validation Magasin refait le contrôle avec verrouillage.

Les lignes sans numéro suivent le stock total de l'article.

## 7. Numéro indisponible : refus de l'envoi

Aucune scission n'existe plus depuis 2.34. Un numéro absent ou réservé compte
comme indisponible. Les numéros sélectionnés doivent aussi égaler exactement
la quantité demandée pour l'envoi.

| Situation | Résultat |
|---|---|
| Les numéros sont libres et le compte est exact | Disponibilité égale au nombre de numéros libres; l'envoi passe. |
| Le compte sélectionné est faux | Message dans le bandeau et refus de l'envoi; l'enregistrement reste autorisé. |
| Un numéro est absent ou réservé | Le disponible diminue; l'envoi est bloqué si la quantité demandée dépasse le nombre disponible. |
| Un numéro est retenu par une autre DSS envoyée | Le domaine l'exclut et l'envoi cite la référence de cette autre DSS. |

Un brouillon peut partager un numéro avec un autre brouillon; seul l'envoi
réserve logiquement la sélection. Rejet et clôture libèrent cette rétention.

Deux envois simultanés sur le même numéro ne peuvent pas réussir. La méthode
d'envoi verrouille puis met à jour la ligne du numéro : sous l'isolation
`REPEATABLE READ` d'Odoo 10, la transaction qui attend reçoit une erreur de
sérialisation au lieu de relire un état périmé. Elle est refusée avec le
message « Les numéros de série de la DSS … sont en cours de traitement par une
autre demande. »

## 8. Cas particuliers et interactions

| Sujet | Comportement |
|---|---|
| Double validation | Le figeage et le premier contrôle ont lieu à la validation du magasinier ; un second contrôle du numéro a lieu à la validation finale, avant le mouvement. |
| Stock figé | `qty_dispo_figee` vaut le nombre de numéros disponibles par article sérialisé. Les alertes ne sont plus recalculées après le figeage. |
| AM-12 | Inchangée : `dss.stock.alert` surveille la quantité par article et emplacement, sans notion de numéro. |
| AM-06 | La double validation et ses délégations ne changent pas ; seul l'ordre des contrôles de numéro est ajouté. |
| Sens `Sortie` | Chaque numéro contrôlé produit un mouvement sortant distinct avec `restrict_lot_id`. |
| Sens `Transfert` | Même contrôle ; un mouvement interne par numéro. |
| Sens `Sortie + Entree` (dépannage) | La sortie porte le numéro ; l'entrée de clôture n'en porte pas. |
| Basculement | Sortie initiale avec le numéro ; retour différé sans numéro. Une ligne `is_retour_complement` est exclue des contrôles. |
| `retour_materiel` | Aucun numéro affiché (vue) et aucun contrôle ; la colonne `lot_ids` est masquée. |

## 9. Messages d'erreur

| Message exact du code | Quand | Que faire |
|---|---|---|
| « Article %s : %s numéros demandés, %s sélectionnés. » | Bandeau et envoi lorsque les comptes diffèrent. | Sélectionner ou retirer des numéros, ou corriger la quantité. |
| « L'article %s est suivi par numéro de série : la ligne doit demander une quantité entière positive. » | Contrainte `_check_serial_quantity_is_positive_integer`. | Corriger la quantité demandée. |
| « Le numéro de série %s appartient à l'article %s, pas à l'article %s (DSS %s). » | Contrainte `_check_lots_match_product`. | Choisir un numéro de l'article de la ligne. |
| « Le numéro de série %s figure déjà sur une autre ligne de la DSS %s (article %s). » | Contrainte `_check_lots_are_unique_on_request`. | Retirer le doublon dans cette demande. |
| « Le numéro de série %s est déjà retenu par la DSS %s. » | Envoi, numéro sélectionné par une autre DSS envoyée. | Retirer le numéro ou attendre le rejet/la clôture de l'autre DSS. |
| « Les numéros de série de la DSS %s sont en cours de traitement par une autre demande. » | Envoi ou validation lancés en même temps depuis deux sessions sur le même numéro. | Recharger la fiche et réessayer : l'autre demande a réservé le numéro. |
| « Un emplacement source est requis pour vérifier les numéros de série de la DSS %s. » | Validation Magasin, sans emplacement. | Renseigner l'emplacement. |
| « Numéro de série manquant pour l'article %s (DSS %s). » | Validation Magasin, ligne sans numéro. | Choisir un numéro disponible. |
| « Article %s : %s numéros sélectionnés, mais la quantité à sortir est %s. » | Validation Magasin, nombre différent de `qty_sortie`. | Corriger la quantité de sortie avant validation. |
| « Le numéro de série %s ne correspond pas à l'article %s (DSS %s). » | Validation Magasin, numéro d'un autre article. | Choisir le bon numéro. |
| « Le numéro de série %s est retenu par la DSS %s. » | Validation Magasin, numéro pris par une autre DSS envoyée. | Choisir un autre numéro. |
| « Le numéro de série %s de l'article %s n'est plus disponible dans l'emplacement source de la DSS %s. » | Validation Magasin, quant absent, nul ou réservé. | Réapprovisionner ou choisir un numéro libre. |
| « Les numéros de série réservés ne correspondent pas aux quantités du transfert %s. » | `_dss_renseigner_lots_operations`, incohérence des lots réservés. | Vérifier le transfert et les réservations Odoo. |

## 10. Détail technique

| Élément | Fichier | Nom exact | Rôle |
|---|---|---|---|
| Champ suivi | `models/dss_request_line.py` | `tracking` | `Selection` lié à `product_id.tracking`, lecture seule. |
| Champ numéro | `models/dss_request_line.py` | `lot_ids` | `Many2many(stock.production.lot)`, `copy=False`, table `dss_request_line_lot_rel`. |
| Calcul de disponibilité | `models/dss_request_line.py` | `_compute_qty_dispo` | Dépend de `lot_ids`; compte les numéros disponibles de l'article. |
| Onchange article | `models/dss_request_line.py` | `_onchange_product_id_lot_ids` | Vide les numéros incompatibles et renvoie le domaine. |
| Liste des numéros | `models/dss_request_line.py` | `_dss_lots_disponibles` | Quants libres de la source, moins les numéros retenus par d'autres DSS envoyées. |
| Onchange numéros | `models/dss_request_line.py` | `_onchange_lot_ids_qty_demandee` | Peut aligner la quantité demandée sur le nombre de numéros cochés. |
| Contraintes | `models/dss_request_line.py` | `_check_serial_quantity_is_positive_integer`, `_check_lots_match_product`, `_check_lots_require_serial_tracking`, `_check_lots_are_unique_on_request` | Quantité entière positive, bon produit/suivi, unicité dans la demande. |
| Onchange emplacement | `models/dss_request.py` | `_onchange_location_id_lot_ids` | Retire les numéros absents du nouvel emplacement. |
| Sens qui consomment | `models/dss_request_stock.py` | `_dss_sortie_consomme_stock`, `_DSS_SENS_QUI_CONSOMMENT` | Décide si la demande retire du stock. |
| Lignes concernées | `models/dss_request_stock.py` | `_dss_lignes_series_sortie` | Lignes `serial` hors retour matériel et hors complément. |
| Contrôle d'envoi | `models/dss_request_stock.py` | `_dss_verifier_series_avant_envoi` | Réserve les numéros par `_dss_verrouiller_lots()` et vérifie leur rétention logique. |
| Contrôle avant validation | `models/dss_request_stock.py` | `_dss_verifier_series_avant_validation` | Revalide chaque numéro et verrouille les lots et quants par `FOR UPDATE`. |
| Disponibilité des numéros | `models/dss_request_stock.py` | `_dss_qty_disponible_lot` | Nombre de numéros libres pour l'article. |
| Disponibilités | `models/dss_request_stock.py` | `_dss_disponibilites_lignes` | Applique la même règle de compte des numéros que les alertes. |
| Figeage | `models/dss_request_stock.py` | `_dss_figer_stock_validation_magasin` | Écrit `qty_dispo_figee` avec le helper groupé. |
| Lots des opérations | `models/dss_request_stock.py` | `_dss_renseigner_lots_operations` | `pack_lot_ids` et `qty_done` avant `action_done()`. |
| Mouvement | `models/dss_request_stock.py` | `restrict_lot_id` dans `_generer_mouvement_sortie` et `_generer_mouvement_transfert` | Un `stock.move` distinct par numéro. |
| Appels | `models/dss_request_workflow.py` | `action_valider_magasin`, `action_valider_validation_finale` | Ordre des contrôles décrit au § 4. |
| Vue | `views/dss_request_views.xml` | `tracking`, `lot_ids` | `tracking` masqué ; `lot_ids` avec `many2many_tags`, visible si `tracking == 'serial'` et hors retour matériel. |
| Droits | `security/ir.model.access.csv` | `access_stock_production_lot_*` | Lecture seule de `stock.production.lot` pour les cinq groupes DSS. |

### Verrouillage des quants

Avant de figer le stock, la méthode de contrôle exécute un `SELECT ... FOR
UPDATE` sur `stock_quant`, filtré par article, emplacement, numéro, `qty > 0`
et `reservation_id IS NULL`. Les quants sont verrouillés jusqu'à la fin de la
transaction. Deux validations simultanées ne peuvent donc pas réserver le même
numéro.

### Droits d'accès

Cinq lignes ACL accordent `perm_read = 1` et aucun autre droit sur
`stock.production.lot` : `group_dss_demandeur`, `group_dss_chef`,
`group_dss_magasin`, `group_dss_chef_magasin` et `group_dss_securite`. Les
groupes DSS n'ont pas d'`implied_ids` entre eux : chaque groupe a sa ligne.

### Changements de vue

Dans l'onglet Articles, `tracking` est présent mais masqué (`invisible="1"`).
`lot_ids` utilise `many2many_tags` et est masqué si l'article n'est pas
`serial` ou si la demande est un retour matériel. L'égalité de compte est
contrôlée côté serveur, sans rendre le champ obligatoire à la sauvegarde.

## 11. Tests

### Scénarios historiques exécutés avant la version 2.35

Ces résultats documentent les versions antérieures et ne valident pas la
nouvelle sélection multiple :

| Scénario | Résultat observé |
|---|---|
| Article à 3 numéros, DSS avec SN-001 libre | Ancienne règle : `qty_dispo=1.0`, aucune alerte. |
| SN-001 retiré du stock puis sauvegarde | Ancienne règle : `manque_enreg=1.0`, alerte écrite, `a_manque_stock=True`. |
| SN-002 seulement réservé | Même résultat que le retrait. |
| Scission avec SN-001 absent (avant 2.34) | Reliquat : une ligne, `lot_id` vide, quantité `1` ; origine vide ; message citant SN-001 et l'article. Fonction supprimée en 2.34. |
| Reliquat avec SN-003, validation Stock (avant 2.34) | Quant `1.0 → 0.0`, `restrict_lot_id=SN-003`, `qty_dispo_figee=1.0`, état `approuve`. |
| Article sans numéro | Disponibilité `3.0`, aucune alerte, comportement inchangé. |
| DSS validée puis rafraîchie | Aucune alerte réécrite (figement). |
| Figeage groupé | Ancienne règle : numéro libre `qty_dispo_figee=1.0` ; article simple `3.0`. |
| ACL par groupe | Les cinq groupes lisent un numéro sans `stock.group_stock_user`. |

### Scénarios non exécutés (non vérifié)

- **Rendu navigateur** : `many2many_tags` dans la liste éditable, « Rechercher
  plus » et le domaine onchange n'ont pas été contrôlés dans un navigateur.
- **PDF et bon de livraison** avec un numéro de série : non vérifiés. Le template porte une colonne « N° SÉRIE » et trie les lignes à numéro en premier (`_get_lines_bon_livraison()`), mais aucun PDF avec numéro n'a été rendu pendant la rédaction.
- **Tests automatiques 2.35** : `test_dss_serial_multi.py` (quantité entière, doublons en brouillon, blocage d'un compte incorrect, champs `dss_a_des_series` / `dss_series_resume`), `test_dss_am03_series_valide_magasin.py`, `test_dss_serial_scenarios.py` (dont `TestDssSerieWizardB1`) et `test_dss_serie_demandeur.py` (assistant côté demandeur). Dernière exécution complète rapportée sur `dss_v2_test` : `test_dss_serial_scenarios` 14/14, `test_dss_am03_series_valide_magasin` 8, `test_dss_serial_multi` 3, `test_dss_serie_demandeur` 6. La suite complète reste rouge sur des cas hérités.

## 12. Limites connues et dépannage

| Symptôme | Cause probable | Action |
|---|---|---|
| Le demandeur ne voit aucun numéro dans la liste. | Article non `serial`, emplacement source vide, numéros tous réservés, ou droits de lecture du lot absents. | Vérifier `tracking`, les quants de l'emplacement exact, `reservation_id`, et les ACL `stock.production.lot`. |
| « Numéro de série manquant » à la validation Magasin. | La ligne a été enregistrée sans numéro. | Choisir un numéro disponible, puis valider. |
| Le numéro proposé n'apparaît plus après sauvegarde. | Un autre mouvement l'a réservé ou sorti. | Choisir un autre numéro ; l'envoi est refusé tant que le numéro manque. |
| « n'est plus disponible dans l'emplacement source ». | Quant absent, quantité nulle ou réservé. | Réapprovisionner ou libérer la réservation. |
| Le numéro reste affiché après un changement d'emplacement. | Changement fait hors formulaire (import, RPC) : l'`onchange` ne s'exécute pas. | Corriger la ligne ; la validation Magasin refusera un numéro absent. |
| L'envoi est bloqué avec un écart de numéros. | Le nombre sélectionné diffère de la quantité demandée. | Aligner les numéros cochés et la quantité demandée. |

## 13. Historique

| Repère | Valeur |
|---|---|
| Version | `2.35` (manifeste et documentation alignés). |
| Branche d'origine | `feature/AM-03-serial`. |
| Commits | `54c6cd6` (champs, filtrage par emplacement, contraintes), `c8a5e25` (contrôles de validation, mouvement, figeage), `9cde1ba` (passage à `lot_ids` Many2many), `45b91ef` (assistant `dss.serie.wizard`), `08cf8f9` (sélection rapide). |
| Documentation | Ce guide, complété par les fiches de modèles et la doc de sécurité. |

## 14. Fiche de mémorisation

| Repère | À retenir |
|---|---|
| Champ | `lot_ids` Many2many sur `dss.request.line`, widget `many2many_tags`. |
| Assistant | `dss.serie.wizard` et `dss.serie.wizard.candidat` ; widget `dss_serie_check` ; case d'en-tête `selection_rapide`. |
| Ouverture | Un numéro retenu ailleurs est décoché et annoncé ; la sélection est mémorisée par ligne. |
| Quantité | Entier positif, strictement égale au nombre de numéros à l'envoi. |
| Disponibilité | Nombre de numéros libres à l'emplacement source, jamais le stock total. |
| Rétention | Blocage logique à partir de l'envoi; rejet/clôture libèrent. Ce n'est pas une réservation Odoo. |
| Mouvement | Un `stock.move` par numéro avec `restrict_lot_id`. |
| Alertes | Même disponibilité dans `qty_dispo`, `manque_enreg`, le bandeau et le refus d'envoi. |
| Validation | Revalidation des numéros, de leur compte par rapport à `qty_sortie` et des quants verrouillés. |
| Verrou | `SELECT ... FOR UPDATE` sur les numéros retenus et les quants avant le mouvement. |
| Source | [`dss_request_line.py`](../../models/dss_request_line.py), [`dss_request_stock.py`](../../models/dss_request_stock.py), [`dss_request_workflow.py`](../../models/dss_request_workflow.py), [`dss_request_views.xml`](../../views/dss_request_views.xml). |
