# Fonctionnement des alertes de stock AM-12

Ce guide décrit la surveillance périodique du stock ajoutée en version `2.32`.
En résumé : Odoo vérifie les articles surveillés une fois par heure, compare
leur quantité à un seuil, puis met en file un courriel uniquement lorsqu'un
nouveau niveau d'alerte doit être signalé.

## 1. Deux alertes différentes à ne pas confondre

| Mécanisme | Quand ? | Résultat |
|---|---|---|
| Surveillance AM-12 (`dss.stock.alert`) | Au passage du cron horaire | Recalcule les niveaux par couple article/emplacement et peut créer des courriels groupés. |
| Alerte d'une demande DSS (AM-04) | Après l'enregistrement d'une demande ou de ses lignes | Affiche le manque sur la demande; si la demande est engagée, un courriel de rupture lié à cette DSS peut être créé. |

La seconde alerte n'attend pas le cron AM-12. Elle concerne une demande
précise; la suite de ce document explique la surveillance AM-12.

AM-12 ne connaît pas les numéros de série : elle mesure la quantité de
l'article par emplacement, tous lots confondus. AM-03 ne change ni son
périmètre, ni son seuil, ni ses courriels.

## 2. Quand le stock est-il vérifié ?

Le cron **« DSS : alertes de stock »** est activé pour s'exécuter chaque heure,
avec l'utilisateur technique super-utilisateur. Il appelle
`dss.stock.alert.cron_check_stock()`. Le paramétrage initial est dans
[`dss_stock_alert_cron.xml`](../../data/dss_stock_alert_cron.xml).

La vérification n'est pas déclenchée à chaque mouvement de stock ni à chaque
ouverture de la liste. Une variation peut donc apparaître au prochain passage
horaire, au plus tard au prochain passage normal après son enregistrement.
`doall=False` signifie que le cron ne rejoue pas toutes les heures manquées si
le serveur était arrêté.

Un administrateur peut lancer manuellement le cron depuis les tâches
planifiées Odoo. Cela effectue le même recalcul et met éventuellement les
courriels en file. La méthode `run_check()` seule recalcule les niveaux, mais
n'envoie ni ne met en file de courriel.

```text
Cron AM-12 (chaque heure)
        |
        v
Choisir les couples article + emplacement à surveiller
        |
        v
Lire la quantité de stock sur chaque emplacement exact
        |
        v
Classer : OK / stock bas / rupture
        |
        +-- niveau inchangé et déjà notifié --> aucun nouveau courriel
        |
        +-- nouveau niveau à signaler ------> grouper les articles
                                                |
                                                v
                                      créer le mail.mail
                                      (courriel mis en file)
                                                |
                                                v
                              traitement séparé de la file Odoo
                                                |
                                                v
                                   serveur SMTP puis destinataires
```

## 3. Quels articles et emplacements sont surveillés ?

AM-12 construit des couples **article + emplacement source** à partir des
lignes de demandes DSS créées pendant la fenêtre de surveillance. Par défaut,
cette fenêtre est de `90` jours. Sont retenus les articles de type « produit »,
les emplacements internes et les demandes dont le sens consomme du stock :
`Sortie`, `Transfert` ou `Sortie + Entree`. Les demandes rejetées sont exclues;
une demande en brouillon peut donc faire entrer un couple dans le périmètre.

La quantité est calculée depuis `stock.quant.qty` à l'emplacement exact de la
demande. Les sous-emplacements ne sont pas ajoutés et le calcul ne soustrait
ni les DSS en attente ni les réservations Odoo : ce n'est pas une projection
du stock libre. S'il n'existe aucun quant pour le couple, la quantité prise
en compte est zéro.

Le paramètre `dss.alerte_stock_jours` contrôle la fenêtre de surveillance;
`dss.seuil_stock_bas` règle le seuil. Leurs valeurs initiales sont
respectivement `90` jours et `20` unités. Elles sont chargées avec
`noupdate="1"` : une mise à jour du module ne remplace pas un réglage modifié
manuellement. Les paramètres se trouvent dans les paramètres système Odoo.
Voir [`dss_stock_alert_data.xml`](../../data/dss_stock_alert_data.xml).

Un couple qui sort de la fenêtre cesse d'être recalculé et est réarmé sans
courriel (`niveau` et `niveau_notifie` reviennent à `ok`). Sa ligne de suivi
reste en base; la quantité affichée peut donc être celle de son dernier
contrôle, et non une mesure en temps réel.

## 4. Comment le niveau est-il déterminé ?

Le seuil par défaut est `20`. La comparaison tient compte d'une précision de
deux décimales.

| Quantité constatée | Niveau | Interprétation |
|---:|---|---|
| `quantité <= 0` | `rupture` | Aucune quantité positive à cet emplacement. |
| `0 < quantité <= seuil` | `bas` | Il reste du stock, mais il est au seuil ou en dessous. |
| `quantité > seuil` | `ok` | Le stock dépasse le seuil. |

Le nombre **DSS en attente** est une information complémentaire, pas une
condition pour déclencher l'alerte. Il compte les demandes qui consomment du
stock pour le couple et dont l'état n'est ni `brouillon`, `cloture` ni `rejete`.
Dans le courriel de rupture, jusqu'à dix références DSS sont affichées par
article; les autres sont indiquées sous la forme « et N autres ».

## 5. Quand un courriel est-il créé ?

