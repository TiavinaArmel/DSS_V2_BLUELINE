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
| `action_scinder` | Exige `brouillon`, `valide_chef` ou `valide_magasin`; refuse `retour_materiel`; acteur = demandeur, groupe Chef ou groupe Magasin (hors superutilisateur) | `valide_chef` pour le reliquat; pour l'origine : `valide_chef` si elle était en `brouillon` (soumission normale), sinon inchangé | Depuis 2.29 : relit le stock en direct au clic, crée le reliquat en Validation Chef (`dss_origine_id`, `is_reliquat`), ramène ou déplace les lignes d'origine au disponible réel, avance l'origine par le chemin normal, envoie le courriel de soumission du reliquat, trace les deux chats et ouvre la nouvelle DSS. Depuis 2.33, une ligne à numéro de série indisponible part en entier dans le reliquat avec `lot_id` vidé. |

Les actions métier et leur ordre réel sont implémentés dans [`dss_request_workflow.py`](../../models/dss_request_workflow.py). Les contrôles d'accès visuels et les contrôles serveur ne sont pas équivalents.

## 2 bis. Règle de validation des quantités

La méthode `_prepare_quantities_before_stock_validation()` applique la règle suivante avant de générer les mouvements :

- si `is_qty_modified` vaut `False`, `qty_sortie` reçoit `qty_demandee` et `qty_retour` reçoit `0.0` ;
- si `is_qty_modified` vaut `True`, les valeurs confirmées par le wizard sont conservées ;
- `has_ecart` vaut vrai si `qty_sortie + qty_retour` diffère de `qty_demandee` avec `float_compare(..., precision_digits=2)`.

Depuis 2.28, `_dss_check_stock_suffisant()` intervient dans la même méthode, après la reprise des quantités et **avant** le calcul de `has_ecart` : un reliquat dont `stock_suffisant` est faux est refusé (`Stock insuffisant : en attente de réapprovisionnement.`) ; une demande ordinaire voit ses `qty_sortie` plafonnées au disponible par `_dss_plafonner_sorties()`, ce qui laisse l'écart correctement calculé. Le détail est dans [la génération des mouvements](04-dss-request-stock.md).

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

## 2 quater. Scission de la demande (versions 2.28 et 2.29)

`action_scinder()` reporte la quantité manquante sur une nouvelle DSS, sans jamais bloquer l'utilisateur.

| Étape | Contenu |
|---|---|
| Contrôles | Type différent de `retour_materiel`; état `brouillon`, `valide_chef` ou `valide_magasin`; acteur demandeur, Chef DSS ou Magasin (le superutilisateur reste libre). |
| Stock relu | La disponibilité est relue **au moment du clic** par `_dss_qty_disponible()` en `sudo()`, ligne par ligne : `a_scinder` n'est qu'un signal d'affichage. `reste = qty_demandee - disponible`, `servie = disponible`. |
| Ligne partiellement servie | `qty_demandee_origine` reçoit la quantité demandée initiale, puis `qty_demandee` est ramenée à `servie`; la nouvelle DSS reçoit une ligne de `reste` avec la même `qty_demandee_origine`. |
| Ligne non servie | Disponible nul : la ligne est supprimée de la demande d'origine (`unlink()`), la nouvelle DSS en reprend la ligne entière. |
| Refus | Aucune quantité manquante, ou **toutes** les lignes au disponible nul (la DSS d'origine serait vide) : `ValidationError`, aucune écriture, rien n'est créé. |
| Nouvelle DSS | Mêmes informations d'en-tête, `dss_origine_id`, `is_reliquat = True`, état `valide_chef` (Validation Chef) avec `signataire_demandeur_id` et `date_soumission` renseignés : le circuit reprend après la soumission. La validation Magasin reste refusée tant que `stock_suffisant` est faux. Le BCI est dérivé de l'original (`_dss_prochain_bci_reliquat()`, suffixes `-R1`, `-R2`…) pour rester unique. |
| Demande d'origine | Écritures en `sudo()` avec le contexte `dss_alerte_stock_refresh` (un seul rafraîchissement final). Un brouillon est ensuite soumis par `action_soumettre()` dans l'environnement du demandeur (`sudo(demandeur)` : droits techniques, signature et trace à son nom) ; `valide_chef` et `valide_magasin` sont conservés tels quels : aucune validation, dont la validation finale réservée au Chef Magasin (AM-06), n'est contournée. Un échec de soumission (champ obligatoire manquant, service sans Chef…) n'annule pas la scission : il est isolé par un savepoint, expliqué dans le chatter et la demande reste en brouillon. |
| Notification | Le reliquat n'étant pas créé par `action_soumettre()`, `_dss_notify_submission()` est appelé explicitement sur la nouvelle DSS : le Chef DSS reçoit le courriel de soumission, sans seconde transition d'état (la notification n'écrit que la file de courriels et `dss.notification.log`). |
| Traces | Message dans le chatter de l'origine (« Cette DSS a été scindée faute de stock suffisant. Articles scindés : article, demandé X, servi Y, reste Z. Reste dans la DSS [lien]. ») et message symétrique dans le reliquat avec lien vers l'origine (`data-oe-model` / `data-oe-id`). Retour : action `ir.actions.act_window` ouvrant la nouvelle DSS en édition. |
| Réserve de l'origine | Depuis 2.30, `_dss_qty_disponible()` déduit ce que la DSS d'origine doit encore sortir : le reliquat affiche comme manquant le reste qui lui a été transféré (`manque_enreg` = reste) et sa validation Stock attend un stock qui couvre l'origine et lui. |
| Rafraîchissement | Après toutes les écritures, `_rafraichir_alerte_stock()` est relancé sur les deux DSS : `a_scinder`, `manque_enreg`, `alerte_enreg` et `resume_alerte` reflètent l'état réel. |

Le demandeur et le service du reliquat restent ceux de la demande d'origine : `create()` est appelé en `sudo()` avec le contexte `dss_user_id`, sans ouvrir la modification du demandeur à un non-administrateur.

## 2 quinquies. Numéros de série (version 2.33)

`action_valider_magasin()` appelle `_dss_verifier_series_avant_validation()`
avant `_dss_figer_stock_validation_magasin()`, puis de nouveau avec
`verifier_sortie=True` après `_prepare_quantities_before_stock_validation()`.
`action_valider_validation_finale()` refait ce contrôle avant le mouvement.
`action_scinder()` relit un numéro avec `_dss_qty_disponible_lot()` : une ligne
dont le numéro n'est plus libre part en entier dans le reliquat avec
`lot_id = False`, et le message de l'origine cite le numéro retiré. Voir
[le guide AM-03](../04-workflow/fonctionnement_am03_numeros_de_serie.md).

## 3. Traçabilité

| Champ | Renseigné par | Moment |
|---|---|---|
| `signataire_demandeur_id` | `action_soumettre()` | Utilisateur courant à la soumission. |
| `date_soumission` | `action_soumettre()` | `fields.Datetime.now()`. |
| `signataire_demandeur_id` / `date_soumission` du reliquat | `action_scinder()` | Renseignés à la création, puisque le reliquat naît directement en `valide_chef`. |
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
| Scission | Depuis 2.29, `action_scinder()` relit le stock, crée le reliquat en `valide_chef`, notifie le Chef DSS et rafraîchit les deux fiches; le contrôle du stock (`_dss_check_stock_suffisant()`) intervient à la validation Stock, avant le calcul de l'écart. |
| Source | [`models/dss_request_workflow.py`](../../models/dss_request_workflow.py). |