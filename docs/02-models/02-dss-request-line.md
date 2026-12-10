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
| `tracking` | `Selection` | Non (lié) | Depuis 2.33, suivi de l'article, lié à `product_id.tracking`, lecture seule. Masqué dans la vue; pilote l'affichage de `lot_id`. |
| `lot_id` | `Many2one(stock.production.lot)` | Non | Depuis 2.33, numéro de série exact à sortir. `copy=False`, `ondelete='restrict'`. Visible seulement pour un article `serial`, hors retour matériel. Voir [le guide AM-03](../04-workflow/fonctionnement_am03_numeros_de_serie.md). |
| `qty_standard` | `Float` | Oui, stocké | Somme des `stock.quant.qty` de l'article dans l'emplacement exact de la demande; vaut `0.0` sans article ou sans emplacement. |
| `qty_dispo` | `Float` | Oui, non stocké | Depuis 2.28, somme des `stock.quant.qty` de l'article dans l'emplacement source, **relue à chaque calcul** (contrairement à `qty_standard`, mémorisé à la saisie). Lecture en `sudo()` : un demandeur sans droits Inventory n'obtient pas d'`AccessError`. Depuis 2.30, le calcul est délégué à `dss.request._dss_qty_disponible()`, qui déduit sur un reliquat le stock encore promis à la DSS d'origine. Depuis 2.33, une ligne à numéro de série vaut `1` si ce numéro est libre à l'emplacement source, sinon `0`, via `dss.request._dss_disponibilites_lignes()`. |
| `qty_manquante` | `Float` | Oui, non stocké | Depuis 2.28, `max(0, qty_demandee - qty_dispo)`. Aucune contrainte n'interdit une quantité demandée supérieure au stock. Sur un reliquat, la valeur porte donc sur ce qui manque réellement à ce reliquat (stock diminué de la réserve de l'origine). |
| `qty_dispo_figee` | `Float` | Non, stocké | Stock disponible de l'article dans l'emplacement source, au moment de la validation Magasin, avant la sortie. Rempli par `_dss_figer_stock_validation_magasin()`, avec la même règle que `qty_dispo` (emplacement exact, réserve du reliquat). Depuis 2.33, une ligne à numéro de série fige `1` ou `0` selon la disponibilité de ce seul numéro. `copy=False`. |
| `stock_fige` | `Boolean` | Oui, non stocké | Vrai si la demande parente a figé son stock : `date_stock_fige` renseignée ou état après la validation Magasin. Pilote le masquage de `qty_dispo` et de `manque_enreg`. |
| `qty_dispo_figee_label` | `Char` | Oui, non stocké | Affichage de `qty_dispo_figee` : quantité formatée, ou `-` quand la demande n'a pas de date de figeage. Alimente l'onglet « Stock à la validation ». |
| `stock_alert` | `Char` | Oui, non stocké | Depuis 2.28, « Seulement X dispo. Veuillez créer une nouvelle DSS pour le reste (Y) » lorsque `qty_manquante > 0`, vide sinon. Calculé à la lecture, plus affiché par aucune vue depuis 2.29. |
| `manque_enreg` | `Float` | Non, stocké | Depuis 2.29, quantité manquante **écrite à la sauvegarde** par `dss.request._rafraichir_alerte_stock()`; reste à `0.0` pendant la saisie. Porte `decoration-danger` de la liste des lignes. |
| `alerte_enreg` | `Char` | Non, stocké | Depuis 2.29, message « Seulement X dispo… » écrit à la sauvegarde, vide sinon. Alimente `resume_alerte` du bandeau; masqué dans la liste. |
| `qty_demandee_origine` | `Float` | Non, stocké | Depuis 2.29, `qty_demandee` figée juste avant la scission, pour le message « demandé X, servi Y, reste Z ». |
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
| `_onchange_product_id_lot_id` | `@api.onchange('product_id')` | Depuis 2.33, vide un numéro incompatible, force `qty_demandee = 1.0` pour une ligne qui consomme du stock, et renvoie le domaine des numéros libres. |
| `_dss_lots_disponibles` | `@api.multi` | Numéros présents dans l'emplacement source (`qty > 0`, `reservation_id = False`), moins ceux déjà posés sur une autre DSS ni rejetée ni clôturée. |
| `_dss_lot_est_disponible` | `@api.multi` | Vrai si le numéro figure dans `_dss_lots_disponibles()`. |
| `_compute_stock_fige` | `@api.depends('request_id.state', 'request_id.date_stock_fige')` | Vrai si la demande a figé son stock à la validation Magasin. |
| `_compute_qty_dispo_figee_label` | `@api.depends('qty_dispo_figee', 'request_id.state', 'request_id.date_stock_fige')` | Formate `qty_dispo_figee`, ou renvoie `-` quand la demande n'a pas de date de figeage. |
| `_compute_qty_dispo` | `@api.depends('product_id', 'request_id.location_id', 'request_id.is_reliquat', 'request_id.dss_origine_id')` | Somme les quants de l'article dans l'emplacement source de la DSS, sans sous-emplacements; vaut `0.0` sans article, sans emplacement ou hors demande. Depuis 2.30, déduit la réserve du reliquat via `_dss_qty_disponible()`. Depuis 2.33, délègue à `dss.request._dss_disponibilites_lignes()` et applique la règle du numéro (1 ou 0). |
| `_compute_qty_manquante` | `@api.depends('qty_demandee', 'qty_dispo')` | Calcule `max(0, qty_demandee - qty_dispo)` avec `float_compare(..., precision_digits=2)`. |
| `_compute_stock_alert` | `@api.depends('qty_manquante', 'qty_dispo')` | Rédige le message d'alerte calculé, vide sans emplacement source ou sans article. Conservé pour `action_scinder()` et l'ancien bandeau 2.28; plus affiché depuis 2.29. |
| `create` / `write` / `unlink` | `@api.model` / `@api.multi` | Après `super()`, appellent `dss.request._rafraichir_alerte_stock()` sur la demande parente, puis renvoient le résultat du `super()`. `unlink()` lit `request_id` avant la suppression, car les lignes n'existent plus ensuite. |

