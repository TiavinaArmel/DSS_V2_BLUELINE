# Groupes DSS

## 1. Catégorie

`security/dss_security.xml` crée la catégorie Odoo `DSS`, puis y rattache les groupes du module. Ce fichier ne déclare pas de relation hiérarchique ni de droits CRUD.

## 2. Groupes déclarés

| XML ID | Nom affiché | Usage déclaré ou visible |
|---|---|---|
| `dss_v2.group_dss_demandeur` | DSS / Demandeur | Accès au menu « Mes demandes ». |
| `dss_v2.group_dss_chef` | DSS / Chef | Validations Chef, rejet au niveau Chef, renvoi et clôture exceptionnelle. |
| `dss_v2.group_dss_magasin` | DSS / Magasin | Validation Stock, rejet au niveau Stock, modification des quantités et impression du BL. |
| `dss_v2.group_dss_securite` | DSS / Securite | Vue de demande en lecture seule et menu de consultation « Demandes approuvées ». Aucune étape de validation. |
| `dss_v2.group_dss_chef_magasin` | DSS / Chef Magasin | Groupe autonome de la double validation : **sans `implied_ids`**, il n'hérite pas du groupe Magasin. Il dispose de la lecture/écriture sur `dss.request`, de la lecture seule sur les lignes et d'une visibilité propre aux emplacements concernés; il intervient à l'étape de validation finale quand `double_validation_requise` est actif. |

Le groupe Sécurité n'a pas de transition dans le workflow principal `dss.request`; le libellé du groupe ne prouve donc pas qu'une étape d'approbation est implémentée.

Depuis la version 2.24, le Chef Magasin valide définitivement ou retourne au Magasin les demandes entrées en `attente_validation_finale`. Il ne prépare pas les quantités et ne remplace pas l'étape du magasinier. Les règles de séparation des tâches et les délégations actives sont contrôlées côté serveur; voir le [cycle de vie](../04-workflow/00-cycle-de-vie.md) et le [modèle de délégation](../02-models/09-dss-delegation.md).

Depuis la version 2.33, les groupes Demandeur, Chef et Magasin gèrent les templates de matériel de leur service (AM-02). Le groupe Chef Magasin et le groupe Sécurité n'ont aucune ACL sur ces modèles. Le périmètre par service est filtré par les règles d'enregistrement, pas par le groupe ; voir [les règles d'enregistrement](02-regles-enregistrement.md).

La clôture normale est réservée au demandeur d'origine de la DSS. Le groupe Chef conserve l'action de clôture exceptionnelle, qui exige un motif obligatoire et fait l'objet d'un contrôle serveur.

## 3. Attribution des groupes

Les groupes sont des enregistrements `res.groups` rangés sous la catégorie DSS. Leur attribution aux utilisateurs se fait dans la configuration Odoo; aucun utilisateur nominatif n'est déclaré par les sources du module.

## 4. Fiche de mémorisation

| Repère | À retenir |
|---|---|
| Définition | Groupes et catégorie dans `dss_security.xml`. |
| Permissions | Les droits d'accès sont séparés dans `ir.model.access.csv`. |
| Sécurité | Depuis 2.14, chaque groupe porte ses ACL et son périmètre d'enregistrements : plus aucune ACL DSS n'est laissée sans groupe. |
| Source | [`security/dss_security.xml`](../../security/dss_security.xml). |