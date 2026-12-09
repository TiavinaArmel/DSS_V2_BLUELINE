# Modèle `dss.stock.alert`

## 1. Rôle

Le modèle `dss.stock.alert` est la mémoire de la surveillance du stock demandée
par AM-12 (version `2.32`). Il stocke une ligne par couple **article +
emplacement exact**, avec le niveau constaté au dernier passage du cron, le
dernier niveau réellement signalé et les valeurs lues à ce moment-là.

Il ne remplace pas l'alerte de rupture d'une demande DSS (AM-04, voir
[`dss.notifications`](06-dss-notifications.md)) : cette alerte-là reste liée à
une demande précise et part dès l'enregistrement de la demande. Le modèle
`dss.stock.alert` est une surveillance indépendante, déclenchée par un cron
horaire ; son fonctionnement complet est décrit dans
[le guide des alertes de stock](../06-integrations/fonctionnement_alerte_stock.md).

Source : [`models/dss_stock_alert.py`](../../models/dss_stock_alert.py).

## 2. Champs

| Champ | Type | Contenu |
|---|---|---|
| `product_id` | Many2one `product.product` | Article surveillé. Requis, `ondelete="cascade"` : supprimer l'article supprime sa surveillance. |
| `location_id` | Many2one `stock.location` | Emplacement source surveillé, **exact** : les sous-emplacements ne sont pas consolidés. Requis, `ondelete="cascade"`. |
| `niveau` | Selection | Niveau constaté au dernier passage : `ok`, `bas` ou `rupture`. Défaut `ok`, `copy=False`. |
| `niveau_notifie` | Selection | Dernier niveau pour lequel un courriel a réellement été mis en file, ou acquitté sans courriel. Défaut `ok`, `copy=False`. |
| `qty_actuelle` | Float (16,2) | Quantité disponible lue sur le quant de l'emplacement exact au dernier passage. |
| `seuil` | Float (16,2) | Seuil appliqué lors du dernier passage. Recopié pour garder une trace lisible si le paramètre change. |
| `nb_dss_attente` | Integer | Nombre de DSS engagées qui attendent cet article sur cet emplacement. Information de lecture, pas une condition d'alerte. |
| `date_derniere_alerte` | Datetime | Date du dernier courriel mis en file (ou du dernier acquittement) pour ce couple. |

Contraintes et tri :

- contrainte SQL `dss_stock_alert_unique` : `unique(product_id, location_id)`.
  Elle protège aussi contre deux crons qui créeraient le même couple en
  parallèle ;
- ordre `_order = "qty_actuelle asc, id"` : les quantités les plus basses
  d'abord, puis un ordre stable par identifiant.

## 3. Niveaux

`_niveau(qty, seuil)` classe la quantité avec la tolérance d'arrondi du module
(`float_compare`, deux décimales) :

| Quantité constatée | Niveau | Sens |
|---:|---|---|
| `quantité <= 0` | `rupture` | Aucun stock positif à cet emplacement. |
| `0 < quantité <= seuil` | `bas` | Stock restant au seuil ou en dessous. |
| `quantité > seuil` | `ok` | Stock au-dessus du seuil. |

Le seuil vient de `_get_seuil()` (paramètre `dss.seuil_stock_bas`, défaut `20`).
Une valeur absente, vide, non numérique ou négative retombe sur `20`.

Les DSS en attente ne changent pas le niveau. Elles servent au courriel de
rupture, qui peut demander un réapprovisionnement quand au moins une DSS attend
l'article.

## 4. `niveau` et `niveau_notifie`

Les deux champs sont séparés volontairement :

- `niveau` décrit le stock réel constaté ;
- `niveau_notifie` décrit ce qui a déjà été signalé.

Cette séparation évite de perdre une alerte quand aucun destinataire n'est
joignable : `niveau` reste `bas` ou `rupture`, `niveau_notifie` reste `ok`, et
le passage suivant réessaie.

Transitions appliquées par `_traiter_couple()` :

| Situation | Effet sur `niveau_notifie` | Courriel |
|---|---|---|
| Niveau `ok` | Ramené à `ok` (réarmement) | Aucun |
| Niveau `bas`, `niveau_notifie = ok` | Reste `ok` jusqu'à la mise en file | Un courriel « Stock faible » |
| Niveau `rupture`, `niveau_notifie != rupture` | Reste inchangé jusqu'à la mise en file | Un courriel « Rupture de stock » |
| `rupture` → `bas` | Ramené à `bas` sans attendre de courriel | Aucun |
| Niveau inchangé et déjà notifié | Inchangé | Aucun |
| Couple sorti de la fenêtre de surveillance | `niveau` et `niveau_notifie` ramenés à `ok` | Aucun |

