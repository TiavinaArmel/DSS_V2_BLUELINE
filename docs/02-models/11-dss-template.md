# Templates de matériel par service (AM-02)

## 1. Rôle

Un template est un kit d'articles propre à un service. Le bouton « Utiliser »
copie ses lignes dans une DSS : la DSS ne garde **aucun lien** vers le
template. Modifier ou supprimer un template ne change donc aucune DSS
existante.

| Élément | Valeur |
|---|---|
| Version livrée | `2.33` |
| Modèles | `dss.template`, `dss.template.line`, `dss.template.supprimer.wizard` |
| Extension | `dss.request` (`models/dss_request_template.py`) |
| Vues | `views/dss_template_views.xml`, `views/dss_template_supprimer_wizard_views.xml`, panneau dans `views/dss_request_views.xml` |
| Sécurité | `security/dss_template_rules.xml`, lignes ACL dans `security/ir.model.access.csv` |

## 2. Modèles

### 2.1 `dss.template`

| Champ | Type | Règle constatée |
|---|---|---|
| `name` | Char, obligatoire | Titre unique dans un même service (contrainte SQL `dss_template_name_service_uniq`). |
| `sequence` | Integer, défaut 10 | Ordre des cards et tri du panneau. |
| `service_id` | Many2one `dss.service`, obligatoire | Rempli par `create()`, non modifiable hors administrateur. Suppression du service en cascade. |
| `location_id` | Many2one `stock.location` | Facultatif, domaine `usage = 'internal'`. |
| `line_ids` | One2many `dss.template.line` | Copié en cascade ; suppression du template = suppression des lignes. |
| `resume_articles` | Html, calculé non stocké | Aperçu « Article x quantité » pour les cards. |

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

### 2.3 `resume_articles`

Champ `Html` calculé (`_compute_resume_articles`), non stocké. Il affiche une
ligne `Article x quantité` par article, **8 au maximum**, puis
« … et N autres ». Les noms d'articles sont échappés avec `cgi.escape` avant
d'entrer dans le HTML : un nom contenant `<b>` s'affiche en texte.

## 3. Service et droits

| Règle | Implémentation |
|---|---|
| Service forcé à la création | `create()` remplace `service_id` par `_dss_default_service()` (résolu par `dss.request._dss_service_for_user()`). |
| Sans service | `create()` lève « Vous n'êtes rattaché à aucun service : impossible de créer un template. » |
| Service immuable | `write()` refuse un `service_id` différent avec « Le service d'un template ne peut pas être modifié. » |
| Administrateur | `base.group_system` et le superutilisateur gardent la main sur le service. |
| Visibilité | Quatre `ir.rule` : le service de l'utilisateur, avec la condition `service_id != False`, plus une règle `base.group_system` qui voit tout. |
| Groupes | Demandeur, Chef et Magasin ont les quatre droits CRUD sur `dss.template`, `dss.template.line` et l'assistant de suppression. |

Le domaine d'une règle ne peut pas appeler `_dss_service_for_user()`. Le
service de l'utilisateur est donc traduit en SQL :
`service_id.dss_demandeurs_ids` **ou** `service_id.dss_chef_id`. Un utilisateur
Magasin qui n'est ni demandeur ni chef d'un service ne voit aucun template.

