# Validation Stock

## 1. Acteur et déclencheur

Le bouton « Valider Stock » porte directement l'attribut `groups="dss_v2.group_dss_magasin"` dans le `<header>` et est conditionné par l'état `valide_magasin`. Il ouvre un wizard de confirmation, qui appelle `action_valider_magasin()`.

## 2. Précondition

| Contrôle | Résultat si non respecté |
|---|---|
| Membre du groupe **DSS / Magasin** (ou superutilisateur) | `AccessError` : le rôle est revérifié côté serveur depuis la version `2.14`, car un attribut `groups` de vue ne protège pas un appel direct. |
| `state == valide_magasin` | `ValidationError`; le traitement des mouvements ne démarre pas. |

La méthode contrôle d'abord le rôle, puis l'état. Elle enregistre ensuite le signataire Stock et la date, puis choisit les méthodes de mouvement selon `sens_mouvement`.

## 2 bis. Ajustement des quantités

Le bouton **Modifier Qte** n'est visible qu'à l'état `valide_magasin`. L'action `action_open_modifier_qte_sortie()` et la confirmation de l'assistant `action_valider()` vérifient toutes deux le rôle Magasin **et** cet état : une demande déjà approuvée ou clôturée ne peut plus voir ses quantités modifiées, car les mouvements de stock sont déjà enregistrés.

## 3. Routeur des mouvements

| `sens_mouvement` | Traitement appelé |
|---|---|
| `Sortie` | `_generer_mouvement_sortie()` |
| `Entree` | `_generer_mouvement_entree()` |
| `Sortie + Entree` | Sortie puis entrée, **sauf Basculement** : sortie seule, puis retour différé |
| `Transfert` | `_generer_mouvement_transfert()` |

Pour les interventions `nouvelle_installation` et `installation_interne` (sens `Sortie`), le wizard Stock ne permet pas de renseigner `qty_retour`; cette valeur est remise à zéro côté serveur. Les quantités installée et retournée sont déterminées seulement lors de la clôture. Depuis 2.19, le **Basculement** masque également ce champ dans Modifier Qte et le force à zéro côté serveur : son retour est saisi après la sortie. Les autres sens suivent le routeur ci-dessus sans changement.

Pour `retour_materiel` (sens `Entree`), la demande de retour est préremplie dans le wizard Stock et peut être corrigée. Toute variation, à la hausse ou à la baisse, exige un motif; une quantité négative est refusée côté serveur. Si Stock confirme sans modifier, la quantité demandée est conservée. Les quantités demandée, sortie et installée restent à zéro; le mouvement entrant est généré selon la quantité retournée validée. La clôture ne modifie ensuite plus cette quantité.