Après une mise en file réussie, `niveau_notifie` reçoit le niveau du courriel
(`bas` ou `rupture`) et `date_derniere_alerte` reçoit l'heure courante.

## 5. Moteur `run_check()`

`run_check()` recalcule tous les couples et retourne uniquement ceux qui sont
« à signaler ». Il ne crée aucun courriel.

```text
run_check()
|-- _perimetre_couples()   1 requete SQL : couples a surveiller
|-- _calculer_stocks()     1 read_group : quantite par couple
|-- _dss_en_attente()      1 requete SQL : references DSS engagees
|-- _get_seuil()           parametre systeme
|-- search([])             toutes les alertes existantes, en un dict
|-- libelles article/emplacement lus en une fois (prefetch)
|-- couples hors perimetre : remise a ok/ok, sans courriel
`-- pour chaque couple : _traiter_couple() dans un savepoint
    `-- retourne (niveau, ligne) si le couple est a signaler
```

Détail des étapes :

| Méthode | Rôle |
|---|---|
| `_perimetre_couples()` | Couples issus des lignes de DSS créées pendant les `_get_jours()` derniers jours (défaut `90`), pour un article de type `product`, un emplacement `internal`, un sens qui consomme du stock (`Sortie`, `Transfert`, `Sortie + Entree`) et une demande non rejetée. Une seule requête SQL. |
| `_calculer_stocks(couples)` | Somme `stock.quant.qty` par couple, avec `read_group` en `sudo()`. Emplacement exact, sans sous-emplacements, sans déduction des DSS en attente ni des réservations. Un couple sans quant vaut `0.0`. |
| `_dss_en_attente(couples)` | Références des DSS qui consomment du stock et dont l'état n'est ni `brouillon` ni `rejete`, ni un état après validation Magasin (`attente_validation_finale`, `attente_retour`, `saisie_retour`, `retour_effectue`, `approuve`, `cloture`). Une seule requête SQL ; les reliquats comptent. Voir [le figeage du stock](../04-workflow/05-stock-fige-validation-magasin.md). |
| `_traiter_couple(couple, qty, seuil, dss_refs, alerte=None, noms=None)` | Met à jour la ligne existante, ou la crée dans un savepoint si elle manque. N'écrit que si une valeur change. Ne touche pas `niveau_notifie` pour un couple à signaler. |
| `run_check()` | Orchestration. Chaque couple est traité dans un `savepoint` : une erreur n'arrête pas les autres. |

Le dictionnaire des alertes existantes et les libellés sont construits une
seule fois : `_traiter_couple()` ne fait plus de `search` par couple. La
création d'un couple absent garde son propre savepoint (création concurrente
absorbée par `IntegrityError`).

Résultat retourné :

```python
{
    "bas": [ligne, ...],
    "rupture": [ligne, ...],
}
```

Chaque `ligne` contient `alert` (enregistrement `dss.stock.alert`), `product`,
`location`, `qty`, `seuil`, `dss_refs` (liste de références) et `nb_dss`.

## 6. Cron

