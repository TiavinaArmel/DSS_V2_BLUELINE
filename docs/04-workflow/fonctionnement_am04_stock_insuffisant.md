# Fonctionnement AM-04 : stock insuffisant, alerte et scission d'une DSS

AM-04 traite les cas où une demande DSS contient une quantité supérieure au
stock disponible. Le module signale le manque, permet de servir la partie
disponible et crée une seconde demande (« reliquat ») pour le reste.

Le stock manquant n'empêche pas de créer ou d'enregistrer la demande. En
revanche, la validation Stock ne peut pas faire sortir une quantité supérieure
au disponible.

## 1. Les éléments en jeu

| Élément | Rôle |
|---|---|
| `qty_dispo` | Disponibilité calculée pour une ligne, depuis les quantités de stock à l'emplacement source exact. |
| `qty_manquante` | Différence positive entre la quantité demandée et la disponibilité; sinon zéro. |
| `manque_enreg` | Manque recalculé et enregistré après la sauvegarde. Il colore la ligne et reste le signal utilisé pour proposer la scission. |
| `alerte_enreg` | Message de manque enregistré après la sauvegarde. |
| `a_scinder` | Indique qu'au moins une ligne en manque a une quantité disponible positive; pilote le bandeau et le bouton de scission. |
| `resume_alerte` | Résumé du manque par article, affiché dans le bandeau de la demande. |
| `dss_origine_id` | Sur le reliquat, lien vers la DSS d'origine. |
| `reliquat_ids` | Sur l'origine, liste de ses DSS reliquats. |
| `notifie_stock` | Sur le reliquat, marque que la tâche quotidienne a traité l'avis de réapprovisionnement. |

```text
Pour chaque ligne :

manque = quantité demandée - quantité disponible

si manque <= 0 : pas d'alerte de manque
si manque > 0  : ligne signalée et quantité manquante affichée
```

Le calcul compare avec une précision de deux décimales. L'emplacement pris en
compte est l'emplacement source exact : ses sous-emplacements ne sont pas
additionnés.

Pour une demande normale, la disponibilité est la somme de
`stock.quant.qty` pour l'article et l'emplacement. Pour un reliquat, le calcul
retire aussi la quantité encore promise par la DSS d'origine (et, le cas
échéant, ses ancêtres). Cette règle empêche le reliquat de considérer comme
libre le stock destiné à l'origine.

## 2. Quand l'alerte visuelle apparaît-elle ?

Les champs `qty_dispo`, `qty_manquante` et `stock_alert` sont calculés à la
lecture. Cependant, le bandeau rouge et la coloration des lignes s'appuient
sur `manque_enreg`, `alerte_enreg`, `a_scinder` et `resume_alerte`, mis à jour
après l'enregistrement de la DSS ou de ses lignes.

```text
Saisie de la quantité
        |
        +--> pas encore enregistrée : l'alerte mémorisée ne change pas
        |
        v
Enregistrement / modification de la DSS ou d'une ligne
        |
        v
Le serveur relit le stock et calcule le manque
        |
        +--> toutes les lignes couvertes : pas de bandeau, pas de rouge
        |
        +--> au moins une ligne en manque :
                 ligne en rouge + quantité manquante
                 + bandeau récapitulatif si scission possible
```

L'alerte visuelle n'est pas un blocage de saisie ou d'enregistrement. Un
mouvement de stock ne lance pas à lui seul le rafraîchissement des indicateurs
enregistrés : le bandeau et les lignes colorées représentent le dernier
enregistrement de la demande ou de ses lignes. Le champ calculé
`qty_dispo` n'est pas stocké et peut être recalculé lors d'une nouvelle
lecture; les actions **Scinder** et **Valider Stock** vérifient le stock
réellement disponible au moment de leur exécution.

## 3. Le bandeau et le bouton « Scinder la demande »

La ligne déficitaire est décorée en rouge lorsque son manque enregistré est
positif. Le bandeau de la fiche regroupe le détail des manques.

Le bouton **Scinder la demande** est proposé si :

- l'utilisateur est dans un des rôles autorisés (demandeur, Chef DSS ou
  Magasin; le superutilisateur reste autorisé);
- la demande est en `brouillon`, `valide_chef` ou `valide_magasin`;
- le type n'est pas `retour_materiel`;
- le serveur trouve une ligne en manque et une quantité positive qui peut
  rester dans la demande d'origine.

