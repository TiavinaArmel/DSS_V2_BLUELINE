# Figeage du stock à la validation Magasin

## 1. Rôle

À la validation Magasin, la demande garde une photo du stock disponible
**avant** la sortie. Sans cette photo, la demande est comparée au stock
qu'elle vient de consommer : elle affiche un faux manque, une ligne rouge et
un bouton « Scinder » inutile.

Le figeage commence à `action_valider_magasin()` et couvre ensuite tous les
états du circuit : `attente_validation_finale`, `attente_retour`,
`saisie_retour`, `retour_effectue`, `approuve` et `cloture`.

La page décrit le code courant. Aucune migration rétroactive n'est faite : une
DSS validée avant ce correctif n'a pas de date de figeage.

## 2. Champs

| Modèle | Champ | Type | Attributs | Rôle |
|---|---|---|---|---|
| `dss.request` | `date_stock_fige` | `Datetime` | `readonly=True`, `copy=False` | Date du figeage. Sert de marqueur technique et couvre l'intervalle entre l'écriture et le changement d'état. |
| `dss.request` | `line_stock_validation_ids` | `One2many(dss.request.line)` | `readonly=True`, `copy=False`, inverse `request_id` | Seconde vue, en lecture seule, des mêmes lignes. Alimente l'onglet « Stock à la validation ». |
| `dss.request.line` | `qty_dispo_figee` | `Float` (16,2) | `copy=False` | Stock disponible de la ligne au moment de la validation Magasin. |
| `dss.request.line` | `stock_fige` | `Boolean` | Calculé, non stocké | Vrai si la demande parente a figé son stock (`date_stock_fige` ou état après validation). |
| `dss.request.line` | `qty_dispo_figee_label` | `Char` | Calculé, non stocké | Valeur affichée : quantité formatée, ou `-` quand la DSS n'a pas de date de figeage. |

Sources : [`models/dss_request.py`](../../models/dss_request.py),
[`models/dss_request_line.py`](../../models/dss_request_line.py).

## 3. Moment du figeage

`action_valider_magasin()` appelle
`_dss_figer_stock_validation_magasin()` après le contrôle du rôle et de
l'état, **avant** `_prepare_quantities_before_stock_validation()` et avant
tout `stock.move`.

La méthode fige chaque ligne avec `_dss_disponibilites_lignes(self.line_ids)` :
une seule lecture groupée pour toutes les lignes, avec la même règle que
`qty_dispo` et que le filtre de recherche.

- elle lit l'emplacement source **exact**, sans les sous-emplacements ;
- elle déduit, sur un reliquat, le stock encore promis à la DSS d'origine ;
- une ligne à numéro de série vaut `1` si son numéro est présent et libre, sinon `0` ;
- elle écrit `qty_dispo_figee` ;
- elle remet `manque_enreg` à `0` et `alerte_enreg` à vide.

Sur la demande, elle écrit `date_stock_fige`, remet `a_scinder` à faux et vide
`resume_alerte`. Le figeage est dans la même transaction que la validation :
si elle échoue, la date et les quantités figées sont annulées.

Pour un emplacement à **double validation**, le figeage a lieu à la validation
du magasinier. Le stock n'est pas encore sorti : il part seulement à
`action_valider_validation_finale()`, exécutée par le Chef Magasin. La date
reste posée pendant cette attente.

## 4. Effets sur les alertes

`dss.request._dss_stock_fige()` renvoie vrai si l'une des deux conditions est
remplie :

- `date_stock_fige` est renseignée : c'est le cas entre le figeage et le
  changement d'état, puis pour toute DSS validée par ce correctif ;
- l'état appartient à `_DSS_STATES_APRES_VALIDATION_MAGASIN` : c'est le cas
  des DSS validées avant l'ajout de la date.

Quand le stock est figé :

| Mécanisme | Effet |
|---|---|
| `_rafraichir_alerte_stock()` | Sort sans recalculer ni écrire : aucune alerte ne remplace la photo. |
| `_compute_stock_suffisant()` | Renvoie `True` sans comparer au stock actuel. |
| Filtre `stock_suffisant` | La DSS est exclue du filtre, en `True` comme en `False`, par `_search_stock_suffisant()`. |
| `dss.stock.alert._dss_en_attente()` | La DSS n'est plus citée dans le courriel de rupture AM-12. |
| Vue formulaire | Ligne sans rouge, bandeau rouge masqué, bouton « Scinder » masqué (l'état n'est plus `brouillon`, `valide_chef` ou `valide_magasin`). |

La décoration verte de la liste est aussi limitée aux états d'attente
(`brouillon`, `valide_chef`, `valide_magasin`).

## 5. Onglet « Stock à la validation »

Le bloc d'onglets du formulaire contient trois pages :

```text
Articles | Stock à la validation | Reliquats
```

La page est masquée tant que l'état n'est pas dans la liste des états après
validation Magasin. Elle affiche une liste en lecture seule
(`line_stock_validation_ids`) avec cinq colonnes :

| Colonne | Contenu |
|---|---|
| Article | Article de la ligne. |
| Stock à la validation | `qty_dispo_figee_label` : la quantité figée, ou `-` sur une DSS ancienne. |
| Qte Demandee | Quantité demandée. |
| Qte Sortie | Quantité sortie. |
| Qte Installee | Quantité installée, renseignée à la clôture. |