La tâche planifiée **« DSS : alertes de stock »** est déclarée dans
[`data/dss_stock_alert_cron.xml`](../../data/dss_stock_alert_cron.xml) avec
`noupdate="1"` (un intervalle modifié à la main n'est pas écrasé par `-u`) :

| Réglage | Valeur |
|---|---|
| Modèle / méthode | `dss.stock.alert` / `cron_check_stock` |
| Fréquence | Toutes les 1 heure |
| Exécutions | Illimitées (`numbercall = -1`) |
| `doall` | `False` : les heures manquées ne sont pas rejouées |
| Utilisateur | `base.user_root` |

`cron_check_stock()` est le seul point d'entrée du cron. Il appelle
`run_check()`, puis `_envoyer_courriels(resultat)`, puis journalise un résumé :
nombre d'articles en stock bas, nombre en rupture, nombre de courriels mis en
file. Il retourne `{'bas': n, 'rupture': n, 'mails': n}`.

Aucun XML de cron n'est déclaré dans un autre fichier : le bloc 4 a livré ce
fichier et la vue de consultation.

## 7. Courriels

`_envoyer_courriels(resultat)` crée **au plus un courriel logique par niveau et
par exécution** :

| Niveau | Sujet | Tableau |
|---|---|---|
| `bas` | `Stock faible - N article(s)` | Article / Emplacement / Stock actuel / Seuil |
| `rupture` | `Rupture de stock - N article(s)` | Article / Emplacement / Stock / DSS en attente |

Règles appliquées :

- un niveau sans ligne n'envoie rien ;
- les destinataires sont les utilisateurs actifs des groupes **DSS / Magasin**
  et **DSS / Chef Magasin**, adresses nettoyées, sans doublon, adresse vide
  ignorée (`_destinataires()`, qui réutilise `_dss_group_emails()` de
  `dss.request`) ;
- un seul `mail.mail` porte toutes les adresses (`email_to` joint par virgule),
  pas un mail par destinataire ;
- le corps est rendu par les templates QWeb de
  [`dss_stock_alert_mail.xml`](../../data/dss_stock_alert_mail.xml) ; `t-esc`
  échappe tout nom venu de la base ;
- jusqu'à dix références DSS par article, puis « et N autres » ;
- si au moins une DSS attend, le corps ajoute : « Merci de faire un
  réapprovisionnement : des DSS sont en attente. » ;
- aucun lien et aucun logo : `web.base.url` vaut une adresse de bouclage sur
  cette installation ;
- `niveau_notifie` et `date_derniere_alerte` sont écrits **après** la création
  réelle du `mail.mail`, dans le même savepoint. Un échec de rendu ou de mise
  en file ne change rien, journalise un avertissement (une fois par exécution)
  et laisse le prochain passage réessayer ;
- une erreur sur un niveau n'empêche pas l'envoi de l'autre ;
- aucun journal `dss.notification.log` n'est écrit : ce journal exige une DSS
  (`request_id` requis). La ligne `dss.stock.alert` sert de trace.

Un courriel « mis en file » n'est pas un courriel « envoyé » : la file Odoo
(`mail.mail`) doit être traitée par le cron **Email Queue Manager** et un
serveur SMTP doit être configuré. Voir
[courriels et SMTP](../06-integrations/01-email-smtp.md).

## 8. Consultation et droits

La vue de liste et le formulaire sont en lecture seule. Le menu **Alertes de
stock** est réservé aux groupes Magasin et Chef Magasin, avec les filtres
**Faible**, **Rupture** et **Tous sauf OK**. Voir
[la vue d'ensemble des vues](../03-views/00-vue-ensemble.md) et
[les menus](../03-views/04-menus.md).

L'ACL est en lecture seule pour ces deux groupes
([`security/ir.model.access.csv`](../../security/ir.model.access.csv)) : seul
le cron, en `sudo()`, écrit les lignes.

## 9. Paramètres

| Clé | Rôle | Défaut |
|---|---|---|
| `dss.seuil_stock_bas` | Seuil de « stock bas ». | `20` |
| `dss.alerte_stock_jours` | Fenêtre de surveillance, en jours (pas un délai de rappel). | `90` |

Les deux valeurs sont chargées avec `noupdate="1"` dans
[`data/dss_stock_alert_data.xml`](../../data/dss_stock_alert_data.xml). Une
valeur absente, vide ou illisible retombe sur le défaut ; `_get_jours()` refuse
aussi `0` et les valeurs négatives.

## 10. Limites connues

- La surveillance dépend du cron horaire : un mouvement de stock n'est pas
  reflété en temps réel dans la liste.
- Le périmètre dépend de la date de création des DSS : un article jamais
  demandé pendant la fenêtre n'est pas surveillé.
- La quantité lue est celle du quant, sans projection des DSS en attente.
  `nb_dss_attente` est une information, pas une réservation.
- Le cron ne renvoie pas un niveau déjà notifié. Si le courriel est perdu
  après la mise en file, il n'est pas recréé automatiquement.
- Les niveaux, le regroupement et le réessai sont couverts par
  [`tests/test_dss_stock_alert.py`](../../tests/test_dss_stock_alert.py).

## 11. Fiche de mémorisation

| Repère | À retenir |
|---|---|
| Unité de suivi | Un couple article + emplacement exact, protégé par la contrainte `dss_stock_alert_unique`. |
| Niveaux | `rupture` si `qty <= 0`, `bas` si `0 < qty <= seuil`, sinon `ok`. |
| Double état | `niveau` = constat, `niveau_notifie` = dernier signalement réel ; le second permet le réessai. |
| Moteur | `run_check()` : une requête par étape, savepoint par couple, écriture seulement si une valeur change. |
| Cron | « DSS : alertes de stock », chaque heure, `cron_check_stock()`. |
| Courriels | Un « Stock faible » et un « Rupture » maximum par passage, groupés, sans lien ni logo. |
| Trace | `dss.stock.alert` remplace `dss.notification.log`, qui exige une DSS. |
| Source | [`models/dss_stock_alert.py`](../../models/dss_stock_alert.py). |
