# Fonctionnement AM-03 : numéros de série sur une ligne de DSS

Ce guide décrit le circuit des numéros de série ajouté en version `2.33`. Il
s'adresse à une personne qui découvre le module : il part du besoin, suit une
demande de bout en bout, puis donne le détail technique et les limites.

## 1. En 30 secondes

1. Un article suivi par numéro de série est demandé **unité par unité**.
2. La ligne porte le numéro exact à sortir dans `lot_id`.
3. Le numéro doit être présent dans l'emplacement source et ne pas être réservé.
4. Le même numéro ne peut figurer que sur une seule DSS ouverte.
5. Le mouvement de stock sort ce numéro, et non un autre.

Les produits sans suivi et les produits suivis par lot ne changent pas de
comportement.

## 2. Quand la règle s'applique

| Situation | Règle appliquée |
|---|---|
| `product_id.tracking == 'serial'` | La ligne peut porter `lot_id`, et doit en porter un avant la validation Stock. |
| Sens `Sortie`, `Transfert` ou `Sortie + Entree` (`_DSS_SENS_QUI_CONSOMMENT`) | Le numéro est contrôlé et sorti. |
| Type `retour_materiel` (sens `Entree`) | Aucune règle de numéro : `_dss_lignes_series_sortie()` renvoie un ensemble vide. |
| Ligne `is_retour_complement` (supplément du retour Basculement) | Exclue des contrôles de sortie ; le numéro n'est pas repris par le mouvement de retour. |
| `product_id.tracking == 'none'` ou `'lot'` | Comportement antérieur : aucune colonne de numéro, aucun contrôle. |

`_dss_sortie_consomme_stock()` décide si la demande retire du stock. C'est la
même liste de sens pour AM-04, les alertes et les numéros de série.

## 3. Règles de gestion

1. **Une ligne, une unité.** Une ligne à numéro de série d'une demande qui
   consomme du stock doit demander exactement `1` (`_check_serial_quantity_is_one`).
2. **Numéro libre à la source.** Le numéro doit exister dans l'emplacement
   source exact, avec `qty > 0` et `reservation_id = False`.
3. **Un numéro, une DSS ouverte.** Un numéro déjà présent sur une DSS dont
   l'état n'est ni `rejete` ni `cloture` est refusé.
4. **Numéro obligatoire avant la validation Magasin.** Le contrôle a lieu dans
   `action_valider_magasin()`, avant le figeage du stock et avant tout
   mouvement. Le champ `lot_id` n'est pas `required=True` dans le modèle : la
   ligne peut être enregistrée incomplète, pas validée.
5. **Le mouvement sort ce numéro.** `restrict_lot_id` est renseigné sur le
   `stock.move` ; les opérations de transfert reçoivent le lot
   (`pack_lot_ids`) avant `action_done()`.

## 4. Parcours, étape par étape

### 4.1 Saisie et enregistrement

| Moment | Contrôle ou effet |
|---|---|
| Choix de l'article | `_onchange_product_id_lot_id()` vide un numéro incompatible, force `qty_demandee = 1.0` pour une ligne qui consomme du stock, et renvoie le domaine des numéros disponibles. |
| Liste des numéros | `_dss_lots_disponibles()` lit les `stock.quant` de l'emplacement source (`lot_id` non vide, `qty > 0`, `reservation_id = False`) et retire les numéros déjà posés sur une autre DSS ouverte. |
| Changement d'emplacement source | `dss.request._onchange_location_id_lot_id()` vide un numéro absent du nouvel emplacement. |
| Enregistrement | Les quatre contraintes de `dss.request.line` contrôlent l'unité, l'article du numéro, le suivi de l'article et l'unicité. Aucune vérification de présence en stock à ce stade. |

Les `onchange` agissent dans le formulaire seulement. Les contraintes et les
contrôles de validation sont côté serveur.

### 4.2 Validation Chef

Aucun contrôle de numéro. La validation Chef ne vérifie ni la présence du
numéro en stock ni sa réservation : le stock peut changer avant le Magasin.

### 4.3 Validation Magasin

`action_valider_magasin()` exécute les étapes dans cet ordre :

1. contrôle du rôle Magasin et de l'état `valide_magasin` ;
2. `_dss_verifier_series_avant_validation()` : présence du numéro, quantité
   demandée à `1`, article du numéro, unicité sur les autres DSS ouvertes,
   puis verrouillage et contrôle du quant libre (`FOR UPDATE`) ;
