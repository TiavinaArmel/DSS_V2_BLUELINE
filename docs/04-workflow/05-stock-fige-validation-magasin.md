# Figeage du stock à la validation Magasin

## 1. Rôle

À la validation Magasin, la demande garde une photo du stock disponible
**avant** la sortie. Sans cette photo, la demande est comparée au stock
qu'elle vient de consommer : elle affiche un faux manque et une ligne rouge
inutile.

Le figeage commence à `action_valider_magasin()` et couvre ensuite tous les
états du circuit : `attente_validation_finale`, `attente_retour`,
`saisie_retour`, `retour_effectue`, `approuve` et `cloture`.

La page décrit le code courant. Aucune migration rétroactive n'est faite : une
DSS validée avant ce correctif n'a pas de date de figeage.

## 2. Champs

| Modèle | Champ | Type | Attributs | Rôle |
|---|---|---|---|---|
| `dss.request` | `date_stock_fige` | `Datetime` | `readonly=True`, `copy=False` | Date du figeage. Sert de marqueur technique et couvre l'intervalle entre l'écriture et le changement d'état. |
| `dss.request.line` | `qty_dispo_figee` | `Float` (16,2) | `copy=False` | Stock disponible de la ligne au moment de la validation Magasin. |
| `dss.request.line` | `stock_fige` | `Boolean` | Calculé, non stocké | Vrai si la demande parente a figé son stock (`date_stock_fige` ou état après validation). |
| `dss.request.line` | `qty_dispo_affichee` | `Float` | Calculé, non stocké | Depuis 2.34, valeur de la colonne « Qté dispo » : `qty_dispo_figee` après le figeage, `qty_dispo` avant. |

Sources : [`models/dss_request.py`](../../models/dss_request.py),
[`models/dss_request_line.py`](../../models/dss_request_line.py).

## 3. Moment du figeage

`action_valider_magasin()` appelle
`_dss_figer_stock_validation_magasin()` après le contrôle du rôle et de
l'état, **avant** `_prepare_quantities_before_stock_validation()` et avant
tout `stock.move`.

La méthode fige chaque ligne avec `_dss_disponibilites_lignes(self.line_ids)` :
une seule lecture groupée pour toutes les lignes, avec la même règle que
`qty_dispo`.

- elle lit l'emplacement source **exact**, sans les sous-emplacements ;
- une ligne à numéro de série vaut `1` si son numéro est présent et libre, sinon `0` ;
- elle écrit `qty_dispo_figee` ;
- elle remet `manque_enreg` à `0` et `alerte_enreg` à vide.

Sur la demande, elle écrit `date_stock_fige`, remet `a_manque_stock` à faux et
vide `resume_alerte`. Le figeage est dans la même transaction que la
validation : si elle échoue, la date et les quantités figées sont annulées.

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
| `dss.stock.alert._perimetre_couples()` | La DSS n'entre plus dans les couples surveillés par AM-12 après son figeage (état hors `brouillon` / `rejete` et sortie déjà faite). |
| Vue formulaire | Colonne « Qté dispo » figée, ligne sans rouge (`manque_enreg` remis à zéro, décoration limitée à `not stock_fige`), bandeau rouge masqué (`a_manque_stock` faux). |

## 5. Affichage des quantités figées

Depuis 2.34, l'onglet unique « Articles » affiche la valeur figée dans sa
colonne « Qté dispo », sans page séparée :

| Colonne | Contenu |
|---|---|
| Qté dispo | `qty_dispo_affichee` : stock actuel avant la validation Magasin, quantité figée ensuite. |
| Qté demandée | Quantité demandée. |
| Qté sortie | Quantité sortie. |
| Qté installée | Quantité installée, renseignée à la clôture. |

Avant la validation, la colonne suit le stock réel et la ligne devient rouge
si `manque_enreg > 0`. Après la validation, elle conserve la photo du stock :
la ligne n'est plus rouge, même si le stock a baissé depuis.

L'ancienne seconde vue en lecture seule (`line_stock_validation_ids`) et son
onglet « Stock à la validation » sont supprimés. Les quantités sortie et
installée sont visibles directement dans l'onglet Articles.

## 6. Retour au magasin

Le Chef Magasin peut renvoyer une demande à `valide_magasin` avec
`action_retourner_magasin()`. Le motif est obligatoire.

