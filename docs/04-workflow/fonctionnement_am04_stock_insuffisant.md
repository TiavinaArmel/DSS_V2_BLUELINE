# Fonctionnement AM-04 : stock insuffisant et blocage de l'envoi

AM-04 traite les demandes dont une quantité dépasse le stock disponible. Depuis
la version `2.34` (AM-04 2/2), le module **signale** le manque après
l'enregistrement et **refuse l'envoi** tant que le stock ne couvre pas les
lignes. La scission de la demande, le reliquat et l'attente de stock sont
supprimés.

Résumé des règles :

- la saisie reste libre : aucune alerte pendant la frappe ;
- après l'enregistrement, une ligne en manque devient rouge et un bandeau
  explique le manque, article par article ;
- le bouton « Soumettre » refuse l'envoi tant qu'une ligne manque de stock,
  avec le même message ;
- la validation Magasin ne sort jamais plus que le stock réellement présent.

## 1. Les éléments en jeu

| Élément | Rôle |
|---|---|
| `qty_dispo` | Disponibilité calculée pour une ligne, depuis les quantités de stock à l'emplacement source exact. |
| `qty_dispo_affichee` | Colonne unique « Qté dispo » : le stock actuel avant la validation Magasin, la valeur figée ensuite. |
| `manque_enreg` | Manque écrit à la sauvegarde. Il colore la ligne en rouge. |
| `alerte_enreg` | Message de manque de la ligne, écrit à la sauvegarde. |
| `a_manque_stock` | Vrai si au moins une ligne enregistrée manque de stock. Pilote le bandeau. |
| `resume_alerte` | Texte du bandeau : une phrase par article, puis un conseil unique. |
| `dss_origine_id`, `is_reliquat` | Données historiques des anciens reliquats. Lecture seule, invisibles, aucune règle ne s'appuie dessus. |

```text
Pour chaque ligne qui consomme du stock :

manque = quantité demandée - quantité disponible

si manque <= 0 : pas d'alerte
si manque > 0  : ligne rouge + phrase dans le bandeau
```

Le calcul compare avec une précision de deux décimales. L'emplacement est
l'emplacement source exact : ses sous-emplacements ne sont pas additionnés.
Le stock est lu en `sudo()` : un demandeur sans droits Inventory ne reçoit pas
d'`AccessError`.

Une ligne à numéro de série passe par `_dss_qty_disponible_ligne()`, point
d'extension prévu pour compter plus tard le numéro précis. Aujourd'hui, cette
méthode renvoie le stock de l'article.

## 2. Quand l'alerte apparaît-elle ?

Pendant la saisie, rien ne change : aucun `@api.onchange` ne calcule le
manque. Le contrôle a lieu après l'enregistrement.

```text
Saisie de la quantité
        |
        +--> pas encore enregistrée : aucune alerte
        |
        v
Enregistrement de la DSS ou d'une ligne
        |
        v
_dss_lignes_en_manque() relit le stock de l'emplacement exact
        |
        +--> toutes les lignes couvertes : pas de bandeau, pas de rouge
        |
        +--> au moins une ligne en manque :
                 ligne rouge + manque_enreg
                 bandeau + resume_alerte
```

Le bandeau et le rouge représentent donc le dernier enregistrement. Un
mouvement de stock ne les met pas à jour à lui seul.

## 3. Le bandeau et son message

Le bandeau est un bloc `alert alert-danger`, affiché sur la fiche tant que
`a_manque_stock` est vrai et que la validation Magasin n'est pas passée.

Message, une phrase par article :

```text
Le stock n'est pas suffisant pour l'article X : la quantité disponible est N, il manque M.
```

Puis le conseil, une seule fois :

```text
Veuillez modifier la quantité demandée de cet article si vous voulez quand même faire la demande, ou attendre le réapprovisionnement.
```

Le conseil passe au pluriel (« de ces articles ») dès qu'il y a plusieurs
articles en manque. Les quantités sont écrites sans décimale inutile : `64`,
et non `64.0`.

Exemple à deux articles :

```text
Le stock n'est pas suffisant pour l'article [E-COM08] Apple In-Ear Headphones : la quantité disponible est 18, il manque 2.
Le stock n'est pas suffisant pour l'article [1] Ice Cream : la quantité disponible est 0, il manque 3.
Veuillez modifier la quantité demandée de ces articles si vous voulez quand même faire la demande, ou attendre le réapprovisionnement.
```

Le message est construit par `_dss_message_manque()`, utilisé à la fois par le
bandeau et par le refus d'envoi : les deux textes sont toujours identiques.

## 4. Refus de l'envoi

`action_soumettre()` appelle `_dss_controles_avant_envoi()` après les contrôles
habituels (champs obligatoires, quantités positives). Si une ligne manque de
stock, l'action lève une `ValidationError` avec le message du bandeau :
la demande reste en `brouillon` et aucun courriel de soumission n'est émis.

Le contrôle relit le stock **au moment du clic** : un bandeau périmé ne peut
pas laisser passer un envoi.

Dans Odoo 10, le client Web enregistre la fiche avant d'exécuter un bouton
d'en-tête : `execute_action()` de
`web/static/src/js/views/form_widgets.js` appelle `recursive_save()` puis
l'action. Le bandeau est donc déjà à jour quand l'erreur s'affiche. Cette
règle est vérifiée dans le code du client, pas à la main dans le navigateur.

