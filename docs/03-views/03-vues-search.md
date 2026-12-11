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

Les filtres temporels utilisent `context_today()` et `relativedelta`; `uid` représente l'utilisateur connecté. L'accès aux filtres limités par `groups` ne constitue pas une règle de sécurité des enregistrements.

## 2 bis. Filtres supprimés (version 2.34)

Les filtres « Reliquats en attente » et « Stock disponible » sont retirés avec la scission et le reliquat. Les champs `is_reliquat`, `stock_suffisant` et leur méthode de recherche `_search_stock_suffisant()` n'existent plus.

Le manque de stock se lit désormais sur la fiche : bandeau `resume_alerte` et lignes rouges, écrits à la sauvegarde. Aucun filtre de liste ne reproduit ce contrôle.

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
| Stock insuffisant | Aucun filtre de liste depuis 2.34 : le manque se lit sur la fiche (bandeau et lignes rouges), et l'envoi est bloqué. |
| Demandeur/Sécurité | Aucun filtre spécifique à ces groupes n'est déclaré dans cette vue. |
| Source | [`views/dss_request_search_views.xml`](../../views/dss_request_search_views.xml). |