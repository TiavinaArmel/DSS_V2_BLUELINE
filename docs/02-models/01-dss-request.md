# Modèle `dss.request`

## 1. Rôle

`dss.request` est le modèle persistant de l'en-tête d'une demande. Il porte les références métier, les emplacements, le type d'intervention, les états, les signataires et la relation vers les lignes. Les actions de workflow et les traitements associés sont ajoutés dans des extensions séparées.

## 2. Champs

| Champ | Type Odoo | Attributs visibles dans le code | Description |
|---|---|---|---|
| `name` | `Char` | `copy=False`, `readonly=True`, défaut `/` | Numéro produit par la séquence `dss.request` dans `create()`. |
| `state` | `Selection` | Défaut `brouillon` | État du workflow; clés listées ci-dessous. |
| `bci` | `Char` | Aucun `required=True` | Référence administrative; les espaces extérieurs sont supprimés et la valeur non vide doit être unique. |
| `partner_id` | `Many2one(res.partner)` | Aucun `required=True` | Client de l'intervention. |
| `lieu_intervention` | `Char` | Aucun `required=True` | Lieu saisi pour l'intervention. |
| `date_intervention` | `Date` | Défaut `fields.Date.today` | Date prévue/renseignée pour l'intervention. |
| `demandeur_id` | `Many2one(res.users)` | `required=True`, `readonly=True`, `copy=False` | Propriétaire de la DSS, déterminé à la création depuis l'utilisateur cible ou `dss_user_id`. |
| `service_demandeur_id` | `Many2one(dss.service)` | Défaut depuis `_dss_service_for_user()`; `readonly` dans la vue | Service DSS affecté automatiquement : affiliation `dss_demandeurs_ids` d'abord, sinon service dont l'utilisateur est `dss_chef_id` (le Chef est un demandeur légitime). Les corrections par un administrateur après soumission sont tracées dans le chatter. |
| `is_current_user_chef` | `Boolean` | Calculé, non stocké | Indicateur d'affichage; vrai lorsque l'utilisateur courant est le Chef DSS configuré sur le service, ou son suppléant actif depuis 2.25. L'autorisation est revérifiée par le workflow. |
| `current_user_titulaire_absent` | `Boolean` | Calculé, non stocké | Vrai lorsque l'utilisateur courant est le titulaire d'une délégation active (2.26); masque les boutons Chef, dont l'action est refusée côté serveur. |
| `can_auto_valider_chef` | `Boolean` | Calculé, non stocké | Depuis 2.27, vrai lorsque l'utilisateur courant est à la fois le demandeur et le Chef DSS de son service, Chef actif, sans délégation active dont il est le titulaire. Pilote la visibilité du bouton « Valider ma propre demande » et masque « Soumettre » ; le serveur refait le contrôle avant d'enchaîner la transition. |
| `location_id` | `Many2one(stock.location)` | Domaine `usage = internal` | Emplacement source. |
| `location_dest_id` | `Many2one(stock.location)` | Domaine `usage = internal` | Destination interne, notamment pour `appro_distant`. |
| `type_intervention` | `Selection` | Six valeurs | Catégorie métier qui détermine le sens calculé. |
| `sens_mouvement` | `Char` | `compute`, `store=True`, `readonly=True` | Sens de stock dérivé du type d'intervention. |
| `picking_id` | `Many2one(stock.picking)` | `readonly=True` | Lien vers le dernier picking affecté par les méthodes DSS. |
| `picking_retour_cloture_id` | `Many2one(stock.picking)` | `readonly=True`, `copy=False` | Picking entrant qui réintègre les retours des interventions de sens `Sortie` à l'emplacement d'origine. |
| `has_ecart` | `Boolean` | `readonly=True` | À la validation Stock, compare sortie + retour à la demande; à la clôture des interventions de sortie seule, compare installé + retour à la demande, à deux décimales près. |
| `is_qty_modified` | `Boolean` | Défaut `False`, `readonly=True`, `copy=False` | Indique que le wizard de modification des quantités a été confirmé. |
| `motif_rejet` | `Text` | Aucun | Motif reporté depuis le wizard de rejet. |
| `line_ids` | `One2many(dss.request.line)` | Relation inverse `request_id` | Lignes de la demande. |
| `line_stock_validation_ids` | `One2many(dss.request.line)` | Inverse `request_id`, `readonly=True`, `copy=False` | Seconde vue en lecture seule des lignes, pour l'onglet « Stock à la validation ». |
| `dss_origine_id` | `Many2one(dss.request)` | `readonly=True`, `copy=False`, `ondelete='set null'` | Depuis 2.28, DSS d'origine d'un reliquat créé par « Scinder la demande ». |
| `reliquat_ids` | `One2many(dss.request)` | Inverse `dss_origine_id`, `readonly=True` | Depuis 2.28, reliquats issus de la demande, listés dans l'onglet « Reliquats » (masqué tant qu'il est vide). |
| `is_reliquat` | `Boolean` | Défaut `False`, `readonly=True`, `copy=False` | Depuis 2.28, vrai sur la DSS créée pour la quantité qui manquait. Porte le refus de validation Stock tant que le stock est insuffisant. |
| `notifie_stock` | `Boolean` | Défaut `False`, `readonly=True`, `copy=False` | Depuis 2.28, posé par la tâche planifiée après l'alerte de réapprovisionnement; évite une seconde notification pour le même reliquat. |
| `stock_suffisant` | `Boolean` | `compute`, `search`, non stocké | Depuis 2.28, vrai si chaque ligne vérifie `qty_dispo >= qty_demandee`. Filtrable dans la recherche via `_search_stock_suffisant()`. Depuis 2.30, sur un reliquat, la disponibilité comparée est diminuée du stock encore promis à la DSS d'origine (`_dss_qty_attendue_origine()`). |
| `stock_alert` | `Char` | `compute`, non stocké | Depuis 2.28, concaténation des `stock_alert` des lignes. Conservé pour compatibilité; aucune vue ne l'utilise depuis 2.29. |
| `a_scinder` | `Boolean` | Défaut `False`, `readonly=True`, `copy=False` | Depuis 2.29, vrai si au moins une ligne **enregistrée** manque de stock. Écrit à la sauvegarde; pilote seul le bandeau et le bouton « Scinder la demande ». Depuis 2.30, il exige en plus une ligne servable (`dispo > 0`) : un reliquat qui attend son réapprovisionnement n'affiche plus un bouton de scission inutilisable. |
| `resume_alerte` | `Text` | `readonly=True`, `copy=False` | Depuis 2.29, un `alerte_enreg` par ligne (« article : Seulement X dispo… »), écrit à la sauvegarde; détail affiché dans le bandeau. |
| `rupture_signature` | `Char` | `readonly=True`, `copy=False` | Depuis 2.31, couples `(article, manque)` de la dernière rupture notifiée au magasin. Effacé dès que le manque disparaît, pour qu'une nouvelle rupture, même identique, soit de nouveau notifiée. |
| `signataire_demandeur_id` | `Many2one(res.users)` | `readonly=True`, `copy=False` | Acteur ayant soumis la demande; distinct du propriétaire `demandeur_id`. |
| `date_soumission` | `Datetime` | `readonly=True`, `copy=False` | Horodatage de soumission. |
| `signataire_chef_id` | `Many2one(res.users)` | `readonly=True` | Utilisateur ayant validé l'étape Chef. |
| `date_validation_chef` | `Datetime` | `readonly=True` | Horodatage de validation Chef. |
| `validation_chef_pour_id` | `Many2one(res.users)` | `readonly=True`, `copy=False` | Depuis 2.27, titulaire remplacé lorsque la validation Chef a été faite par son suppléant ; sert la mention « Validé par X à la place de Y » du PDF. Vaut `False` pour une validation en titulaire et pour une auto-validation. |
| `auto_validee_chef` | `Boolean` | `readonly=True`, `copy=False`, protégé | Depuis 2.27, vrai lorsque le Chef a validé sa propre demande, par l'assistant d'auto-validation ou par « Soumettre » ; affiché dans la fiche et filtrable. |
| `signataire_magasin_id` | `Many2one(res.users)` | `readonly=True` | Utilisateur ayant validé l'étape Stock. |
| `date_validation_magasin` | `Datetime` | `readonly=True` | Horodatage de validation Stock. |
| `date_stock_fige` | `Datetime` | `readonly=True`, `copy=False` | Date du figeage du stock à la validation Magasin. Marqueur technique ; les DSS validées avant le correctif n'en ont pas. Voir [le figeage du stock](../04-workflow/05-stock-fige-validation-magasin.md). |

