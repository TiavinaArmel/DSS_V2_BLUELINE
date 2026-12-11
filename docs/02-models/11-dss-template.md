# Templates de matériel par service (AM-02)

## 1. Rôle

Un template est un kit d'articles propre à un service. L'utilisateur choisit un
titre dans le champ déroulant **Template** de la DSS : ses lignes sont copiées
dans la demande. La DSS ne garde **aucun lien** vers le template. Modifier ou
supprimer un template ne change donc aucune DSS existante.

Depuis la simplification AM-02 (11/12/2026), il n'y a plus de panneau de
cartes. La création, la modification et la suppression d'un template se font
uniquement dans le menu **DSS › Templates**.

| Élément | Valeur |
|---|---|
| Version livrée | `2.33` (simplification AM-02 du 11/12/2026) |
| Modèles | `dss.template`, `dss.template.line` |
| Extension | `dss.request` (`models/dss_request_template.py`) |
| Vues | `views/dss_template_views.xml`, champ `template_id` dans `views/dss_request_views.xml` |
| Sécurité | `security/dss_template_rules.xml`, lignes ACL dans `security/ir.model.access.csv` |

## 2. Modèles

### 2.1 `dss.template`

| Champ | Type | Règle constatée |
|---|---|---|
| `name` | Char, obligatoire | Titre unique dans un même service (contrainte SQL `dss_template_name_service_uniq`). |
| `sequence` | Integer, défaut 10 | Ordre de la liste des templates. |
| `service_id` | Many2one `dss.service`, obligatoire | Rempli par `create()`, non modifiable hors administrateur. Suppression du service en cascade. |
| `location_id` | Many2one `stock.location` | Facultatif, domaine `usage = 'internal'`. |
| `line_ids` | One2many `dss.template.line` | Copié en cascade ; suppression du template = suppression des lignes. |

La description technique est `"Template de materiel DSS"`, sans accent :
en Python 2, une description accentuée casse le message d'`AccessError`
d'Odoo 10 (`UnicodeDecodeError`).

### 2.2 `dss.template.line`

| Champ | Type | Règle constatée |
|---|---|---|
| `template_id` | Many2one `dss.template`, obligatoire | `ondelete="cascade"`. |
| `product_id` | Many2one `product.product`, obligatoire | Un article une seule fois par template (contrainte SQL `dss_template_line_product_uniq`). |
| `tracking` | Selection lié à `product_id.tracking` | Lecture seule, pilote la quantité entière. |
| `quantity` | Float, obligatoire, défaut 1 | Strictement positive ; entier pour un article `serial`. |

Messages des contraintes :

| Contrainte | Message |
|---|---|
| Titre unique | « Un template porte déjà ce titre dans ce service. » |
| Article unique | « Cet article est déjà présent dans le template. » |
| Quantité positive | « La quantité de l'article %s doit être supérieure à 0. » |
| Quantité entière (série) | « L'article %s est suivi par numéro de série : la quantité doit être un entier. » |

## 3. Service et droits

| Règle | Implémentation |
|---|---|
| Service forcé à la création | `create()` remplace `service_id` par `_dss_default_service()` (résolu par `dss.request._dss_service_for_user()`). Tout utilisateur du service peut créer. |
| Sans service | `create()` lève « Vous n'êtes rattaché à aucun service : impossible de créer un template. » |
| Service immuable | `write()` refuse un `service_id` différent avec « Le service d'un template ne peut pas être modifié. » |
| Modification et suppression | Réservées au **créateur** (`create_uid`), au **Chef du même service** ou à un **administrateur**. |
| Message de refus | « Seul le créateur de ce template, le Chef de son service ou un administrateur peut le modifier / le supprimer. » (`AccessError`). |
| Lignes du template | Même contrôle : créer, modifier ou supprimer une `dss.template.line` est une modification du template. |
| Chef du même service | Utilisateur du groupe `dss_v2.group_dss_chef` **et** `template.service_id.dss_chef_id == user`. |
| Administrateur | `base.group_system` et le superutilisateur (`SUPERUSER_ID`). |
| Visibilité | Quatre `ir.rule` : le service de l'utilisateur, avec la condition `service_id != False`, plus une règle `base.group_system` qui voit tout. |

Le domaine d'une règle ne peut pas appeler `_dss_service_for_user()`. Le
service de l'utilisateur est donc traduit en SQL :
`service_id.dss_demandeurs_ids` **ou** `service_id.dss_chef_id`. Un utilisateur
qui n'est rattaché à aucun service ne voit aucun template : aucune règle ne
compare à un service vide.

Le contrôle de modification et de suppression est fait dans `write()` et
`unlink()` du modèle, pas par une règle d'enregistrement : une règle filtre
des enregistrements, elle ne distingue pas le créateur pour une même ligne.

