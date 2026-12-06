# Cycle de vie d'une demande DSS

## 1. Schéma général

```text
brouillon --Soumettre--> valide_chef --Validation Chef--> valide_magasin
valide_chef --Rejet--> rejete
valide_magasin --Rejet--> rejete
rejete --Renvoi par un Chef--> brouillon
valide_magasin --Validation Stock + mouvements + BL--> approuve
approuve --Cloture--> cloture

# Basculement client uniquement, depuis 2.19
valide_magasin --Sortie initiale + BL--> attente_retour
attente_retour --Initier retour--> saisie_retour
saisie_retour --Confirmer retour + picking entrant--> retour_effectue
retour_effectue --Clôture par le Magasin--> cloture
```

Le groupe Sécurité ne forme pas une étape du circuit de `dss.request`. Le circuit DSS séparé autrefois porté par `stock.picking` a été retiré en `2.16` (voir [l'intégration Stock](../06-integrations/00-stock.md)). Le groupe Chef Magasin n'a pas non plus de transition : `attente_validation_finale` est déclaré dans la sélection mais aucune action ne l'atteint (§ 2 bis).

## 2. États

| État technique | Libellé de sélection | Description constatée |
|---|---|---|
| `brouillon` | Brouillon | État par défaut et destination du renvoi par un Chef. |
| `valide_chef` | Validation Chef | Attente de l'action Chef. |
| `valide_magasin` | Validation Stock | Attente de l'action Magasin. |
| `attente_validation_finale` | Attente validation finale | Double validation : état déclaré après `valide_magasin`, atteint par aucune transition à ce stade (§ 2 bis). |
| `attente_retour` | En attente de retour | Basculement : sortie terminée, retour pas encore initié. |
| `saisie_retour` | Saisie du retour | Basculement : quantités retournées et observations modifiables par le Magasin. |
| `retour_effectue` | Retour effectué | Basculement : transfert entrant terminé, clôture Magasin possible. |
| `approuve` | Approuvé | État après le routeur de mouvements et avant clôture pour les autres interventions et les anciens Basculements. |
| `cloture` | Clôturé | État assigné par le wizard de clôture. |
| `rejete` | Rejeté | État assigné par l'action de rejet. |

## 2 bis. État de la double validation (fondations 2.23)

`attente_validation_finale` (« Attente validation finale ») est déclaré dans la sélection `state`, **après `valide_magasin`**. Aucune transition, aucun bouton et aucun assistant ne l'utilise encore : les fondations posées s'arrêtent aux données, à la sécurité et aux verrous (voir [`dss.request`](../02-models/01-dss-request.md)).

## 3. Transitions

| De | Vers | Action | Contrôle explicite dans le code |
|---|---|---|---|
| `brouillon` | `valide_chef` | `action_soumettre()` | Champs de soumission et au moins une ligne; pas de contrôle explicite de l'état initial. |
| `valide_chef` | `valide_magasin` | `action_valider_chef()` | Vérifie l'état `valide_chef`. |
| `valide_magasin` | `approuve` | `action_valider_magasin()` | Autres interventions et anciens Basculements : vérifie l'état et exécute les mouvements avant d'approuver. |
| `valide_magasin` | `attente_retour` | `action_valider_magasin()` | Basculement : crée uniquement la sortie et remet le retour anticipé à zéro. |
| `attente_retour` | `saisie_retour` | `action_initier_retour()` | Exige le type Basculement et le groupe Magasin; ouvre la vue de retour dédiée. |
| `saisie_retour` | `retour_effectue` | `action_confirmer_retour()` | Contrôle les quantités, crée le picking entrant et conserve acteur/date dans les champs de signature. |
| `retour_effectue` | `cloture` | `action_cloturer_basculement()` | Exige un picking de retour terminé et le groupe Magasin. |
| `valide_chef` ou `valide_magasin` | `rejete` | `action_rejeter()` | `_check_rejet_access()` vérifie l'état **et** le rôle : Chef du service à l'étape Chef, groupe Magasin à l'étape Stock. Tout autre état est refusé. |
| `attente_validation_finale` | `brouillon` | `action_rejeter()` | Rejet final depuis 2.26 : `double_validation_requise` est actif, l'indicateur est remis à zéro et la demande repart directement en brouillon, sans passer par `rejete`. |
| `rejete` | `brouillon` | `action_renvoyer_demandeur()` | Vérifie l'état et le groupe Chef. |
| `approuve` | `cloture` | `DssClotureWizard.action_confirmer()` | Clôture normale par le demandeur d'origine ou exceptionnelle par le Chef avec motif; état et acteur vérifiés côté serveur. |

## 4. Cas particuliers

Le rejet conserve son motif dans `motif_rejet`. Le renvoi retourne l'état à `brouillon`; depuis `2.20`, il remet aussi à zéro les traces de l'essai précédent (`has_ecart`, `is_qty_modified`, `motif_rejet`, signataires et dates Chef/Stock), le motif étant transmis explicitement au courriel de renvoi. Voir [rejet et clôture](04-rejet-et-cloture.md). Pour les deux types d'intervention de sens `Sortie`, la clôture impose `qty_installee + qty_retour = qty_sortie`; les retours positifs sont transférés à l'emplacement source d'origine.

## 5. Fiche de mémorisation

| Repère | À retenir |
|---|---|
| Parcours nominal | Brouillon -> Chef -> Stock -> approuvé -> clôturé ; Basculement : Stock -> attente retour -> saisie -> retour effectué -> clôturé par le Magasin. |
| Rejet | Depuis les boutons Chef ou Magasin, puis renvoi éventuel au brouillon par un Chef. |
| Étape sécurité | Absente du workflow `dss.request`. |
| Sources | [`dss_request.py`](../../models/dss_request.py), [`dss_request_workflow.py`](../../models/dss_request_workflow.py), wizards dans `models/`. |