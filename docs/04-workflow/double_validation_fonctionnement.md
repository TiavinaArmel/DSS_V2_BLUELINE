# Fonctionnement de la double validation et des délégations

Ce guide explique deux mécanismes liés, mais distincts :

1. **La double validation** : après le travail du Magasinier, un Chef Magasin
   valide définitivement la sortie pour certains emplacements.
2. **La délégation** : pendant une absence, un suppléant désigné peut agir
   pour un Chef DSS ou un Chef Magasin si la délégation est active.

La double validation est appliquée depuis la version `2.24`. Le comportement
décrit ci-dessous correspond aux contrôles présents dans le module.

## 1. Les acteurs et leurs responsabilités

| Acteur | Étape | Rôle |
|---|---|---|
| Demandeur | Création et soumission | Décrit le besoin et les articles demandés. |
| Chef DSS | `valide_chef` | Valide la demande pour son service, ou la rejette. Un suppléant Chef DSS actif peut le remplacer. |
| Magasinier | `valide_magasin` | Vérifie et prépare les quantités de sortie. |
| Chef Magasin | `attente_validation_finale` | Pour un emplacement configuré en double validation, approuve définitivement la sortie ou la retourne au Magasin. Un suppléant Chef Magasin actif peut agir. |

La validation Chef DSS reste une étape normale en amont. La **double
validation de stock** ajoute ensuite une séparation entre la préparation du
Magasinier et la décision finale du Chef Magasin.

## 2. Configuration : quels emplacements exigent deux validations ?

Un administrateur configure la case **Double validation requise** sur la
fiche de l'emplacement de stock. Cette case est visible et modifiable par un
administrateur système; un appel direct au serveur est également contrôlé.

À la validation du Magasinier, le système mémorise le choix sur la demande.
Le circuit ne dépend donc plus d'une modification ultérieure de l'emplacement.
Le demandeur ne peut pas forcer lui-même ce marqueur lors de la création de sa
demande.

```text
Emplacement normal
    Double validation requise = non
        -> le Magasinier valide et génère les mouvements

Emplacement contrôlé
    Double validation requise = oui
        -> le Magasinier prépare les quantités
        -> le Chef Magasin doit encore valider
```

## 3. Parcours complet d'une demande

```text
Demandeur
   |
   v
Chef DSS (ou suppléant Chef DSS actif)
   | validation
   v
Magasin : préparation des quantités et validation Stock
   |
   +-- emplacement sans double validation
   |       -> mouvements de stock + bon de livraison
   |       -> état approuve
   |
   +-- emplacement avec double validation
           -> quantités mémorisées, mais aucun mouvement ni bon de livraison
           -> état attente_validation_finale
                    |
                    +-- Chef Magasin (ou suppléant actif) valide
                    |       -> mouvements de stock + bon de livraison
                    |       -> état approuve
                    |          (attente_retour pour un Basculement)
                    |
                    +-- Chef Magasin retourne au Magasin
                    |       -> motif obligatoire, état valide_magasin
                    |       -> correction puis nouvelle validation Stock
                    |
                    +-- Magasin rejette à cette étape
                            -> état brouillon, double validation réinitialisée
```

### Ce qui se passe à la validation Stock

Le Magasinier doit appartenir au groupe **DSS / Magasin**. Le serveur
revérifie son rôle et l'état `valide_magasin`, même si le bouton est masqué
dans l'interface.

Le système prépare et mémorise les quantités. Si l'emplacement exige une
double validation :

- la demande passe à `attente_validation_finale`;
- le signataire et la date de validation Stock sont enregistrés;
- une note est ajoutée au chatter;
- aucun transfert, mouvement de stock ou bon de livraison n'est généré;
- un courriel d'attente est mis en file pour le groupe Chef Magasin.

Le Magasinier peut encore rejeter la demande à cette étape. Ce rejet ramène la
demande directement à `brouillon`, efface le marqueur de double validation,
conserve le motif et déclenche les notifications de rejet habituelles.

### Décision finale du Chef Magasin

Dans `attente_validation_finale`, le Chef Magasin dispose de deux actions :

| Action | Résultat |
|---|---|
| **Validation Finale** | Le serveur vérifie l'état, le marqueur, le rôle et la séparation des tâches. Il enregistre l'acteur, génère les mouvements et le bon de livraison, puis passe à `approuve` (ou `attente_retour` pour un Basculement). |
| **Retourner au Magasin** | Un assistant demande un motif obligatoire. Le motif et le nombre de retours sont conservés; l'état revient à `valide_magasin` pour correction et nouvelle validation. |

