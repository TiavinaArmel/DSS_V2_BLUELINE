# DSS — Journal de progression (double validation)

- Prompt 1 : audit commencé
- Prompt 1 : spec lue (docs/DSS_SPEC_DOUBLE_VALIDATION.md)
- Prompt 1 : lecture ciblée models/ (request, workflow, stock, notifications, assistants, service)
- Prompt 1 : lecture ciblée security/, views/, data/, report/
- Prompt 1 : rapport écrit dans docs/DSS_AUDIT.md
- Prompt 1 : audit terminé (lecture seule, aucun fichier métier modifié)
- 2.1 : groupe `group_dss_chef_magasin` (indépendant) + 2 lignes ACL + 2 ir.rule de visibilité (request + line)
- 2.2 : `stock.location.double_validation_requise` (booléen, admin seulement : vue + contrôle serveur)
- 2.2 : état `attente_validation_finale` + 8 champs de double validation sur `dss.request`
- 2.1 : PAS d'ACL assistant — aucun assistant de validation finale n'existe encore (créé à l'étape 3) ; une ligne ACL ne peut pas référencer un modèle inexistant
