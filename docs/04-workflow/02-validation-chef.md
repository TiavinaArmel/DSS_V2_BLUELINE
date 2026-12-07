# Validation Chef

## 1. Acteur

Le bouton « Valider Chef » porte directement l'attribut `groups="dss_v2.group_dss_chef"` dans le `<header>`; il est également conditionné par l'état `valide_chef`.

## 2. Action

Le bouton appelle `action_open_wizard_chef()`, qui ouvre `dss.validation.chef.wizard`. Le bouton de confirmation du wizard délègue à `dss.request.action_valider_chef()`.

## 3. Précondition

| Contrôle | Résultat si non respecté |
|---|---|
| `state == valide_chef` | `ValidationError` indique que la demande doit être en Validation Chef. |
| Utilisateur = Chef du service de la demande | `AccessError` sinon. |
| Utilisateur ≠ demandeur de la demande | `AccessError` depuis la version `2.14` : un Chef qui serait aussi le demandeur ne peut pas valider sa propre demande (séparation des tâches). |
| Pas de délégation active dont l'utilisateur est le titulaire | `AccessError` depuis la version `2.26` : « Vous avez délégué vos tâches à [suppléant] pendant cette période. Seul votre suppléant peut valider cette demande. » |

La méthode vérifie l'état, l'identité du Chef du service et l'absence d'auto-validation. Depuis 2.26, `_dss_check_titulaire_delegue()` est appelé avant `_dss_role_actor("chef_service")` : le Chef qui a déclaré une délégation active ne valide plus lui-même. Le suppléant actif reste autorisé, puisqu'il n'est pas le titulaire de la délégation. La restriction du bouton dans la vue est une condition d'interface qui ne remplace pas ces contrôles.

## 4. Effets

| Donnée | Effet |
|---|---|
| `state` | Passe à `valide_magasin`. |
| `signataire_chef_id` | Prend l'utilisateur courant (le suppléant s'il agit en délégation). |
| `validation_chef_pour_id` | Depuis 2.27, prend le titulaire remplacé lorsque le suppléant agit, sinon reste vide. |
| `date_validation_chef` | Prend l'heure courante Odoo. |
| Chatter | Note interne (`subtype="mail.mt_note"`) : `<b>{utilisateur}</b> a validé la demande en tant que <b>Responsable Chef</b>.` Le nom est échappé par `html_escape()`; en suppléance, le message ajoute `(à la place de <b>{titulaire}</b>)`. |
| Notification | Prépare `chef_validation` vers les utilisateurs actifs du groupe Magasin et le demandeur. |

## 4 bis. Auto-validation du Chef demandeur (2.27)

Lorsque le Chef du service est lui-même le demandeur, l'étape Chef serait impossible : `_dss_role_actor("chef_service")` refuse la validation de sa propre demande. Un chemin explicite et tracé est donc proposé, sans assouplir la fonction centrale.

| Élément | Comportement |
|---|---|
| Bouton | « Valider ma propre demande », groupe DSS / Chef, visible seulement si `state == brouillon` et `can_auto_valider_chef` est vrai. Ce champ calculé exige : utilisateur = demandeur, utilisateur = `service_demandeur_id.dss_chef_id`, Chef actif du groupe Chef, aucune délégation active dont il est le titulaire. |
| Assistant | `dss.auto_validation.wizard` : confirmation seule, sans logique métier. `action_confirmer()` appelle `dss.request.action_auto_valider_chef()`. |
| Soumission | Le bouton « Soumettre » est masqué lorsque `can_auto_valider_chef` est vrai. Si l'action est appelée autrement (RPC, import), le serveur enchaîne lui-même la transition : message de soumission, puis `_dss_valider_par_chef_demandeur()`. Un Chef ne peut donc plus être bloqué en `valide_chef` par son propre clic. |
| Demande héritée | Un brouillon du Chef créé sans service (avant la résolution par `dss_chef_id`) est rattaché à son service à la soumission via `_dss_service_for_user()`, puis auto-validé ; si aucun service n'est trouvé, le message d'erreur habituel est conservé. |
| Filet de sécurité | Une demande du Chef déjà bloquée en `valide_chef` est terminée par `action_valider_chef()`, qui bascule sur `_dss_valider_par_chef_demandeur()` au lieu de lever l'`AccessError` de séparation des tâches. La trace (`auto_validee_chef`, signature, date, chatter, notification) est identique. |
| Contrôles serveur | État `brouillon`, au moins une ligne, et (hors superutilisateur) utilisateur = Chef du service = demandeur, membre du groupe Chef, `_dss_check_titulaire_delegue()` respecté. Toute autre identité lève `AccessError`. |
| Transition | `valide_magasin` directement, sans passer par `valide_chef`. |
| Traces | `signataire_chef_id` = utilisateur courant, `date_validation_chef` = horodatage, `auto_validee_chef = True`. |
| Chatter | « <b>{Chef}</b> a créé et validé sa propre demande (auto-validation) : elle passe directement à l'étape <b>Validation Stock</b>. » |
| Notification | `_dss_notify_auto_validation()` : courriel dédié `chef_auto_validation` vers le groupe Magasin. Le texte précise que le Chef a créé la DSS et auto-soumis sa validation, et que la demande attend la validation et vérification du Magasin. Le demandeur n'est pas destinataire de ce courriel : il est l'auteur de l'action et la trace reste dans le chatter. |

Le contournement de la séparation des tâches est structurel : les trois entrées (`action_auto_valider_chef()`, `action_soumettre()`, filet de `action_valider_chef()`) revérifient l'identité avant d'appeler `_dss_valider_par_chef_demandeur()`, qui ne passe pas par `_dss_role_actor()`. `_dss_role_actor()` continue de refuser toute autre auto-validation.

## 5. Fiche de mémorisation

| Repère | À retenir |
|---|---|
| Confirmation | Le wizard ne porte pas la logique de transition. |
| État cible | `valide_magasin`. |
| Auto-validation | Assistant dédié, Chef demandeur uniquement, `auto_validee_chef` et mail dédié `chef_auto_validation` au Magasin. |
| Source | [`dss_request_workflow.py`](../../models/dss_request_workflow.py), [`dss_validation_wizard.py`](../../models/dss_validation_wizard.py). |