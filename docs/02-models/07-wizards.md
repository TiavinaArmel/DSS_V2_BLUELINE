# Wizards DSS

## 1. Liste des assistants

| Assistant | Modèle temporaire | Rôle | Déclencheur |
|---|---|---|---|
| Rejet | `dss.rejet.wizard` | Recueille le motif obligatoire puis appelle le rejet de la demande. | Bouton « Rejeter » du Chef ou du Magasin. |
| Quantités Stock | `dss.qty.sortie.wizard` et lignes | Copie les lignes et permet de modifier sortie/retour. | Bouton « Modifier Qte ». |
| Clôture | `dss.cloture.wizard` et lignes | Copie les lignes, calcule installé/retour pour les sorties seules, crée le transfert de retour et clôture. | Bouton du demandeur ou clôture exceptionnelle du Chef. |
| Confirmation Chef | `dss.validation.chef.wizard` | Confirme puis délègue à `action_valider_chef()`. | Bouton « Valider Chef ». |
| Confirmation Stock | `dss.validation.stock.wizard` | Confirme puis délègue à `action_valider_magasin()`. | Bouton « Valider Stock ». |
| Auto-validation Chef | `dss.auto_validation.wizard` | Confirme puis délègue à `action_auto_valider_chef()` (2.27). | Bouton « Valider ma propre demande ». |
| Retour de validation finale | `dss.validation.finale.retour.wizard` | Confirme la validation finale ou le retour au Magasin, avec motif (2.24). | Boutons de l'étape `attente_validation_finale`. |
| Numéros de série | `dss.serie.wizard`, `dss.serie.wizard.candidat`, `dss.serie.wizard.line` | Sélection des numéros par cases à cocher, compteur, plafond local, mémoire par ligne (2.35). | Boutons « Sélectionner les numéros de série » (demandeur) et « Modifier N° série » (Magasin). |

## 2. `Model` et `TransientModel`

`dss.request` et ses lignes sont des modèles persistants. Les modèles de wizard héritent de `models.TransientModel`; leurs enregistrements servent à une interaction temporaire. Une ligne de wizard est une copie de travail liée à l'enregistrement réel via `request_line_id`.

## 3. Préremplissage et validation

Les wizards de quantité et de clôture utilisent `default_get()` pour lire `default_request_id`, avec `active_id` en repli, puis construisent des lignes One2many temporaires. La confirmation écrit ensuite les valeurs autorisées sur les lignes DSS réelles. Les wizards Chef et Stock ne portent pas la logique métier de transition; ils délèguent à l'action du modèle principal.

Pour le wizard de quantités, le motif est porté par `dss.qty.sortie.wizard.line` afin de permettre un motif différent pour chaque article. Le champ est recopié depuis `dss.request.line` à l'ouverture.

Depuis 2.21 (AM-05), `motif_ecart` est prérempli avec `u"Stock insuffisant"` (`MOTIF_ECART_DEFAUT`) quand la ligne DSS n'en porte pas. Le préremplissage est aussi recopié dans `motif_ecart_initial` : ouvrir le wizard ne marque donc aucune ligne comme modifiée.

Depuis 2.22, ce motif par défaut justifie l'écart : corriger une quantité sans retoucher le motif valide la ligne sans aucune fenêtre d'erreur. Seul un motif vidé par le magasinier est refusé, dès que la quantité sortie diffère de la quantité demandée :

```text
ValidationError(u"Le motif de l'écart est obligatoire pour l'article ...")
```