3. `_dss_figer_stock_validation_magasin()` : `qty_dispo_figee` par ligne
   (voir § 8) ;
4. signature et date du magasinier ;
5. `_prepare_quantities_before_stock_validation()` : reprise des quantités,
   contrôle de stock AM-04, calcul de l'écart ;
6. `_dss_verifier_series_avant_validation(verifier_sortie=True)` : la quantité
   de sortie doit aussi valoir `1` ;
7. emplacement sans double validation : `_generer_mouvements_selon_sens()` ;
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
| `stock.move.restrict_lot_id` | Reçoit `line.lot_id` pour un article `serial`, hors ligne de complément (`_generer_mouvement_sortie`, `_generer_mouvement_transfert`). |
| `stock.move` créé | Un mouvement par ligne retenue, avec la quantité sortie. |
| `action_confirm()` puis `action_assign()` | Réserve le stock standard Odoo. |
| `_dss_renseigner_lots_operations(picking)` | Reporte les numéros réservés sur `pack_operation_ids` (`pack_lot_ids`) et renseigne `qty_done`. |
| `action_done()` | Termine le transfert : le quant du numéro quitte l'emplacement source. |

Les mouvements de retour (clôture, Basculement) ne portent pas de
`restrict_lot_id` : le numéro est choisi à la sortie, pas au retour.

### 4.6 Figeage du stock

À la validation Magasin, `_dss_disponibilites_lignes()` calcule toutes les
lignes en une lecture groupée. Une ligne à numéro de série reçoit `1.0` si son
quant est libre, sinon `0.0`. La valeur est écrite dans `qty_dispo_figee` et
les alertes de la ligne sont remises à zéro. Voir
[le figeage du stock](05-stock-fige-validation-magasin.md).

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
enregistré, `stock_suffisant` et le filtre SQL.

| Élément | Calcul pour une ligne à numéro |
|---|---|
| Disponibilité | `1` si le numéro est présent à l'emplacement source exact avec `qty > 0` et `reservation_id = False`, sinon `0`. Jamais le stock total de l'article. |
| `qty_dispo` | Résultat de `dss.request._dss_disponibilites_lignes()`, une lecture groupée par lot. |
| `manque_enreg` et `a_scinder` | `_rafraichir_alerte_stock()` lit la même table de disponibilités. `a_scinder` passe à vrai dès qu'une ligne en manque porte un `lot_id`, même à disponible nul. |
| `stock_suffisant` | `_compute_stock_suffisant()` agrège les quants libres par couple `(emplacement, lot)` dans un `read_group`, puis compare `1` ou `0` à `qty_demandee`. |
| Filtre SQL | `_search_stock_suffisant()` teste, pour chaque ligne à `lot_id`, l'existence d'un quant libre (`ql.qty > 0 AND ql.reservation_id IS NULL`) et le cas `qty_demandee > 1`. |

Un quant réservé par un autre mouvement est donc traité comme absent ; c'est
la même règle que la validation Stock, qui refuse un numéro réservé.

Les lignes sans numéro conservent le calcul antérieur : stock total de
l'article, moins la réserve de la DSS d'origine d'un reliquat.

## 7. Scission d'une ligne dont le numéro n'est plus disponible

`action_scinder()` relit la disponibilité de chaque ligne. Pour une ligne à
numéro de série, elle appelle `_dss_qty_disponible_lot(line)` et non le stock
total de l'article.

| Situation | Résultat |
|---|---|
| Le numéro est libre | `reste = 1 - 1 = 0` : la ligne reste sur l'origine, jamais scindée. |
| Le numéro est absent ou réservé | La ligne part **en entier** dans le reliquat, avec `qty_demandee = 1` et `lot_id = False`. |
| Toutes les lignes manquantes sont des numéros indisponibles | La scission continue malgré une origine vide, pour laisser le demandeur choisir un autre numéro. C'est une exception à la règle « pas d'origine vide ». |

Le message de la DSS d'origine cite les numéros retirés :

```text
Cette DSS a été scindée faute de stock suffisant.
Articles scindés : article, demandé X, servi Y, reste Z
Numéros de série retirés : SN-001 (article X). Ils sont à choisir à nouveau sur le reliquat.
Reste dans la DSS <lien>.
```