Détail complet : [les droits CRUD](../07-securite/01-droits-crud.md) et
[les règles d'enregistrement](../07-securite/02-regles-enregistrement.md).

## 4. Application d'un template

L'interface utilise un `@api.onchange('template_id')` sur `dss.request`. Cet
onchange appelle la méthode métier unique `appliquer_template(template)` :
aucune règle n'est dupliquée.

| Contrôle | Message levé |
|---|---|
| DSS hors `brouillon` | « Ce template ne peut être appliqué que sur une DSS en brouillon, avant la validation Magasin. » |
| Type `retour_materiel` | « Ce template ne s'applique pas à un retour de matériel : cette DSS ne consomme pas de stock. » |
| Template absent | « Aucun template n'a été fourni. » |
| Template d'un autre service | « Ce template appartient à un autre service que le vôtre. » (`AccessError`) |
| Template sans ligne | « Le template « %s » ne contient aucune ligne. » |

Le contrôle est **brouillon uniquement**, plus strict que « avant la
validation Magasin » : la vue rend les lignes en lecture seule dès la
soumission et `_check_locked_state_write()` refuse les écritures hors
brouillon. Ajouter des lignes à une DSS soumise contournerait la validation
Chef.

Aucune vérification de stock n'est faite à ce moment : les alertes AM-04
suivent leur chemin normal après l'écriture des lignes.

### 4.1 Effets

| Cas | Effet constaté |
|---|---|
| Emplacement de la DSS vide | Rempli avec `template.location_id`. |
| Emplacement déjà renseigné | Jamais écrasé. |
| Article non sérialisé déjà présent | Quantité additionnée sur la ligne existante sans numéro de série. |
| Article non sérialisé absent | Nouvelle ligne avec `qty_demandee` du template. |
| Article `serial`, quantité N | Une ligne de quantité N sans `lot_ids`; le demandeur choisit N numéros dans la même ligne (AM-03). |
| Article archivé, supprimé ou de type `service` | Ignoré, listé dans un avertissement à l'écran et dans l'historique. |
| Champ `template_id` | Vidé après l'application : le même template peut être réutilisé. |
| Lien vers le template | Aucun champ de `dss.request.line` ne pointe vers un template. |
| Lignes ajoutées | Copies sans lien : entièrement modifiables et supprimables. |

Les lignes s'**ajoutent** toujours : le template ne remplace jamais les lignes
existantes. Toutes les commandes partent dans **un seul** `write({'line_ids':
...})` (ou dans le cache du formulaire pour une DSS non enregistrée) :
`dss.request.write()` appelle alors `_rafraichir_alerte_stock()` une seule
fois, et les alertes AM-04 sont recalculées par le chemin normal.

### 4.2 Message dans l'historique

`message_post()` avec `subtype="mail.mt_note"`, sur une DSS déjà enregistrée :

```text
Template <b>Titre</b> utilisé : N ligne(s) ajoutée(s)[, M article(s) déjà présent(s) additionné(s)].
Articles ignorés : nom1, nom2.
```

Les noms et le titre sont échappés. Le message est posté à chaque
utilisation, même si le template a déjà servi.

## 5. Champ déroulant dans l'onglet « Articles »

| Élément | Déclaration constatée |
|---|---|
| Champ | `template_id`, Many2one `dss.template`, libellé « Template », `copy=False`. |
| Options | `options="{'no_create': True, 'no_open': True}"` : pas de création et pas d'ouverture du formulaire depuis la DSS. |
| Masquage | Invisible si `state != brouillon` ou `type_intervention = retour_materiel`. |
| Liste | Filtrée par les règles d'accès : seuls les templates du service de l'utilisateur. Un utilisateur sans service ne voit rien. |
| Mise en page | L'onglet garde un tableau à pleine largeur. Plus de colonnes 60 % / 40 %, plus de kanban. |
| Création, modification, suppression | Uniquement dans le menu DSS › Templates. |

L'ancien panneau (champ calculé `template_ids`, `dss_a_un_service`,
`dss_a_des_templates`, `resume_articles`, boutons de card) et l'assistant
`dss.template.supprimer.wizard` sont supprimés. Le CSS de la disposition en
colonnes (`dss_articles_split`) est retiré.

Cas d'une DSS non enregistrée : Odoo 10 refuse `write()` sur un `NewId`.
L'onchange affecte donc les valeurs directement dans le cache du formulaire
(`self[nom] = valeur`). Le résultat est le même à l'écran, sans écriture.

## 6. Menu

Un menu « Templates » (séquence 80) ouvre la liste et le formulaire des
templates. Il est visible des groupes Demandeur, Chef et Magasin. Voir
[les menus](../03-views/04-menus.md).

## 7. Limites et points non vérifiés

- Le **rendu navigateur** du champ déroulant n'a pas été vérifié visuellement :
  le masquage hors brouillon et hors retour matériel est déclaré par `attrs`.
- Aucun test automatique n'est livré pour AM-02.
- Les contrôles shell sont faits avec de vrais utilisateurs (deux services,
  un Chef, un créateur, un autre utilisateur du service), puis `rollback`.
- Les colonnes du tableau de l'onglet Articles relèvent d'une tâche séparée.
- La suppression d'un template supprime ses lignes (`cascade`) ; les DSS
  restent intactes.

## 8. Fiche de mémorisation

| Repère | À retenir |
|---|---|
| Nature | `dss.template` = kit d'articles d'un service ; les lignes copiées ne gardent aucun lien. |
| Service | Forcé à la création, immuable hors administrateur, filtré par quatre `ir.rule`. |
| Contraintes | Titre unique par service, article unique par template, quantité > 0, entier si `serial`. |
| Application | Champ `template_id` + onchange → `appliquer_template()` : ajout seulement, brouillon et hors retour matériel, une ligne de quantité N sans `lot_ids` pour les séries, emplacement non écrasé, champ vidé. |
| Droits | Création : tout utilisateur du service. Modification et suppression : créateur, Chef du même service ou administrateur. |
| Message | « Template X utilisé : N ligne(s) ajoutée(s) » et « Articles ignorés : … ». |
| Interface | Champ déroulant simple, tableau à pleine largeur, plus de panneau ni d'assistant ; gestion dans DSS › Templates. |
| Source | [`dss_template.py`](../../models/dss_template.py), [`dss_request_template.py`](../../models/dss_request_template.py). |
