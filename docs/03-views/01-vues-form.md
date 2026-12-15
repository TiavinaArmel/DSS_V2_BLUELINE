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
| Sélectionner les numéros de série | DSS / Demandeur | `peut_choisir_series` : brouillon, demandeur, au moins une ligne sérialisée (`dss_a_des_series`) | `action_open_modifier_series` |
| Modifier N° série | DSS / Magasin | `state == valide_magasin`, hors retour matériel, `dss_a_des_series` | `action_open_modifier_series` |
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
| Articles | Depuis la simplification AM-02, l'onglet est un **tableau à pleine largeur**. Le champ `template_id` ajoute les lignes d'un template. `line_ids` devient readonly hors brouillon. Depuis 2.35, `lot_ids` utilise `many2many_tags`, avec un domaine onchange, visible si `tracking == 'serial'` et hors retour matériel. Le résumé `dss_series_resume` est affiché sous l'en-tête dès qu'une ligne sérialisée existe. Le rendu de « Rechercher plus » doit être confirmé dans le navigateur Odoo 10. |
| Colonnes du tableau des lignes | Huit colonnes visibles : Article, N° de série, Qté dispo, Qté demandée, Qté sortie, Qté installée, Qté retour, Observation. `qty_dispo_affichee` montre la valeur figée après validation Magasin; `manque_enreg` reste masqué et porte la décoration rouge. Odoo 10 n'a pas `column_invisible`. |
| Quantité demandée | Lecture seule selon `qty_demandee_readonly`. |
| Quantité sortie et installée | Les deux colonnes sont visibles dans l'onglet Articles. L'édition de `qty_sortie` reste limitée au Magasin ; `qty_installee` est en lecture seule. |
| Alerte stock | Depuis 2.34, un bandeau `<div class="alert alert-danger">` affiche `resume_alerte` quand `a_manque_stock` est vrai : une phrase par article en manque, puis un conseil unique. La liste des lignes porte `decoration-danger="manque_enreg > 0 and not stock_fige"`. Ni bouton « Scinder la demande », ni onglet « Reliquats », ni onglet « Stock à la validation ». |
| Chatter | Affiche `message_follower_ids` et `message_ids`. |
| Rejet | Depuis 2.18, un bandeau rouge conditionnel (`state = rejete`) s'affiche en haut du formulaire. La barre d'état ne peut pas représenter un rejet : ce n'est pas une étape du parcours, et Odoo exclut de la même façon son propre état `cancel`. |

Une vue héritée réservée aux groupes Chef, Magasin et Sécurité désactive `create`, `edit`, `delete` et retire le bouton Soumettre. Ces paramètres d'interface ne remplacent pas les ACL serveur.

Depuis 2.19, `view_dss_request_return_form` est une vue autonome réservée au Magasin. Ouverte par `action_initier_retour()`, elle permet l'édition contrôlée du retour sans desserrer le formulaire standard : en-tête readonly, lignes initiales limitées à `qty_retour` et `observation`, ajout de lignes supplémentaires marquées `is_retour_complement`.

## 3 bis. Double validation (version 2.23)

L'état `attente_validation_finale` est présent dans les **deux** barres d'état et dans la fiche, aux côtés de `valide_magasin`. Les champs de double validation de la demande y sont également affichés. Aucun bouton ni transition ne l'accompagne à ce stade.

## 3 ter. Champ Template (AM-02, simplification du 11/12/2026)

L'onglet Articles contient un seul champ déroulant de template. Le panneau de
cartes, le champ calculé `template_ids`, les compteurs `dss_a_un_service` et
`dss_a_des_templates`, `resume_articles` et l'assistant de suppression sont
supprimés.

