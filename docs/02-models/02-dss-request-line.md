# Modèle `dss.request.line`

## 1. Rôle

Chaque enregistrement `dss.request.line` décrit un article et les quantités suivies dans une demande. Le modèle est défini dans `models/dss_request_line.py`.

## 2. Relation avec `dss.request`

```text
dss.request.line.request_id (Many2one) -> dss.request
dss.request.line_ids (One2many) -> dss.request.line
```

`request_id` porte `ondelete='cascade'`; la relation est inverse de `line_ids` sur la demande.

## 3. Champs

| Champ | Type | Calculé | Description |
|---|---|---|---|
| `request_id` | `Many2one` | Non | Demande parente; suppression en cascade. |
| `product_id` | `Many2one(product.product)` | Non | Article; `required=True`. |
| `tracking` | `Selection` | Non (lié) | Depuis 2.33, suivi de l'article, lié à `product_id.tracking`, lecture seule. Masqué dans la vue; pilote l'affichage de `lot_ids`. |
| `lot_ids` | `Many2many(stock.production.lot)` | Non | Depuis 2.35, numéros exacts à sortir. `copy=False`, relation `dss_request_line_lot_rel`. Visible seulement pour un article `serial`, hors retour matériel. Voir [le guide AM-03](../04-workflow/fonctionnement_am03_numeros_de_serie.md). |
| `qty_standard` | `Float` | Oui, stocké | Somme des `stock.quant.qty` de l'article dans l'emplacement exact de la demande; vaut `0.0` sans article ou sans emplacement. |
| `qty_dispo` | `Float` | Oui, non stocké | Stock relu à chaque calcul. Pour `serial`, nombre de numéros libres dans la source, en `sudo()` et sans droits Inventory requis; les numéros retenus par la DSS courante restent comptés. |
| `qty_dispo_affichee` | `Float` | Oui, non stocké | Depuis 2.34, colonne unique « Qté dispo » : `qty_dispo` avant la validation Magasin, `qty_dispo_figee` ensuite. Aucune couleur sur cette colonne. |
| `qty_dispo_figee` | `Float` | Non, stocké | Disponibilité de l'article avant mouvement; pour `serial`, nombre de numéros disponibles à la source. `copy=False`. |
| `stock_fige` | `Boolean` | Oui, non stocké | Vrai si la demande parente a figé son stock : `date_stock_fige` renseignée ou état après la validation Magasin. Pilote le choix de la valeur affichée par `qty_dispo_affichee` et masque `manque_enreg`. |
| `manque_enreg` | `Float` | Non, stocké | Depuis 2.29, quantité manquante **écrite à la sauvegarde** par `dss.request._rafraichir_alerte_stock()`; reste à `0.0` pendant la saisie. Porte `decoration-danger` de la liste des lignes. |
| `alerte_enreg` | `Char` | Non, stocké | Message de manque de stock et/ou d'écart entre quantité demandée et numéros sélectionnés; écrit à la sauvegarde. |
| `qty_demandee` | `Float` | Non | Quantité demandée. |
| `qty_sortie` | `Float` | Non | Quantité effectivement sortie ou déplacée par le flux DSS. |
| `qty_installee` | `Float` | Non | Quantité déclarée installée lors de la clôture. |
| `qty_retour` | `Float` | Non | Quantité retournée; utilisée à la clôture pour une sortie seule et au mouvement Stock selon les autres sens. |
| `is_sortie_only` | `Boolean` | Oui, non stocké | Vrai pour les interventions dont la clôture calcule une quantité à partir de l'autre : sens `Sortie`, sens `Transfert` et `depannage`. Verrouille l'installation et le retour hors wizard de clôture. |
| `is_retour_materiel` | `Boolean` | Oui, non stocké | Vrai pour l'intervention « Retour de matériel »; distingue la quantité retournée des champs de sortie/installation. |
| `is_retour_complement` | `Boolean` | Non | Vrai pour un article ajouté pendant le retour Basculement; force les autres quantités à zéro et sépare les sections du bon combiné. |
| `motif_ecart` | `Text` | Non | Motif de l'écart saisi par article lorsque la quantité sortie diffère de la quantité demandée. |
| `observation` | `Char` | Non | Texte d'observation affiché notamment sur le BL. |
| `qty_demandee_readonly` | `Boolean` | Non | Indicateur lu par la vue pour verrouiller la quantité demandée. |

## 4. Méthodes de calcul et onchange