Une ligne totalement indisponible peut être indiquée comme en manque, mais
elle ne peut pas, à elle seule, produire une DSS d'origine utile. Si toutes
les lignes manquantes ont une disponibilité nulle, la scission est refusée :
il faut réapprovisionner d'abord, puis réessayer.

Même si le bouton apparaît, l'action peut refuser la scission si le stock a
changé et couvre désormais toute la demande, ou si aucune quantité positive
ne peut être servie. Un contrôle côté serveur protège également contre les
appels directs et les indicateurs d'écran périmés.

## 4. Ce que fait la scission

La scission ne crée **aucun mouvement de stock**. Elle partage les quantités
à traiter en deux DSS :

```text
Avant :
  DSS d'origine : article A demandé 10, disponible 6

Action « Scinder la demande »
  - relecture du stock au moment du clic
  - quantité servie maintenant : 6
  - quantité manquante : 4

Après :
  DSS d'origine : article A demandé 6
  Nouvelle DSS reliquat : article A demandé 4
```

Pour chaque ligne qui manque :

1. Le serveur lit de nouveau la disponibilité de l'article à l'emplacement.
2. Il calcule `reste = demandé - disponible`.
3. La partie disponible reste sur l'origine; le reliquat reçoit la quantité
   manquante.
4. Si la disponibilité est nulle, la ligne est déplacée entièrement vers le
   reliquat et supprimée de l'origine.
5. Les lignes déjà entièrement couvertes restent sur l'origine.

Le calcul de la scission est fait à partir des quantités **demandées** et
disponibles; aucun picking n'est créé. Les sorties ne seront générées que plus
tard par les validations normales du workflow.

La scission est refusée si aucune quantité ne manque finalement, si le type
est `retour_materiel`, si l'état a déjà dépassé les étapes autorisées, ou si
toutes les lignes en manque ont zéro stock disponible.

## 4 bis. Ligne à numéro de série (2.33)

Une ligne dont l'article est suivi par numéro de série n'utilise pas le stock
total de l'article pour sa disponibilité. `_dss_disponibilites_lignes()`
renvoie `1` si le numéro de `lot_id` est présent dans l'emplacement source et
libre (`qty > 0`, `reservation_id = False`), sinon `0`. Cette valeur alimente
`qty_dispo`, `manque_enreg`, `stock_suffisant` et le filtre SQL.

Conséquences sur la scission :

- un numéro libre n'est jamais scindé (la ligne vaut une unité) ;
- un numéro absent ou réservé fait partir la ligne **en entier** dans le
  reliquat, avec `lot_id = False` et une quantité de `1` ;
- `a_scinder` est vrai même à disponible nul pour une ligne à numéro ;
- si toutes les lignes en manque sont des numéros indisponibles, la scission
  continue malgré une origine vide, pour laisser choisir un autre numéro.

Le message de la DSS d'origine ajoute la ligne « Numéros de série retirés :
SN-001 (article X). Ils sont à choisir à nouveau sur le reliquat. ». Voir
[le guide AM-03](fonctionnement_am03_numeros_de_serie.md).

## 5. Comment les deux DSS restent liées ?

La nouvelle demande est créée avec :

- `is_reliquat = True`;
- `dss_origine_id` pointant sur la demande d'origine;
- l'article et la quantité manquante de chaque ligne concernée;
- le même demandeur, service et contexte de demande que l'origine;
- un BCI unique dérivé du BCI d'origine (suffixe `-R1`, puis `-R2`, etc. si
  nécessaire);
- l'état `valide_chef`.

L'origine expose la relation inverse `reliquat_ids`. Les deux fiches reçoivent
une note de chatter avec leurs liens et un résumé « demandé / servi / reste ».
La quantité initiale est conservée dans `qty_demandee_origine` sur la ligne de
l'origine.

```text
DSS d'origine (id = 100)
  - article demandé : 10
  - article conservé : 6
  - reliquat_ids --------------------------+
                                             |
                                             v
                                  DSS reliquat (id = 145)
                                    - dss_origine_id = 100
                                    - article restant : 4
                                    - is_reliquat = oui
```

## 6. État de la demande d'origine après la scission

Les lignes de l'origine sont ajustées, mais son parcours existant n'est pas
contourné :

