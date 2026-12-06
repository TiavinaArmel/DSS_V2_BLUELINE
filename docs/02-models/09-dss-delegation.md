# Modèle `dss.delegation`

## 1. Rôle

Une seule table porte les deux rôles de la double validation : `chef_service` (Chef DSS) et `chef_magasin` (Chef Magasin). Elle décrit le remplacement temporaire d'un titulaire par un suppléant, sur une fenêtre de dates, avec un motif. Déclarée dans [`models/dss_delegation.py`](../../models/dss_delegation.py), elle étend aussi `dss.request` et doit donc être importée **après** `dss_request_workflow` dans `models/__init__.py`.

## 2. Champs

| Champ | Contenu |
|---|---|
| `titulaire_id` | Utilisateur absent, titulaire du rôle délégué. |
| `suppleant_id` | Utilisateur désigné pour le remplacer. |
| `role` | `chef_service` ou `chef_magasin`. |
| `service_id` | Service concerné par la délégation. |
| `date_debut` / `date_fin` | Fenêtre de validité de la délégation. |
| `active` | Délégation active ou non. |
| `motif` | Motif de l'absence. |

## 3. Règles de déclaration

| Règle | Contenu |
|---|---|
| Qui déclare | La déclaration est réservée au titulaire (ou à l'administrateur) ; un tiers est refusé. Un utilisateur normal ne choisit pas le titulaire : le formulaire le préremplit avec lui-même et le verrouille. |
| Rôle et service | Déduits du titulaire : un Chef DSS apporte son service (`dss_chef_id`) ; le Chef Magasin n'est rattaché à aucun service. |
| Groupe du suppléant | Le suppléant doit porter le groupe du rôle délégué, car l'ACL en dépend. |
| Périmètre du suppléant | Chef DSS : utilisateurs affiliés au même service (`dss_demandeurs_ids`) et du groupe DSS / Chef. Chef Magasin : membres du groupe Chef Magasin. |
| Séparation magasin | Un membre du groupe Magasin ne peut jamais être suppléant du Chef Magasin. |
| Double emploi | Le suppléant ne peut pas être le titulaire lui-même. |
| Période d'action | Un Chef Magasin désigné comme suppléant n'agit que pendant sa délégation ; hors période, le droit d'agir lui est refusé même s'il porte le groupe. Un Chef Magasin qui n'est suppléant d'aucune délégation conserve les droits de son groupe. |

## 4. Fonction centrale

`dss.request._dss_role_actor(role, user=None)` répond à « cet utilisateur peut-il agir à cette étape, en titulaire ou suppléant actif ? » et renvoie `(acteur, titulaire remplacé ou False)`.

Elle applique la séparation des tâches de la spec (points 7 et 11) :

- personne ne valide sa propre demande, même en suppléance ;
- le validateur final n'est pas le magasinier qui a validé la sortie ;
- une même personne ne valide pas deux étapes.

## 5. Visibilité et synchronisation

La visibilité du suppléant Chef DSS passe par `dss.service.dss_suppleants_ids` (Many2many stocké), resynchronisé par `dss.delegation.create()` / `write()` / `unlink()` et toutes les 5 minutes par la tâche planifiée « DSS - Synchro des suppléances ». Les règles correspondantes sont décrites dans [les règles d'enregistrement](../07-securite/02-regles-enregistrement.md) ; les pièges rencontrés sont dans [le dépannage](../09-maintenance/00-depannage.md).

## 6. Fiche de mémorisation

| Repère | À retenir |
|---|---|
| Un seul modèle | Les deux rôles partagent la même table, distingués par `role`. |
| Autorisation | Le droit d'agir est vérifié en direct sur les dates ; la visibilité est resynchronisée toutes les 5 minutes par la tâche planifiée. |
| Source | [`models/dss_delegation.py`](../../models/dss_delegation.py). |
