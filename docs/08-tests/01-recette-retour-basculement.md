# Recette du retour Basculement — version 2.19

## 1. Préparation obligatoire

Ne pas exécuter les tests transactionnels sur la production. Créer une copie de base, par exemple `DSS_V2_TEST`, puis lancer depuis le serveur Odoo :

```powershell
cd "C:\Program Files (x86)\Odoo 10.0\server"
.\odoo-bin.exe -c C:\ODOO_10_DEV\odoo.conf -d DSS_V2_TEST --logfile= -u dss_v2 --test-enable --stop-after-init
```

Vérifier dans le journal la présence de `test_dss_basculement_retour`, `test_dss_security` et `test_dss_no_parallel_circuit`, puis l'absence de `FAIL` et `ERROR`.

Préparer un utilisateur de chaque rôle : Demandeur, Chef et Magasin. Le Magasin doit aussi disposer des droits Stock nécessaires à la sortie existante. Utiliser un article avec **10 unités** disponibles dans l'emplacement source et un second article pour le complément.

## 2. Scénario nominal

| Étape | Action | Résultat attendu |
|---|---|---|
| 1 | Créer une DSS **Basculement client**, une ligne de 10 articles, la soumettre puis la valider en tant que Chef | État `Validation Stock` |
| 2 | Ouvrir **Modifier Qte** | `Quantité retour` est masquée pour le Basculement ; les autres types conservent leur affichage |
| 3 | Valider Stock | Une seule sortie `outgoing` terminée, état **En attente de retour**, `picking_id` conservé, aucun retour entrant à cette étape |
| 4 | Consulter le chatter | Un message de sortie initiale et le `Bon_Livraison_<DSS>.pdf` sont présents ; aucun courriel n'invite déjà le demandeur à clôturer |
| 5 | Cliquer **Initier retour** en tant que Magasin | État **Saisie du retour**, ouverture de la vue dédiée, en-tête readonly |
| 6 | Examiner les lignes initiales | Article, quantités demandée/sortie/installée et motif verrouillés ; seuls `Qte Retour` et `Observation` sont modifiables |
| 7 | Ajouter un article supplémentaire | L'ajout est possible uniquement pour le Magasin ; `is_retour_complement` est vrai et les autres quantités sont forcées à zéro |
| 8 | Saisir retour 3 sur la ligne initiale et retour 25 sur le complément, avec observations | Le complément au-delà de la sortie initiale est accepté, car il n'a pas de plafond |
| 9 | Cliquer **Confirmer retour** | État **Retour effectué**, un seul picking entrant `incoming` terminé, deux mouvements de 3 et 25, destination = emplacement source DSS |
| 10 | Vérifier la traçabilité | `picking_id` désigne toujours la sortie ; `picking_retour_id` désigne l'entrée ; signataire et date/heure du retour sont enregistrés |
| 11 | Cliquer **Bon de retour** | Un PDF distinct présente **SORTIE INITIALE**, **RETOUR DE MATÉRIEL**, le complément, les observations et la zone de signature avec acteur/date |
| 12 | Vérifier les pièces jointes | Le `Bon_Livraison_<DSS>.pdf` initial est toujours présent et n'a pas été remplacé ; le `Bon_Retour_<DSS>.pdf` est distinct |
| 13 | Cliquer **Clôturer** en tant que Magasin | État **Clôturé**, fiche et lignes entièrement verrouillées ; le bon de retour reste imprimable |

## 3. Scénarios de refus

| Scénario | Résultat attendu |
|---|---|
| Confirmer avec toutes les quantités retour à zéro | `ValidationError`, aucun picking créé |
| Retourner 11 sur une ligne initiale sortie à 10 | `ValidationError`, aucun picking créé |
| Cliquer deux fois sur Confirmer retour | La seconde confirmation est refusée, aucun doublon de picking |
| Initier, confirmer ou clôturer en tant que Demandeur sans groupe Magasin | `AccessError` |
| Initier, confirmer ou clôturer en tant que Chef sans groupe Magasin | `AccessError` |
| Modifier `qty_sortie` ou `product_id` d'une ligne initiale pendant le retour | `AccessError`, y compris par RPC |
| Modifier `partner_id`, `location_id` ou `type_intervention` par RPC pendant le retour | `AccessError` : la fiche principale est readonly côté serveur aussi |
| Modifier `is_retour_complement` par RPC | `AccessError` ; à la création hors retour, le drapeau est forcé à `False` |
| Ajouter une ligne avant initiation ou après confirmation/clôture | Refus côté serveur |
| Ouvrir directement le rapport combiné avant confirmation ou avec un rôle non Magasin | Refus dans le modèle de rendu, pas seulement masquage du bouton |

## 4. Non-régression obligatoire

1. **Ancien Basculement `approuve`** : le wizard de clôture du demandeur reste disponible ; aucun mouvement historique n'est modifié.
2. **Ancien Basculement `cloture`** : la fiche reste consultable, sans nouveau retour ni migration de picking.
3. **Dépannage** : son retour reste géré à la clôture par complément de quantités, sans passer par les nouveaux états.
4. **Nouvelle installation / installation interne** : le parcours `approuve` et la clôture existante restent inchangés.
5. **Approvisionnement distant** : le transfert et le retour interne de clôture restent inchangés.
6. **Retour de matériel** : l'entrée à la validation Stock et sa clôture de confirmation restent inchangées.

## 5. Points visuels à contrôler sur le PDF

- logo, DSS et BCI lisibles ;
- accents corrects ;
- lignes supplémentaires absentes de la section sortie mais présentes dans la section retour ;
- distinction visuelle des deux sections ;
- nom du confirmateur et date/heure exacts ;
- zone de signature non coupée entre deux pages ;
- format A5 paysage identique au bon de livraison.

## 6. Statut des vérifications

La compilation Python, le XML, les expressions `attrs` et la résolution des XPath QWeb ont été contrôlés statiquement. Les tests Odoo et le rendu PDF doivent être confirmés sur la base de recette : ne pas les considérer comme exécutés tant que leur journal et le PDF n'ont pas été vérifiés.
