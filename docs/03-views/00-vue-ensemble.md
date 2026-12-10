# Vue d'ensemble des vues

## 1. Inventaire

| Fichier | Type de contenu | Modèle ou cible |
|---|---|---|
| `dss_request_views.xml` | Formulaire, liste, action fenêtre et vue héritée | `dss.request` |
| `dss_request_search_views.xml` | Recherche, filtres et regroupements | `dss.request` |
| `dss_request_display_views.xml` | Vue formulaire héritée : indicateur `is_magasin_user` masqué | `dss.request` / `dss.request.line` |
| `dss_qty_sortie_wizard_views.xml` | Formulaire modal | `dss.qty.sortie.wizard` |
| `dss_cloture_wizard_views.xml` | Formulaire modal | `dss.cloture.wizard` |
| `dss_rejet_wizard_views.xml` | Formulaire modal | `dss.rejet.wizard` |
| `dss_validation_wizard_views.xml` | Deux formulaires modaux | Wizards de validation Chef et Stock |
| `dss_service_views.xml` | Formulaires et liste de configuration | `dss.service` |
| `dss_stock_location_views.xml` | Vue héritée de l'emplacement | `stock.location` |
| `dss_stock_alert_views.xml` | Liste, formulaire, recherche, action et menu (lecture seule) | `dss.stock.alert` |
| `dss_delegation_views.xml` | Formulaires, liste et action de délégation | `dss.delegation` |
| `dss_template_views.xml` | Liste, formulaire, action et menu des templates | `dss.template` |
| `dss_template_supprimer_wizard_views.xml` | Formulaire modal de confirmation | `dss.template.supprimer.wizard` |
| `dss_menu.xml` | Menu DSS et action générique | Application DSS |
| `dss_group_menus.xml` | Actions et menus conditionnés par groupe | `dss.request` |
| `assets_backend.xml` | Extension du bundle CSS Web | `web.assets_backend` |

Le module utilise des vues Form, Tree et Search ainsi que des formulaires de wizard. La seule vue de type Kanban est la sous-vue du champ `template_ids` dans l'onglet « Articles » du formulaire de demande (AM-02) ; aucun type Calendar ou Gantt n'est déclaré.

## 2. Formulaire principal

La vue de demande comprend l'en-tête d'actions, les informations administratives, l'onglet Articles et le chatter. Les boutons sont documentés dans [la fiche formulaire](01-vues-form.md); les champs des lignes utilisent le modèle [`dss.request.line`](../02-models/02-dss-request-line.md). Depuis la 2.33, l'onglet Articles est divisé en deux colonnes : le tableau des lignes (60 %) et le panneau des templates (40 %) ; les deux blocs s'empilent sous 992 px. Depuis le correctif de figeage, l'onglet « Stock à la validation » apparaît après la validation Magasin ; voir [le figeage du stock](../04-workflow/05-stock-fige-validation-magasin.md).

## 3. Assets

| Asset | Déclaration | Cible |
|---|---|---|
| `dss_chatter.css` | `views/assets_backend.xml` | Bundle `web.assets_backend`. Contient les styles du chatter et la disposition 60 % / 40 % de l'onglet Articles (`.dss_articles_split`). |
| `report_bl_server.css` | `report/dss_report.xml` | Feuille de style du rapport (le fichier `report_bl.css` n'est pas référencé par le XML). |

## 4. Fiche de mémorisation

| Repère | À retenir |
|---|---|
| Vues principales | `dss_request_views.xml` contient le formulaire et la liste de `dss.request`. |
| Recherche | Les filtres sont dans `dss_request_search_views.xml`; ils ne remplacent pas les ACL. |
| Assistants | Chaque wizard utilisé par un bouton possède une vue XML dédiée, sauf le modèle d'approbation absent non utilisé par la vue. |
| Source | [`views/`](../../views/), [`report/dss_report.xml`](../../report/dss_report.xml). |