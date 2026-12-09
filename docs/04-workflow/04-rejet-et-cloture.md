# Rejet, renvoi et clôture

## 1. Rejet

Les boutons « Rejeter » apparaissent au Chef à l'état `valide_chef` et au Magasin à l'état `valide_magasin`. Ils ouvrent `dss.rejet.wizard`.

| Étape | Comportement |
|---|---|
| Saisie | Le champ `motif` du wizard est requis. |
| Confirmation | Copie `motif` vers `dss.request.motif_rejet`, puis appelle `action_rejeter()`. |
| Transition | `state` devient `rejete`; une note interne (`subtype="mail.mt_note"`) est ajoutée au chatter : `<b>{utilisateur}</b> a rejeté la demande.<br/><b>Motif :</b> {motif}`, ou sans motif `<b>{utilisateur}</b> a rejeté la demande.` |
| Notification | Le destinataire et la clé dépendent de l'état précédent. |

Le motif de rejet provient d'une saisie libre : il passe par `html_escape()` avant l'injection HTML, puis ses retours à la ligne sont convertis en `<br/>`. Le nom de l'utilisateur est échappé de la même manière. Sans ce traitement, un motif contenant `<`, `>` ou `&` cassait l'affichage du message.

`action_rejeter()` appelle `_check_rejet_access()` : seuls le Chef assigné à l'étape Chef et le groupe Magasin aux étapes Stock et Attente validation finale peuvent rejeter. Les autres états sont refusés côté serveur. Un titulaire de délégation active est refusé à l'étape Chef (voir § 2 bis).

## 1 bis. Rejet final d'une demande à double validation (2.26)

Lorsque la demande est à l'état `attente_validation_finale` et que `double_validation_requise` est actif, un rejet du magasinier termine le circuit : la demande ne passe pas par `rejete`.

| Étape | Comportement |
|---|---|
| Contrôle | `_check_rejet_access()` exige l'état `attente_validation_finale`, l'indicateur actif et le groupe DSS / Magasin. |
| Indicateur | `double_validation_requise` est remis à zéro via `_dss_write_workflow()` (champ protégé, écriture directe impossible). |
| Transition | `state` devient directement `brouillon` : le Chef Magasin n'a plus de validation finale à effectuer. |
| Motif | `motif_rejet` est conservé et repris dans le chatter. |
| Chatter | Note de rejet habituelle, puis un message précisant que la demande est remise en brouillon et que la validation finale n'est plus requise. |
| Courriel | `final_validation_rejection` au demandeur, avec le motif. |
| Alerte | `final_validation_rejection_alert` au Chef DSS du service, purement informative (aucune action attendue). |

Hors double validation, le rejet conserve exactement son comportement antérieur : passage à `rejete`, puis renvoi éventuel au brouillon par un Chef.

Le rejet final efface le figeage du stock : la date est retirée et les alertes sont recalculées sur le stock actuel. Un rejet depuis `valide_magasin` n'a rien à effacer, car le figeage n'a pas encore eu lieu. Voir [le figeage du stock](05-stock-fige-validation-magasin.md).

## 2. Renvoi au demandeur (2.27)

Le renvoi est affiché au Chef quand l'état vaut `rejete`. Le contrôle serveur ne se limite plus à l'appartenance au groupe Chef : `action_renvoyer_demandeur()` appelle `_dss_check_titulaire_delegue()` puis `_dss_role_actor("chef_service", check_separation=False)`.

| Cas | Résultat |
|---|---|
| Chef assigné au service de la demande | Autorisé. |
| Chef d'un autre service | `AccessError` : la fonction centrale ne le reconnaît pas comme acteur de l'étape. |
| Suppléant d'une délégation active | Autorisé ; le chatter précise « (renvoi effectué à la place de [titulaire], absent) ». |
| Titulaire d'une délégation active | `AccessError` : il a délégué ses tâches pendant la période. |
| État différent de `rejete` | `ValidationError`. |

Le paramètre `check_separation=False` est propre au renvoi : il neutralise les contrôles « personne ne valide sa propre demande » et « une même personne ne valide pas deux étapes », qui bloqueraient à tort un Chef ayant déjà signé une étape de la même demande. Un renvoi n'est pas une validation ; l'identité de l'acteur reste vérifiée.

L'état passe à `brouillon`, le chatter est mis à jour et une notification `return_to_requester` est préparée à l'adresse du signataire ou, à défaut, du créateur. Un Chef non assigné ne peut donc plus renvoyer une demande rejetée d'un autre service.

Depuis 2.20, le renvoi réinitialise les traces de l'essai précédent : `has_ecart`, `is_qty_modified`, `motif_rejet`, `signataire_chef_id`, `date_validation_chef`, `signataire_magasin_id` et `date_validation_magasin` ; depuis 2.27, `validation_chef_pour_id` est remis à zéro de la même façon. La demande corrigée repart ainsi d'un circuit vierge, sans écart ni signature hérités. Le motif du rejet est mémorisé avant la remise à zéro et transmis explicitement à `_dss_notify_return_to_requester()` : il reste donc lisible dans le courriel de renvoi, alors que le champ de la demande est vide.

L'écriture de ces remises à zéro passe par `_dss_write_workflow()` : la demande est encore `rejete`, donc le verrou d'état de `write()` refuserait une écriture directe.

## 3. Clôture