Le reliquat respecte les contraintes du bloc 1 : quantité `1`, numéro du bon
article s'il est renseigné, unicité. Son numéro est vide : le demandeur en
choisit un nouveau quand le stock revient.

## 8. Cas particuliers et interactions

| Sujet | Comportement |
|---|---|
| Double validation | Le figeage et le premier contrôle ont lieu à la validation du magasinier ; un second contrôle du numéro a lieu à la validation finale, avant le mouvement. |
| Stock figé | `qty_dispo_figee` vaut `1` ou `0` par ligne à numéro. Les alertes ne sont plus recalculées après le figeage. |
| AM-12 | Inchangée : `dss.stock.alert` surveille la quantité par article et emplacement, sans notion de numéro. |
| AM-06 | La double validation et ses délégations ne changent pas ; seul l'ordre des contrôles de numéro est ajouté. |
| Sens `Sortie` | Numéro contrôlé, mouvement sortant avec `restrict_lot_id`. |
| Sens `Transfert` | Même contrôle ; le mouvement interne porte `restrict_lot_id`. |
| Sens `Sortie + Entree` (dépannage) | La sortie porte le numéro ; l'entrée de clôture n'en porte pas. |
| Basculement | Sortie initiale avec le numéro ; retour différé sans numéro. Une ligne `is_retour_complement` est exclue des contrôles. |
| `retour_materiel` | Aucun numéro affiché (vue) et aucun contrôle ; la colonne `lot_id` est masquée. |

## 9. Messages d'erreur

| Message exact du code | Quand | Que faire |
|---|---|---|
| « L'article %s est suivi par numéro de série : la ligne doit demander exactement 1 unité (numéro %s, DSS %s). » | Contrainte `_check_serial_quantity_is_one`, à l'enregistrement. | Mettre `qty_demandee` à `1`. |
| « Le numéro de série %s appartient à l'article %s, pas à l'article %s (DSS %s). » | Contrainte `_check_lot_matches_product`. | Choisir un numéro de l'article de la ligne. |
| « Le numéro de série %s ne peut pas être renseigné pour l'article %s, qui n'est pas suivi par numéro de série (DSS %s). » | Contrainte `_check_lot_requires_serial_tracking`. | Vider le numéro ou changer d'article. |
| « Le numéro de série %s est déjà utilisé sur la DSS %s (article %s). Un numéro ne peut figurer que sur une seule DSS ouverte. » | Contrainte `_check_lot_is_unique_on_open_request`. | Choisir un autre numéro ou clôturer l'autre DSS. |
| « Un emplacement source est requis pour vérifier les numéros de série de la DSS %s. » | Validation Magasin, sans emplacement. | Renseigner l'emplacement. |
| « Numéro de série manquant pour l'article %s (DSS %s). » | Validation Magasin, ligne sans numéro. | Choisir un numéro disponible. |
| « L'article %s doit avoir une quantité demandée de 1 pour le numéro de série %s (DSS %s). » | Validation Magasin, quantité demandée différente de 1. | Corriger la quantité. |
| « L'article %s doit sortir en quantité 1 pour le numéro de série %s (DSS %s). » | Validation Magasin, après préparation des quantités. | Rétablir une quantité sortie de 1. |
| « Le numéro de série %s ne correspond pas à l'article %s (DSS %s). » | Validation Magasin, numéro d'un autre article. | Choisir le bon numéro. |
| « Le numéro de série %s est déjà utilisé sur la DSS %s (article %s). » | Validation Magasin, numéro pris par une autre DSS ouverte. | Choisir un autre numéro. |
| « Le numéro de série %s de l'article %s n'est plus disponible dans l'emplacement source de la DSS %s. » | Validation Magasin, quant absent, nul ou réservé. | Réapprovisionner ou choisir un numéro libre. |
| « Les numéros de série réservés ne correspondent pas aux quantités du transfert %s. » | `_dss_renseigner_lots_operations`, incohérence des lots réservés. | Vérifier le transfert et les réservations Odoo. |

## 10. Détail technique

