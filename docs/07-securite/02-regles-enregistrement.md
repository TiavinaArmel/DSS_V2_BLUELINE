# Règles d'enregistrement

## 1. Rôle

Une règle d'enregistrement (`ir.rule`) filtre **quels enregistrements** un utilisateur peut atteindre. Elle complète les ACL : l'ACL dit « ce rôle peut lire le modèle », la règle dit « sur quelles lignes ».

Sans règle, un utilisateur qui possède le droit de lecture peut ouvrir n'importe quelle demande en connaissant son identifiant, même si le menu ne lui en montre qu'une partie.

## 2. Déclarations dans le module

| Fichier | Contenu |
|---|---|
| [`security/dss_security.xml`](../../security/dss_security.xml) | Catégorie DSS et **cinq groupes** `res.groups`. |
| [`security/ir.model.access.csv`](../../security/ir.model.access.csv) | ACL par modèle et par rôle. |
| [`security/dss_record_rules.xml`](../../security/dss_record_rules.xml) | **Seize règles d'enregistrement** : dix depuis la version `2.14` (cinq sur `dss.request`, cinq sur `dss.request.line`), et six ajoutées en `2.23` (deux pour le groupe Chef Magasin, deux pour la suppléance, deux sur `dss.delegation`). |

Le fichier de règles est déclaré dans le manifeste **après** les ACL, car il référence les groupes créés par `dss_security.xml`.

## 3. Périmètre par rôle

| Rôle | Domaine appliqué sur `dss.request` | Conséquence |
|---|---|---|
| DSS / Demandeur | `['|', ('demandeur_id', '=', user.id), ('create_uid', '=', user.id)]` | Ne voit que ses propres demandes |
| DSS / Chef | `[('service_demandeur_id.dss_chef_id', '=', user.id)]` | Ne voit que les demandes des services qu'il dirige |
| DSS / Magasin | `[(1, '=', 1)]` | Voit toutes les demandes, car il prépare toutes les sorties |
| DSS / Securite | `[(1, '=', 1)]` | Voit tout, mais ne peut pas écrire (ACL en lecture seule) |
| Administrateur système | `[(1, '=', 1)]` | Accès complet, y compris aux demandes orphelines |

Les mêmes règles existent sur `dss.request.line`, avec le préfixe `request_id.` : le périmètre d'une ligne est celui de sa demande.

**Combinaison :** Odoo applique un **OU** entre les règles des groupes d'un même utilisateur. Un collaborateur à la fois Demandeur et Chef voit donc l'union de ses demandes et des demandes de son service.

**Exceptions :** le superutilisateur (identifiant 1) et le mode `sudo()` ignorent les règles. C'est ce qui permet aux scripts de maintenance, aux notifications et aux tests de fonctionner.

## 4. Différence avec les autres mécanismes

| Mécanisme | Question traitée |
|---|---|
| ACL (`ir.model.access`) | Ce rôle peut-il lire, écrire, créer ou supprimer dans ce modèle ? |
| Record rule (`ir.rule`) | Quels enregistrements de ce modèle peut-il lire ou modifier ? |
| `groups` de vue / `attrs` | Quels éléments l'interface affiche-t-elle ou rend-elle éditables ? |
| Domaine d'action | Quels enregistrements sont présentés par cette action de menu ? |
| Contrôle dans une méthode Python | Cette action précise est-elle autorisée pour cet utilisateur et cet état ? |

Les quatre premiers mécanismes ne remplacent pas le cinquième : un appel RPC contourne l'interface, donc les méthodes sensibles revérifient le rôle et l'état côté serveur.

## 4 bis. Verrou d'état serveur (depuis 2.20)

Une règle d'enregistrement ne dit rien de l'étape d'une demande : un Magasin peut atteindre toutes les DSS, y compris celles déjà approuvées. Le contrôle de l'état est donc porté par `write()` :

| Modèle | Blocage | Exceptions |
|---|---|---|
| `dss.request` | Toute écriture lorsque la demande n'est plus `brouillon`. | Superutilisateur, administrateur système (affectations tracées), Magasin à `valide_magasin` et pour `line_ids` à `saisie_retour`, champs `message_*`, contextes internes `dss_workflow_write` et `dss_return_confirmation`. |
| `dss.request.line` | Modification de `qty_demandee`, `qty_sortie`, `qty_installee`, `qty_retour` ou `motif_ecart` hors `brouillon` et `valide_magasin`. | Superutilisateur, `qty_retour` pendant `saisie_retour` d'un Basculement, contextes internes du workflow. |

Le champ `state` reste protégé séparément : seul `_dss_set_state()` peut l'écrire, grâce à la clé de contexte `dss_workflow_write`. Ces contrôles s'appliquent aux appels RPC et aux imports, que les `attrs` des vues ne couvrent pas.

## 4 ter. Double validation et suppléance (version 2.23)

| Règle | Modèle | Groupe | Domaine |
|---|---|---|---|
| `rule_dss_request_chef_magasin` | `dss.request` | DSS / Chef Magasin | `[('location_id.double_validation_requise', '=', True)]` |
| `rule_dss_request_line_chef_magasin` | `dss.request.line` | DSS / Chef Magasin | `[('request_id.location_id.double_validation_requise', '=', True)]` |
| Suppléance Chef DSS (demande et ligne) | `dss.request` et `dss.request.line` | — | `[('service_demandeur_id.dss_suppleants_ids', 'in', [user.id])]`, et la même chose via `request_id` pour les lignes. |

Les règles existantes n'ont pas été modifiées : uniquement des ajouts. La visibilité du suppléant Chef Magasin repose sur la règle de groupe, sans règle dédiée. Le domaine de suppléance ne lit que `user.id` et traverse un Many2many stocké : voir [les pièges Odoo 10](../09-maintenance/00-depannage.md).

## 5. Vérification

| Contrôle | Méthode |
|---|---|
| Un utilisateur hors groupe DSS ne voit rien | `test_outsider_has_no_access_to_requests` |
| Un demandeur ne voit pas la demande d'un autre service | `test_requester_cannot_read_request_of_another_service` |
| Un Chef ne voit que son service | `test_chef_sees_only_his_service` |
| Le Magasin voit toutes les demandes | `test_magasin_sees_all_requests` |

Ces tests se trouvent dans [`tests/test_dss_security.py`](../../tests/test_dss_security.py).

## 6. Fiche de mémorisation

| Repère | À retenir |
|---|---|
| État du module | Seize règles déclarées dans `security/dss_record_rules.xml` : dix depuis 2.14, six ajoutées en 2.23. |
| Principe | Un demandeur voit ses demandes, un Chef son service, le Magasin tout. |
| Combinaison | OU entre les groupes d'un même utilisateur. |
| Limite | Une règle ne remplace pas un contrôle dans la méthode pour une action précise. |
| Verrou d'état | Depuis 2.20, `write()` refuse les modifications hors `brouillon` (demande) et hors `brouillon`/`valide_magasin` (quantités). |
| Rigidité | Si un Chef change de service, il perd l'accès aux demandes de l'ancien service. |