La même règle s'applique au retour de matériel lorsque `qty_retour` varie (`Le motif de modification de la quantité retournée est obligatoire pour l'article ...`). Le motif n'est écrit sur la ligne DSS que si celle-ci est réellement modifiée : une ligne sans écart ne conserve jamais le texte par défaut.

### Compatibilité Unicode avec Odoo 10

Le serveur Odoo 10 fonctionne avec Python 2. Les messages construits dans `action_valider()` utilisent donc des chaînes Unicode préfixées par `u` lorsqu'ils incorporent des valeurs Odoo comme `product_id.name` ou `env.user.name`. Cette précaution évite une conversion ASCII implicite et l'erreur `UnicodeDecodeError` lorsqu'un article, un utilisateur ou un motif contient des caractères accentués.

| Wizard | Valeurs modifiables dans l'assistant | Effets à la confirmation |
|---|---|---|
| Rejet | `motif` requis | Copie dans `motif_rejet`, puis appelle `action_rejeter()`. |
| Quantités | `qty_sortie`, `qty_retour`, `motif_ecart` | Compare chaque ligne à ses valeurs initiales, exige un motif uniquement pour une ligne réellement modifiée, initialise les autres lignes avec `qty_demandee` et conserve `qty_demandee`. Depuis 2.21 le motif est prérempli à « Stock insuffisant » ; depuis 2.22 ce texte est accepté tel quel, donc corriger `qty_sortie` ne demande plus de ressaisie du motif, seul un motif vidé étant refusé. Pour `retour_materiel`, la quantité retournée est préremplie; toute variation exige un motif non vide (le défaut convient) et les autres quantités restent à zéro. |
| Clôture | `qty_installee`, `qty_retour`, `mode_saisie`, `is_exception`, `motif_exception` | Pour les sens `Sortie` et `Transfert` (`appro_distant`) ainsi que pour le `depannage`, installe = sortie et retour = 0 par défaut; le demandeur choisit une quantité à saisir, l'autre est calculée et contrôlée entre 0 et la sortie. Un retour positif est transféré à l'emplacement source (picking entrant pour une sortie ou un dépannage, transfert interne depuis `location_dest_id` pour un approvisionnement distant). Pour `retour_materiel`, l'assistant affiche la quantité validée au Stock en lecture seule et ne réécrit pas la ligne ni ne crée de mouvement. Le Chef doit toujours fournir le motif de clôture exceptionnelle. |
| Confirmation Chef | Aucune donnée métier saisie | Appelle `action_valider_chef()`. |
| Confirmation Stock | Aucune donnée métier saisie | Appelle `action_valider_magasin()`. |
| Auto-validation Chef | Aucune donnée métier saisie | Appelle `action_auto_valider_chef()` : `brouillon` → `valide_magasin`, signature Chef, `auto_validee_chef = True`, message et courriel `chef_auto_validation` au Magasin. |

Chaque ligne du wizard mémorise ses valeurs initiales (`qty_sortie_initiale`, `qty_retour_initiale`, `motif_ecart_initial`). Une ligne non modifiée reçoit automatiquement `qty_sortie = qty_demandee` et `qty_retour = 0.0`.

Depuis 2.20, les règles `attrs` de `qty_installee` et `qty_retour` sont écrites en notation préfixée valide : lecture seule pour un retour de matériel, ou lorsqu'une intervention de sortie seule saisit déjà l'autre quantité (`mode_saisie`). L'opérateur `&amp;` n'est plus isolé entre deux conditions. Les wizards de rejet et de clôture écrivent ensuite le motif et les quantités validées via `_dss_write_workflow()` : la demande n'est plus en brouillon, donc le verrou d'état de `write()` refuserait une écriture directe.

Pour les deux interventions dont le sens est uniquement `Sortie` (« Nouvelle installation client » et « Installation interne »), pour l'approvisionnement distant (`appro_distant`, sens `Transfert`) et pour le `depannage`, `qty_installee` et `qty_retour` ne sont pas modifiables sur la demande ni dans le wizard Stock; ils le sont uniquement dans le wizard de clôture. Par ligne, `mode_saisie` choisit le champ actif. Le serveur recalcule la valeur complémentaire et rejette une quantité saisie négative ou supérieure à `qty_sortie`, même si l'on contourne l'interface.

Pour `retour_materiel`, le wizard Stock compare `qty_retour` à sa valeur initiale et exige un motif si elle diffère, quelle que soit la direction du changement. La clôture est une confirmation seule; les valeurs transmises par le wizard ne peuvent pas remplacer la quantité déjà validée au Stock.

À la clôture, les retours positifs de ces interventions créent un picking entrant depuis l'emplacement client vers `request.location_id`. Le lien de ce transfert est conservé dans `picking_retour_cloture_id`; le chatter et la notification de clôture mentionnent chaque article, sa quantité retournée et son emplacement d'origine.

Le chatter du wizard Stock regroupe les lignes modifiées dans un seul message à puces. Chaque article affiche son nom, sa quantité demandée, sa nouvelle quantité sortie et le motif; la puce est un caractère Unicode et non la séquence littérale `\u2022`. Le message est posté en note interne (`subtype="mail.mt_note"`), avec l'en-tête `Le Responsable Stock {utilisateur} a modifié les quantités.` et des libellés accentués (`Quantité demandée`, `Quantité sortie`, `Motif de modification`, `Quantité retournée`).

## 3 bis. Assistant d'auto-validation (2.27)

`dss.auto_validation.wizard` est un `TransientModel` à un seul champ (`request_id`, lecture seule) et deux méthodes : `action_confirmer()` et `action_annuler()`. Comme les assistants Chef et Stock, il ne porte aucune logique métier : la transition et les contrôles d'identité sont dans `dss.request.action_auto_valider_chef()`.

Il est ouvert par `action_open_wizard_auto_validation()`, avec `default_request_id` dans le contexte. L'ACL est accordée au groupe Chef et à l'administrateur système (`security/ir.model.access.csv`) ; cette ACL ne protège pas la transition, qui revérifie l'identité et l'état côté serveur.

## 3 ter. Assistant des numéros de série (2.35)

`dss.serie.wizard` ouvre la liste des numéros candidats de la ligne sérialisée
choisie (`line_a_traiter_id`). Chaque candidat (`dss.serie.wizard.candidat`)
porte `selected`, `selectable`, `retenu_par` et un état lisible (`lot_state`).
`dss.serie.wizard.line` sert de mémoire de sélection par ligne DSS
(`line_ids.lot_ids`, `line_affichee_id`).

| Élément | Rôle |
|---|---|
| `default_get` | Ouvre la ligne demandée (`default_line_a_traiter_id`) ou la première ligne sérialisée ; coche les numéros non retenus ailleurs ; signale un retrait à l'ouverture. |
| `_onchange_line_a_traiter` | Mémorise la sélection affichée dans la ligne quittée, puis recharge les candidats de la nouvelle. |
| `_onchange_selection_rapide` | Coche les numéros disponibles jusqu'à la quantité cible, sans dépasser la cible. |
| `_onchange_search_lot` | Reconstruit les candidats avec le filtre sans perdre les cases cochées. |
| `_onchange_candidats` | Signale le dépassement de la cible ; Odoo 10 retire le `*2many` déclencheur du retour, donc le plafond est bloqué à la confirmation. |
| `action_valider` | Refuse le surplus, revalide chaque numéro, écrit `lot_ids` sur la ligne DSS. |

Le widget JavaScript `dss_serie_check` (fichier
`static/src/js/dss_serie_check.js`) affiche le compteur et refuse la case N+1 ;
sans script, la case redevient booléenne ordinaire. Selon les droits, l'assistant
est réservé au demandeur en brouillon ou au Magasin à `valide_magasin`.

## 4. Cycle de vie d'un wizard

```text
Bouton de la demande -> action window modal + default_request_id
        `-> default_get() (si assistant de copie)
                `-> saisie temporaire
                        |-> Confirmer : appliquer l'action métier
                        `-> Annuler : fermer sans confirmation
```

## 5. Fiche de mémorisation

| Repère | À retenir |
|---|---|
| Données temporaires | Le wizard collecte des valeurs; les méthodes `action_*` déterminent les effets persistants. |
| Délégation | Les confirmations Chef/Stock appellent les méthodes de `dss.request`. |
| Modèle supprimé | `dss.validation.approuver.wizard` n'a jamais été écrit : la méthode qui le référençait a été retirée en 2.17. |
| Sources | [`models/`](../../models/), [`views/`](../../views/). |