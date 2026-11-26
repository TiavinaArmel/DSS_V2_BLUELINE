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
| `dss_v2.group_dss_chef_magasin` | DSS / Chef Magasin | Groupe autonome de la double validation : **sans `implied_ids`**, il n'hérite ni des ACL, ni des menus, ni des règles du groupe Magasin. Lecture + écriture sur `dss.request`, lecture seule sur les lignes, visibilité limitée aux emplacements marqués `double_validation_requise`. |

Le groupe Sécurité n'a pas de transition dans le workflow principal `dss.request`; le libellé du groupe ne prouve donc pas qu'une étape d'approbation est implémentée.

Le groupe Chef Magasin ne forme pas encore une étape du workflow : les fondations posées en 2.23 s'arrêtent aux données, aux ACL, aux règles et aux verrous.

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