| Élément | Déclaration constatée |
|---|---|
| Champ | `template_id`, Many2one `dss.template`, libellé « Template », `copy=False`, placé dans un `<group>`. Odoo 10 n'affiche le label implicite que pour un enfant direct d'un `group`. |
| Options | `options="{'no_create': True, 'no_open': True}"` : ni création ni ouverture du formulaire depuis la DSS. |
| Masquage | `attrs` invisible si `state != brouillon` ou `type_intervention = retour_materiel`. |
| Liste | Filtrée par les `ir.rule` de `dss.template` : seuls les templates du service. Un utilisateur sans service ne voit rien. |
| Action | `@api.onchange('template_id')` : ajoute les lignes du template, puis vide le champ. Voir [la fiche des templates](../02-models/11-dss-template.md). |
| Gestion | Création, modification et suppression uniquement dans le menu DSS › Templates. |

Aucun bouton de formulaire n'est ajouté : l'ajout des lignes ne dépend pas
d'un enregistrement préalable. Pour une DSS non enregistrée, l'onchange écrit
dans le cache du formulaire, car Odoo 10 refuse `write()` sur un `NewId`.

Voir [la fiche des templates](../02-models/11-dss-template.md).

## 3 quater. Assistant des numéros de série (2.35)

La vue `view_dss_serie_wizard_form` affiche, pour la ligne sérialisée choisie
(`line_a_traiter_id`), la liste des candidats (`candidat_ids`) en tableau
éditable sans création ni suppression (`create="0" delete="0"`).

| Élément | Déclaration constatée |
|---|---|
| En-tête | `reference`, `line_a_traiter_id`, `product_id` (article de la ligne à traiter), `qty_cible_label`, `serie_compteur`, `serie_etat`. |
| Champs lus par le script | `qty_cible` et `selection_rapide`, tous deux `invisible="1"`. |
| Candidats | `selected` (widget `dss_serie_check`), `lot_id`, `location_id`, `lot_state` ; `selectable` et `retenu_par` invisibles. |
| Colonnes | Une case à cocher tout à gauche ; une ligne non sélectionnable est sans case. |
| Informations | `serie_absents_info` et `serie_retires_info` affichés s'ils sont non vides ; bandeau si `aucun_disponible`. |
| Filtre | `search_lot` filtre les numéros sans perdre les cases cochées. |
| Pied | « Confirmer » masqué si `aucun_disponible` ; « Annuler ». |
| Asset | Template `assets_backend` héritant de `web.assets_backend` qui charge `dss_serie_check.js`. |

## 4. Fiche de mémorisation

| Repère | À retenir |
|---|---|
| Bouton | `type="object"` délègue à une méthode Python; les boutons de validation ouvrent d'abord un wizard. |
| Visibilité | `groups` et `attrs` pilotent l'affichage côté interface. |
| Restrictions | La vue « readonly » ne constitue pas une règle d'enregistrement ; depuis 2.20, `write()` verrouille aussi l'état côté serveur. |
| Attributs de vue | Un `position="attributes"` **remplace** l'attribut : la dernière vue appliquée gagne. Toute règle à conserver doit être répétée dans cette vue. |
| Auto-validation | Bouton Chef demandeur uniquement, assistant de confirmation, `auto_validee_chef` posé côté serveur. |
| Stock insuffisant | Depuis 2.34, bandeau `resume_alerte` après enregistrement et envoi bloqué ; l'enregistrement reste possible, mais aucune règle `attrs` ne rend le formulaire en lecture seule pour ce motif. |
| Templates | Champ déroulant `template_id` en tête de l'onglet Articles, masqué hors brouillon et pour un retour de matériel ; plus de panneau ni d'assistant. |
| Enregistrement | Un bouton de formulaire enregistre le parent ; `special="1"` l'empêche. Un onchange, lui, ne sauvegarde rien. |
| Colonnes | Odoo 10 n'a pas `column_invisible` : masquage seulement par `invisible="1"`, fixe pour tous les états. |
| Source | [`views/dss_request_views.xml`](../../views/dss_request_views.xml), [`views/dss_request_display_views.xml`](../../views/dss_request_display_views.xml). |