Les contrôles de stock, les emplacements et le cycle des pickings sont décrits dans [l'intégration Stock](../06-integrations/00-stock.md).

## 3 bis. Stock insuffisant et reliquat (version 2.28)

`_prepare_quantities_before_stock_validation()` appelle désormais `_dss_check_stock_suffisant()` **après** la reprise des quantités et **avant** le calcul de `has_ecart`.

| Situation | Résultat |
|---|---|
| `stock_suffisant` vrai | Traitement inchangé : routeur, mouvements, BL, approbation. |
| Reliquat (`is_reliquat = True`) insuffisant | `ValidationError("Stock insuffisant : en attente de réapprovisionnement.")`. Aucun picking, aucune signature conservée (la transaction est annulée). |
| Demande ordinaire insuffisante | `_dss_plafonner_sorties()` ramène chaque `qty_sortie` au disponible, poste une note de chatter « sortie plafonnée à X au lieu de Y », puis le circuit continue. `has_ecart` est calculé après le plafond. |

La scission en amont reste la voie normale : `action_scinder()` crée le reliquat et ramène la demande d'origine à la quantité disponible (voir [le workflow du modèle](../02-models/03-dss-request-workflow.md)). Aucun mouvement de stock ne dépasse le disponible, y compris en cas d'appel direct : les générateurs rejouent le plafond avant de créer le picking.

## 3 ter. Numéros de série (2.33)

`action_valider_magasin()` ajoute deux contrôles de numéro dans l'ordre
suivant :

| Ordre | Appel | Contenu |
|---|---|---|
| 1 | `_dss_verifier_series_avant_validation()` | Emplacement source, numéro renseigné, quantité demandée à `1`, article du numéro, unicité sur les autres DSS ouvertes, quant libre verrouillé par `FOR UPDATE`. |
| 2 | `_dss_figer_stock_validation_magasin()` | `qty_dispo_figee` par ligne : `1` ou `0` pour une ligne à numéro. |
| 3 | `_prepare_quantities_before_stock_validation()` | Reprise des quantités, contrôle de stock AM-04, calcul de l'écart : inchangé. |
| 4 | `_dss_verifier_series_avant_validation(verifier_sortie=True)` | Mêmes contrôles, plus `qty_sortie == 1`. |

Un refus à l'une de ces étapes annule la validation : aucun picking, aucune
signature conservée. Pour un emplacement à double validation, le Chef Magasin
refait le contrôle avec `verifier_sortie=True` dans
`action_valider_validation_finale()`, avant la création des mouvements. Voir
[le guide AM-03](fonctionnement_am03_numeros_de_serie.md).

## 4. Effets après le routeur

Pour un emplacement sans double validation, si la génération des mouvements ne lève pas d'exception, l'action passe normalement l'état à `approuve`, poste **un seul** message de chatter, génère ou met à jour le PDF du BL, puis prépare `stock_approval` pour le demandeur.

Pour un **Basculement sans double validation**, elle passe à `attente_retour` après la seule sortie. Le BL initial est généré avant toute saisie de retour et n'est pas remplacé. Le courriel `stock_approval`, qui inviterait déjà le demandeur à clôturer, n'est pas envoyé pour ce type.

Hors double validation, le message de validation Stock est une note interne (`subtype="mail.mt_note"`). La validation Stock et l'approbation finale sont regroupées en un seul message de chatter.

La validation Magasin enregistre aussi le stock disponible d'avant la sortie. Ce figeage supprime les fausses alertes de manque et alimente l'onglet « Stock à la validation ». Voir [le figeage du stock](05-stock-fige-validation-magasin.md).

## 4 bis. Double validation finale (depuis la version 2.24)

Le champ `stock.location.double_validation_requise`, configuré par un administrateur, détermine si la validation Stock est finale. Si le champ est actif, `action_valider_magasin()` prépare les quantités puis passe la demande à `attente_validation_finale`; aucun mouvement de stock ni BL n'est créé avant l'étape suivante.

Le Chef Magasin (ou son suppléant pendant une délégation active) exécute `action_valider_validation_finale()`. Le contrôle serveur vérifie l'état, le rôle et la séparation des tâches; les mouvements et le BL ne sont créés qu'après ce contrôle. La demande passe à `approuve`, ou à `attente_retour` pour un Basculement. Le Chef Magasin peut plutôt la retourner au Magasin avec `action_retourner_magasin()` et un motif obligatoire; elle revient alors à `valide_magasin` pour correction et nouvelle validation. Voir aussi [délégations](../02-models/09-dss-delegation.md) et [cycle de vie](00-cycle-de-vie.md).

Pour le parcours complet, les rôles et les délégations, voir le guide
[illustré de double validation et délégations](double_validation_fonctionnement.md).

## 5. Fiche de mémorisation

| Repère | À retenir |
|---|---|
| État source | `valide_magasin`. |
| État cible | `approuve` normalement; `attente_validation_finale` si l'emplacement l'exige; `attente_retour` pour le Basculement. |
| PDF | Généré automatiquement après l'approbation. |
| Sécurité | Aucune transition DSS vers un groupe Sécurité n'est exécutée par cette action. |
| Stock insuffisant | Depuis 2.28 : reliquat refusé tant que le stock manque, demande ordinaire plafonnée au disponible, aucun mouvement au-delà. |
| Numéros de série | Depuis 2.33 : contrôle avant et après la préparation des quantités, puis à la validation finale. Un numéro absent ou réservé bloque la validation. |