| Élément | Fichier | Nom exact | Rôle |
|---|---|---|---|
| Champ suivi | `models/dss_request_line.py` | `tracking` | `Selection` lié à `product_id.tracking`, lecture seule. |
| Champ numéro | `models/dss_request_line.py` | `lot_id` | `Many2one(stock.production.lot)`, `copy=False`, `ondelete='restrict'`. |
| Calcul de disponibilité | `models/dss_request_line.py` | `_compute_qty_dispo` | Délègue au helper de la demande, dépend de `lot_id`. |
| Onchange article | `models/dss_request_line.py` | `_onchange_product_id_lot_id` | Vide un numéro incompatible, force l'unité, renvoie le domaine. |
| Liste des numéros | `models/dss_request_line.py` | `_dss_lots_disponibles` | Quants libres de la source, moins les numéros des autres DSS ouvertes. |
| Test d'un numéro | `models/dss_request_line.py` | `_dss_lot_est_disponible` | Appartenance au résultat précédent. |
| Contraintes | `models/dss_request_line.py` | `_check_serial_quantity_is_one`, `_check_lot_matches_product`, `_check_lot_requires_serial_tracking`, `_check_lot_is_unique_on_open_request` | Contrôles serveur à l'enregistrement. |
| Onchange emplacement | `models/dss_request.py` | `_onchange_location_id_lot_id` | Vide les numéros absents du nouvel emplacement. |
| Sens qui consomment | `models/dss_request_stock.py` | `_dss_sortie_consomme_stock`, `_DSS_SENS_QUI_CONSOMMENT` | Décide si la demande retire du stock. |
| Lignes concernées | `models/dss_request_stock.py` | `_dss_lignes_series_sortie` | Lignes `serial` hors retour matériel et hors complément. |
| Contrôle avant validation | `models/dss_request_stock.py` | `_dss_verifier_series_avant_validation` | Contrôles listés au § 5.2, puis `FOR UPDATE` sur `stock_quant`. |
| Disponibilité d'un numéro | `models/dss_request_stock.py` | `_dss_qty_disponible_lot` | `1` ou `0` selon le quant libre. |
| Disponibilités groupées | `models/dss_request_stock.py` | `_dss_disponibilites_lignes` | Deux `read_group` au plus : lots, puis articles. Même règle que les alertes. |
| Figeage | `models/dss_request_stock.py` | `_dss_figer_stock_validation_magasin` | Écrit `qty_dispo_figee` avec le helper groupé. |
| Lots des opérations | `models/dss_request_stock.py` | `_dss_renseigner_lots_operations` | `pack_lot_ids` et `qty_done` avant `action_done()`. |
| Mouvement | `models/dss_request_stock.py` | `restrict_lot_id` dans `_generer_mouvement_sortie` et `_generer_mouvement_transfert` | Force le numéro du mouvement. |
| Appels | `models/dss_request_workflow.py` | `action_valider_magasin`, `action_valider_validation_finale` | Ordre des contrôles décrit au § 4. |
| Scission | `models/dss_request_workflow.py` | `action_scinder` | Ligne à numéro indisponible déplacée avec `lot_id = False`. |
| Vue | `views/dss_request_views.xml` | `tracking`, `lot_id` | `tracking` masqué ; `lot_id` visible si `tracking == 'serial'` et hors retour matériel. |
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
`lot_id` est masqué si l'article n'est pas `serial` ou si la demande est un
retour matériel. Le champ n'est pas `required` dans la vue : l'obligation est
serveur, à la validation Magasin.

## 11. Tests

### Scénarios exécutés

Vérifications en shell Odoo, transaction annulée à la fin, sur la base
`DSS_V2_DB` :

| Scénario | Résultat observé |
|---|---|
| Article à 3 numéros, DSS avec SN-001 libre | `stock_suffisant=True`, `qty_dispo=1.0`, aucune alerte, filtre SQL identique au champ. |
| SN-001 retiré du stock puis sauvegarde | `stock_suffisant=False`, `manque_enreg=1.0`, alerte écrite, `a_scinder=True`, filtre SQL identique. |
| SN-002 seulement réservé | Même résultat que le retrait. |
| Scission avec SN-001 absent | Reliquat : une ligne, `lot_id` vide, quantité `1` ; origine vide ; message citant SN-001 et l'article. |
| Reliquat avec SN-003, validation Stock | Quant `1.0 → 0.0`, `restrict_lot_id=SN-003`, `qty_dispo_figee=1.0`, état `approuve`. |
| Article sans numéro | Disponibilité `3.0`, aucune alerte, comportement inchangé. |
| DSS validée puis rafraîchie | Aucune alerte réécrite (figement). |
| Figeage groupé | Numéro libre : `qty_dispo_figee=1.0` ; article simple : `3.0`. |
| ACL par groupe | Les cinq groupes lisent un numéro sans `stock.group_stock_user`. |

