# Extension workflow de `dss.request`

## 1. Actions et transitions

| Méthode | État contrôlé | État affecté | Effets constatés |
|---|---|---|---|
| `action_soumettre` | Aucun contrôle d'état explicite | `valide_chef`, ou `valide_magasin` pour le Chef demandeur | Valide les champs requis et les lignes, rattache le service d'un brouillon hérité (`_dss_service_for_user()`), renseigne demandeur/date, poste un message et prépare une notification. Si `can_auto_valider_chef` est vrai, enchaîne `_dss_valider_par_chef_demandeur()` : signature Chef, date, `auto_validee_chef` et courriel `chef_auto_validation` vers le groupe Magasin. |
| `action_valider_chef` | Exige `valide_chef` et l'utilisateur doit être le Chef DSS configuré sur le service (ou son suppléant actif), sans délégation active dont il est le titulaire ; filet : si `can_auto_valider_chef` est vrai, bascule directement sur `_dss_valider_par_chef_demandeur()` | `valide_magasin` | Enregistre signataire/date Chef, poste un message et prépare une notification. Le filet termine une demande du Chef restée bloquée en `valide_chef` avant les contrôles de séparation des tâches. |
| `action_valider_magasin` | Exige `valide_magasin` et le groupe Magasin | `approuve`, ou `attente_retour` pour un Basculement | Autres types : routeur stock inchangé. Basculement : remet le retour anticipé à zéro, crée uniquement la sortie et génère le BL initial sans notification de clôture immédiate. Depuis 2.33, contrôle les numéros de série avant le figeage puis après la préparation des quantités (voir § 2 quinquies). |
| `action_initier_retour` | Basculement à `attente_retour` ou `saisie_retour`, groupe Magasin | `saisie_retour` à la première initiation | Ouvre la vue dédiée; un nouvel appel rouvre la saisie sans transition ni message supplémentaire. |
| `action_confirmer_retour` | Basculement à `saisie_retour`, groupe Magasin | `retour_effectue` | Exige un retour positif, plafonne les lignes initiales à `qty_sortie`, autorise les suppléments sans plafond, crée le picking entrant et enregistre son lien, l'acteur et la date. |
| `action_cloturer_basculement` | Basculement à `retour_effectue`, groupe Magasin et picking `done` | `cloture` | Clôture sans wizard du demandeur ou du Chef, puis réutilise la notification de clôture. |
| `action_rejeter` | Chef DSS assigné à l'étape Chef, groupe Magasin aux étapes Stock et Attente validation finale; autres états refusés | `rejete`, ou `brouillon` pour un rejet final | Contrôle l'acteur côté serveur, conserve l'état précédent pour le routage, poste le motif et prépare une notification. À `attente_validation_finale`, remet `double_validation_requise` à zéro, revient directement en `brouillon` et alerte le Chef DSS. |
| `action_confirmer` du wizard de clôture | Demandeur signataire ou Chef DSS en mode exceptionnel; état `approuve` obligatoire | `cloture` | Contrôle l'acteur et l'état; pour les sorties seules, valide les quantités, crée le picking entrant des retours et journalise/notifie la clôture. |
| `action_renvoyer_demandeur` | Exige l'état `rejete` et l'acteur reconnu par `_dss_role_actor("chef_service", check_separation=False)` : Chef assigné ou suppléant actif, titulaire en délégation refusé (2.27) | `brouillon` | Réinitialise écart, motif de rejet, signatures des étapes précédentes et `validation_chef_pour_id`, poste le nom du demandeur (et le titulaire remplacé en suppléance) et prépare un courriel de renvoi. |
| `action_auto_valider_chef` | Exige `brouillon`, au moins une ligne, et (hors superutilisateur) utilisateur = demandeur = Chef du service, groupe Chef, hors délégation active (2.27) | `valide_magasin` | Chemin d'auto-validation (assistant) : contrôles d'identité puis `_dss_valider_par_chef_demandeur()`. |
| `_dss_valider_par_chef_demandeur` | Appelée après contrôle d'identité par l'assistant, la soumission du Chef ou le filet de `action_valider_chef` | `valide_magasin` | Transition unique d'auto-validation : renseigne `signataire_chef_id`, `date_validation_chef`, `auto_validee_chef`, poste le message « a créé et validé sa propre demande » et émet le courriel `chef_auto_validation` vers le groupe Magasin. |

