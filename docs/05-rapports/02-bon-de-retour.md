# Bon de retour du Basculement client

## 1. Disponibilité

Depuis la version **2.19**, le Basculement client dispose d'un rapport PDF autonome intitulé **Bon de livraison et de retour**. Il est accessible par le bouton **Bon de retour** après la confirmation du mouvement entrant, donc aux états `retour_effectue` et `cloture`, sous réserve d'un `picking_retour_id` renseigné et du groupe DSS / Magasin.

Les autres interventions conservent leur bon de livraison et ne voient pas ce nouveau bouton.

## 2. Conservation du bon initial

La validation Stock du Basculement crée d'abord la sortie et attache le fichier `Bon_Livraison_<DSS>.pdf`. Ce fichier n'est pas remplacé par le bon de retour.

Le bouton de retour utilise un rapport distinct et recherche une pièce jointe nommée `Bon_Retour_<DSS>.pdf`. L'action de rapport est limitée au groupe Magasin dans le menu Imprimer. Le modèle `report.dss_v2.report_bon_retour_document` répète également les contrôles de type, d'état et de groupe avant chaque rendu, ce qui protège l'accès direct par URL ou `get_html()` :

- si elle n'existe pas, elle est créée et postée dans le chatter ;
- si elle existe, elle est mise à jour sans créer de doublon ;
- le fichier `Bon_Livraison_<DSS>.pdf` n'est jamais modifié par cette action.

## 3. Structure du document

Le template `report_bon_retour_document` hérite du bon de livraison avec `primary="True"`, ce qui permet à Odoo 10 de l'utiliser comme rapport autonome sans modifier le template original.

| Partie | Contenu |
|---|---|
| En-tête commun | Logo, DSS, BCI et titre « BON DE LIVRAISON ET DE RETOUR » |
| Informations | Client, lieu, date, type d'intervention et emplacement |
| **SORTIE INITIALE** | Lignes dont `is_retour_complement` est faux ; la colonne retour reste à zéro puisque le nouveau circuit ne retourne rien lors de la sortie |
| **RETOUR DE MATÉRIEL** | Toutes les lignes avec `qty_retour > 0`, y compris les articles supplémentaires ; affichage de la sortie initiale, du retour et de l'observation |
| Signatures initiales | Demandeur, Chef DSS et Magasin, reprises du bon de livraison |
| **RETOUR CONFIRMÉ PAR** | `signataire_retour_id`, `date_confirmation_retour` et une zone de signature |

Le document conserve le format **A5 paysage** et les styles du bon de livraison. Des classes CSS dédiées distinguent visuellement les deux sections et évitent de couper la zone de signature entre deux pages.

## 4. Méthodes et fichiers

| Élément | Rôle |
|---|---|
| `_get_lines_sortie_basculement()` | Exclut les lignes supplémentaires de la première partie |
| `_get_lines_retour_basculement()` | Retient les lignes dont la quantité retournée est positive |
| `_generer_bon_retour()` | Produit et attache le PDF sans toucher au BL initial |
| `action_imprimer_bon_retour()` | Vérifie l'état et le groupe, puis retourne l'action d'impression |
| `report_bon_retour_layout` | Reprend l'en-tête avec le titre combiné |
| `action_report_bon_retour` | Déclare l'action PDF et le nom du fichier téléchargé |

Sources : [`models/dss_request_bon_livraison.py`](../../models/dss_request_bon_livraison.py), [`report/dss_report.xml`](../../report/dss_report.xml), [`static/src/css/report_bl_server.css`](../../static/src/css/report_bl_server.css).

## 5. Vérification nécessaire

La compilation Python, le XML et la résolution des XPath d'héritage ont été contrôlés statiquement. Le rendu visuel PDF doit néanmoins être vérifié sur l'instance Odoo avec `wkhtmltopdf` : sauts de page, logo, accents, date/heure, articles supplémentaires et signatures.

## 6. Fiche de mémorisation

| Repère | À retenir |
|---|---|
| Périmètre | Nouveau circuit Basculement uniquement |
| Historique | Le BL initial et le picking de sortie sont conservés |
| Contenu | Une section sortie, une section retour et une signature de confirmation |
| Accès | Groupe Magasin, après retour confirmé |
| Validation restante | Impression réelle sur une base de test avec wkhtmltopdf |