AM-12 mémorise séparément le niveau constaté (`niveau`) et le dernier niveau
notifié (`niveau_notifie`). Cela évite de répéter le même courriel à chaque
passage horaire.

```text
OK -- quantité positive <= seuil / courriel « Stock faible » --> BAS
BAS -- quantité <= 0 / courriel « Rupture de stock » --------> RUPTURE

BAS -- quantité toujours au seuil bas / pas de courriel ------> BAS
RUPTURE -- quantité toujours <= 0 / pas de courriel ----------> RUPTURE

BAS ou RUPTURE -- quantité > seuil / aucun courriel, réarmement --> OK
RUPTURE -- la quantité redevient positive mais reste <= seuil
        / pas de courriel, niveau notifié ramené à BAS ---------> BAS
```

Conséquences pratiques :

- Une première détection de stock bas crée une alerte « Stock faible ».
- Si le stock tombe ensuite à zéro ou moins, une alerte « Rupture de stock »
  est créée, même si le stock bas avait déjà été signalé.
- Tant que le niveau reste identique, le cron ne renvoie pas le même courriel
  chaque heure.
- Le retour au niveau `ok` réarme la surveillance. Une baisse ultérieure peut
  donc déclencher un nouvel avertissement.
- Le passage de `rupture` à `bas` n'envoie pas un nouvel avertissement; il
  réarme le niveau bas pour permettre une nouvelle alerte si une rupture
  survient ensuite.

## 6. À qui les courriels sont-ils envoyés ?

Les destinataires sont les utilisateurs actifs des groupes **DSS / Magasin**
et **DSS / Chef Magasin**. Les adresses vides et les doublons sont ignorés;
l'adresse du contact utilisateur est préférée, avec l'adresse du compte comme
repli.

L'expéditeur est recherché dans les adresses disponibles pour l'utilisateur
du cron, puis dans l'adresse de sa société. Si aucun expéditeur valide ou
aucun destinataire joignable n'est trouvé, le courriel n'est pas créé, un
avertissement est journalisé et le prochain passage réessaie.

Les courriels sont groupés : au plus **un courriel « Stock faible » et un
courriel « Rupture » par passage**, chacun pouvant contenir plusieurs
articles. Le corps est rendu par les templates QWeb de
[`dss_stock_alert_mail.xml`](../../data/dss_stock_alert_mail.xml).

## 7. « Mis en file » ne signifie pas « envoyé »

Le cron crée un enregistrement `mail.mail`, mais n'appelle pas directement le
serveur SMTP. Le traitement séparé de la file de courriels Odoo doit ensuite
envoyer le message, et un serveur sortant doit être configuré. Le résultat
`mails` de `cron_check_stock()` indique le nombre de courriels **créés/mis en
file**, pas le nombre de messages reçus.

Après la création réussie du `mail.mail`, le niveau est considéré comme
notifié par AM-12, même si le traitement SMTP échoue plus tard. Le cron horaire
ne créera donc pas automatiquement un doublon pour le même niveau. En cas
d'échec, consulter l'état et le message d'erreur du courriel dans Odoo, puis
corriger la configuration ou relancer le courriel selon la procédure de
l'instance.

## 8. Où voir le résultat ?

Le menu **Alertes de stock**, accessible aux groupes Magasin et Chef Magasin,
affiche les derniers niveaux enregistrés. La liste est en lecture seule et
présente l'article, l'emplacement, le niveau, la quantité constatée, le seuil,
le nombre de DSS en attente et la date du dernier courriel mis en file. Les
filtres **Faible**, **Rupture** et **Tous sauf OK**
permettent de retrouver les alertes.

```text
Exemple avec un seuil de 20 :

Contrôle 1 : quantité 24  -> OK, pas de courriel
Contrôle 2 : quantité 18  -> BAS, courriel « Stock faible »
Contrôle 3 : quantité 12  -> BAS, aucun doublon
Contrôle 4 : quantité 0   -> RUPTURE, courriel « Rupture de stock »
Contrôle 5 : quantité 6   -> BAS, pas de courriel; le niveau bas est réarmé
Contrôle 6 : quantité 0   -> RUPTURE, nouveau courriel de rupture
```

## 9. Si aucune alerte n'arrive

1. Vérifier que l'article et l'emplacement sont dans le périmètre des DSS des
   `dss.alerte_stock_jours` derniers jours.
2. Comparer la quantité du quant de l'emplacement exact au seuil configuré.
3. Vérifier si le niveau a déjà été notifié; un niveau inchangé ne renvoie pas
   un courriel à chaque heure.
4. Vérifier les adresses des utilisateurs Magasin et Chef Magasin, l'expéditeur
   et les avertissements dans le journal Odoo.
5. Si un `mail.mail` existe, vérifier son état, la file Odoo et le serveur SMTP.

### Sources

- [`dss_stock_alert.py`](../../models/dss_stock_alert.py) : périmètre, calcul,
  niveaux, anti-répétition et création des courriels.
- [`dss_stock_alert_views.xml`](../../views/dss_stock_alert_views.xml) :
  consultation des alertes.
- [Courriels et SMTP](01-email-smtp.md) : configuration et diagnostic de la
  file d'envoi.
- [Notifications du workflow](../02-models/06-dss-notifications.md) : alertes
  de rupture liées à une demande DSS, distinctes d'AM-12.
- [Modèle `dss.stock.alert`](../02-models/10-dss-stock-alert.md) : champs,
  niveaux, moteur `run_check()` et cron.