Les actions métier et leur ordre réel sont implémentés dans [`dss_request_workflow.py`](../../models/dss_request_workflow.py). Les contrôles d'accès visuels et les contrôles serveur ne sont pas équivalents.

## 2 bis. Règle de validation des quantités

La méthode `_prepare_quantities_before_stock_validation()` applique la règle suivante avant de générer les mouvements :

- si `is_qty_modified` vaut `False`, `qty_sortie` reçoit `qty_demandee` et `qty_retour` reçoit `0.0` ;
- si `is_qty_modified` vaut `True`, les valeurs confirmées par le wizard sont conservées ;
- `has_ecart` vaut vrai si `qty_sortie + qty_retour` diffère de `qty_demandee` avec `float_compare(..., precision_digits=2)`.

`_dss_plafonner_avant_validation()` intervient dans la même méthode, après la reprise des quantités et **avant** le calcul de `has_ecart` : chaque `qty_sortie` est ramenée au stock disponible par `_dss_plafonner_sorties()`, ce qui laisse l'écart correctement calculé. Aucun refus lié au stock : la sortie réduite reste valide. Le détail est dans [la génération des mouvements](04-dss-request-stock.md).

À la clôture des interventions `nouvelle_installation` et `installation_interne`, une seule quantité est saisie par ligne. Le wizard impose `qty_installee + qty_retour = qty_sortie`; `has_ecart` y compare ce total à `qty_demandee`. Le retour positif est transféré à l'emplacement source.

## 2. Validations de soumission

| Donnée contrôlée | Règle dans `action_soumettre()` |
|---|---|
| `bci` | Doit être renseigné. |
| `partner_id` | Doit être renseigné. |
| `lieu_intervention` | Doit être renseigné. |
| `date_intervention` | Doit être renseignée. |
| `type_intervention` | Doit être renseigné. |
| `location_id` | Doit être renseigné. |
| `location_dest_id` | Requis si `type_intervention == 'appro_distant'`. |
| `line_ids` | Au moins une ligne est requise. |
| `demandeur_id` / `service_demandeur_id` | Le propriétaire doit être renseigné et figurer dans les demandeurs autorisés du service, **ou** être le Chef DSS du service ; un service vide est d'abord résolu par `_dss_service_for_user()`. Le Chef DSS doit être actif et appartenir au groupe DSS / Chef. Seul le propriétaire ou le superuser peut soumettre. |

Chaque échec lève `ValidationError` avant l'enregistrement de la soumission. Le code ne vérifie pas explicitement que l'état initial est `brouillon`.

## 2 ter. Écritures internes et périmètre des fondations (version 2.23)

Les écritures légitimes du workflow passent par `_dss_write_workflow()` : la soumission et la validation Stock n'écrivent plus directement les champs de signature.

Aucune logique de flux n'a été ajoutée à cette étape : ni bouton, ni transition, ni assistant de validation finale. L'état `attente_validation_finale` et les champs associés sont décrits dans [la fiche `dss.request`](01-dss-request.md).

## 2 quater. Blocage de l'envoi (version 2.34)

Une quantité supérieure au stock s'enregistre, mais l'envoi est refusé. La scission et le reliquat sont supprimés.

| Étape | Contenu |
|---|---|
| Contrôles existants | `action_soumettre()` vérifie d'abord les champs obligatoires et la présence d'au moins une ligne. |
| Contrôle de stock | `_dss_controles_avant_envoi()` appelle `_dss_lignes_en_manque()` : le stock est relu **au moment du clic** par `_dss_qty_disponible_ligne()`, pour chaque ligne qui consomme du stock. Un manque strictement positif lève une `ValidationError`. |
| Message | Il vient de `_dss_message_manque()` : une phrase par article, puis un conseil unique au singulier ou au pluriel. C'est le texte exact du bandeau, donc aucun écart entre l'alerte visuelle et le refus. |
| Effets | La demande reste en `brouillon` ; aucune signature, aucun courriel de soumission, aucune écriture métier. |
| Après correction | La quantité corrigée puis enregistrée remet `manque_enreg` à zéro, vide `resume_alerte` et remet `a_manque_stock` à faux ; l'envoi passe par le chemin normal. |
| Validation Magasin | La validation Stock ne refuse plus rien pour cause de stock : elle plafonne `qty_sortie` au disponible (voir [le stock](04-dss-request-stock.md)). |

## 2 quinquies. Numéros de série (version 2.33)