| Méthode | Déclencheur | Effet |
|---|---|---|
| `_compute_qty_standard` | `@api.depends('product_id', 'request_id.location_id')` | Somme le stock de l'article dans l'emplacement exact, sans inclure les sous-emplacements; vaut `0.0` si l'article ou l'emplacement manque. Le champ est déclaré `store=True`. |
| `_compute_is_sortie_only` | `@api.depends('request_id.sens_mouvement', 'request_id.type_intervention')` | Active les règles de clôture calculée : sens `Sortie`, sens `Transfert` et `depannage`. La règle est centralisée dans `dss.request._closure_uses_complement_quantities()`. |
| `_check_quantities_are_not_negative` | `@api.constrains('qty_demandee', 'qty_sortie', 'qty_installee', 'qty_retour')` | Refuse toute quantité négative, à la création comme à la modification, avec `float_compare(..., precision_digits=2)`. Le zéro reste autorisé pour permettre d'ajouter une ligne vide puis de la remplir. |
| `_onchange_product_id_qty_demandee_readonly` | `@api.onchange('product_id')` | Si la ligne a une demande parente, reflète le type `retour_materiel` dans `qty_demandee_readonly`. |
| `_onchange_product_id_lot_ids` | `@api.onchange('product_id')` | Depuis 2.35, retire les numéros incompatibles et renvoie le domaine des numéros disponibles. |
| `_onchange_lot_ids_qty_demandee` | `@api.onchange('lot_ids')` | Peut aligner `qty_demandee` sur le nombre de numéros cochés. |
| `_compute_stock_fige` | `@api.depends('request_id.state', 'request_id.date_stock_fige')` | Vrai si la demande a figé son stock à la validation Magasin. |
| `_compute_qty_dispo_affichee` | `@api.depends('qty_dispo', 'request_id.date_stock_fige')` | Depuis 2.34, renvoie `qty_dispo_figee` quand la demande a une date de figeage, sinon `qty_dispo`. |
| `_compute_qty_dispo` | `@api.depends('product_id', 'request_id.location_id', 'lot_ids')` | Délègue à `dss.request._dss_disponibilites_lignes()`; pour un produit `serial`, compte les numéros disponibles. |
| `create` / `write` / `unlink` | `@api.model` / `@api.multi` | Après `super()`, appellent `dss.request._rafraichir_alerte_stock()` sur la demande parente, puis renvoient le résultat du `super()`. `unlink()` lit `request_id` avant la suppression, car les lignes n'existent plus ensuite. |

Le modèle parent met également à jour cet indicateur lors du changement du type d'intervention. L'`onchange` agit sur le formulaire; il ne constitue pas à lui seul une contrainte de sécurité serveur.

Depuis 2.19, `create()` et `write()` protègent le retour Basculement côté serveur. Les ajouts sont possibles uniquement à `saisie_retour` avec le groupe Magasin; ils sont marqués `is_retour_complement` et leurs quantités demandée/sortie/installée sont forcées à zéro. Hors de ce chemin contrôlé, le drapeau est forcé à `False` à la création et sa modification ultérieure est refusée. Sur une ligne initiale, seuls `qty_retour` et `observation` sont modifiables pendant cette étape. Après confirmation et clôture, les lignes sont verrouillées.

L'ACL Magasin reste à `perm_create=0` : elle n'est pas ouverte globalement. Le `create()` utilise un `sudo()` strictement limité au seul ajout d'un complément après contrôle du type, de l'état et du groupe.

Depuis 2.20, `write()` appelle `_check_locked_quantity_write()` : hors superutilisateur et hors écritures internes du workflow, les champs `qty_demandee`, `qty_sortie`, `qty_installee`, `qty_retour` et `motif_ecart` ne sont modifiables que si la demande parente est en `brouillon` ou à l'étape `valide_magasin`. Seule exception métier : `qty_retour` pendant `saisie_retour` d'un Basculement, où le Magasin saisit le retour sans pouvoir toucher à la sortie initiale. Une demande approuvée ou clôturée est donc figée pour les quantités, même par appel RPC.

Les actions qui écrivent légitimement des quantités hors de ces étapes (clôture du demandeur, clôture exceptionnelle du Chef, normalisation à la validation Stock) passent par `_dss_write_workflow()`, qui pose le contexte `dss_workflow_write` après leurs propres contrôles d'acteur et d'état.

## 4 bis. Alerte de stock insuffisant (version 2.34)

Une quantité demandée supérieure au stock disponible est **enregistrée normalement** : aucune contrainte ne l'interdit. La saisie ne produit aucun message : le contrôle a lieu à la sauvegarde, et l'envoi est refusé tant que le stock manque.

