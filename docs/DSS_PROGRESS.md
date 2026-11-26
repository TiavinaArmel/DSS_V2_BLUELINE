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
- 2.3 : visibilité suppléant Chef DSS via `res.users.dss_suppleance_service_ids` + 2 ir.rule ; suppléant Chef Magasin = via le groupe (documenté)
- 2.2 : état `attente_validation_finale` + 8 champs de double validation sur `dss.request`
- 2.1 : PAS d'ACL assistant — aucun assistant de validation finale n'existe encore (créé à l'étape 3) ; une ligne ACL ne peut pas référencer un modèle inexistant