Le demandeur d'origine ouvre `dss.cloture.wizard` à l'état `approuve` pour une clôture normale. Le Chef dispose d'une action de clôture exceptionnelle utilisant le même wizard et exigeant un motif, vérifié aussi côté serveur.

Pour les interventions **Nouvelle installation client** et **Installation interne** (`sens_mouvement == "Sortie"`), pour l'**approvisionnement distant** (`appro_distant`, `sens_mouvement == "Transfert"`) et pour le **dépannage** (`depannage`, `sens_mouvement == "Sortie + Entree"`), l'ouverture du wizard initialise chaque ligne avec `qty_installee = qty_sortie` et `qty_retour = 0`. Le choix « Quantité à saisir » rend un seul champ modifiable par ligne :

- saisir la quantité installée calcule `qty_retour = qty_sortie - qty_installee` ;
- saisir la quantité retournée calcule `qty_installee = qty_sortie - qty_retour`.

La quantité saisie doit être comprise entre zéro et `qty_sortie`; le contrôle est répété côté serveur à la confirmation. Les lignes laissées intactes sont donc considérées entièrement installées. À la clôture, chaque retour positif crée un picking vers l'emplacement source `location_id` : picking entrant depuis le stock client pour une sortie ou un dépannage, picking interne depuis l'emplacement destination `location_dest_id` pour un approvisionnement distant. Le picking est accessible depuis `picking_retour_cloture_id`; le chatter et l'e-mail de clôture indiquent l'article, la quantité retournée et son emplacement d'origine.

Pour le **dépannage**, cela déplace l'entrée de stock à la clôture : à la validation Stock, seule la sortie est générée, puis l'entrée est créée à partir de la quantité retournée saisie par le demandeur. Aucun second mouvement n'est produit par une autre étape.

Pour le **Basculement**, deux cas coexistent depuis 2.19 :

- les DSS déjà `approuve` ou `cloture` avant l'évolution conservent le wizard et leurs mouvements historiques ;
- les nouvelles validations Stock passent par `attente_retour`, `saisie_retour` puis `retour_effectue`. Le Magasin confirme le retour réel et appelle ensuite `action_cloturer_basculement()` : le demandeur et le Chef sans groupe Magasin ne peuvent pas effectuer cette clôture.

L'indicateur d'écart des interventions à clôture calculée compare le total installé + retourné à la quantité demandée.

### Retour de matériel

Pour `retour_materiel`, le demandeur renseigne en brouillon l'article, la quantité retournée et l'observation. À la validation Stock, la quantité retournée est préremplie et modifiable; toute différence par rapport à la quantité demandée impose un motif. Une confirmation sans modification conserve la valeur initiale. Les quantités demandée, sortie et installée sont ignorées et ramenées à zéro. À la clôture normale ou exceptionnelle, la quantité retournée validée est affichée en lecture seule : confirmer ne réécrit pas les quantités et ne crée pas un second mouvement. Le motif reste obligatoire pour toute clôture exceptionnelle.

| Opération lors de la confirmation | Détail |
|---|---|
| Écriture | Écrit `qty_installee` et `qty_retour` sur les lignes DSS. |
| Quantités sortie seule | Le total installé + retourné correspond à `qty_sortie`; une seule quantité est saisie et l'autre est calculée. |
| Retour stock | Chaque quantité retournée positive est transférée à la clôture vers l'emplacement source de la demande. |
| Écart | Pour une sortie seule, compare le total installé + retourné à `qty_demandee`; `has_ecart` devient vrai si une ligne diffère. |
| État | Passe la demande à `cloture`. |
| Chatter | Note interne (`subtype="mail.mt_note"`) avec récapitulatif par article (`Qté installée`, `Qté retour`; `Qté retour confirmée` pour un retour de matériel), les retours à l'emplacement d'origine et, s'il y en a, la section `Écarts détectés`. |
| Notification | Appelle `_dss_notify_closure()` pour le Chef, le Magasin et le demandeur; le contexte conserve le type et le motif d'une clôture exceptionnelle. |

Le wizard vérifie côté serveur que la demande est encore à l'état `approuve` avant toute écriture. Les boutons XML ajoutent une protection d'interface, mais ne remplacent pas ce contrôle serveur.

## 4. Fiche de mémorisation

| Repère | À retenir |
|---|---|
| Rejet | Motif obligatoire dans le wizard; état et rôle contrôlés par `_check_rejet_access()`. |
| Rejet final | À `attente_validation_finale`, retour direct en `brouillon`, indicateur remis à zéro, courriel au demandeur et alerte au Chef DSS. |
| Renvoi | Chef assigné ou suppléant actif (`_dss_role_actor`), état `rejete` vérifié côté serveur ; titulaire délégué refusé. |
| Clôture sortie seule | `qty_installee + qty_retour = qty_sortie`; un retour positif crée un transfert entrant à la clôture. |
| Clôture retour matériel | Confirmation uniquement; conserve la quantité validée au Stock, sans réécriture ni nouveau mouvement. |
| Clôture Basculement | Nouveau circuit : réservée au Magasin après un picking de retour terminé ; anciennes DSS approuvées inchangées. |
| Sources | [`dss_rejet_wizard.py`](../../models/dss_rejet_wizard.py), [`dss_cloture_wizard.py`](../../models/dss_cloture_wizard.py), [`dss_request_workflow.py`](../../models/dss_request_workflow.py). |