| Élément | Comportement |
|---|---|
| Saisie | Aucun `@api.onchange` sur `qty_demandee` : ni `warning`, ni ligne rouge avant l'enregistrement. |
| Écriture | À la fin de `create()`, `write()` et `unlink()`, `dss.request._rafraichir_alerte_stock()` relit le stock (emplacement exact, sans sous-emplacements) et écrit `manque_enreg` et `alerte_enreg` en `sudo()`. La clé de contexte `dss_alerte_stock_refresh` empêche la récursion. |
| Affichage | La liste des lignes du formulaire porte `decoration-danger="manque_enreg > 0 and not stock_fige"` ; `manque_enreg` et `alerte_enreg` sont déclarés en `invisible="1"`. |
| Envoi | `action_soumettre()` refuse l'envoi avec une `ValidationError` tant qu'une ligne manque, en relisant le stock au clic (voir [le workflow](03-dss-request-workflow.md)). |
| Validation Stock | `_dss_plafonner_avant_validation()` ramène la sortie au disponible, sans refus (voir [le stock](04-dss-request-stock.md)). |

## 4 ter. Figeage après validation Magasin

À la validation Magasin, `dss.request._dss_figer_stock_validation_magasin()` écrit `qty_dispo_figee` sur chaque ligne, puis remet `manque_enreg` à `0` et vide `alerte_enreg`. La ligne n'est plus comparée au stock actuel : la colonne « Qté dispo » affiche la valeur figée via `qty_dispo_affichee`, et la décoration rouge est désactivée (`not stock_fige`). L'onglet « Stock à la validation » est supprimé depuis 2.34. Le retour au magasin et le rejet final effacent ce figeage. Voir [le figeage du stock](../04-workflow/05-stock-fige-validation-magasin.md).

## 4 quater. Numéros de série (2.35)

Une ligne d'article `serial` peut porter plusieurs numéros de série. Les contraintes
serveur s'exécutent à chaque `create()` et `write()` :

| Contrainte | Règle et message |
|---|---|
| `_check_serial_quantity_is_positive_integer` | Une ligne qui consomme du stock doit demander un entier positif. |
| `_check_lots_match_product` | Chaque numéro doit appartenir à l'article de la ligne. |
| `_check_lots_require_serial_tracking` | Les numéros sont interdits sur un article non `serial`. |
| `_check_lots_are_unique_on_request` | Un numéro ne peut figurer deux fois dans la même DSS; plusieurs brouillons peuvent le partager. |

Aucune contrainte ne vérifie la présence du numéro en stock : ce contrôle a
lieu à l'envoi et de nouveau à la validation Magasin. Le parcours complet et
la disponibilité par numéro sont décrits dans
[le guide AM-03](../04-workflow/fonctionnement_am03_numeros_de_serie.md).

## 5. Fiche de mémorisation

| Repère | À retenir |
|---|---|
| Relation | Une demande possède plusieurs lignes; chaque ligne pointe vers un seul article. |
| Disponibilité locale | `qty_standard` est calculé depuis `stock.quant` avec `location_id = request_id.location_id`; les sous-emplacements sont exclus. |
| Quantités | Pour les sorties seules, l'approvisionnement distant et le dépannage, installation et retour sont saisis à la clôture, l'un étant calculé à partir de l'autre; un retour positif est remis à l'emplacement source. Depuis 2.19, le retour Basculement est saisi après la sortie : les lignes initiales sont plafonnées par `qty_sortie`, les suppléments sont sans plafond. Les anciennes DSS `approuve` ou `cloture` restent inchangées. Depuis 2.20, les quantités sont verrouillées en écriture hors `brouillon` et `valide_magasin`. |
| Signe des quantités | Aucune quantité ne peut être négative (contrainte serveur depuis 2.15). Une quantité sortie négative rendait la clôture impossible, le contrôle imposant `0 ≤ saisie ≤ quantité sortie`. |
| Retour de matériel | `qty_retour` est la seule quantité métier; les quantités demandée, sortie et installée sont normalisées à zéro à la soumission et à la validation Stock. |
| Stock insuffisant | `qty_dispo` et `qty_dispo_affichee` sont calculés à la lecture. Depuis 2.34, `manque_enreg` et `alerte_enreg` sont écrits à la sauvegarde et portent seuls la couleur et l'alerte ; l'envoi est refusé tant que le stock manque, et aucun mouvement ne dépasse le stock. |
| Numéro de série | Depuis 2.35, `lot_ids` porte les numéros exacts ; la quantité entière positive est égale à leur nombre à l'envoi et à `qty_sortie` avant mouvement. |
| Source | [`models/dss_request_line.py`](../../models/dss_request_line.py). |