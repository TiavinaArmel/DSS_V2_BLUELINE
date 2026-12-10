# Génération des mouvements de stock

## 1. Rôle

L'extension `DssRequestStock` crée les transferts Odoo lors de la validation Stock de `dss.request`. Elle travaille avec `stock.picking`, `stock.move`, `stock.quant`, `stock.location` et `stock.picking.type`.

## 2. Routeur et quantités

| Sens calculé | Méthode | Lignes retenues | Type de picking |
|---|---|---|---|
| `Sortie` | `_generer_mouvement_sortie()` | `qty_sortie > 0` | `outgoing` |
| `Entree` | `_generer_mouvement_entree()` | `qty_retour > 0` | `incoming` |
| `Sortie + Entree` | Sortie puis entrée | Selon chaque méthode | Deux pickings possibles |
| `Transfert` | `_generer_mouvement_transfert()` | `qty_sortie > 0` | `internal` |

Le routeur est dans `action_valider_magasin()`; les types d'intervention et leur sens sont décrits dans [le modèle principal](01-dss-request.md).

Pour les interventions de sens `Sortie` seulement (« Nouvelle installation client » et « Installation interne »), pour le transfert interne (`appro_distant`) et pour le `depannage`, le wizard Stock conserve `qty_retour` à zéro. Le retour réel est saisi à la clôture, puis `_generer_mouvement_retour_cloture()` crée un picking pour chaque ligne dont `qty_retour > 0` :

- sens `Sortie` et `depannage` : picking `incoming` depuis l'emplacement client vers l'emplacement source d'origine `location_id` ;
- sens `Transfert` : picking `internal` de l'emplacement destination `location_dest_id` vers l'emplacement source `location_id`, puisque le matériel a déjà été transféré à l'emplacement distant.

Depuis 2.19, le `basculement` crée uniquement sa sortie à la validation Stock. Son retour est saisi après coup et `_generer_mouvement_retour_basculement()` crée un picking `incoming` depuis l'emplacement client vers `location_id`. Ce transfert est conservé dans `picking_retour_id`, sans écraser `picking_id` qui reste la sortie initiale. Les anciennes DSS déjà `approuve` ou `cloture` ne sont pas migrées.

Pour un `depannage`, le routeur appelle toujours `_generer_mouvement_sortie()` puis `_generer_mouvement_entree()` à la validation Stock. Comme `qty_retour` y vaut zéro, l'appel d'entrée ne crée aucun picking : l'entrée réelle est celle produite à la clôture.

## 3. Emplacements et contrôle de quantité

| Mouvement | Source | Destination | Vérification dans le code DSS |
|---|---|---|---|
| Sortie | `location_id` | `partner_id.property_stock_customer`, sinon emplacement client standard | `_dss_qty_disponible()` sur `location_id` et `product_id`; depuis 2.28, aucune exception n'est levée : `qty_sortie` est plafonnée au disponible avant la création du picking. |
| Entrée de validation Stock | Emplacement client du partenaire, sinon emplacement client standard | `location_id` | Pas de contrôle de disponibilité de stock source dans cette méthode. |
| Retour à la clôture (sortie seule) | Emplacement client du partenaire, sinon emplacement client standard | `location_id` d'origine | Créé uniquement si la quantité retournée est positive. |
| Retour à la clôture (transfert interne) | `location_dest_id` | `location_id` d'origine | Picking `internal`; la destination doit être un emplacement interne, sinon `ValidationError`. |
| Retour Basculement | Emplacement client du partenaire, sinon emplacement client standard | `location_id` | Lignes initiales plafonnées à `qty_sortie`; suppléments sans plafond; lien `picking_retour_id`. |
| Transfert interne | `location_id` | `location_dest_id` | Destination obligatoire et `_dss_qty_disponible()`; `qty_sortie` est plafonnée au stock source (2.28), sans exception. |

La destination du transfert interne est également contrôlée dans la méthode, même si la soumission exige déjà une destination pour `appro_distant`.

## 3 bis. Stock insuffisant et reliquat (version 2.28)

La validation Stock ne rejette plus une quantité supérieure au stock : elle la réduit, et seul un reliquat non réapprovisionné reste bloqué.

| Méthode | Rôle |
|---|---|
| `_dss_sortie_consomme_stock()` | Vrai pour les sens `Sortie`, `Transfert` et `Sortie + Entree`, seuls parcours qui retirent du stock à la validation. |
| `_dss_qty_disponible(product)` | Quantité agrégée de l'article dans `location_id`, lue en `sudo()` (read-only) pour ne pas dépendre des droits Inventory de l'acteur. Depuis 2.30, un reliquat en déduit la quantité que ses DSS d'origine doivent encore sortir (`_dss_qty_attendue_origine()`) : elle sert donc à la fois à l'affichage et au plafond des sorties. Une ligne à numéro de série n'utilise pas cette méthode pour sa disponibilité : voir `_dss_qty_disponible_lot()`. |
| `_dss_plafonner_sorties()` | Ramène chaque `qty_sortie` au disponible par `_dss_write_workflow()` et poste une note de chatter (« sortie plafonnée à X au lieu de Y »). |
| `_dss_check_stock_suffisant()` | Appelée par `_prepare_quantities_before_stock_validation()` : `stock_suffisant` vrai → rien à faire ; reliquat faux → `ValidationError("Stock insuffisant : en attente de réapprovisionnement.")` ; demande ordinaire fausse → plafonnement. |
| `_dss_cron_notifier_reliquats()` | Tâche planifiée quotidienne : reliquats non clôturés et non notifiés, du plus ancien au plus récent; message de chatter, événement `reliquat_stock_disponible` et `notifie_stock = True`. |

