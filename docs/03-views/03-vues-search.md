# Recherche, filtres et regroupements

## 1. Champs de recherche

| Libellé | Champ ou domaine |
|---|---|
| Numéro DSS | `name` |
| BCI | `bci` |
| Client | `partner_id` |
| Lieu d'intervention | `lieu_intervention` |
| Article | `line_ids.product_id.name ilike self` |

## 2. Filtres définis

| Portée | Filtre | Domaine ou critère |
|---|---|---|
| Tous | Aujourd'hui | `date_intervention` de `context_today()` inclus à demain exclu. |
| Tous | Cette semaine | Lundi courant inclus, lundi suivant exclu. |
| Tous | Ce mois | Premier jour du mois courant inclus, premier jour du mois suivant exclu. |
| Tous | Avec écart | `has_ecart = True`. |
| Tous | Transferts inter-sites | `type_intervention = appro_distant`. |
| Chef | À valider | `state = valide_chef`. |
| Chef | Mes validations | `signataire_chef_id = uid`. |
| Chef | À clôturer | `state = approuve`. |
| Chef | Rejetées | `state = rejete`. |
| Magasin | À valider Stock | `state = valide_magasin`. |
| Magasin | Approuvées (à remettre) | `state = approuve`. |
| Magasin | Mes validations Stock | `signataire_magasin_id = uid`. |
| Chef Magasin | À valider (validation finale) | porte sur l'état `attente_validation_finale`. |
| Tous | Retournées | `retourne_par_validation_finale = True` (2.27). |
| Tous | Auto-validées | `auto_validee_chef = True` (2.27). |
| Tous | Reliquats en attente | `is_reliquat = True` et `state not in ['cloture', 'rejete']` (2.28). |
| Tous | Stock disponible | `stock_suffisant = True` (2.28), via `_search_stock_suffisant()`. |

Les filtres temporels utilisent `context_today()` et `relativedelta`; `uid` représente l'utilisateur connecté. L'accès aux filtres limités par `groups` ne constitue pas une règle de sécurité des enregistrements.

## 2 bis. Filtre calculé « Stock disponible » (version 2.28)

`stock_suffisant` n'est pas stocké : il compare, pour chaque ligne, `qty_dispo` et `qty_demandee`. Odoo 10 n'accepte un attribut `search` que sur un champ non stocké, et la méthode `_search_stock_suffisant()` évite deux pièges d'une implémentation naïve.

| Piège évité | Solution retenue |
|---|---|
| Parcours complet de la base | Une CTE agrège `stock_quant` par couple `(location_id, product_id)`, **uniquement** pour les emplacements utilisés par une DSS; une sous-requête `EXISTS` / `NOT EXISTS` corrélée compare ensuite les lignes. Une seule requête, aucun enregistrement chargé, aucune requête par ligne. |
| `AccessError` sur `stock.quant` | La requête est du SQL direct : elle ne passe par aucune ACL, donc un demandeur sans droits Inventory peut filtrer. Les lectures de disponibilité restées en ORM (`qty_dispo`, `_dss_qty_disponible`) sont en `sudo()` read-only. |

La méthode renvoie `[('id', 'in', ids)]`; `search()` combine ce domaine avec celui de l'appelant **puis** applique les `ir.rule`, qui écartent les DSS non visibles. Le filtre ne contourne donc pas la sécurité d'enregistrement.

Limite assumée : la liste d'identifiants grandit avec le nombre de DSS, pas avec le volume de `stock_quant`. Le filtre combiné à « Reliquats en attente » reste le cas d'usage recommandé.

## 3. Regroupements

| Portée | Libellé | Champ |
|---|---|---|
| Tous | État | `state` |
| Tous | Type d'intervention | `type_intervention` |
| Tous | Client | `partner_id` |
| Chef | Soumis par | `signataire_demandeur_id` |
| Chef | Valideur Chef | `signataire_chef_id` |
| Chef | Date d'intervention (par semaine) | `date_intervention:week` |
| Magasin | Emplacement | `location_id` |
| Magasin | Valideur Stock | `signataire_magasin_id` |
| Magasin | Date d'intervention (par semaine) | `date_intervention:week` |

## 4. Fiche de mémorisation

| Repère | À retenir |
|---|---|
| Filtres | Ils ajoutent un domaine de recherche, ils ne limitent pas les accès ORM. |
| Groupes | Les filtres Chef, Magasin et Chef Magasin portent des attributs `groups` ; « Retournées » et « Auto-validées » sont visibles par tous. |
| Stock disponible | Depuis 2.28, calculé par requête SQL et filtré après les règles d'enregistrement ; aucun parcours Python de la base. |
| Demandeur/Sécurité | Aucun filtre spécifique à ces groupes n'est déclaré dans cette vue. |
| Source | [`views/dss_request_search_views.xml`](../../views/dss_request_search_views.xml). |