`action_valider_magasin()` appelle `_dss_verifier_series_avant_validation()`
avant `_dss_figer_stock_validation_magasin()`, puis de nouveau avec
`verifier_sortie=True` après `_prepare_quantities_before_stock_validation()`.
`action_valider_validation_finale()` refait ce contrôle avant le mouvement.
Le refus, le message affiché et la ligne rouge d'un numéro indisponible sont
produits par les mêmes contrôles que pour un article ordinaire. Voir
[le guide AM-03](../04-workflow/fonctionnement_am03_numeros_de_serie.md).

## 3. Traçabilité

| Champ | Renseigné par | Moment |
|---|---|---|
| `signataire_demandeur_id` | `action_soumettre()` | Utilisateur courant à la soumission. |
| `date_soumission` | `action_soumettre()` | `fields.Datetime.now()`. |
| `signataire_chef_id` / `date_validation_chef` | `action_valider_chef()`, `_dss_valider_par_chef_demandeur()` | Validation Chef, y compris auto-validation. |
| `validation_chef_pour_id` | `action_valider_chef()` | Titulaire remplacé lorsque le suppléant valide (2.27) ; remis à zéro par le renvoi. |
| `auto_validee_chef` | `_dss_valider_par_chef_demandeur()` | Vrai lorsque le Chef a validé sa propre demande (2.27), par l'assistant ou par `Soumettre`. |
| `signataire_magasin_id` / `date_validation_magasin` | `action_valider_magasin()` | Avant la génération des mouvements. |
| `picking_retour_id` | `action_confirmer_retour()` | Lien du transfert entrant Basculement; `picking_id` reste celui de la sortie initiale. |
| `signataire_retour_id` / `date_confirmation_retour` | `action_confirmer_retour()` | Identité et horodatage utilisés dans la signature du bon de retour. |

Les actions de validation contrôlent l'état attendu et leur acteur côté serveur. Les actions du retour Basculement revérifient systématiquement le type, l'état et le groupe Magasin : les conditions `groups` et `attrs` des vues ne constituent qu'une protection d'interface.

## 4. Actions d'ouverture des wizards

| Méthode | Modèle modal référencé |
|---|---|
| `action_open_wizard_rejeter` | `dss.rejet.wizard` |
| `action_open_modifier_qte_sortie` | `dss.qty.sortie.wizard` |
| `action_open_wizard_cloture` | `dss.cloture.wizard` |
| `action_open_wizard_cloture_exception` | `dss.cloture.wizard` |
| `action_open_wizard_chef` | `dss.validation.chef.wizard` |
| `action_open_wizard_stock` | `dss.validation.stock.wizard` |
| `action_open_wizard_auto_validation` | `dss.auto_validation.wizard` (2.27) |

Toutes les méthodes ci-dessus pointent vers un modèle réellement déclaré dans le module.

Une septième méthode, `action_open_wizard_approuver()`, référençait `dss.validation.approuver.wizard` : ce modèle n'a jamais été écrit, aucun bouton ne l'appelait, et l'appeler aurait produit une erreur serveur « Model not found ». Elle a été **supprimée en version `2.17`**. Un test de garde-fou vérifie son absence.

## 5. Fiche de mémorisation

| Repère | À retenir |
|---|---|
| Transitions | Chef puis Stock; l'approbation suit la réussite du routeur de mouvements. |
| Rejet | Le wizard exige un motif; `action_rejeter()` contrôle l'état et le groupe via `_check_rejet_access()`. Depuis 2.26, un rejet à `attente_validation_finale` renvoie directement en `brouillon` (motif conservé, indicateur remis à zéro, alerte au Chef DSS) et le titulaire d'une délégation active est refusé. |
| Renvoi | Depuis 2.27, acteur contrôlé par `_dss_role_actor("chef_service")` (Chef assigné ou suppléant actif, titulaire délégué refusé) et état `rejete` vérifié ; le renvoi n'applique pas la séparation des tâches. Depuis 2.20, le renvoi remet aussi à zéro `has_ecart`, `is_qty_modified`, `motif_rejet`, `signataire_chef_id`, `date_validation_chef`, `signataire_magasin_id` et `date_validation_magasin` : la demande corrigée repart d'un circuit vierge. |
| Stock insuffisant | Depuis 2.34, `action_soumettre()` refuse l'envoi par `_dss_controles_avant_envoi()` tant qu'une ligne manque de stock, en relisant le stock au clic ; la validation Stock plafonne la sortie au disponible, sans refus ni reliquat. |
| Source | [`models/dss_request_workflow.py`](../../models/dss_request_workflow.py). |