Le modèle parent met également à jour cet indicateur lors du changement du type d'intervention. L'`onchange` agit sur le formulaire; il ne constitue pas à lui seul une contrainte de sécurité serveur.

Depuis 2.19, `create()` et `write()` protègent le retour Basculement côté serveur. Les ajouts sont possibles uniquement à `saisie_retour` avec le groupe Magasin; ils sont marqués `is_retour_complement` et leurs quantités demandée/sortie/installée sont forcées à zéro. Hors de ce chemin contrôlé, le drapeau est forcé à `False` à la création et sa modification ultérieure est refusée. Sur une ligne initiale, seuls `qty_retour` et `observation` sont modifiables pendant cette étape. Après confirmation et clôture, les lignes sont verrouillées.

L'ACL Magasin reste à `perm_create=0` : elle n'est pas ouverte globalement. Le `create()` utilise un `sudo()` strictement limité au seul ajout d'un complément après contrôle du type, de l'état et du groupe.

Depuis 2.20, `write()` appelle `_check_locked_quantity_write()` : hors superutilisateur et hors écritures internes du workflow, les champs `qty_demandee`, `qty_sortie`, `qty_installee`, `qty_retour` et `motif_ecart` ne sont modifiables que si la demande parente est en `brouillon` ou à l'étape `valide_magasin`. Seule exception métier : `qty_retour` pendant `saisie_retour` d'un Basculement, où le Magasin saisit le retour sans pouvoir toucher à la sortie initiale. Une demande approuvée ou clôturée est donc figée pour les quantités, même par appel RPC.

Les actions qui écrivent légitimement des quantités hors de ces étapes (clôture du demandeur, clôture exceptionnelle du Chef, normalisation à la validation Stock) passent par `_dss_write_workflow()`, qui pose le contexte `dss_workflow_write` après leurs propres contrôles d'acteur et d'état.

## 4 bis. Alerte de stock insuffisant (versions 2.28 et 2.29)

Une quantité demandée supérieure au stock disponible est **enregistrée normalement** : aucune contrainte ne l'interdit. Depuis 2.29, la saisie ne produit plus aucun message : le contrôle a lieu à la sauvegarde.

