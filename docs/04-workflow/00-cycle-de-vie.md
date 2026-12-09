# Cycle de vie d'une demande DSS

## 1. Schéma général

```text
brouillon --Soumettre--> valide_chef --Validation Chef--> valide_magasin
brouillon --Soumettre par le Chef demandeur (auto-validation, 2.27)--> valide_magasin
brouillon --Auto-validation du Chef demandeur (assistant, 2.27)--> valide_magasin
valide_chef --Rejet--> rejete
valide_magasin --Rejet--> rejete
rejete --Renvoi par un Chef--> brouillon
valide_magasin --Validation Stock + mouvements + BL (sans double validation)--> approuve
valide_magasin --Validation Stock (emplacement à double validation)--> attente_validation_finale
attente_validation_finale --Validation finale Chef Magasin + mouvements + BL--> approuve
attente_validation_finale --Validation finale Basculement + sortie + BL--> attente_retour
attente_validation_finale --Retour au Magasin (motif obligatoire)--> valide_magasin
approuve --Cloture--> cloture

# Stock insuffisant, depuis 2.28 et révisé en 2.29
brouillon --Scinder la demande--> valide_chef (soumission) + reliquat valide_chef
valide_chef --Scinder la demande--> valide_chef + reliquat valide_chef
valide_magasin --Scinder la demande--> valide_magasin + reliquat valide_chef

# Basculement client uniquement, depuis 2.19
valide_magasin --Sortie initiale + BL (sans double validation)--> attente_retour
attente_retour --Initier retour--> saisie_retour
saisie_retour --Confirmer retour + picking entrant--> retour_effectue
retour_effectue --Clôture par le Magasin--> cloture
```