Les champs métiers de soumission ne portent pas `required=True` dans le modèle; l'action de soumission les vérifie au moment du changement d'état.

## 3. Méthodes du fichier de base

| Méthode | Décorateur | Rôle |
|---|---|---|
| `_compute_sens_mouvement` | `@api.depends('type_intervention')` | Associe chaque type au sens correspondant. |
| `_onchange_type_intervention_lines` | `@api.onchange('type_intervention')` | Met à jour `qty_demandee_readonly` des lignes pour un retour matériel. |
| `create` | `@api.model` | Détermine le demandeur cible, lui affecte son service via `_dss_service_for_user()` et génère le numéro DSS si `name` vaut `/`. |
| `_dss_service_for_user` | `@api.model` | Résout le service d'un utilisateur : affiliation `dss_demandeurs_ids` en priorité, sinon service dont il est le Chef (`dss_chef_id`). |
| `_default_service_demandeur` | `@api.model` | Préremplit le service de l'utilisateur courant via `_dss_service_for_user()`, s'il en a un. |
| `write` | `@api.multi` | Réserve la modification du service au superuser/administrateur, trace les changements après soumission et refuse toute écriture hors brouillon (verrou d'état, voir § 5 ter). |
| `_onchange_location_id_qty_standard` | `@api.onchange('location_id')` | Recalcule la disponibilité des articles pour l'emplacement sélectionné. |
| `_onchange_location_id_lot_id` | `@api.onchange('location_id')` | Depuis 2.33, vide les numéros de série absents du nouvel emplacement source. |
| `_dss_format_quantite` | `@api.model` | Formate une quantité sans décimale inutile (`64.0` devient `64`) pour les messages d'alerte et la scission. |
| `_dss_lignes_en_manque` | `@api.multi` | Retourne les lignes dont `qty_manquante > 0` (calculée à la lecture). Utilisée par la tâche planifiée; `action_scinder()` relit désormais le stock ligne par ligne. |
| `_dss_qty_attendue_origine` | `@api.multi` | Depuis 2.30, quantité que la DSS d'origine (et toute sa chaîne) doit encore sortir, par article, tant qu'elle n'a pas validé sa sortie (`brouillon`, `valide_chef`, `valide_magasin`), qu'elle consomme du stock et qu'elle porte sur le même emplacement. Sert de réserve à `_dss_qty_disponible()`, `_compute_stock_suffisant()` et au filtre `_search_stock_suffisant()`. |
| `_compute_stock_suffisant` | `@api.depends('line_ids.qty_dispo', 'line_ids.qty_demandee', ...)` | Agrège les quants en **une** requête `read_group` pour tout le recordset, puis compare chaque ligne. Aucune requête par ligne dans la liste. Depuis 2.33, une ligne à `lot_id` compare `1` ou `0` (quant libre par lot) au lieu du stock total. |
| `_search_stock_suffisant` | `@api.model` | Rend `stock_suffisant` filtrable par une requête SQL unique (voir § 5 quinquies). Depuis 2.33, la branche des lignes à `lot_id` teste l'existence d'un quant libre par lot. |
| `_compute_stock_alert` | `@api.depends('line_ids.stock_alert', ...)` | Concatène les alertes calculées de lignes; plus utilisé par aucune vue depuis 2.29. |
| `_rafraichir_alerte_stock` | `@api.multi` | Écrit `manque_enreg` et `alerte_enreg` des lignes, puis `a_scinder` et `resume_alerte` de la demande, en `sudo()` et sous la clé de contexte `dss_alerte_stock_refresh`. Appelée à la fin de `create()` et `write()` de `dss.request`, à la fin de `create()`, `write()` et `unlink()` de `dss.request.line`, et par `action_scinder()`. Depuis 2.31, elle appelle aussi `_dss_notify_rupture_stock()` quand une demande engagée manque de stock. |

Les méthodes de transition sont documentées dans [le workflow](03-dss-request-workflow.md).
Le circuit des numéros de série (champs de ligne, contrôles, mouvement et
scission) est décrit dans
[le guide AM-03](../04-workflow/fonctionnement_am03_numeros_de_serie.md).

La validation Stock utilise `is_qty_modified` pour distinguer une validation directe d'une validation confirmée par le wizard de quantités. En validation directe, `qty_sortie` reprend `qty_demandee` et `qty_retour` est remis à zéro.

La contrainte SQL et `_check_unique_bci()` interdisent les BCI dupliqués. `create()` et `write()` retirent les espaces en début/fin et transforment une valeur vide en valeur nulle avant contrôle; la comparaison reste sensible à la casse.

## 4. Machine à états

```text
brouillon --soumettre--> valide_chef --valider Chef--> valide_magasin
valide_magasin --valider Stock--> approuve --cloturer--> cloture
valide_chef --rejeter--> rejete
valide_magasin --rejeter--> rejete
attente_validation_finale --rejeter (double validation)--> brouillon
rejete --renvoi par un Chef--> brouillon
```

Le code ne déclare pas de transition Sécurité pour `dss.request`.

## 5. Valeurs de `state`

| Clé | Libellé défini dans le modèle | Acteur/action observé(e) |
|---|---|---|
| `brouillon` | Brouillon | État initial; soumission depuis le formulaire. |
| `valide_chef` | Validation Chef | Étape présentée au groupe Chef. |
| `valide_magasin` | Validation Stock | Étape présentée au groupe Magasin. |
| `attente_retour` | En attente de retour | Nouveau Basculement après sa sortie initiale. |
| `saisie_retour` | Saisie du retour | Saisie Magasin des retours et observations. |
| `retour_effectue` | Retour effectué | Picking entrant terminé, avant clôture Magasin. |
| `approuve` | Approuvé | Après génération des mouvements par l'action Stock pour les autres types et les anciens Basculements. |
| `cloture` | Clôturé | État défini par le wizard de clôture. |
| `rejete` | Rejeté | État défini par l'action de rejet. |

Les libellés sont accentués depuis la version `2.18` et déclarés en chaînes Unicode (`u"..."`), car Odoo 10 s'exécute en Python 2 et ces libellés sont sérialisés en JSON vers le navigateur.

## 5 bis. Verrouillage du retour Basculement

Depuis 2.19, `_check_basculement_return_readonly()` protège l'en-tête des nouveaux Basculements pendant `attente_retour`, `saisie_retour`, `retour_effectue` et `cloture`. Pendant la saisie, le Magasin ne peut écrire que `line_ids` ; chaque commande est ensuite contrôlée dans le modèle de ligne. Les champs `picking_retour_id`, `signataire_retour_id` et `date_confirmation_retour` ne sont autorisés que par le contexte technique de confirmation. Les autres interventions et les anciens Basculements `approuve` ne sont pas concernés.

## 5 ter. Verrou d'état des écritures (depuis 2.20)

`write()` appelle `_check_locked_state_write()` après le garde-fou du champ `state`. Une demande qui n'est plus en `brouillon` refuse toute modification, afin qu'un appel RPC, un import ou un script ne puisse pas réécrire le client, l'emplacement ou un signataire hors circuit.

| Cas autorisé | Justification |
|---|---|
| Superutilisateur (`uid = 1`) | Maintenance et tests. |
| Administrateur système (`base.group_system`) | Corrections d'affectation demandeur/service, déjà contrôlées et tracées dans le chatter ; le champ `state` reste protégé séparément. |
| Magasin à l'étape `valide_magasin` | Il prépare la sortie, ajuste les quantités et signe sa validation. |
| Magasin à `saisie_retour`, avec `line_ids` seul | Enregistrement du formulaire de retour Basculement ; chaque ligne est contrôlée par `dss.request.line.write()`. |
| Champs `message_*` seuls | Compteurs techniques du chatter, sans donnée métier. |
| Contexte `dss_workflow_write` / `dss_return_confirmation` | Écritures internes des actions du circuit et de la confirmation du retour, posées uniquement côté serveur. |

Toute autre écriture lève une `AccessError` invitant à repasser la demande en brouillon. Les actions du workflow utilisent `_dss_write_workflow(vals)` pour leurs champs techniques (signatures, motif de rejet, réinitialisations) ; le contexte correspondant n'est jamais fourni par le client Web.

## 5 quater. Fondations de la double validation (version 2.23)

Ces éléments ont été posés sans logique de flux : ni bouton, ni transition, ni assistant de validation finale. Le circuit a été câblé en 2.24 (validation finale et retour), 2.26 (rejet final) et 2.27 (auto-validation).

| Élément | Contenu |
|---|---|
| État | `attente_validation_finale` (« Attente validation finale »), ajouté à la sélection `state` après `valide_magasin`. |
| `double_validation_requise` | Booléen stocké, recopié depuis l'emplacement ; `create()` ignore une valeur forcée par un non-administrateur. |
| Champs de validation finale | `signataire_validation_finale_id`, `date_validation_finale`, `validation_finale_pour_id` (« pour le compte de »), `retourne_par_validation_finale`, `nombre_retours_validation_finale`, `motif_retour_validation_finale`, `auto_validee_chef`. |
| Magasin validé par / date | Aucun champ ajouté : `signataire_magasin_id` et `date_validation_magasin` sont réutilisés. |
| Champs protégés | `_DSS_PROTECTED_FIELDS` énumère 15 champs depuis 2.27 (signatures, dates dont `validation_chef_pour_id`, `double_validation_requise`, indicateurs de retour dont `auto_validee_chef`) ; `write()` refuse toute écriture directe hors méthodes officielles et hors superutilisateur. |
| Lignes | `dss.request.line._check_locked_quantity_write` n'autorisait déjà que `brouillon` et `valide_magasin` : `attente_validation_finale` est donc verrouillé sans modification de code (vérifié par test). |

Le verrou d'état des versions précédentes est conservé ; il couvre désormais aussi le nouvel état.

## 5 quinquies. Stock insuffisant, scission et reliquat (versions 2.28 et 2.29)

Le module n'interdit plus une quantité supérieure au stock : il la signale **après enregistrement**, permet de la scinder et suit le reliquat jusqu'au réapprovisionnement.

| Élément | Comportement |
|---|---|
| Alerte écrite | `_rafraichir_alerte_stock()` recopie le contrôle dans des champs stockés : `manque_enreg` et `alerte_enreg` sur la ligne, `a_scinder` et `resume_alerte` sur la demande. Rien ne change pendant la saisie : l'alerte n'apparaît qu'après `create()`, `write()` ou `unlink()`. Aucune écriture métier n'est bloquée. |
| Scission | `action_scinder()` relit le stock au clic, crée le reliquat (`dss_origine_id`, `is_reliquat = True`, état `valide_chef`) et ramène les lignes d'origine au disponible réel (voir [le workflow](03-dss-request-workflow.md)). Le BCI du reliquat est dérivé de l'original (`<BCI>-R1`, `-R2`, etc.) pour respecter l'unicité. |
| Suivi | L'onglet « Reliquats » liste `reliquat_ids`; la liste principale signale les reliquats servis en vert et les reliquats en attente en rouge via `stock_suffisant`. |
| Validation | `stock_suffisant` est faux tant qu'une ligne manque de stock : la validation Stock d'un reliquat est refusée. Une demande ordinaire non suffisante est plafonnée au disponible, sans mouvement au-delà. |
| Réapprovisionnement | La tâche planifiée quotidienne `_dss_cron_notifier_reliquats()` traite les reliquats non clôturés du plus ancien au plus récent, poste « Le stock est disponible pour la DSS X », envoie l'événement `reliquat_stock_disponible` et pose `notifie_stock`. |
| Courriel de rupture | Depuis 2.31, `_rafraichir_alerte_stock()` prévient les groupes Magasin et Chef Magasin par l'événement `rupture_stock_<rang>_<empreinte>` dès qu'une demande engagée manque de stock : tableau des articles (demandé, disponible, manque), mention « Rupture de stock » à disponible nul, consigne de réapprovisionner l'emplacement source. Aucun courriel pour un brouillon, une demande clôturée/rejetée ou un sens sans consommation de stock. |

### Filtre `stock_suffisant` : requête SQL, pas de parcours Python

`_search_stock_suffisant()` exécute une requête unique : une CTE agrège `stock_quant` par couple `(location_id, product_id)` pour les seuls emplacements utilisés par une DSS, puis une sous-requête `EXISTS` / `NOT EXISTS` corrélée compare chaque ligne à son stock. La méthode renvoie la liste d'identifiants demandée, sans charger d'enregistrement et sans passer par les ACL de `stock.quant` : un demandeur sans droits Inventory peut donc filtrer.

Les règles d'enregistrement restent appliquées : le domaine renvoyé est combiné par `search()` avec celui de l'appelant et avec les `ir.rule`. Limite assumée : la liste d'identifiants grandit avec le nombre de DSS (et non avec le volume de `stock_quant`), et le filtre seul n'évite pas le balayage de `dss_request`.

## 6. Limite connue : module mono-société

`dss.request` ne possède **aucun champ `company_id`**. Le module est donc conçu pour une seule société : dans une base Odoo multi-société, les demandes de toutes les sociétés seraient visibles par les rôles DSS autorisés, sans cloisonnement. Cette limite est assumée et documentée ; l'ajouter supposerait un champ société, une règle d'enregistrement par société et une valeur par défaut à la création.

## 7. Fiche de mémorisation

| Repère | À retenir |
|---|---|
| Numérotation | `create()` utilise le code de séquence `dss.request`. |
| Sens | `sens_mouvement` est stocké et recalculé selon `type_intervention`. |
| Contrôles | Les champs requis de soumission sont validés par l'action, pas par `required=True` sur tous les champs. |
| Société | Mono-société : aucun `company_id`, donc aucun cloisonnement par société. |
| Reliquat | `dss_origine_id` / `is_reliquat` depuis 2.28; `a_scinder` et `resume_alerte` stockés depuis 2.29; `stock_suffisant` reste calculé, jamais stocké. |
| Source | [`models/dss_request.py`](../../models/dss_request.py). |