# Vue formulaire de la demande

## 1. Structure

La vue `view_dss_request_form` déclare un formulaire de `dss.request` avec quatre zones : en-tête, informations générales, onglet Articles et chatter. Les boutons `type="object"` appellent des méthodes Python du modèle.

## 2. Boutons d'en-tête

| Bouton | Groupe de vue | Condition d'affichage | Méthode appelée |
|---|---|---|---|
| Soumettre | Aucun groupe explicite | `state == brouillon` et `can_auto_valider_chef` faux (Chef demandeur : auto-validation) | `action_soumettre` |
| Valider ma propre demande | DSS / Chef | `state == brouillon` et `can_auto_valider_chef` vrai (Chef du service = demandeur, hors délégation active) | `action_open_wizard_auto_validation` (2.27) |
| Valider Chef | DSS / Chef (attribut `groups` direct sur le bouton) | `state == valide_chef`, `is_current_user_chef` et pas de délégation active | `action_open_wizard_chef` |
| Rejeter | DSS / Chef (attribut `groups` direct sur le bouton) | `state == valide_chef`, `is_current_user_chef` et pas de délégation active | `action_open_wizard_rejeter` |
| Cloturer | DSS / Demandeur | `state == approuve` | `action_open_wizard_cloture` |
| Clôture exceptionnelle | DSS / Chef | `state == approuve` | `action_open_wizard_cloture_exception` |
| Valider Stock | DSS / Magasin (attribut `groups` direct sur le bouton) | `state == valide_magasin` | `action_open_wizard_stock` |
| Rejeter | DSS / Magasin (attribut `groups` direct sur le bouton) | `state == valide_magasin` | `action_open_wizard_rejeter` |
| Modifier Qte | DSS / Magasin | `state == valide_magasin` | `action_open_modifier_qte_sortie` |
| Scinder la demande | DSS / Demandeur, Chef et Magasin | `stock_alert` non vide, `state` dans `brouillon`/`valide_chef`/`valide_magasin`, type différent de `retour_materiel` (2.28) | `action_scinder` |
| Initier retour | DSS / Magasin | Basculement à `attente_retour` | `action_initier_retour` |
| Saisir retour | DSS / Magasin | Basculement à `saisie_retour` | `action_initier_retour` |
| Confirmer retour | DSS / Magasin | Basculement à `saisie_retour` | `action_confirmer_retour` |
| Bon de retour | DSS / Magasin | Basculement à `retour_effectue` ou `cloture`, avec `picking_retour_id` | `action_imprimer_bon_retour` |
| Clôturer | DSS / Magasin | Basculement à `retour_effectue` | `action_cloturer_basculement` |
| Bon de Livraison | DSS / Magasin (attribut `groups` direct sur le bouton) | `state == approuve` | `action_imprimer_bon_livraison` |
| Renvoyer au demandeur | DSS / Chef | `state == rejete` | `action_renvoyer_demandeur` |

Le champ `state` est rendu avec le widget `statusbar`. Les autres interventions et les anciens Basculements exposent `brouillon`, `valide_chef`, `valide_magasin`, `approuve`, `cloture`. Le nouveau Basculement affiche `attente_retour`, `saisie_retour` et `retour_effectue` avant la clôture. L'état `rejete` reste hors du parcours linéaire.

Depuis 2.26, les deux boutons Chef ajoutent `('current_user_titulaire_absent', '=', True)` à leur `attrs` : le titulaire qui a délégué ses tâches pendant la période ne les voit plus, alors que son suppléant les voit normalement. Le champ correspondant est déclaré en `invisible="1"` dans la fiche et recalculé à chaque lecture, donc l'expiration de la délégation rétablit les boutons immédiatement.

Depuis 2.27, le bouton « Valider ma propre demande » est réservé au groupe Chef et n'apparaît qu'en brouillon lorsque `can_auto_valider_chef` est vrai (même champ `invisible="1"`, calculé à la lecture). Il ouvre `dss.auto_validation.wizard`; la transition et les contrôles d'identité sont refaits par `action_auto_valider_chef()`. Dans ce même cas, « Soumettre » est masqué pour ne pas proposer deux entrées concurrentes ; si l'action est appelée hors interface, le serveur enchaîne lui-même l'auto-validation.

Les actions Chef et Magasin sont des boutons directs du `<header>`; aucun `<span>` ne les enveloppe. Les droits de groupe sont définis bouton par bouton avec `groups`, tout en conservant leur ordre, leurs conditions `attrs` et leurs classes CSS. Ce choix évite de dépendre du traitement d'un élément conteneur non standard dans l'en-tête de certaines versions ou personnalisations Odoo.

