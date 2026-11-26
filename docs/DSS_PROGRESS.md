# DSS — Journal de progression (double validation)

- Prompt 1 : audit commencé
- Prompt 1 : spec lue (docs/DSS_SPEC_DOUBLE_VALIDATION.md)
- Prompt 1 : lecture ciblée models/ (request, workflow, stock, notifications, assistants, service)
- Prompt 1 : lecture ciblée security/, views/, data/, report/
- Prompt 1 : rapport écrit dans docs/DSS_AUDIT.md
- Prompt 1 : audit terminé (lecture seule, aucun fichier métier modifié)
- 2.1 : groupe `group_dss_chef_magasin` (indépendant) + 2 lignes ACL + 2 ir.rule de visibilité (request + line)
- 2.2 : `stock.location.double_validation_requise` (booléen, admin seulement : vue + contrôle serveur)
- 2.5 : `dss.service.write()` refuse le changement de `dss_chef_id` hors administrateur (même valeur autorisée) ; pas de conflit avec l'usage actuel (création inchangée)
- 2.6 : état ajouté aux 2 statusbar, aux champs de la fiche, à un filtre de recherche et à un menu/action Chef Magasin (rapport : libellé automatique)
- 2.4 : verrou `_DSS_PROTECTED_FIELDS` + `_check_protected_validation_fields()` ; `create()` ignore `double_validation_requise` hors admin
- 2.4 : soumission et validation Stock passent par `_dss_write_workflow()` (plus d'écriture directe de signature)
- 2.4 : lignes déjà verrouillées en `attente_validation_finale` par `dss_request_line._check_locked_quantity_write` (aucun changement nécessaire, vérifié par test)
- 2.3 : modèle `dss.delegation` (titulaire, suppléant, rôle, service, début, fin, actif, motif) + ACL + règles + menu
- 2.3 : fonction centrale `dss.request._dss_role_actor(role, user=None)` (rôles `chef_service` / `chef_magasin`, décision 7)
- 2.3 : visibilité suppléant Chef DSS via `dss.service.dss_suppleants_ids` (Many2many stocké) + 2 ir.rule ; suppléant Chef Magasin = via le groupe (documenté)
- 2.3 (correction) : un domaine d'ir.rule qui lit un attribut Python de `user` (ex. `user.mon_champ.ids`) n'est PAS fiable — observé : domaine évalué à `in []` alors que le champ valait `[36]`, suppléant invisible. Le domaine ne lit plus que `user.id` et traverse un Many2many stocké sur `dss.service`, traduit en SQL.
- 2.3 (correction) : `dss_suppleants_ids` resynchronisé par `dss.delegation.create/write/unlink` + tâche planifiée quotidienne « DSS - Synchro des suppléances » (expirations). `_dss_role_actor()` lit le service en `sudo()` : le refus doit être motivé, pas un AccessError de lecture.
- 2.2 : état `attente_validation_finale` + 8 champs de double validation sur `dss.request`
- 2.1 : PAS d'ACL assistant — aucun assistant de validation finale n'existe encore (créé à l'étape 3) ; une ligne ACL ne peut pas référencer un modèle inexistant

## Tests

### Faits
- Mise à jour du module : `-u dss_v2 --stop-after-init` -> code retour 0, aucune `ERROR`/`CRITICAL` dans le journal (tables, vues, règles, tâche planifiée créées).
- Vérification à comptes RÉELS (aucun superutilisateur dans les contrôles), script hors dépôt, transaction annulée : **43 contrôles, 43 réussis, 0 échec**.
  - 2.1 : groupe Chef Magasin présent, sans `implied_ids` ; 2 ACL ; 2 règles ; aucune ACL d'assistant ; visibilité limitée aux emplacements à double validation (demande + lignes) ; création/suppression refusées.
  - 2.2 : `stock.location.double_validation_requise` modifiable par l'administrateur seulement (refusé au gestionnaire de stock) ; état et 8 champs présents ; `double_validation_requise` forcée à la création ignorée.
  - 2.3 : déclaration de délégation réservée au titulaire ; tiers refusé ; magasinier jamais suppléant Chef Magasin ; suppléant actif autorisé et tracé (pour = titulaire) ; suppléant voit le service délégué ; délégation expirée -> refus + visibilité perdue.
  - 2.4 : `write({'state'})` direct refusé ; champ de validation direct refusé ; écriture métier normale permise ; quantités et en-tête verrouillés en `attente_validation_finale`.
  - 2.5 : `dss_chef_id` refusé au Chef DSS (même valeur acceptée), permis à l'administrateur ; autres champs du service permis.
  - 2.6 : état présent dans les deux barres d'état, la fiche, le filtre et le menu.

### À faire
- Suite `--test-enable` du module : BLOQUÉE dans cet environnement, hors périmètre du code. Tous les `setUp` (y compris les 7 fichiers de tests antérieurs au travail) échouent sur `IntegrityError: null value in column "purchase_warn"` (`res.partner`) / `"purchase_line_warn"` (`product.template`). Cause : dans ce registre `dss_v2` est chargé en 33/37 et exécute ses tests AVANT `purchase` (37/37) ; les colonnes NOT NULL laissées par `purchase` n'ont alors pas de champ ORM correspondant. Correctif = migration de schéma de la base de l'utilisateur, non appliqué.
- Rejouer la suite dans une base où `purchase` est chargé avant `dss_v2` (ou après réparation du schéma).
- Étapes suivantes (3+) : assistants, transitions, rapports — non commencées (mission = fondations).