Les deux générateurs de mouvements (`_generer_mouvement_sortie()`, `_generer_mouvement_transfert()`) rejouent le plafond juste avant de créer le picking : une quantité forcée par un script ou un import ne peut donc pas produire de stock négatif. L'ancien `ValidationError` « Quantite insuffisante pour l article … » a été supprimé.

Choix de périmètre : le refus strict ne vise que les reliquats (`is_reliquat = True`). Une demande ordinaire non suffisante est plafonnée, car `stock_suffisant` se calcule sur `qty_demandee` : un refus général rendrait inutilisable l'ajustement « Modifier Qte » de l'AM-05, où le magasinier corrige `qty_sortie` sans changer la demande.

Le parcours utilisateur de l'alerte visuelle, de la scission et des notifications de réapprovisionnement est décrit dans le guide [AM-04 : stock insuffisant et reliquat](../04-workflow/fonctionnement_am04_stock_insuffisant.md).

## 3 ter. Numéros de série (version 2.33)

| Méthode | Rôle |
|---|---|
| `_dss_lignes_series_sortie()` | Lignes à contrôler : article `serial`, hors type `retour_materiel`, hors sens sans consommation de stock et hors `is_retour_complement`. |
| `_dss_verifier_series_avant_validation(verifier_sortie=False)` | Vérifie emplacement, présence du numéro, quantité demandée à `1`, article du numéro et unicité sur les autres DSS ouvertes. Verrouille ensuite les quants libres par `SELECT ... FOR UPDATE` (`stock_quant`, `qty > 0`, `reservation_id IS NULL`). Avec `verifier_sortie=True`, exige aussi `qty_sortie == 1`. |
| `_dss_qty_disponible_lot(line)` | `1` si le numéro est présent et libre à l'emplacement source, sinon `0`. |
| `_dss_disponibilites_lignes(lines)` | Disponibilité de toutes les lignes en deux `read_group` au plus : quants libres par lot, puis stock par article. Même règle que `qty_dispo`, `manque_enreg` et le filtre SQL. |
| `_dss_figer_stock_validation_magasin()` | Écrit `qty_dispo_figee` avec le helper groupé : `1` ou `0` pour une ligne à numéro, stock total sinon. |
| `_dss_renseigner_lots_operations(picking)` | Reporte les numéros réservés sur `pack_operation_ids` (`pack_lot_ids`) et renseigne `qty_done` avant `action_done()`. |
| `restrict_lot_id` | Renseigné sur le `stock.move` dans `_generer_mouvement_sortie()` et `_generer_mouvement_transfert()` pour une ligne `serial` hors complément de retour. |

Le parcours complet est décrit dans
[le guide AM-03](../04-workflow/fonctionnement_am03_numeros_de_serie.md).

## 4. Modèles Odoo utilisés

| Modèle | Utilisation dans le traitement |
|---|---|
| `stock.quant` | Agrège le champ `qty` par emplacement et article avant sortie/transfert. |
| `stock.picking.type` | Recherche un type par code `outgoing`, `incoming` ou `internal`. |
| `stock.picking` | Porte l'en-tête du transfert et ses emplacements. |
| `stock.move` | Un mouvement est créé pour chaque ligne retenue. |
| `stock.location` | Définit les emplacements source et destination. |

## 5. Cycle d'un picking

```text
Créer stock.picking
       |
Créer un stock.move par ligne retenue
       |
action_confirm() -> action_assign() -> action_done()
       |
Mettre à jour dss.request.picking_id (routeur Stock), picking_retour_cloture_id
(retour de clôture) ou picking_retour_id (retour Basculement)
```

Le picking est confirmé, affecté, puis terminé dans chacune des trois méthodes de génération.

## 6. Fiche de mémorisation

| Repère | À retenir |
|---|---|
| Sortie/transfert | Utilisent `qty_sortie` et contrôlent la quantité agrégée du stock source. |
| Stock insuffisant | Depuis 2.28, aucun mouvement ne dépasse le disponible : plafond à la validation Stock, rejoué dans les générateurs. Un reliquat non réapprovisionné est refusé; les autres demandes sont réduites avec une note de chatter. |
| Entrée | Utilise `qty_retour`; aucun contrôle de disponibilité source n'est effectué par cette méthode. |
| Numéro de série | Depuis 2.33, la sortie et le transfert portent `restrict_lot_id`; le numéro est vérifié et figé par les méthodes décrites au § 3 ter. |
| Retour clôture | Réservé aux interventions de sens `Sortie`, de sens `Transfert` et au `depannage`; un picking `incoming` (client) ou `internal` (destination distante) réintègre les articles dans `location_id`. |
| Sortie + entrée | Deux appels successifs peuvent créer deux pickings; `picking_id` est réaffecté à chaque appel et ne conserve donc que le dernier lien. |
| Source | [`models/dss_request_stock.py`](../../models/dss_request_stock.py). |