Avant la validation, l'onglet Articles garde son affichage normal :
`qty_dispo` et `manque_enreg` sont visibles. Les colonnes Qte Sortie et
Qte Installee sont retirées de cet onglet : elles se consultent seulement ici.
Après la validation, les valeurs de `qty_dispo` et de `manque_enreg` sont
masquées ; leurs en-têtes restent, car Odoo 10 ne les retire pas. La photo
est consultable dans l'onglet dédié.

L'onglet est utilisé parce qu'Odoo 10 conserve l'en-tête d'une colonne de
liste même quand toutes ses cellules sont masquées. Masquer la page entière
masque aussi son en-tête ; une simple colonne conditionnelle ne le ferait pas.

## 6. Retour au magasin

Le Chef Magasin peut renvoyer une demande à `valide_magasin` avec
`action_retourner_magasin()`. Le motif est obligatoire.

Après le changement d'état, la méthode appelle
`_dss_defiger_stock_validation_magasin()` :

- `date_stock_fige` est effacée ;
- `a_scinder` est remis à faux et `resume_alerte` est vidé ;
- `_rafraichir_alerte_stock()` recalcule les alertes sur le stock actuel.

L'onglet « Stock à la validation » disparaît, les valeurs de `qty_dispo` et
de `manque_enreg` reviennent dans l'onglet Articles, et une nouvelle
validation Magasin crée une nouvelle photo.

Le recalcul peut remettre une alerte de rupture et envoyer le courriel AM-04,
si le manque n'a pas déjà été signalé. La signature `rupture_signature`
évite un second courriel pour la même rupture.

## 7. Rejet final

À `attente_validation_finale`, avec `double_validation_requise` actif, le
magasinier peut rejeter la demande. `action_rejeter()` la remet directement en
`brouillon` : le Chef Magasin n'a plus de validation finale à faire.

Cette branche appelle aussi `_dss_defiger_stock_validation_magasin()` : la
date est effacée, les alertes sont recalculées et l'onglet est masqué. Le
circuit est terminé, mais la demande redevient une DSS en attente.

Un rejet depuis `valide_magasin` n'a rien à effacer : le figeage n'a pas
encore eu lieu. Un rejet après la validation finale n'existe pas ; les états
`approuve` et `cloture` refusent le rejet côté serveur.

## 8. DSS anciennes et limites

- Aucun remplissage rétroactif : `date_stock_fige` reste vide sur les DSS
  validées avant ce correctif.
- Ces DSS sont quand même considérées comme figées par leur état. L'onglet
  affiche `-`, la ligne n'est pas rouge et AM-12 ne les cite pas.
- Un `a_scinder` resté vrai en base sur une ancienne DSS ne montre ni bandeau
  ni bouton : les deux conditions incluent l'état.
- En double validation, la photo est prise à la validation du magasinier. Si
  le stock change avant la validation finale, le mouvement est replafonné au
  stock réellement présent ; l'onglet garde la valeur du moment du figeage.
- L'onglet n'existe que dans le formulaire. La liste des DSS n'affiche pas la
  quantité figée.

## 9. Vérifications

Le correctif a été contrôlé par des scénarios en shell et dans l'interface :

| Cas | Résultat observé |
|---|---|
| Validation normale | Date posée, quantité figée `10`, stock restant `5`, alertes à zéro, DSS exclue du filtre. |
| DSS ancienne sans date | Figée par l'état, onglet `-`, aucune alerte, exclue de AM-12. |
| Double validation, rejet final | Retour en `brouillon`, date effacée, alertes recalculées. |
| Double validation, retour Magasin | Retour en `valide_magasin`, date effacée, onglet masqué. |
| Interface, avant validation | Onglet et en-tête « Stock à la validation » invisibles. |
| Interface, après validation | Onglet visible, en-tête et ligne affichés. |

Il n'existe pas de test automatisé dédié à ce figeage. Le test
[`tests/test_dss_stock_alert.py`](../../tests/test_dss_stock_alert.py) couvre
seulement les niveaux, le regroupement et le réessai de AM-12.

## 10. Fiche de mémorisation

| Repère | À retenir |
|---|---|
| Moment | `action_valider_magasin()`, avant la préparation des quantités et avant tout mouvement. |
| Photo | `qty_dispo_figee` par ligne, avec l'emplacement exact et la réserve du reliquat ; `1` ou `0` pour une ligne à numéro de série. |
| Marqueur | `date_stock_fige` sur la demande, `copy=False`. |
| Calcul | `_dss_stock_fige()` est vrai par la date ou par l'état après validation. |
| Alertes | Recalcul bloqué, filtre `stock_suffisant` exclu, AM-12 exclu, rouge et « Scinder » masqués. |
| Onglet | « Stock à la validation », lecture seule, visible seulement après la validation Magasin. |
| Retour Magasin | `_dss_defiger_stock_validation_magasin()` efface la date et recalcule les alertes. |
| Rejet final | Même défigeage, puis retour en `brouillon`. |
| Anciennes DSS | Pas de migration ; l'état suffit, l'onglet affiche `-`. |
| Sources | [`dss_request_stock.py`](../../models/dss_request_stock.py), [`dss_request_workflow.py`](../../models/dss_request_workflow.py), [`dss_request_views.xml`](../../views/dss_request_views.xml). |