### Scénarios non exécutés (non vérifié)

- **Validations simultanées** sur le même numéro : le verrou `FOR UPDATE` est
  lu dans le code, mais aucun test de concurrence à deux transactions n'a été
  lancé.
- **Rendu navigateur** : le menu déroulant `lot_id`, la colonne dans la liste
  éditable et l'ouverture de la fiche par un demandeur sans droits Inventory
  n'ont pas été contrôlés dans un navigateur.
- **PDF et bon de livraison** avec un numéro de série : non vérifiés. Le template porte une colonne « N° SÉRIE » et trie les lignes à numéro en premier (`_get_lines_bon_livraison()`), mais aucun PDF avec numéro n'a été rendu pendant la rédaction.
- **Tests automatiques** : aucun fichier de test ne couvre les numéros de
  série. La suite du module s'exécute désormais en post-installation, mais
  reste rouge sur des cas sans rapport avec AM-03 (voir
  [les tests](../08-tests/00-tests-notifications.md)).

## 12. Limites connues et dépannage

| Symptôme | Cause probable | Action |
|---|---|---|
| Le demandeur ne voit aucun numéro dans la liste. | Article non `serial`, emplacement source vide, numéros tous réservés, ou droits de lecture du lot absents. | Vérifier `tracking`, les quants de l'emplacement exact, `reservation_id`, et les ACL `stock.production.lot`. |
| « Numéro de série manquant » à la validation Magasin. | La ligne a été enregistrée sans numéro. | Choisir un numéro disponible, puis valider. |
| Le numéro proposé n'apparaît plus après sauvegarde. | Un autre mouvement l'a réservé ou sorti. | Choisir un autre numéro ; la scission propose le reliquat. |
| « n'est plus disponible dans l'emplacement source ». | Quant absent, quantité nulle ou réservé. | Réapprovisionner ou libérer la réservation. |
| Le numéro reste affiché après un changement d'emplacement. | Changement fait hors formulaire (import, RPC) : l'`onchange` ne s'exécute pas. | Corriger la ligne ; la validation Magasin refusera un numéro absent. |
| La ligne à numéro ne peut pas être scindée partiellement. | Une ligne vaut une unité. | Le numéro indisponible part en entier dans le reliquat. |

## 13. Historique

| Repère | Valeur |
|---|---|
| Version | `2.33` (manifeste et documentation alignés). |
| Branche d'origine | `feature/AM-03-serial`. |
| Commits | `54c6cd6` (champs, filtrage par emplacement, contraintes), `c8a5e25` (contrôles de validation, mouvement, figeage). |
| Documentation | Ce guide, complété par les fiches de modèles et la doc de sécurité. |

## 14. Fiche de mémorisation

| Repère | À retenir |
|---|---|
| Champ | `lot_id` sur `dss.request.line`, visible si `tracking == 'serial'`. |
| Unité | Une ligne à numéro demande exactement `1`. |
| Disponibilité | `1` si le numéro est libre à l'emplacement source, sinon `0` ; jamais le stock total. |
| Unicité | Un numéro sur une seule DSS ni rejetée ni clôturée. |
| Obligation | Contrôle serveur à la validation Magasin, pas à l'enregistrement. |
| Mouvement | `restrict_lot_id` sur le `stock.move`, lots sur les opérations de transfert. |
| Alertes | Même règle dans `qty_dispo`, `manque_enreg`, `stock_suffisant` et le filtre SQL. |
| Scission | Numéro indisponible : ligne entière au reliquat, `lot_id` vidé, message citant le numéro. |
| Verrou | `SELECT ... FOR UPDATE` sur `stock_quant` avant le figeage. |
| Source | [`dss_request_line.py`](../../models/dss_request_line.py), [`dss_request_stock.py`](../../models/dss_request_stock.py), [`dss_request_workflow.py`](../../models/dss_request_workflow.py), [`dss_request_views.xml`](../../views/dss_request_views.xml). |