| État de l'origine au clic | Après la scission |
|---|---|
| `brouillon` | Le reliquat est créé et reçoit son avis de soumission au Chef DSS. L'origine tente également de suivre sa soumission normale. Si cette soumission échoue, elle reste en brouillon et une note explique qu'il faut la soumettre manuellement; le reliquat reste créé. |
| `valide_chef` | L'origine reste à son étape Chef. Le reliquat commence également en `valide_chef`. |
| `valide_magasin` | L'origine reste à l'étape Stock avec les quantités réduites; le reliquat commence en `valide_chef`. |

Le reliquat est directement créé en `valide_chef`; il ne repasse donc pas par
`action_soumettre()`. Il reçoit néanmoins le courriel de soumission au Chef
DSS. Ce courriel est mis dans la file Odoo comme les autres notifications du
workflow.

## 7. Cycle normal du reliquat

```text
Création du reliquat en valide_chef
              |
              v
Chef DSS valide normalement
              |
              v
valide_magasin
       |
       +-- stock encore insuffisant
       |       -> validation Stock refusée
       |       -> aucune sortie/picking
       |       -> attendre le réapprovisionnement
       |
       +-- stock suffisant
               -> validation Stock normale
               -> mouvements générés selon le type de demande
```

Au moment de la validation Stock, le serveur recontrôle la disponibilité.
Pour une demande ordinaire qui manque de stock, les quantités de sortie sont
plafonnées au disponible et une note de chatter explique le plafond. Pour un
reliquat, la validation est refusée tant que le stock ne couvre pas toutes
ses lignes; la transaction est annulée et aucun mouvement n'est créé.

La règle de stock sur le reliquat déduit encore la quantité promise aux DSS
d'origine non sorties. Par exemple, si l'emplacement contient `6`, que
l'origine doit toujours consommer `6` et que le reliquat demande `4`, le stock
net du reliquat est `max(6 - 6, 0) = 0`, donc il manque `4`.

## 8. Quelles notifications sont envoyées, et quand ?

AM-04 contient plusieurs notifications différentes. Elles ne sont pas le
cron horaire AM-12.

### A. Courriel de rupture lié à une demande

Après un enregistrement/modification, si une demande qui consomme du stock
est engagée (pas en brouillon, clôturée ou rejetée) et qu'une quantité manque,
le code peut mettre en file un courriel de rupture lié à cette DSS.

- Destinataires : utilisateurs actifs et adressables des groupes
  **DSS / Magasin** et **DSS / Chef Magasin**.
- Le courriel indique les articles, quantités demandées, disponibles et
  manquantes.
- Une resauvegarde sans changement du manque ne répète pas le même courriel.
- Si le manque change, une nouvelle notification peut être émise.
- Lorsque le manque disparaît, la signature anti-doublon est effacée; une
  rupture ultérieure pourra être notifiée à nouveau.
- Une demande en brouillon peut montrer le bandeau, mais ne déclenche pas ce
  courriel de rupture d'une demande.

Le reliquat créé en `valide_chef` peut lui-même déclencher un courriel de
rupture lors du rafraîchissement suivant sa création, parce qu'il est déjà
engagé dans le workflow et manque encore de stock.

### B. Avis de soumission du reliquat

La création du reliquat déclenche son courriel de soumission au Chef DSS,
même si la demande a été créée directement en `valide_chef`. C'est
l'information que cette nouvelle demande attend une validation Chef.

### C. Avis de réapprovisionnement disponible

La tâche planifiée **« DSS - Notification des reliquats réapprovisionnés »**
tourne une fois par jour. Pour chaque reliquat non clôturé/rejeté qui n'a pas
encore été signalé :

1. elle vérifie si le stock couvre toutes les lignes du reliquat;
2. si non, elle le laisse en attente et le prochain passage réessaiera;
3. si oui, elle inscrit `notifie_stock = True`, poste une note et tente de
   mettre en file un courriel au Chef Magasin et au groupe Magasin.

Cette notification signifie que le reliquat est **servable**; elle ne valide
pas la DSS automatiquement et ne crée pas de mouvement. Le Chef DSS doit
toujours valider le reliquat, puis le Magasinier doit exécuter sa validation
Stock.

**Limite actuelle :** `notifie_stock` est écrit avant la tentative de
création du courriel. La tâche ne réessaie donc pas automatiquement une
notification de disponibilité si le courriel n'a pas pu être créé ou si
aucune adresse n'est configurée. L'administrateur doit vérifier les journaux
et l'état des courriels; ce comportement est différent du contrôle
`stock_suffisant`, qui est refait chaque jour tant que le reliquat n'est pas
encore marqué.