## 3. Champs et lignes

| Zone | Champs et comportement |
|---|---|
| Général | BCI, client, lieu, date, emplacement source, destination et type d'intervention. |
| BCI | Depuis 2.20, le champ est en lecture seule hors `brouillon` **ou** tant que le type d'intervention n'est pas choisi : `['|', ('state', '!=', 'brouillon'), ('type_intervention', '=', False)]`. Le domaine précédent était syntaxiquement invalide (parenthèse et guillemet manquants). |
| Destination | Invisible hors `appro_distant`, marquée obligatoire pour `appro_distant`. |
| Sens et écart | `sens_mouvement`, `has_ecart` et `motif_ecart` sont affichés sans modification depuis la fiche principale. |
| Délégation Chef | Depuis 2.27, `validation_chef_pour_id` (« Validation Chef à la place de ») est affiché en lecture seule, uniquement s'il est renseigné, à côté des champs de validation finale. |
| Articles | Depuis 2.33, l'onglet est une **flexbox** 60 % / 40 % (`div.dss_articles_split` > `.dss_articles_table` + `.dss_articles_panel`, styles dans `static/src/css/dss_chatter.css`). Sous 992 px, les deux blocs s'empilent. `line_ids` devient readonly hors brouillon; article reçoit `dss_location_id` depuis `parent.location_id`. Après la validation Magasin, `qty_dispo` et `manque_enreg` sont masqués. Depuis 2.33, la colonne `tracking` est présente mais invisible (`invisible="1"`) et pilote `lot_id` : le numéro de série est visible si `tracking == 'serial'` et hors retour matériel. |
| Colonnes du tableau des lignes | Six colonnes visibles : Article, N° de série, Qté dispo, Qté demandée, Qté retour, Observation. `manque_enreg` (« Qte manquante ») et `motif_ecart` (« Motif de l'écart ») restent déclarés mais en `invisible="1"` : la décoration rouge lit `manque_enreg`, et le motif se saisit dans l'assistant « Modifier Qte ». Odoo 10 n'a **pas** `column_invisible` : un `attrs` sur une colonne vide la cellule et laisse l'en-tête. `qty_retour` et `observation` restent visibles car modifiables dans cet onglet. |
| Stock à la validation | Page en lecture seule (`line_stock_validation_ids`), visible seulement après la validation Magasin. Colonnes : article, quantité figée, quantité demandée, quantité sortie, quantité installée. Voir [le figeage du stock](../04-workflow/05-stock-fige-validation-magasin.md). |
| Quantité demandée | Lecture seule selon `qty_demandee_readonly`. |
| Quantité sortie et installée | Les colonnes `qty_sortie` et `qty_installee` sont retirées de l'onglet Articles. Les deux valeurs se consultent dans l'onglet « Stock à la validation ». La règle héritée de `dss_request_display_views.xml` qui limitait l'édition de `qty_sortie` au Magasin est supprimée avec la colonne. |
| Alerte stock | Depuis 2.28, un bandeau `<div class="alert alert-danger">` affiche `stock_alert` (message « Seulement X dispo… ») et reste masqué quand le champ est vide. La liste des lignes porte `decoration-danger="qty_manquante > 0"` et une colonne `qty_manquante`; l'onglet « Reliquats » liste `reliquat_ids` et les champs `dss_origine_id` / `notifie_stock` n'apparaissent que renseignés. |
| Chatter | Affiche `message_follower_ids` et `message_ids`. |
| Rejet | Depuis 2.18, un bandeau rouge conditionnel (`state = rejete`) s'affiche en haut du formulaire. La barre d'état ne peut pas représenter un rejet : ce n'est pas une étape du parcours, et Odoo exclut de la même façon son propre état `cancel`. |

Une vue héritée réservée aux groupes Chef, Magasin et Sécurité désactive `create`, `edit`, `delete` et retire le bouton Soumettre. Ces paramètres d'interface ne remplacent pas les ACL serveur.

Depuis 2.19, `view_dss_request_return_form` est une vue autonome réservée au Magasin. Ouverte par `action_initier_retour()`, elle permet l'édition contrôlée du retour sans desserrer le formulaire standard : en-tête readonly, lignes initiales limitées à `qty_retour` et `observation`, ajout de lignes supplémentaires marquées `is_retour_complement`.

## 3 bis. Double validation (version 2.23)

L'état `attente_validation_finale` est présent dans les **deux** barres d'état et dans la fiche, aux côtés de `valide_magasin`. Les champs de double validation de la demande y sont également affichés. Aucun bouton ni transition ne l'accompagne à ce stade.

## 3 ter. Panneau des templates (AM-02, version 2.33)

Le panneau de droite affiche les templates du service de l'utilisateur.

| Élément | Déclaration constatée |
|---|---|
| Liste | Champ `template_ids`, Many2many calculé non stocké, trié par `sequence, name, id`. |
| Mode | `mode="kanban"` avec `<kanban create="false" delete="false" quick_create="false">`. |
| Contexte | `context="{'dss_id': active_id}"` : Odoo 10 transmet le contexte du champ au bouton de card. |
| Card | `name`, `resume_articles` (rendu par `t-raw`), `location_id`. |
| Boutons | « Utiliser » (`action_utiliser`, `fa-play`), « Modifier » (`type="open"`, `fa-pencil`), « Supprimer » (`action_demander_suppression`, `fa-trash`). |
| Création | Aucun bouton de création dans le panneau : un texte renvoie au menu DSS › Templates. |
| Masquage | Panneau invisible si `state != brouillon` ou `type_intervention = retour_materiel`. |
| Sans service | Message « Aucun service n'est rattaché à votre compte », affiché quand `dss_a_un_service` est faux. |
| Panneau vide | Message « Aucun template pour votre service. », affiché quand `dss_a_un_service` est vrai et `dss_a_des_templates` est faux. |
| Largeur | Colonne de 40 % à droite du tableau (60 %) ; empilement sous 992 px. |

Quatre champs pilotent ces règles et sont présents dans la vue : `state`,
`type_intervention`, `dss_a_un_service` et `dss_a_des_templates` (tous deux
déclarés `invisible="1"`).

Odoo 10 n'honore pas l'attribut `confirm` sur un bouton de card : la
suppression passe par l'assistant `dss.template.supprimer.wizard`. Aucun
JavaScript n'est ajouté. « Utiliser » et la suppression renvoient l'action de
la DSS pour recharger lignes et panneau ; « Modifier » recharge les cards par
`type="open"`.

Le panneau n'a plus de bouton « + Nouveau Template ». Il fallait deux
conditions que Odoo 10 ne donne pas ensemble : ne pas enregistrer la DSS, et
rafraîchir les cards. Odoo 10 enregistre le formulaire avant un bouton
`type="object"` (`form_widgets.js`, `execute_action` appelle
`recursive_save()`), sauf si le bouton porte `special`. Et il ne recharge pas
le formulaire à la fermeture d'une fenêtre : `on_confirmed` appelle
`recursive_reload()` seulement quand l'action ne renvoie pas d'objet. Le champ
`template_ids` étant calculé non stocké, la nouvelle card ne peut donc
apparaître qu'après un chargement de la DSS. Repli appliqué : la création
passe par le menu DSS › Templates, et les cards gardent « Utiliser »,
« Modifier » et « Supprimer ».

Voir [la fiche des templates](../02-models/11-dss-template.md).

## 4. Fiche de mémorisation

| Repère | À retenir |
|---|---|
| Bouton | `type="object"` délègue à une méthode Python; les boutons de validation ouvrent d'abord un wizard. |
| Visibilité | `groups` et `attrs` pilotent l'affichage côté interface. |
| Restrictions | La vue « readonly » ne constitue pas une règle d'enregistrement ; depuis 2.20, `write()` verrouille aussi l'état côté serveur. |
| Attributs de vue | Un `position="attributes"` **remplace** l'attribut : la dernière vue appliquée gagne. Toute règle à conserver doit être répétée dans cette vue. |
| Auto-validation | Bouton Chef demandeur uniquement, assistant de confirmation, `auto_validee_chef` posé côté serveur. |
| Stock insuffisant | Bandeau non bloquant, bouton « Scinder la demande » et onglet « Reliquats » depuis 2.28; aucune règle `attrs` ne rend le formulaire en lecture seule pour ce motif. |
| Templates | Panneau kanban à 40 % de l'onglet Articles (tableau à 60 %), masqué hors brouillon et pour un retour de matériel. |
| Enregistrement | Un bouton de formulaire enregistre le parent ; `special="1"` l'empêche. Un bouton de card kanban ne l'enregistre pas. Un panneau calculé non stocké ne se rafraîchit pas après une fenêtre. |
| Colonnes | Odoo 10 n'a pas `column_invisible` : masquage seulement par `invisible="1"`, fixe pour tous les états. |
| Source | [`views/dss_request_views.xml`](../../views/dss_request_views.xml), [`views/dss_request_display_views.xml`](../../views/dss_request_display_views.xml). |