Après le changement d'état, la méthode appelle
`_dss_defiger_stock_validation_magasin()` :

- `date_stock_fige` est effacée ;
- `a_manque_stock` est remis à faux et `resume_alerte` est vidé ;
- `_rafraichir_alerte_stock()` recalcule les alertes sur le stock actuel.

La colonne « Qté dispo » reprend la valeur courante et une nouvelle validation
Magasin crée une nouvelle photo.

Le recalcul peut remettre une alerte de rupture et envoyer le courriel AM-04,
si le manque n'a pas déjà été signalé. La signature `rupture_signature`
évite un second courriel pour la même rupture.

## 7. Rejet final

À `attente_validation_finale`, avec `double_validation_requise` actif, le
magasinier peut rejeter la demande. `action_rejeter()` la remet directement en
`brouillon` : le Chef Magasin n'a plus de validation finale à faire.

Cette branche appelle aussi `_dss_defiger_stock_validation_magasin()` : la
date est effacée et les alertes sont recalculées. Le circuit est terminé, mais
la demande redevient une DSS en attente.

Un rejet depuis `valide_magasin` n'a rien à effacer : le figeage n'a pas
encore eu lieu. Un rejet après la validation finale n'existe pas ; les états
`approuve` et `cloture` refusent le rejet côté serveur.

## 8. DSS anciennes et limites

- Aucun remplissage rétroactif : `date_stock_fige` reste vide sur les DSS
  validées avant ce correctif.
- Ces DSS sont quand même considérées comme figées par leur état : la colonne
  affiche la valeur figée, la ligne n'est pas rouge et AM-12 ne les cite pas.
- Un `a_manque_stock` resté vrai en base sur une ancienne DSS ne montre pas de
  bandeau : le figeage l'a remis à faux et le champ reste masqué.
- En double validation, la photo est prise à la validation du magasinier. Si
  le stock change avant la validation finale, le mouvement est replafonné au
  stock réellement présent ; la colonne garde la valeur du moment du figeage.

## 9. Vérifications

Le correctif de figeage a été contrôlé par des scénarios en shell et dans
l'interface, avant 2.34. Depuis 2.34, la disparition de l'onglet et la colonne
unique n'ont pas été revérifiées à l'écran : seul l'appel `fields_view_get` a
été contrôlé (page `Articles`, colonne « Qté dispo »).

| Cas | Résultat observé |
|---|---|
| Validation normale | Date posée, quantité figée `10`, stock restant `5`, alertes à zéro. |
| DSS ancienne sans date | Figée par l'état, aucune alerte, exclue de AM-12. |
| Double validation, rejet final | Retour en `brouillon`, date effacée, alertes recalculées. |
| Double validation, retour Magasin | Retour en `valide_magasin`, date effacée. |

Il n'existe pas de test automatisé dédié à ce figeage. Le test
[`tests/test_dss_stock_alert.py`](../../tests/test_dss_stock_alert.py) couvre
seulement les niveaux, le regroupement et le réessai de AM-12.

## 10. Fiche de mémorisation

| Repère | À retenir |
|---|---|
| Moment | `action_valider_magasin()`, avant la préparation des quantités et avant tout mouvement. |
| Photo | `qty_dispo_figee` par ligne, avec l'emplacement exact ; `1` ou `0` pour une ligne à numéro de série. |
| Marqueur | `date_stock_fige` sur la demande, `copy=False`. |
| Calcul | `_dss_stock_fige()` est vrai par la date ou par l'état après validation. |
| Alertes | Recalcul bloqué, AM-12 exclu, ligne et bandeau sans rouge. |
| Affichage | Colonne unique « Qté dispo » (`qty_dispo_affichee`) ; plus d'onglet « Stock à la validation ». |
| Retour Magasin | `_dss_defiger_stock_validation_magasin()` efface la date et recalcule les alertes. |
| Rejet final | Même défigeage, puis retour en `brouillon`. |
| Anciennes DSS | Pas de migration ; l'état suffit. |
| Sources | [`dss_request_stock.py`](../../models/dss_request_stock.py), [`dss_request_workflow.py`](../../models/dss_request_workflow.py), [`dss_request_views.xml`](../../views/dss_request_views.xml). |