| Élément | Comportement |
|---|---|
| Saisie | Aucun `@api.onchange` sur `qty_demandee` : ni `warning`, ni ligne rouge, ni bouton avant l'enregistrement. L'ancien `_onchange_qty_demandee_stock_alert()` a été supprimé en 2.29. |
| Écriture | À la fin de `create()`, `write()` et `unlink()`, `dss.request._rafraichir_alerte_stock()` relit la disponibilité (`request.sudo()._dss_qty_disponible()`, emplacement exact, sans sous-emplacements) et écrit `manque_enreg` et `alerte_enreg` en `sudo()`. La clé de contexte `dss_alerte_stock_refresh` empêche la récursion : les `write()` internes ne rappellent pas la méthode. |
| Affichage | La liste des lignes du formulaire porte `decoration-danger="manque_enreg > 0"` et une colonne `manque_enreg`; `alerte_enreg` y est masqué et alimente `resume_alerte` du bandeau. |
| Calculs conservés | `qty_dispo`, `qty_manquante` et `stock_alert` restent calculés à la lecture; ils servent à `action_scinder()`, au plafond des sorties et au filtre `stock_suffisant`, mais ne pilotent plus aucune couleur ni aucun bandeau. |
| Suite | La quantité manquante est reportée par `action_scinder()`, qui relit le stock au moment du clic (voir [le workflow](03-dss-request-workflow.md)). |
| Validation Stock | Un reliquat dont le stock manque est refusé; une demande ordinaire est plafonnée au disponible (voir [le stock](04-dss-request-stock.md)). |

## 4 ter. Figeage après validation Magasin

À la validation Magasin, `dss.request._dss_figer_stock_validation_magasin()` écrit `qty_dispo_figee` sur chaque ligne, puis remet `manque_enreg` à `0` et vide `alerte_enreg`. La ligne n'est plus comparée au stock actuel : `qty_dispo` et `manque_enreg` sont masqués et la valeur figée est consultable dans l'onglet « Stock à la validation ». Le retour au magasin et le rejet final effacent ce figeage. Voir [le figeage du stock](../04-workflow/05-stock-fige-validation-magasin.md).

## 4 quater. Numéros de série (2.33)

Une ligne d'article `serial` peut porter un numéro de série. Quatre contraintes
serveur s'exécutent à chaque `create()` et `write()` :

| Contrainte | Règle et message |
|---|---|
| `_check_serial_quantity_is_one` | Une ligne qui consomme du stock doit demander exactement `1`. |
| `_check_lot_matches_product` | Le numéro doit appartenir à l'article de la ligne. |
| `_check_lot_requires_serial_tracking` | Un numéro est interdit sur un article non `serial`. |
| `_check_lot_is_unique_on_open_request` | Un numéro ne peut figurer que sur une seule DSS dont l'état n'est ni `rejete` ni `cloture`. |

Aucune contrainte ne vérifie la présence du numéro en stock : ce contrôle a
lieu à la validation Magasin. Le parcours complet, la disponibilité par
numéro et la scission sont décrits dans
[le guide AM-03](../04-workflow/fonctionnement_am03_numeros_de_serie.md).

## 5. Fiche de mémorisation

| Repère | À retenir |
|---|---|
| Relation | Une demande possède plusieurs lignes; chaque ligne pointe vers un seul article. |
| Disponibilité locale | `qty_standard` est calculé depuis `stock.quant` avec `location_id = request_id.location_id`; les sous-emplacements sont exclus. |
| Quantités | Pour les sorties seules, l'approvisionnement distant et le dépannage, installation et retour sont saisis à la clôture, l'un étant calculé à partir de l'autre; un retour positif est remis à l'emplacement source. Depuis 2.19, le retour Basculement est saisi après la sortie : les lignes initiales sont plafonnées par `qty_sortie`, les suppléments sont sans plafond. Les anciennes DSS `approuve` ou `cloture` restent inchangées. Depuis 2.20, les quantités sont verrouillées en écriture hors `brouillon` et `valide_magasin`. |
| Signe des quantités | Aucune quantité ne peut être négative (contrainte serveur depuis 2.15). Une quantité sortie négative rendait la clôture impossible, le contrôle imposant `0 ≤ saisie ≤ quantité sortie`. |
| Retour de matériel | `qty_retour` est la seule quantité métier; les quantités demandée, sortie et installée sont normalisées à zéro à la soumission et à la validation Stock. |
| Stock insuffisant | `qty_dispo`, `qty_manquante` et `stock_alert` sont calculés à la lecture. Depuis 2.28, demander plus que le stock est autorisé; depuis 2.29, `manque_enreg` et `alerte_enreg` sont écrits à la sauvegarde et portent seuls la couleur et l'alerte. La quantité manquante peut être scindée en reliquat, et aucun mouvement ne dépasse le stock. |
| Numéro de série | Depuis 2.33, `lot_id` porte le numéro exact ; une ligne vaut une unité, le numéro doit être libre à l'emplacement source et unique sur les DSS ouvertes. Le disponible d'une telle ligne vaut `1` ou `0`. |
| Source | [`models/dss_request_line.py`](../../models/dss_request_line.py). |