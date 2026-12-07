# Vue liste des demandes

## 1. Structure

La vue `view_dss_request_tree` est une liste du modèle `dss.request`. Elle trie les enregistrements selon `id desc` par défaut.

## 2. Colonnes affichées

| Champ | Type de donnée lié | Rôle dans la liste |
|---|---|---|
| `name` | Numéro DSS | Identifie la demande. |
| `partner_id` | Partenaire | Affiche le client. |
| `type_intervention` | Sélection | Résume la catégorie de l'intervention. |
| `sens_mouvement` | Champ calculé | Indique le sens de stock résultant. |
| `state` | Sélection | Affiche l'état courant. |
| `retourne_par_validation_finale` | Booléen | Non affiché (`invisible="1"`) ; alimente la décoration. |
| `auto_validee_chef` | Booléen | Non affiché (`invisible="1"`) ; alimente la décoration. |

## 3. Décorations et widgets

Depuis 2.27, la liste porte deux décorations :

| Attribut | Champ | Effet |
|---|---|---|
| `decoration-warning="retourne_par_validation_finale"` | `retourne_par_validation_finale` | Ligne orange pour une demande renvoyée au magasin par la validation finale. |
| `decoration-info="auto_validee_chef"` | `auto_validee_chef` | Ligne bleue pour une demande validée par son propre Chef. |

Les deux champs correspondants sont déclarés dans la vue en `invisible="1"` : ils sont chargés pour que les décorations s'évaluent, sans ajouter de colonne. Aucun widget spécifique n'est utilisé sur les colonnes. Les filtres de recherche et les regroupements sont détaillés dans [la vue Search](03-vues-search.md).

## 4. Fiche de mémorisation

| Repère | À retenir |
|---|---|
| Modèle | `dss.request`. |
| Ordre | `id desc`. |
| Colonnes | Numéro, client, type, sens et état. |
| Décorations | Orange si retournée par la validation finale, bleue si auto-validée. |
| Source | [`views/dss_request_views.xml`](../../views/dss_request_views.xml). |