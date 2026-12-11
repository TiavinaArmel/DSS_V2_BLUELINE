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
| [`security/dss_template_rules.xml`](../../security/dss_template_rules.xml) | **Quatre règles** pour les templates (AM-02) : deux sur `dss.template`, deux sur `dss.template.line`. |

Les deux fichiers de règles sont déclarés dans le manifeste **après** les ACL, car ils référencent les groupes créés par `dss_security.xml`. Au total, le module déclare **20 règles d'enregistrement**.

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

## 4 quater. Templates de matériel (AM-02, version 2.33)

| Règle | Modèle | Groupes | Domaine |
|---|---|---|---|
| `rule_dss_template_service` | `dss.template` | Demandeur, Chef, Magasin | `['&', ('service_id', '!=', False), '|', ('service_id.dss_demandeurs_ids', 'in', [user.id]), ('service_id.dss_chef_id', '=', user.id)]` |
| `rule_dss_template_system` | `dss.template` | Administrateur système | `[(1, '=', 1)]` |
| `rule_dss_template_line_service` | `dss.template.line` | Demandeur, Chef, Magasin | Même domaine, via `template_id.service_id` |
| `rule_dss_template_line_system` | `dss.template.line` | Administrateur système | `[(1, '=', 1)]` |

Le domaine ne peut pas appeler `_dss_service_for_user()` : le service est
traduit en SQL (affiliation `dss_demandeurs_ids` ou rôle `dss_chef_id`). La
condition `service_id != False` évite toute comparaison avec un service vide.
Un utilisateur sans service, et un utilisateur Magasin qui n'est ni demandeur
ni chef, ne voient aucun template. Le groupe Sécurité n'a aucune ACL sur ces
modèles : il ne peut rien lire.

Ces règles filtrent le service. Le droit de modifier ou de supprimer est
contrôlé dans `write()` et `unlink()` de `dss.template` : seul le créateur
(`create_uid`), le Chef du même service ou un administrateur y est autorisé.
Une règle d'enregistrement ne peut pas exprimer cette distinction.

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
| État du module | 20 règles : 16 dans `security/dss_record_rules.xml`, 4 dans `security/dss_template_rules.xml`. |
| Principe | Un demandeur voit ses demandes, un Chef son service, le Magasin tout. |
| Combinaison | OU entre les groupes d'un même utilisateur. |
| Limite | Une règle ne remplace pas un contrôle dans la méthode pour une action précise. |
| Verrou d'état | Depuis 2.20, `write()` refuse les modifications hors `brouillon` (demande) et hors `brouillon`/`valide_magasin` (quantités). |
| Rigidité | Si un Chef change de service, il perd l'accès aux demandes de l'ancien service. |