```text
Enregistrement d'une DSS avec manque
       |
       +--> bandeau / ligne rouge après sauvegarde
       |
       +--> si demande engagée : courriel de rupture à Magasin + Chef Magasin

Scission
       |
       +--> nouveau reliquat en valide_chef + courriel au Chef DSS
       |
       +--> si manque sur le reliquat engagé : courriel de rupture possible

Cron quotidien
       |
       +--> stock insuffisant : aucun avis de disponibilité, réessai demain
       |
       +--> stock suffisant : note + courriel Chef Magasin / Magasin
                            (pas de validation automatique)
```

La création d'un `mail.mail` signifie que le courriel a été mis en file, pas
qu'il a été remis à la boîte du destinataire. Son envoi dépend de la file Odoo
et de la configuration SMTP.

## 9. Exemple chiffré avec plusieurs articles

État au moment où le Magasinier clique sur **Scinder la demande** :

| Article | Demandé | Disponible | Manque | Après scission : origine | Après scission : reliquat |
|---|---:|---:|---:|---:|---:|
| Article A | 10 | 6 | 4 | 6 | 4 |
| Article B | 3 | 3 | 0 | 3 | aucune ligne |
| Article C | 5 | 0 | 5 | ligne retirée | 5 |

Résultat : la DSS d'origine contient les quantités servables (`A = 6`,
`B = 3`); le reliquat contient les besoins restant à couvrir (`A = 4`,
`C = 5`). Aucun stock n'est sorti au moment de cette opération.

Si l'origine était en brouillon, sa soumission suit ensuite son flux normal.
Le reliquat, lui, attend son Chef DSS en `valide_chef`.

## 10. AM-04 et AM-12 : ne pas les confondre

| AM-04 | AM-12 |
|---|---|
| Alerte contextualisée par une ligne et une demande DSS. | Surveillance consolidée par article et emplacement. |
| Le bandeau/les lignes sont rafraîchis après la sauvegarde de la demande ou de ses lignes. | Le contrôle est lancé par un cron horaire. |
| Peut proposer de scinder la demande et créer un reliquat. | Ne crée, ne modifie ni ne scinde aucune DSS. |
| Courriels de rupture à l'enregistrement d'une demande engagée; avis de réapprovisionnement quotidien pour les reliquats. | Courriels groupés « stock bas » et « rupture » selon les niveaux détectés. |

Pour le suivi périodique global, consulter le guide de
[fonctionnement des alertes AM-12](../06-integrations/fonctionnement_alerte_stock.md).

## 11. Repères pour l'utilisateur

1. **Je vois une ligne rouge** : après le dernier enregistrement, la quantité
   demandée dépasse le stock constaté.
2. **Je vois le bouton Scinder** : au moins un article manque et une quantité
   positive peut rester sur la DSS d'origine; le serveur revérifiera le stock.
3. **La DSS d'origine garde les quantités servables**; le reliquat porte le
   reste et un lien vers l'origine.
4. **Le reliquat attend son Chef DSS**, puis le Magasin; il ne peut pas être
   validé Stock tant que la quantité totale n'est pas disponible.
5. **Le courriel de disponibilité n'approuve rien** : il indique seulement
   qu'un réapprovisionnement couvre le reliquat.
6. **Aucune notification AM-04 ne garantit une livraison email** : vérifier
   l'état du mail dans Odoo et la configuration SMTP si nécessaire.

## 12. Sources du projet

- [`dss_request_line.py`](../../models/dss_request_line.py) : quantité
  disponible, quantité manquante et alerte de ligne.
- [`dss_request.py`](../../models/dss_request.py) : rafraîchissement après
  sauvegarde, champs du reliquat et relation avec la demande d'origine.
- [`dss_request_workflow.py`](../../models/dss_request_workflow.py) :
  action `action_scinder()`.
- [`dss_request_stock.py`](../../models/dss_request_stock.py) : plafond des
  sorties, blocage du reliquat et tâche de notification après réapprovisionnement.
- [`dss_notification.py`](../../models/dss_notification.py) : courriels
  de rupture et avis destinés aux groupes.
- [`dss_request_views.xml`](../../views/dss_request_views.xml) : bandeau,
  couleurs de lignes et bouton.
- [`dss_cron.xml`](../../data/dss_cron.xml) : notification quotidienne des
  reliquats servis.
- [Cycle de vie](00-cycle-de-vie.md), [Validation Stock](03-validation-magasin.md)
  et [notifications DSS](../02-models/06-dss-notifications.md).