Détail complet : [les droits CRUD](../07-securite/01-droits-crud.md) et
[les règles d'enregistrement](../07-securite/02-regles-enregistrement.md).

## 4. Application d'un template

Méthode unique : `dss.request.appliquer_template(template)`. Aucune
dépendance à l'interface.

| Contrôle | Message levé |
|---|---|
| DSS hors `brouillon` | « Ce template ne peut être appliqué que sur une DSS en brouillon, avant la validation Magasin. » |
| Sens qui ne consomme pas de stock | « Ce template ne s'applique pas à un retour de matériel : cette DSS ne consomme pas de stock. » |
| Template absent | « Aucun template n'a été fourni. » |
| Template d'un autre service | « Ce template appartient à un autre service que le vôtre. » (`AccessError`) |
| Template sans ligne | « Le template « %s » ne contient aucune ligne. » |
| Aucun article utilisable | « Aucun article du template « %s » ne peut être ajouté à cette DSS. » |

Le contrôle est **brouillon uniquement**, plus strict que « avant la
validation Magasin » : la vue rend les lignes en lecture seule dès la
soumission et `_check_locked_state_write()` refuse les écritures hors
brouillon. Ajouter des lignes à une DSS soumise contournerait la validation
Chef.

### 4.1 Effets

| Cas | Effet constaté |
|---|---|
| Emplacement de la DSS vide | Rempli avec `template.location_id`. |
| Emplacement déjà renseigné | Jamais écrasé. |
| Article non sérialisé déjà présent | Quantité additionnée sur la ligne existante sans numéro de série. |
| Article non sérialisé absent | Nouvelle ligne avec `qty_demandee` du template. |
| Article `serial`, quantité N | N lignes de quantité 1, `lot_id` vide : le demandeur choisit les numéros avant validation (AM-03). |
| Article archivé, supprimé ou de type `service` | Ignoré et cité dans le message. |
| Lien vers le template | Aucun champ de `dss.request.line` ne pointe vers un template. |

Toutes les commandes partent dans **un seul** `write({'line_ids': ...})` :
`dss.request.write()` appelle alors `_rafraichir_alerte_stock()` une seule
fois, et les alertes AM-04 sont recalculées par le chemin normal.

### 4.2 Message dans l'historique

`message_post()` avec `subtype="mail.mt_note"` :

```text
Template <b>Titre</b> utilisé : N ligne(s) ajoutée(s)[, M article(s) déjà présent(s) additionné(s)].
Articles ignorés : nom1, nom2.
```

Les noms et le titre sont échappés. Le message est posté à chaque
utilisation, même si le template a déjà servi.

## 5. Panneau dans l'onglet « Articles »

| Élément | Implémentation |
|---|---|
| Mise en page | Flexbox 60 % / 40 % : `div.dss_articles_split` contient `.dss_articles_table` et `.dss_articles_panel`. Styles dans `static/src/css/dss_chatter.css`, empilement sous 992 px. `min-width: 0` évite la barre horizontale du tableau. |
| Liste des cards | Champ calculé `dss.request.template_ids` (Many2many non stocké), trié par `sequence, name, id`, filtré par les règles d'accès. |
| Card | Titre, `resume_articles`, emplacement. |
| Boutons | « Utiliser » (`fa-play`), « Modifier » (`fa-pencil`), « Supprimer » (`fa-trash`). |
| Création | Aucun bouton de création dans le panneau. Un texte renvoie au menu DSS › Templates (voir § 5.1). |
| Masquage | Panneau invisible hors `brouillon` et pour `retour_materiel`. |
| Sans service | Message « Aucun service n'est rattaché à votre compte » à la place des cards. |
| Panneau vide | Message « Aucun template pour votre service. » quand `dss_a_des_templates` est faux. |

### 5.1 Choix techniques imposés par Odoo 10

| Point | Constat dans le code Odoo 10 | Conséquence |
|---|---|---|
| Bouton `type="object"` d'une card | `web_kanban` appelle `dataset.call_button(nom, [[id_card], contexte])` | La méthode s'exécute sur `dss.template`. |
| Contexte de la DSS | Le contexte du champ est transmis ; `active_id` y vaut l'id de la DSS | Le champ porte `context="{'dss_id': active_id}"`. |
| Attribut `confirm` | Non copié en `data-confirm` sur les cards | Suppression via l'assistant `dss.template.supprimer.wizard`. |
| DSS non enregistrée | `active_id` vaut `false` | « Utiliser » répond « Enregistrez d'abord la DSS, puis utilisez le template. » ; les cards n'apparaissent qu'après le premier enregistrement (champ calculé). |
| Bouton de formulaire | `form_widgets.js`, `WidgetButton.execute_action` : `if (!attrs.special) { return this.view.recursive_save(); }` | Un bouton de formulaire enregistre la DSS avant d'agir ; `special="1"` l'en empêche. Ce constat explique la DSS vide créée par l'ancien bouton « + Nouveau Template ». |
| Rechargement du panneau | `on_confirmed` recharge le formulaire seulement si l'action ne renvoie pas d'objet ; une fenêtre (`target: 'new'`) renvoie un objet | Aucun bouton ne peut donc rafraîchir les cards après la fermeture d'une fenêtre. Le panneau n'a plus de bouton de création. |
| Bouton de card | `kanban_view.js`, `open_action` appelle `do_execute_action` sans `recursive_save` | Les trois boutons de card n'enregistrent pas la DSS. |
| Colonne masquée par état | `column_invisible` absent du code web Odoo 10 ; `Column.format` vide seulement la cellule | `manque_enreg` et `motif_ecart` sont masqués par `invisible="1"`, pour tous les états. |
| Rafraîchissement | Pas de hook de rechargement à la fermeture d'une fenêtre en Odoo 10 | « Utiliser » et la suppression renvoient l'action de la DSS, donc la DSS est rechargée ; « Modifier » utilise `type="open"`, qui recharge les cards. La création passe par le menu, et la carte apparaît à l'ouverture suivante de la DSS. |

Repli retenu : le panneau ne propose plus la création. Afficher la nouvelle
carte sans enregistrer la DSS exigerait un contrôle JavaScript qui relise un
champ calculé non stocké. Odoo 10 ne recharge pas le formulaire à la fermeture
d'une fenêtre, et un rechargement de la DSS en cours d'édition la sauverait
(ou perdrait la saisie). Aucun JavaScript propre au module n'est ajouté.

### 5.2 Actions

| Méthode | Rôle | Retour |
|---|---|---|
| `dss.request.appliquer_template()` | Méthode métier | Compte rendu `{ajoutees, fusionnees, ignores}`. |
| `dss.template.action_utiliser()` | Bouton de card ; lit `dss_id` dans le contexte | Action de la DSS (`dss.request`, `target = current`). |
| `dss.template.action_modifier()` | Bouton hors card (API) | Action formulaire du template. La card utilise `type="open"`. |
| `dss.template.action_demander_suppression()` | Bouton de card | Action de l'assistant de confirmation. |
| `dss.template.action_supprimer()` | Suppression contrôlée | `True` ; refuse un autre service (`AccessError`). |
| `dss.template.supprimer.wizard.action_confirmer()` | Confirmation | Supprime, puis recharge la DSS si `dss_id` est connu. |
| `dss.request._compute_dss_a_des_templates()` | Message « panneau vide » | `dss_a_des_templates` vrai si `template_ids` n'est pas vide ; un `default` couvre la DSS non enregistrée. |

## 6. Menu

Un menu « Templates » (séquence 80) ouvre la liste et le formulaire des
templates. Il est visible des groupes Demandeur, Chef et Magasin. Voir
[les menus](../03-views/04-menus.md).

## 7. Limites et points non vérifiés

- Le **rendu navigateur** du panneau, des cards et des icônes n'a pas été
  vérifié visuellement.
- Le clic réel sur un bouton de card n'a pas été exécuté : les méthodes ont
  été appelées en shell. Le chemin JavaScript (contexte `active_id`,
  `type="open"`) est déduit du code Odoo 10, pas observé.
- Aucun test automatique n'est livré pour AM-02.
- Les cards n'apparaissent pas sur une DSS jamais enregistrée.
- La création d'un template ne se fait pas depuis le panneau : elle passe
  par le menu DSS › Templates, et la carte apparaît à l'ouverture suivante de
  la DSS. Aucun mécanisme ne rafraîchit un panneau déjà affiché.
- Les colonnes ne se masquent pas **par état** : `column_invisible` n'existe
  pas en Odoo 10. « Qte manquante » et « Motif de l'écart » sont masquées dans
  tous les états de l'onglet Articles ; le motif se saisit dans l'assistant
  « Modifier Qte ».
- La suppression d'un template supprime ses lignes (`cascade`) ; les DSS
  restent intactes.

## 8. Fiche de mémorisation

| Repère | À retenir |
|---|---|
| Nature | `dss.template` = kit d'articles d'un service ; les lignes copiées ne gardent aucun lien. |
| Service | Forcé à la création, immuable hors administrateur, filtré par quatre `ir.rule`. |
| Contraintes | Titre unique par service, article unique par template, quantité > 0, entier si `serial`. |
| Application | `appliquer_template()` : brouillon + sens qui consomme du stock seulement ; addition des quantités, N lignes de 1 pour les séries. |
| Message | « Template X utilisé : N ligne(s) ajoutée(s) » et « Articles ignorés : … ». |
| Interface | 60 % / 40 % en flexbox, cards kanban (« Utiliser », « Modifier », « Supprimer »), `confirm` remplacé par un assistant, création par le menu DSS › Templates. |
| Source | [`dss_template.py`](../../models/dss_template.py), [`dss_request_template.py`](../../models/dss_request_template.py), [`dss_template_supprimer_wizard.py`](../../models/dss_template_supprimer_wizard.py). |