Depuis 2.33, **Validation Finale** appelle d'abord
`_dss_verifier_series_avant_validation(verifier_sortie=True)` : un numéro de
série devenu absent ou réservé entre-temps bloque la validation avant tout
mouvement, et le Chef Magasin laisse la demande en attente.

Le Chef Magasin ne choisit pas les quantités à la place du Magasinier. Les
quantités préparées sont verrouillées durant l'attente de validation finale.
Après le retour, le Magasinier les corrige si nécessaire.

Le groupe **DSS / Chef Magasin** est autonome : il n'hérite pas du groupe
**DSS / Magasin**. Il n'a pas les assistants de préparation ni de validation
Stock; son intervention est la décision finale.

## 4. Séparation des tâches

Le contrôle est fait côté serveur; cacher un bouton ne constitue pas une
autorisation. Pour la validation finale, le serveur refuse notamment :

- un utilisateur qui ne possède pas le rôle Chef Magasin requis;
- le demandeur qui essaie de valider sa propre demande;
- le Magasinier qui a préparé/validé la sortie;
- une personne qui a déjà signé une autre étape de cette même demande.

Si un suppléant agit, la signature indique l'acteur réel et le titulaire
remplacé. Les mouvements et le PDF sont générés avec les droits techniques
nécessaires, mais l'identité inscrite dans le chatter et dans la signature
reste celle de l'utilisateur qui a réellement cliqué.

## 5. Comment fonctionne une délégation ?

Le modèle `dss.delegation` porte les deux types de suppléance :

| Champ | Signification |
|---|---|
| Titulaire | Chef absent dont les validations sont concernées. |
| Suppléant | Personne choisie pour le remplacer. |
| Rôle | `chef_service` (Chef DSS) ou `chef_magasin` (Chef Magasin). |
| Service | Obligatoire pour le Chef DSS; non utilisé pour le Chef Magasin. |
| Début / fin | Période pendant laquelle le suppléant peut agir. Les bornes sont inclusives. |
| Active | Interrupteur qui permet de désactiver la délégation sans supprimer son historique. |
| Motif | Raison de l'absence, par exemple congé ou mission. |

```text
Titulaire (ou administrateur)
          |
          | déclare l'absence, choisit le suppléant et la période
          v
Enregistrement dss.delegation
          |
          +-- active = non --------------------> aucun droit de suppléance
          |
          +-- avant la date de début ----------> aucun droit de suppléance
          |
          +-- dans la période et active = oui -> le serveur autorise
          |                                      le suppléant désigné
          |
          +-- après la date de fin -------------> droit refusé immédiatement
```

Le serveur vérifie le drapeau `active` et compare l'heure courante aux dates
de début et de fin à chaque action. La tâche planifiée de synchronisation,
toutes les cinq minutes, actualise surtout la **visibilité** des demandes
pour les suppléants Chef DSS; elle n'accorde pas le droit d'agir. Ce droit est
vérifié directement par le code au moment de la validation.

### Qui peut déclarer une délégation ?

- Le titulaire peut déclarer ou modifier **sa propre** délégation.
- Un administrateur système peut déclarer une délégation pour un autre
  titulaire.
- Un utilisateur ordinaire ne peut pas choisir un autre titulaire : le
  serveur déduit son rôle et son service à partir de son affectation.
- Le titulaire et le suppléant doivent être deux personnes différentes.
- Une date de fin antérieure à la date de début est refusée.
- La création de la délégation n'envoie pas, à elle seule, de courriel.

Les utilisateurs Chef DSS et Chef Magasin ne voient que les délégations dont
ils sont titulaire ou suppléant. L'administrateur peut consulter l'ensemble.

### Qui peut être suppléant ?

| Rôle délégué | Conditions pour le suppléant |
|---|---|
| Chef DSS | Utilisateur actif, membre du groupe **DSS / Chef** et affilié au même service que le Chef remplacé. |
| Chef Magasin | Utilisateur actif, membre du groupe **DSS / Chef Magasin**, et non membre du groupe **DSS / Magasin**. |

Ces conditions sont vérifiées par le serveur, pas seulement par le menu
déroulant de l'écran.

## 6. Différences entre les deux suppléances

### Suppléance du Chef DSS

