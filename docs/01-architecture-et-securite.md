# Architecture et sécurité

## 1. Arborescence du module

```text
dss_v2/
|-- __init__.py                 # Charge le package models
|-- __manifest__.py             # Métadonnées, dépendances et données XML/CSV
|-- data/                       # Paramètres, séquences, modèles de courriel et crons
|-- docs/                       # Documentation du module
|-- migrations/                 # Migrations du format PDF, des services et des propriétaires
|-- models/                     # Modèles, extensions, workflow et assistants
|-- report/                     # Rapport QWeb et format papier
|-- security/                   # Groupes et droits d'accès aux modèles
|-- static/src/css/             # Styles de l'interface et du rapport
|-- tests/                      # Tests Odoo des services, quantités, stocks et workflows
`-- views/                      # Formulaires, listes, recherche, menus et wizards
```

Les fichiers compilés Python (`.pyc`) présents localement ne sont pas des sources du module. Le dossier `.git/` relève du dépôt et n'est pas détaillé ici.

## 2. Couches du module

| Couche | Dossier ou fichier | Rôle vérifié |
|---|---|---|
| Métadonnées | `__manifest__.py` | Déclare la version `2.33`, les dépendances et les fichiers de données chargés. |
| Modèles | `models/` | Définit la demande, ses lignes, les extensions Odoo et les traitements métier. La surveillance du stock est décrite dans [la fiche `dss.stock.alert`](02-models/10-dss-stock-alert.md). |
| Interface | `views/` | Déclare les vues, filtres, menus et fenêtres modales. |
| Sécurité | `security/` | Crée cinq groupes, déclare les ACL CSV par rôle et **20 règles d'enregistrement** : 16 dans `dss_record_rules.xml` et 4 pour les templates dans `dss_template_rules.xml`. |
| Données | `data/` | Déclare la [séquence DSS](../data/dss_sequence.xml), les [paramètres AM-12](../data/dss_stock_alert_data.xml), les [templates workflow](../data/dss_mail_templates.xml) et [AM-12](../data/dss_stock_alert_mail.xml), ainsi que les [crons de maintenance](../data/dss_cron.xml) et le [cron horaire AM-12](../data/dss_stock_alert_cron.xml). Les réglages initiaux préservés à la mise à jour sont déclarés avec `noupdate="1"`. |
| Rapport | `report/` | Déclare les rapports QWeb du bon de livraison et du bon de retour, et le format A5 paysage. |
| Assets | `static/`, `views/assets_backend.xml` | Fournit les CSS du chatter et du rapport. |
| Tests | `tests/` | Couvre les notifications, services, quantités, emplacements, clôtures, la sécurité, les garde-fous et la double validation. |

## 3. Chargement et flux de données

```text
Chargement du module
__manifest__.py -> fichiers XML/CSV déclarés dans data
__init__.py -> models/__init__.py -> extensions et modèles Python

Traitement d'une demande
Utilisateur -> vue XML -> methode du modele -> ORM Odoo -> PostgreSQL
                                      |-> stock.picking / stock.move
                                      |-> chatter et file mail.mail
                                      `-> rapport QWeb -> PDF / ir.attachment
```

L'ordre exact des imports Python est défini dans [`models/__init__.py`](../models/__init__.py). L'ordre des fichiers XML/CSV est défini dans [`__manifest__.py`](../__manifest__.py).

## 4. Groupes de sécurité

| Identifiant XML | Libellé | Usage visible dans le module |
|---|---|---|
| `dss_v2.group_dss_demandeur` | DSS / Demandeur | Menu « Mes demandes ». |
| `dss_v2.group_dss_chef` | DSS / Chef | Boutons Chef, filtres et menu de validation. |
| `dss_v2.group_dss_magasin` | DSS / Magasin | Boutons Stock, modification des quantités et menus Magasin. |
| `dss_v2.group_dss_securite` | DSS / Securite | Vue en lecture seule et menu de consultation « Demandes approuvées ». |
| `dss_v2.group_dss_chef_magasin` | DSS / Chef Magasin | Groupe autonome de la double validation, sans `implied_ids`; visibilité limitée aux emplacements marqués. |

Le groupe Sécurité n'ajoute pas d'étape au workflow `dss.request`. Les états et transitions de cette demande sont décrits dans [le cycle de vie](04-workflow/00-cycle-de-vie.md). Un circuit différent existe sur `stock.picking`; voir [les héritages](02-models/08-heritages.md).

## 4 bis. Double validation (fondations 2.23, workflow depuis 2.24)

| Élément | Contenu posé |
|---|---|
| Groupe | `dss_v2.group_dss_chef_magasin` (« DSS / Chef Magasin »), autonome, sans `implied_ids`. |
| Modèle | `dss.delegation` (délégation de rôle Chef DSS ou Chef Magasin). |
| Fonction centrale | `dss.request._dss_role_actor(role, user=None)` : « autorisé / refusé, titulaire ou suppléant actif ». |
| État | `attente_validation_finale`, déclaré après `valide_magasin`. |
| Flux | Depuis 2.24, la validation Stock conduit à `attente_validation_finale` si l'emplacement l'exige; le Chef Magasin valide ensuite les mouvements ou retourne la demande au Magasin avec un motif. |

