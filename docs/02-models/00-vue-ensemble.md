# Vue d'ensemble des modèles

## 1. Modèles et extensions

| Modèle | Fichier | Type | Rôle constaté |
|---|---|---|---|
| `dss.request` | [`dss_request.py`](../../models/dss_request.py) | Modèle persistant | En-tête, champs métier, états et numérotation d'une demande. |
| `dss.request.line` | [`dss_request_line.py`](../../models/dss_request_line.py) | Modèle persistant | Article, quantités et numéro de série éventuel d'une demande. |
| `dss.request` (extension workflow) | [`dss_request_workflow.py`](../../models/dss_request_workflow.py) | `_inherit` | Soumission, validations, préparation des quantités, calcul des écarts, rejet, renvoi et ouverture des wizards. |
| `dss.request` (extension stock) | [`dss_request_stock.py`](../../models/dss_request_stock.py) | `_inherit` | Génération des pickings et mouvements. |
| `dss.request` (extension BL) | [`dss_request_bon_livraison.py`](../../models/dss_request_bon_livraison.py) | `_inherit` | Génération, rattachement et impression du PDF. |
| `dss.request` (extension notification) | [`dss_notification.py`](../../models/dss_notification.py) | `_inherit` | Routage des courriels métier. |
| `dss.notification.log` | [`dss_notification.py`](../../models/dss_notification.py) | Modèle persistant | Journal et déduplication des notifications par demande/événement. |
| `dss.request.line` (extension d'affichage) | [`dss_request_display.py`](../../models/dss_request_display.py) | `_inherit` | Champ calculé `is_magasin_user` utilisé par une vue. |
| `dss.rejet.wizard` | [`dss_rejet_wizard.py`](../../models/dss_rejet_wizard.py) | `TransientModel` | Saisie obligatoire du motif avant rejet. |
| `dss.qty.sortie.wizard` et `.line` | [`dss_qty_sortie_wizard.py`](../../models/dss_qty_sortie_wizard.py) | `TransientModel` | Copie temporaire pour ajuster sortie et retour. |
| `dss.cloture.wizard` et `.line` | [`dss_cloture_wizard.py`](../../models/dss_cloture_wizard.py) | `TransientModel` | Saisie des quantités installées/retournées, clôture normale par le demandeur ou clôture exceptionnelle justifiée par le Chef. |
| `dss.validation.chef.wizard` et `dss.validation.stock.wizard` | [`dss_validation_wizard.py`](../../models/dss_validation_wizard.py) | `TransientModel` | Confirmation avant les validations Chef et Stock. |
| `dss.auto_validation.wizard` | [`dss_auto_validation_wizard.py`](../../models/dss_auto_validation_wizard.py) | `TransientModel` | Confirmation avant l'auto-validation du Chef demandeur (2.27). |
| `product.product` | [`product_product.py`](../../models/product_product.py) | Extension | Filtre les articles proposés si le contexte contient `dss_location_id`. |
| `dss.delegation` | [`dss_delegation.py`](../../models/dss_delegation.py) | Modèle persistant | Délégation (suppléance) d'un rôle Chef DSS ou Chef Magasin, avec fenêtre de dates et motif. Voir [la fiche dédiée](09-dss-delegation.md). |
| `stock.location` (extension) | [`stock_location.py`](../../models/stock_location.py) | Extension | Indicateur `double_validation_requise`, modifiable par l'administrateur seulement. |
| `dss.stock.alert` | [`dss_stock_alert.py`](../../models/dss_stock_alert.py) | Modèle persistant | Suivi du stock par couple article/emplacement : niveau constaté, dernier niveau notifié et valeurs du dernier passage. Voir [la fiche dédiée](10-dss-stock-alert.md). |
| `dss.template` | [`dss_template.py`](../../models/dss_template.py) | Modèle persistant | Kit d'articles propre à un service (AM-02). Voir [la fiche dédiée](11-dss-template.md). |
| `dss.template.line` | [`dss_template.py`](../../models/dss_template.py) | Modèle persistant | Article et quantité d'un template. |
| `dss.request` (extension templates) | [`dss_request_template.py`](../../models/dss_request_template.py) | `_inherit` | Champ `template_id` et onchange d'application d'un template. |
| `dss.serie.wizard`, `dss.serie.wizard.candidat`, `dss.serie.wizard.line` | [`dss_serie_wizard.py`](../../models/dss_serie_wizard.py) | `TransientModel` | Assistant de sélection des numéros de série, candidats par case à cocher et mémoire par ligne (2.35). |
| `dss.validation.finale.retour.wizard` | [`dss_validation_finale_wizard.py`](../../models/dss_validation_finale_wizard.py) | `TransientModel` | Confirmation de validation finale ou de retour au magasin avec motif (2.24). |

> Depuis la version `2.16`, le module n'étend plus `product.template`, `stock.picking` ni `stock.immediate.transfer` : le circuit DSS parallèle qu'ils portaient n'a jamais été utilisé et a été retiré. Voir [les extensions](08-heritages.md).

## 2. Relations principales

```text
dss.request
|-- line_ids (One2many) -> dss.request.line
|   `-- product_id -> product.product
|-- partner_id -> res.partner
|-- location_id -> stock.location
|-- location_dest_id -> stock.location
|-- picking_id -> stock.picking
|-- picking_retour_cloture_id -> stock.picking
`-- signataires -> res.users

Wizards temporaires -> dss.request / dss.request.line
dss.notification.log -> dss.request + mail.mail
dss.stock.alert -> product.product + stock.location
dss.template -> dss.service + stock.location
dss.template.line -> dss.template + product.product
```

## 3. Découpage par responsabilité

| Fichier | Responsabilité |
|---|---|
| `dss_request.py` | Déclaration des champs d'en-tête, calcul du sens et numéro de séquence. |
| `dss_request_line.py` | Champs et calculs de ligne. |
| `dss_request_workflow.py` | Transitions, auto-validation, messages chatter et ouverture des assistants. |
| `dss_request_stock.py` | Mouvements sortants, entrants et internes ; contrôle de disponibilité, plafond des sorties et contrôles de stock avant l'envoi (2.34). |
| `dss_request_bon_livraison.py` | Rapport PDF et pièce jointe. |
| `dss_notification.py` | Journal et notifications par e-mail. |
| `dss_request_display.py` | Indicateur utilisateur calculé pour la vue. |
| `dss_delegation.py` | Délégations de suppléance et fonction centrale du rôle agissant. |
| `stock_location.py` | Indicateur d'emplacement soumis à la double validation. |
| `dss_stock_alert.py` | Périmètre des couples à surveiller, calcul des niveaux, courriels groupés AM-12 et cron horaire. |
| `dss_template.py` | Templates de matériel et contraintes. |
| `dss_request_template.py` | Champ `template_id` et onchange d'application d'un template. |
| `dss_serie_wizard.py` | Assistant des numéros de série, candidats et mémoire de ligne (`dss.serie.wizard.candidat`, `dss.serie.wizard.line`). |

L'ordre des imports est défini dans [`models/__init__.py`](../../models/__init__.py). Les extensions se rattachent aux modèles par leur nom technique Odoo; elles ne créent pas toutes une nouvelle table. `dss_delegation` (qui étend `dss.request`) doit être importé **après** `dss_request_workflow`.

## 4. Convention de nommage

Les modèles propres à DSS utilisent des noms techniques `dss.*`. Les assistants se déclarent avec `models.TransientModel`. Une classe d'extension utilise `_inherit` seul lorsqu'elle ajoute un comportement à un modèle déjà déclaré. Le seul modèle standard étendu est `product.product`, rejoint en `2.23` par `stock.location` ; tous deux sont étendus avec `_inherit`, pas recréés. `product.template`, `stock.picking` et `stock.immediate.transfer` ne sont plus étendus depuis `2.16`.

## 5. Fiche de mémorisation

| Repère | À retenir |
|---|---|
| En-tête et lignes | `dss.request` et `dss.request.line` sont deux modèles persistants liés par One2many/Many2one. |
| Extensions | Le workflow, le stock, le BL et les notifications étendent `dss.request` dans des fichiers distincts. |
| État distinct | Le circuit DSS porté par `stock.picking` a été retiré en `2.16`; seul subsiste le workflow de `dss.request`, complété en `2.23` par l'indicateur de `stock.location`. |