Le Chef DSS est rattaché à un service. Son suppléant doit donc appartenir à
ce même service et avoir le groupe DSS / Chef. Pendant la période active, il
peut traiter les demandes qui attendent le Chef de ce service. Le contrôle
des actions Chef bloque aussi le titulaire pendant sa délégation active.

La visibilité des demandes pour le suppléant Chef DSS est synchronisée dans
le service lors de la création, de la modification ou de la suppression de
la délégation, puis rafraîchie par le cron **« DSS - Synchro des
suppléances »**, toutes les cinq minutes. Une fin de délégation retire donc
immédiatement le droit côté serveur; la liste affichée peut attendre le
prochain rafraîchissement.

### Suppléance du Chef Magasin

Le Chef Magasin intervient à l'étape `attente_validation_finale`, quel que
soit le service demandeur. Le suppléant doit avoir le groupe DSS / Chef
Magasin et ne peut pas être un membre du groupe Magasin, afin de préserver la
séparation entre préparation et validation finale.

Le contrôle serveur reconnaît le suppléant désigné uniquement pendant la
période active et trace la validation « à la place de » son titulaire.

> **Point d'attention sur le comportement actuel :** l'action finale contrôle
> bien la délégation lorsque l'utilisateur agit comme suppléant, mais elle
> n'appelle pas le contrôle qui bloque le titulaire pendant sa propre
> délégation. Un titulaire Chef Magasin qui possède toujours son groupe peut
> donc encore être autorisé à valider pendant cette période. La délégation
> n'est pas exclusive pour le titulaire dans ce chemin de code.

## 7. Notifications associées au workflow

Les courriels sont créés dans la file Odoo; leur livraison dépend du traitement
de cette file et de la configuration SMTP.

| Événement | Destinataires principaux | Quand ? |
|---|---|---|
| Attente de validation finale | Utilisateurs actifs du groupe Chef Magasin ayant une adresse | À chaque entrée en `attente_validation_finale`, y compris après un retour et une nouvelle validation Stock. |
| Retour au Magasin | Groupe Magasin et demandeur | Après le retour par le Chef Magasin; le motif accompagne le courriel. |
| Rejet à l'étape finale | Demandeur; Chef DSS informé | Quand le Magasinier rejette depuis `attente_validation_finale`; la demande revient alors en brouillon. |
| Approbation finale | Notifications habituelles d'approbation | Après la génération des mouvements pour les interventions autres qu'un Basculement. |

Les messages de décision sont également inscrits dans le chatter. Une
délégation créée ou désactivée ne déclenche pas automatiquement de notification
email.

## 8. Exemple concret

1. Le service **Maintenance** soumet une demande.
2. Le Chef DSS de Maintenance, ou son suppléant Chef DSS actif, la valide.
3. Le Magasinier prépare une sortie de `5` articles depuis un emplacement où
   **Double validation requise** est cochée.
4. Après **Valider Stock**, la demande est en attente finale. Les `5` articles
   ne sont pas encore sortis du stock et aucun bon de livraison n'est généré.
5. Le Chef Magasin ou son suppléant Chef Magasin actif vérifie le dossier.
   - S'il valide, le mouvement de stock et le bon de livraison sont générés.
   - S'il retourne la demande, il saisit un motif; le Magasinier corrige et
     revalide.
6. Si le Chef Magasin suppléant agit, Odoo enregistre son identité et le
   titulaire remplacé.

## 9. Sources du projet

- [`dss_request_workflow.py`](../../models/dss_request_workflow.py) :
  transitions Stock, validation finale, retour et rejet.
- [`dss_delegation.py`](../../models/dss_delegation.py) : déclarations,
  candidats, période active et contrôle du rôle.
- [`dss_security.xml`](../../security/dss_security.xml) et
  [`ir.model.access.csv`](../../security/ir.model.access.csv) : groupes et
  droits d'accès.
- [`dss_record_rules.xml`](../../security/dss_record_rules.xml) : visibilité
  des demandes et délégations.
- [`dss_stock_location_views.xml`](../../views/dss_stock_location_views.xml) :
  configuration administrateur de l'emplacement.
- [`dss_cron.xml`](../../data/dss_cron.xml) : synchronisation de la visibilité
  des suppléants.
- [Cycle de vie](00-cycle-de-vie.md), [Validation Stock](03-validation-magasin.md)
  et [modèle de délégation](../02-models/09-dss-delegation.md).