## 5. Correction, envoi et recalcul

Après correction des quantités, le nouvel enregistrement remet
`manque_enreg` à zéro, vide `resume_alerte` et remet `a_manque_stock` à faux :
le bandeau et le rouge disparaissent. L'envoi passe alors normalement.

Après l'envoi, le stock n'est plus recalculé pour le bandeau : les quantités
sont en lecture seule. Le rafraîchissement continue néanmoins jusqu'au
figement de la validation Magasin, parce que le courriel de rupture d'une
demande engagée en dépend (voir § 7). Il s'arrête dès que
`date_stock_fige` est renseignée ou que la demande a dépassé la validation
Magasin.

Le recalcul est aussi déclenché par l'ajout et la suppression d'une ligne et
par un changement d'emplacement source. Les écritures internes passent par
`sudo()` et la clé de contexte `dss_alerte_stock_refresh` évite la récursion.

## 6. Validation Magasin

`action_valider_magasin()` appelle `_dss_plafonner_avant_validation()` : chaque
`qty_sortie` est ramenée au stock réellement disponible par
`_dss_plafonner_sorties()`, et une note de chatter explique le plafond. Un
appel direct, un import ou un script ne peuvent donc pas créer de stock
négatif : les générateurs de mouvements rejouent le plafond avant de créer le
picking.

La sortie plafonnée reste valide : la demande continue son circuit normal.
Aucun refus lié au stock, aucun reliquat, aucune attente de réapprovisionnement
ne sont créés.

## 7. Notifications

### A. Courriel de rupture lié à une demande

Après un enregistrement, si une demande qui consomme du stock est engagée
(pas en brouillon, clôturée ou rejetée) et qu'une quantité manque,
`_rafraichir_alerte_stock()` peut mettre en file un courriel de rupture lié à
cette DSS.

- Destinataires : utilisateurs actifs et adressables des groupes
  **DSS / Magasin** et **DSS / Chef Magasin**.
- Le courriel indique les articles, quantités demandées, disponibles et
  manquantes.
- Une resauvegarde sans changement du manque ne répète pas le même courriel.
- Quand le manque disparaît, `rupture_signature` est effacée : une rupture
  ultérieure, même identique, est de nouveau notifiée.

Ce courriel ne crée aucun bouton et ne propose aucun réapprovisionnement
automatique.

### B. Autres courriels

Les courriels de soumission, de validation Chef, de validation Stock et de
clôture ne changent pas ; ils sont décrits dans la fiche
[notifications DSS](../02-models/06-dss-notifications.md).

## 8. AM-04 et AM-12 : ne pas les confondre

| AM-04 | AM-12 |
|---|---|
| Alerte contextualisée par une ligne et une demande DSS. | Surveillance consolidée par article et emplacement. |
| Le bandeau et les lignes sont rafraîchis après la sauvegarde de la demande ou de ses lignes. | Le contrôle est lancé par un cron horaire. |
| Bloque l'envoi tant que le stock manque ; ne crée aucune DSS. | Ne crée, ne modifie ni ne bloque aucune DSS. |
| Courriel de rupture à l'enregistrement d'une demande engagée. | Courriels groupés « stock bas » et « rupture » selon les niveaux détectés. |

Pour le suivi périodique global, consulter le guide de
[fonctionnement des alertes AM-12](../06-integrations/fonctionnement_alerte_stock.md).

## 9. Repères pour l'utilisateur

1. **Je vois une ligne rouge** : après le dernier enregistrement, la quantité
   demandée dépasse le stock constaté.
2. **Je lis le bandeau** : il nomme chaque article, son stock disponible et la
   quantité manquante.
3. **« Soumettre » est refusé** : je corrige la quantité demandée, ou j'attends
   le réapprovisionnement.
4. **J'enregistre** : le bandeau et le rouge disparaissent dès que le stock
   couvre la demande.
5. **Aucune notification ne garantit une livraison email** : vérifier l'état
   du mail dans Odoo et la configuration SMTP si nécessaire.

## 10. Sources du projet

- [`dss_request_line.py`](../../models/dss_request_line.py) : `qty_dispo`,
  `qty_dispo_affichee`, `manque_enreg` et `alerte_enreg`.
- [`dss_request.py`](../../models/dss_request.py) : `_rafraichir_alerte_stock()`
  et les champs `a_manque_stock` / `resume_alerte`.
- [`dss_request_stock.py`](../../models/dss_request_stock.py) :
  `_dss_lignes_en_manque()`, `_dss_message_manque()`,
  `_dss_controles_avant_envoi()` et le plafond de la validation Magasin.
- [`dss_request_workflow.py`](../../models/dss_request_workflow.py) : appel du
  contrôle dans `action_soumettre()`.
- [`dss_notification.py`](../../models/dss_notification.py) : courriel de
  rupture.
- [`dss_request_views.xml`](../../views/dss_request_views.xml) : bandeau,
  couleurs de lignes et onglet Articles.
- [Cycle de vie](00-cycle-de-vie.md), [Validation Stock](03-validation-magasin.md)
  et [notifications DSS](../02-models/06-dss-notifications.md).