Le groupe Sécurité ne forme pas une étape du circuit de `dss.request`. Le circuit DSS séparé autrefois porté par `stock.picking` a été retiré en `2.16` (voir [l'intégration Stock](../06-integrations/00-stock.md)). Depuis `2.24`, le Chef Magasin dispose des transitions de validation finale et de retour au magasin décrites dans [Validation Stock](03-validation-magasin.md); les règles de rejet restent dans [rejet et clôture](04-rejet-et-cloture.md).

## 2. États

| État technique | Libellé de sélection | Description constatée |
|---|---|---|
| `brouillon` | Brouillon | État par défaut et destination du renvoi par un Chef. |
| `valide_chef` | Validation Chef | Attente de l'action Chef. |
| `valide_magasin` | Validation Stock | Attente de l'action Magasin. |
| `attente_validation_finale` | Attente validation finale | Double validation : atteint par la validation Stock lorsque l'emplacement l'exige (2.24), quitté par la validation finale ou le retour au magasin. |
| `attente_retour` | En attente de retour | Basculement : sortie terminée, retour pas encore initié. |
| `saisie_retour` | Saisie du retour | Basculement : quantités retournées et observations modifiables par le Magasin. |
| `retour_effectue` | Retour effectué | Basculement : transfert entrant terminé, clôture Magasin possible. |
| `approuve` | Approuvé | État après l'approbation définitive; les Basculements passent à `attente_retour`. |
| `cloture` | Clôturé | État assigné par le wizard de clôture. |
| `rejete` | Rejeté | État assigné par l'action de rejet. |

## 2 bis. État de la double validation

`attente_validation_finale` (« Attente validation finale ») est déclaré dans la sélection `state`, **après `valide_magasin`**. Les fondations de la `2.23` n'étaient que des données ; depuis `2.24`, la validation Stock y conduit lorsque l'emplacement exige une double validation, le Chef Magasin exécute la validation finale ou le retour au magasin, et le rejet final (`2.26`) ramène directement la demande en brouillon. Voir [rejet et clôture](04-rejet-et-cloture.md).

## 3. Transitions

| De | Vers | Action | Contrôle explicite dans le code |
|---|---|---|---|
| `brouillon` | `valide_chef`, ou `valide_magasin` pour le Chef demandeur | `action_soumettre()` | Champs de soumission et au moins une ligne; pas de contrôle explicite de l'état initial. Le service est résolu par le rôle (affiliation, sinon `dss_chef_id`) lorsque la demande n'en a pas. Si `can_auto_valider_chef` est vrai, la soumission enchaîne l'auto-validation et la demande passe directement à `valide_magasin`. |
| `valide_chef` | `valide_magasin` | `action_valider_chef()` | Vérifie l'état `valide_chef`. Si le demandeur est le Chef du service (`can_auto_valider_chef`), bascule sur `_dss_valider_par_chef_demandeur()` : le dossier bloqué est terminé au lieu d'être refusé par la séparation des tâches. |
| `valide_magasin` | `attente_validation_finale` | `action_valider_magasin()` | Si `location_id.double_validation_requise` : mémorise l'exigence et attend le Chef Magasin; aucun mouvement ni BL n'est généré à cette étape. |
| `valide_magasin` | `approuve` | `action_valider_magasin()` | Emplacement sans double validation : vérifie l'état et exécute les mouvements avant d'approuver. |
| `valide_magasin` | `attente_retour` | `action_valider_magasin()` | Basculement sans double validation : crée uniquement la sortie et remet le retour anticipé à zéro. |
| `attente_validation_finale` | `approuve` ou `attente_retour` | `action_valider_validation_finale()` | Chef Magasin ou suppléant actif autorisé; génère les mouvements et le BL. Un Basculement passe à `attente_retour`. |
| `attente_validation_finale` | `valide_magasin` | `action_retourner_magasin()` | Chef Magasin ou suppléant actif; motif obligatoire, puis correction et nouvelle validation Stock. |
| `attente_retour` | `saisie_retour` | `action_initier_retour()` | Exige le type Basculement et le groupe Magasin; ouvre la vue de retour dédiée. |
| `saisie_retour` | `retour_effectue` | `action_confirmer_retour()` | Contrôle les quantités, crée le picking entrant et conserve acteur/date dans les champs de signature. |
| `retour_effectue` | `cloture` | `action_cloturer_basculement()` | Exige un picking de retour terminé et le groupe Magasin. |
| `valide_chef` ou `valide_magasin` | `rejete` | `action_rejeter()` | `_check_rejet_access()` vérifie l'état **et** le rôle : Chef du service à l'étape Chef, groupe Magasin à l'étape Stock. Tout autre état est refusé. |
| `attente_validation_finale` | `brouillon` | `action_rejeter()` | Rejet final depuis 2.26 : `double_validation_requise` est actif, l'indicateur est remis à zéro et la demande repart directement en brouillon, sans passer par `rejete`. |
| `rejete` | `brouillon` | `action_renvoyer_demandeur()` | Vérifie l'état et l'identité par `_dss_role_actor("chef_service")` : Chef assigné ou suppléant actif, titulaire d'une délégation active refusé (2.27). |
| `brouillon` | `valide_magasin` | `action_auto_valider_chef()` (assistant) ou `action_soumettre()` (Chef demandeur) | Le Chef du service valide sa propre demande : état brouillon, au moins une ligne, utilisateur = demandeur = Chef, hors délégation active. Les deux entrées passent par `_dss_valider_par_chef_demandeur()`, seul chemin qui contourne la séparation des tâches. |
| `approuve` | `cloture` | `DssClotureWizard.action_confirmer()` | Clôture normale par le demandeur d'origine ou exceptionnelle par le Chef avec motif; état et acteur vérifiés côté serveur. |
| Aucun (scission) | Nouvelle DSS `valide_chef`; origine inchangée, ou `valide_chef` si elle était en `brouillon` | `action_scinder()` | Depuis 2.29 : exige `brouillon`, `valide_chef` ou `valide_magasin`, refuse un retour de matériel, relit le stock au clic, ramène ou déplace les lignes au disponible réel et rattache la nouvelle DSS par `dss_origine_id`. Le reliquat naît en Validation Chef et son Chef DSS reçoit le courriel de soumission (`_dss_notify_submission()`); sa validation Stock reste refusée tant que le stock manque. |

## 4. Cas particuliers

Le rejet conserve son motif dans `motif_rejet`. Le renvoi retourne l'état à `brouillon`; depuis `2.20`, il remet aussi à zéro les traces de l'essai précédent (`has_ecart`, `is_qty_modified`, `motif_rejet`, signataires et dates Chef/Stock), le motif étant transmis explicitement au courriel de renvoi. Depuis `2.27`, `validation_chef_pour_id` est également réinitialisé et le renvoi est refusé au Chef non assigné comme au titulaire d'une délégation active. Voir [rejet et clôture](04-rejet-et-cloture.md).

L'auto-validation (`2.27`) est un chemin court réservé au Chef qui est lui-même le demandeur : la demande passe de `brouillon` à `valide_magasin` sans étape Chef, avec `auto_validee_chef = True`, la signature du Chef et le courriel dédié `chef_auto_validation` vers le groupe Magasin. Deux entrées y mènent, toutes deux contrôlées côté serveur et partagées par `_dss_valider_par_chef_demandeur()` : le bouton « Valider ma propre demande » (assistant de confirmation) et `Soumettre`, qui enchaîne la soumission puis l'auto-validation. `action_valider_chef()` applique le même chemin à une demande du Chef restée en `valide_chef` : cette impasse ne peut donc plus bloquer un dossier. Pour les deux types d'intervention de sens `Sortie`, la clôture impose `qty_installee + qty_retour = qty_sortie`; les retours positifs sont transférés à l'emplacement source d'origine.

Le stock insuffisant (`2.28`, révisé en `2.29`) ne crée pas d'état supplémentaire. Une demande peut être enregistrée avec une quantité supérieure au stock ; elle n'est signalée qu'après enregistrement (`a_scinder`, `resume_alerte`) et peut alors être scindée. Le reliquat naît directement en `valide_chef`, marqué `is_reliquat`, relié à l'origine par `dss_origine_id`, et son Chef DSS reçoit le courriel de soumission sans que la transition soit rejouée. Tant que `stock_suffisant` est faux, sa validation Stock est refusée ; dès le réapprovisionnement, la tâche planifiée quotidienne prévient le Chef Magasin une seule fois (`notifie_stock`). Depuis 2.30, `stock_suffisant` déduit le stock encore promis à la DSS d'origine : la quantité manquante du reliquat augmente donc bien du reste transféré (`5` et non `0` après une scission à 5 disponibles), au lieu de rester à zéro.

Depuis 2.31, une rupture propre à une demande engagée déclenche aussi `rupture_stock_<rang>_<empreinte>` vers Magasin et Chef Magasin, sans créer d'état de workflow. Cette notification liée à la DSS est distincte de la surveillance AM-12 (2.32) : son cron horaire suit les niveaux de stock par article et emplacement, indépendamment des transitions de demande. Voir [courriels et SMTP](../06-integrations/01-email-smtp.md) et [notifications du workflow](../02-models/06-dss-notifications.md).

Le traitement AM-04 du stock insuffisant, les alertes sur les lignes et la création d'un reliquat lié à l'origine sont expliqués dans le guide [fonctionnement AM-04](fonctionnement_am04_stock_insuffisant.md).

## 5. Fiche de mémorisation

| Repère | À retenir |
|---|---|
| Parcours nominal | Brouillon -> Chef -> Stock -> approuvé -> clôturé ; Basculement : Stock -> attente retour -> saisie -> retour effectué -> clôturé par le Magasin. |
| Rejet | Depuis les boutons Chef ou Magasin, puis renvoi éventuel au brouillon par un Chef. |
| Auto-validation | Réservée au Chef demandeur, hors délégation active : `brouillon` → `valide_magasin` avec `auto_validee_chef`, par l'assistant ou par `Soumettre`, qui enchaîne la transition. |
| Étape sécurité | Absente du workflow `dss.request`. |
| Reliquat | Depuis 2.29, `action_scinder()` crée une DSS en `valide_chef` liée à l'origine et notifie son Chef DSS; sa validation Stock attend le réapprovisionnement, puis se déroule normalement. |
| Sources | [`dss_request.py`](../../models/dss_request.py), [`dss_request_workflow.py`](../../models/dss_request_workflow.py), wizards dans `models/`. |