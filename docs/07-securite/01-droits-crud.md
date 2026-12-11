# Droits CRUD

## 1. Colonnes de l'ACL CSV

| Colonne | Signification |
|---|---|
| `id` | Identifiant externe de la ligne ACL. |
| `name` | Libellé technique. |
| `model_id:id` | Référence au modèle Odoo. |
| `group_id:id` | Groupe concerné. Depuis la version `2.14`, **aucune ligne DSS n'est laissée sans groupe**. |
| `perm_read` | Lecture. |
| `perm_write` | Modification. |
| `perm_create` | Création. |
| `perm_unlink` | Suppression. |

Un CSV ne supporte pas les commentaires : toute ligne commençant par `#`
serait interprétée comme un droit. La documentation joue donc ce rôle.

## 2. État du fichier

`security/ir.model.access.csv` contient **50 lignes ACL** (hors en-tête),
toutes rattachées à un groupe, pour 18 modèles. Le fichier ne déclare pas de
règle d'enregistrement : celles-ci sont décrites dans
[les règles d'enregistrement](02-regles-enregistrement.md).

`L` = lire, `É` = écrire, `C` = créer, `S` = supprimer. Le tiret signifie
qu'aucune ligne ACL n'existe pour ce groupe : l'accès est refusé.

## 3. Demandes et lignes d'articles

| Modèle | Groupe | L | É | C | S | Identifiant ACL |
|---|---|---:|---:|---:|---:|---|
| `dss.request` | DSS / Demandeur | 1 | 1 | 1 | 0 | `access_dss_request` |
| `dss.request` | DSS / Chef | 1 | 1 | 0 | 0 | `access_dss_request_chef` |
| `dss.request` | DSS / Magasin | 1 | 1 | 0 | 0 | `access_dss_request_magasin` |
| `dss.request` | DSS / Securite | 1 | 0 | 0 | 0 | `access_dss_request_securite` |
| `dss.request` | DSS / Chef Magasin | 1 | 1 | 0 | 0 | `access_dss_request_chef_magasin` |
| `dss.request` | Administrateur système | 1 | 1 | 1 | 1 | `access_dss_request_system` |
| `dss.request.line` | DSS / Demandeur | 1 | 1 | 1 | 0 | `access_dss_request_line` |
| `dss.request.line` | DSS / Chef | 1 | 1 | 0 | 0 | `access_dss_request_line_chef` |
| `dss.request.line` | DSS / Magasin | 1 | 1 | 1 | 0 | `access_dss_request_line_magasin` |
| `dss.request.line` | DSS / Securite | 1 | 0 | 0 | 0 | `access_dss_request_line_securite` |
| `dss.request.line` | DSS / Chef Magasin | 1 | 0 | 0 | 0 | `access_dss_request_line_chef_magasin` |
| `dss.request.line` | Administrateur système | 1 | 1 | 1 | 1 | `access_dss_request_line_system` |

**Aucun rôle DSS ne peut supprimer une demande.** La suppression est réservée
à l'administrateur système, ce qui protège l'historique et les mouvements de
stock déjà générés.

Le Magasin peut créer une ligne (`perm_create = 1`) mais pas une demande : il
ajoute du matériel supplémentaire lors de la saisie du retour Basculement.
Le Chef Magasin lit les lignes sans pouvoir les écrire.

## 4. Numéros de série (version 2.33)

Le modèle standard `stock.production.lot` est réservé aux groupes Inventory
(`stock.group_stock_user`, `stock.group_stock_manager`). Cinq lignes donnent
la **lecture seule** aux groupes DSS :

| Modèle | Groupe | L | É | C | S | Identifiant ACL |
|---|---|---:|---:|---:|---:|---|
| `stock.production.lot` | DSS / Demandeur | 1 | 0 | 0 | 0 | `access_stock_production_lot_demandeur` |
| `stock.production.lot` | DSS / Chef | 1 | 0 | 0 | 0 | `access_stock_production_lot_chef` |
| `stock.production.lot` | DSS / Magasin | 1 | 0 | 0 | 0 | `access_stock_production_lot_magasin` |
| `stock.production.lot` | DSS / Chef Magasin | 1 | 0 | 0 | 0 | `access_stock_production_lot_chef_magasin` |
| `stock.production.lot` | DSS / Securite | 1 | 0 | 0 | 0 | `access_stock_production_lot_securite` |

Les groupes DSS n'ont pas d'`implied_ids` entre eux : chaque groupe a besoin
de sa propre ligne. Aucun droit d'écriture, de création ou de suppression
n'est accordé. Les autres modèles standards ne sont pas modifiés.

## 5. Templates de matériel (AM-02, version 2.33)

| Modèle | Groupe | L | É | C | S | Identifiant ACL |
|---|---|---:|---:|---:|---:|---|
| `dss.template` | DSS / Demandeur | 1 | 1 | 1 | 1 | `access_dss_template_demandeur` |
| `dss.template` | DSS / Chef | 1 | 1 | 1 | 1 | `access_dss_template_chef` |
| `dss.template` | DSS / Magasin | 1 | 1 | 1 | 1 | `access_dss_template_magasin` |
| `dss.template` | Administrateur système | 1 | 1 | 1 | 1 | `access_dss_template_system` |
| `dss.template.line` | DSS / Demandeur | 1 | 1 | 1 | 1 | `access_dss_template_line_demandeur` |
| `dss.template.line` | DSS / Chef | 1 | 1 | 1 | 1 | `access_dss_template_line_chef` |
| `dss.template.line` | DSS / Magasin | 1 | 1 | 1 | 1 | `access_dss_template_line_magasin` |
| `dss.template.line` | Administrateur système | 1 | 1 | 1 | 1 | `access_dss_template_line_system` |

L'ACL accorde les mêmes droits aux trois groupes, mais le modèle applique
une règle plus stricte dans `write()` et `unlink()` : seul le **créateur**
(`create_uid`), le **Chef du même service** ou un **administrateur** peut
modifier ou supprimer un template. Sinon le serveur lève `AccessError` :
« Seul le créateur de ce template, le Chef de son service ou un
administrateur peut le modifier / le supprimer. » Le même contrôle couvre
les lignes du template.

Le groupe Sécurité et le groupe Chef Magasin n'ont **aucune** ligne : ils ne
voient pas les templates par ACL. L'ACL ne filtre pas le service ; ce
filtrage est assuré par les quatre règles d'enregistrement de
[`dss_template_rules.xml`](../../security/dss_template_rules.xml), qui
limitent chaque utilisateur aux templates de son service. Voir
[la fiche des templates](../02-models/11-dss-template.md).

## 6. Services et délégations

| Modèle | Groupe | L | É | C | S | Identifiant ACL |
|---|---|---:|---:|---:|---:|---|
| `dss.service` | Utilisateur interne | 1 | 0 | 0 | 0 | `access_dss_service_internal` |
| `dss.service` | DSS / Demandeur | 1 | 0 | 0 | 0 | `access_dss_service_demandeur` |
| `dss.service` | DSS / Magasin | 1 | 0 | 0 | 0 | `access_dss_service_magasin` |
| `dss.service` | DSS / Chef | 1 | 1 | 1 | 1 | `access_dss_service_chef` |
| `dss.service` | Administrateur système | 1 | 1 | 1 | 1 | `access_dss_service_admin` |
| `dss.delegation` | DSS / Chef | 1 | 1 | 1 | 0 | `access_dss_delegation_chef` |
| `dss.delegation` | DSS / Chef Magasin | 1 | 1 | 1 | 0 | `access_dss_delegation_chef_magasin` |
| `dss.delegation` | Administrateur système | 1 | 1 | 1 | 1 | `access_dss_delegation_admin` |

La lecture de `dss.service` reste ouverte à tout utilisateur interne : ce
modèle ne contient aucune donnée sensible et son nom est affiché sur la
fiche de demande. Aucun rôle métier ne supprime une délégation.

La ligne `access_dss_service_chef` accorde `perm_unlink=1` à tout le groupe
Chef : elle ne peut pas distinguer quel service appartient à quel Chef.
`DssService.unlink()` ajoute donc le contrôle manquant : hors
superutilisateur, seul le Chef affecté au service peut le supprimer, sinon
`AccessError("Seul le Chef de ce service peut le supprimer.")`.

## 7. Assistants (wizards)

| Modèle | Groupe | L | É | C | S | Identifiant ACL |
|---|---|---:|---:|---:|---:|---|
| `dss.validation.chef.wizard` | DSS / Chef | 1 | 1 | 1 | 1 | `access_dss_validation_chef_wizard` |
| `dss.validation.stock.wizard` | DSS / Magasin | 1 | 1 | 1 | 1 | `access_dss_validation_stock_wizard` |
| `dss.qty.sortie.wizard` | DSS / Magasin | 1 | 1 | 1 | 1 | `access_dss_qty_sortie_wizard` |
| `dss.qty.sortie.wizard.line` | DSS / Magasin | 1 | 1 | 1 | 1 | `access_dss_qty_sortie_wizard_line` |
| `dss.rejet.wizard` | DSS / Chef | 1 | 1 | 1 | 1 | `access_dss_rejet_wizard` |
| `dss.rejet.wizard` | DSS / Magasin | 1 | 1 | 1 | 1 | `access_dss_rejet_wizard_magasin` |
| `dss.cloture.wizard` | DSS / Chef | 1 | 1 | 1 | 1 | `access_dss_cloture_wizard` |
| `dss.cloture.wizard.line` | DSS / Chef | 1 | 1 | 1 | 1 | `access_dss_cloture_wizard_line` |
| `dss.cloture.wizard` | DSS / Demandeur | 1 | 1 | 1 | 1 | `access_dss_cloture_wizard_demandeur` |
| `dss.cloture.wizard.line` | DSS / Demandeur | 1 | 1 | 1 | 1 | `access_dss_cloture_wizard_line_demandeur` |
| `dss.auto_validation.wizard` | DSS / Chef | 1 | 1 | 1 | 1 | `access_dss_auto_validation_wizard` |
| `dss.auto_validation.wizard` | Administrateur système | 1 | 1 | 1 | 1 | `access_dss_auto_validation_wizard_system` |
| `dss.validation.finale.retour.wizard` | DSS / Chef Magasin | 1 | 1 | 1 | 1 | `access_dss_validation_finale_retour_wizard` |
| `dss.validation.finale.retour.wizard` | Administrateur système | 1 | 1 | 1 | 1 | `access_dss_validation_finale_retour_wizard_system` |

Les assistants de validation Chef et Stock, de quantités, de rejet et de
clôture disposent chacun de leur ligne. Depuis la version `2.24`,
`dss.validation.finale.retour.wizard` existe pour le Chef Magasin ; la
mention « aucune ACL d'assistant » de la documentation antérieure n'est
plus exacte.

## 8. Journaux et alertes

| Modèle | Groupe | L | É | C | S | Identifiant ACL |
|---|---|---:|---:|---:|---:|---|
| `dss.notification.log` | Administrateur système | 1 | 1 | 1 | 0 | `access_dss_notification_log` |
| `dss.stock.alert` | DSS / Magasin | 1 | 0 | 0 | 0 | `access_dss_stock_alert_magasin` |
| `dss.stock.alert` | DSS / Chef Magasin | 1 | 0 | 0 | 0 | `access_dss_stock_alert_chef_magasin` |

Le module écrit dans `dss.notification.log` en mode `sudo()`. Les alertes de
stock sont calculées par le cron et affichées en lecture seule ; aucun rôle
métier ne peut les modifier ou les supprimer depuis l'interface.

`dss.stock.alert` n'a **aucune** ligne `base.group_system` : l'administrateur
système passe par le superutilisateur ou par une des deux lignes ci-dessus.

## 9. Corrections historiques

| Version | Correction |
|---|---|
| `2.14` | ACL sans groupe sur `dss.request` et `dss.request.line` : les quatre permissions étaient ouvertes à tout utilisateur interne. Chaque rôle a désormais sa ligne, et la suppression n'est plus accordée aux rôles métier. |
| `2.14` | `dss.rejet.wizard` restreint aux groupes Chef et Magasin. |
| `2.14` | `dss.notification.log` restreint à l'administrateur système. |
| `2.14` | Assistants de validation Chef et Stock : ils n'avaient **aucune** ligne ACL, seul le superutilisateur pouvait ouvrir les popups. |
| `2.20` | `DssService.unlink()` : contrôle du Chef affecté, en plus de l'ACL. |
| `2.23` | ACL du Chef Magasin sur `dss.request` et `dss.request.line`, et sur les délégations. |
| `2.24` | ACL de `dss.validation.finale.retour.wizard`. |
| `2.27` | ACL de `dss.auto_validation.wizard`. |
| `2.33` | Cinq ACL de lecture sur `stock.production.lot` (AM-03). |
| `2.33` | ACL des templates et de leurs lignes (AM-02). |
| `2.33` | Suppression de l'assistant de suppression des templates. Création libre dans le service ; modification et suppression contrôlées dans `write()` et `unlink()` (créateur, Chef du même service, administrateur). |

## 10. Points d'attention

- Une ACL autorise un rôle sur un **modèle** ; elle ne filtre pas **quels
  enregistrements** sont accessibles. Ce filtrage est assuré par les règles
  d'enregistrement décrites dans
  [les règles d'enregistrement](02-regles-enregistrement.md).
- Les droits des modèles standards (`product.product`, `stock.picking`,
  `mail.*`, `stock.location`) relèvent des autres modules Odoo et ne sont
  pas modifiés ici, sauf la lecture de `stock.production.lot`.
- Modifier les ACL exige une montée de version du module (`-u dss_v2`) : les
  droits sont stockés en base.
- Odoo 10 n'applique pas les ACL aux `TransientModel` : une ligne ACL sur un
  assistant ne suffit pas à protéger l'action, qui doit être contrôlée dans
  ses méthodes. Les lignes d'assistant restent déclarées pour rester
  cohérentes et lisibles.
- Masquer un bouton dans une vue n'est pas une restriction de droit.

## 11. Fiche de mémorisation

| Repère | À retenir |
|---|---|
| Volume | 50 lignes ACL, toutes rattachées à un groupe. |
| CRUD | R = lecture, W = écriture, C = création, U = suppression (`perm_unlink`). |
| Demandes | Aucun rôle métier ne supprime une demande ; le Magasin crée des lignes, pas des demandes. |
| Chef Magasin | Lit et écrit la demande, lit les lignes seulement. |
| Sécurité | Lecture seule sur les demandes et les lignes, rien sur les templates. |
| Templates | Demandeur, Chef et Magasin ont les quatre droits, filtrés par service via les règles. |
| Lots | Cinq lignes de lecture seule, une par groupe DSS. |
| Suppression d'un service | Contrôlée dans `unlink()` depuis 2.20. |
| Source | [`security/ir.model.access.csv`](../../security/ir.model.access.csv). |