Les fondations de 2.23 (groupe, champs, ACL, règles et verrous) sont complétées par le workflow finalisé en 2.24. Le détail des étapes figure dans le [cycle de vie](04-workflow/00-cycle-de-vie.md) et [Validation Stock](04-workflow/03-validation-magasin.md); les délégations sont décrites dans [le modèle dédié](02-models/09-dss-delegation.md). Le détail ligne par ligne des ACL reste dans [les droits CRUD](07-securite/01-droits-crud.md).

## 5. Droits CRUD

Toutes les lignes de `security/ir.model.access.csv` portent un groupe depuis la version `2.14`. Le tableau donne les droits déclarés par rôle, en 2.33 ; `L` = lire, `É` = écrire, `C` = créer, `S` = supprimer. Le détail ligne par ligne des 50 lignes ACL est dans [les droits CRUD](07-securite/01-droits-crud.md).

| Modèle | Demandeur | Chef | Magasin | Sécurité | Chef Magasin | Administrateur |
|---|---|---|---|---|---|---|
| `dss.request` | L É C | L É | L É | L | L É | L É C S |
| `dss.request.line` | L É C | L É | L É C | L | L | L É C S |
| `dss.service` | L | L É C S | L | L | — | L É C S |
| `dss.template` | L É C S | L É C S | L É C S | — | — | L É C S |
| `dss.template.line` | L É C S | L É C S | L É C S | — | — | L É C S |
| `stock.production.lot` | L | L | L | L | L | — |
| `dss.delegation` | — | L É C | — | — | L É C | L É C S |
| `dss.validation.chef.wizard` | — | L É C S | — | — | — | — |
| `dss.validation.stock.wizard` | — | — | L É C S | — | — | — |
| `dss.qty.sortie.wizard` et sa ligne | — | — | L É C S | — | — | — |
| `dss.rejet.wizard` | — | L É C S | L É C S | — | — | — |
| `dss.cloture.wizard` et sa ligne | L É C S | L É C S | — | — | — | — |
| `dss.auto_validation.wizard` | — | L É C S | — | — | — | L É C S |
| `dss.validation.finale.retour.wizard` | — | — | — | — | L É C S | L É C S |
| `dss.stock.alert` | — | — | L | — | L | — |
| `dss.notification.log` | — | — | — | — | — | L É C |

Aucun rôle métier ne supprime une demande : la suppression est réservée à l'administrateur système. Un Chef ne supprime un `dss.service` que s'il en est le Chef affecté (contrôle dans `unlink()`, depuis `2.20`), et les suppléants agissent par `_dss_role_actor()` sans ACL propre. Les lignes `base.group_system` couvrent `dss.request`, `dss.request.line`, `dss.service`, `dss.delegation`, `dss.notification.log`, les templates et trois assistants ; `dss.stock.alert` n'en a aucune. Le superutilisateur ignore de toute façon les ACL. Pour les templates, `write()` et `unlink()` réservent en plus la modification et la suppression au créateur, au Chef du même service ou à un administrateur. Le détail ligne par ligne figure dans [les droits CRUD](07-securite/01-droits-crud.md).

Les droits effectifs peuvent aussi dépendre des ACL des autres modules et des groupes hérités de l'utilisateur. Les restrictions `groups`, `attrs` et les vues en lecture seule ne remplacent pas les contrôles serveur ; Odoo 10 n'applique pas les ACL aux `TransientModel`, donc les assistants doivent contrôler leurs actions dans leurs méthodes.

## 6. Règles d'enregistrement

`security/dss_security.xml` crée la catégorie et les groupes. Les ACL de `security/ir.model.access.csv` sont désormais toutes rattachées à un groupe, et `security/dss_record_rules.xml` déclare le périmètre de visibilité par rôle : un demandeur ne voit que ses demandes, un Chef celles de son service, le Magasin et la Sécurité voient tout. Depuis `2.23`, le groupe Chef Magasin ne voit que les demandes dont l'emplacement est marqué `double_validation_requise`, et chaque suppléant les demandes des services où il remplace un Chef DSS. Les domaines des actions de menus restent une simple commodité de navigation et ne protègent pas les accès directs à l'ORM.

À noter dans le code actuel : `action_renvoyer_demandeur()` vérifie le groupe Chef côté serveur; les actions de soumission, rejet et validation reposent principalement sur les boutons de vue et, pour les validations Chef/Stock, sur l'état attendu. `action_rejeter()` ne vérifie pas l'état de départ. Voir [les droits détaillés](07-securite/01-droits-crud.md).

## 7. Dépendances

| Dépendance | Utilisation dans le module |
|---|---|
| `web` | Interface Web et bundle d'assets backend. |
| `stock` | Articles, emplacements, quantités, pickings et mouvements. |
| `mail` | Chatter, templates et file de courriels. |

Le workflow courant utilise le modèle DSS `dss.service`, associé aux utilisateurs Odoo (`res.users`), et non les modèles RH. La migration 2.5 lit conditionnellement les anciennes tables `hr_department` et `hr_department_res_users_rel` pour transférer les services historiques. Cette compatibilité de migration ne rend pas le module `hr` nécessaire au fonctionnement courant; le script de migration est conservé pour les bases anciennes.

## 8. Fiche de mémorisation

| Repère | À retenir |
|---|---|
| Source de vérité | Le manifeste, les modèles Python et les XML définissent le comportement réel. |
| Sécurité | Groupes, ACL, restrictions de vue et règles d'enregistrement sont des mécanismes distincts. |
| Workflow principal | `dss.request` n'a pas d'étape de validation Sécurité. |
| Versions | Le manifeste indique `2.33`; il ne déclare pas de version Python. |