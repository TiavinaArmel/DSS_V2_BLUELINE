# Feuille de route — phase suivante (AM-07 à AM-11)

Cette page décrit ce qui est **prévu, non réalisé** pour la phase suivante.
Les éléments AM-07 à AM-11 ne sont pas terminés et ne doivent pas être
présentés comme faits. Le comportement en vigueur reste celui du code actuel
(version `2.35`) : circuit Basculement, retours de matériel, double validation
et alertes de stock.

Statut par élément :

| Réf. | Sujet | Statut |
|---|---|---|
| AM-07 | Validation de la sortie par la Sécurité et les techniciens avec un code saisi sur un écran Elecrow ESP32 via une API | Prévu, non réalisé : phase suivante |
| AM-08 | Sortie clôturée dès que le matériel sort, retour en DSS distincte liée, Bon final | Prévu, non réalisé : phase suivante |
| AM-09 | Fiche de retour | Prévu, non réalisé : phase suivante |
| AM-10 | Numéro de la DSS dans la fiche | Prévu, non réalisé : phase suivante |
| AM-11 | Champ « Retournée » alimenté et cumulé | Prévu, non réalisé : phase suivante |

## 1. AM-07 — Validation de sortie par code (Elecrow ESP32, API)

**Périmètre prévu.** À la sortie du matériel, la Sécurité et les techniciens
valident la sortie en saisissant un code sur un écran Elecrow ESP32. L'écran
appelle une API du module pour vérifier la DSS et enregistrer la validation.

**Ce qui existe déjà.**

- Le groupe `dss_v2.group_dss_securite` (« DSS / Securite ») existe
  (`security/dss_security.xml`).
- Ce groupe a une lecture seule sur `dss.request` et `dss.request.line`
  (`security/ir.model.access.csv`) et voit toutes les demandes
  (`security/dss_record_rules.xml`).
- Un menu de consultation « Demandes approuvées » est réservé à ce groupe
  (`views/dss_group_menus.xml`).
- Aucune étape de validation Sécurité n'existe dans le workflow.

**Ce qui manque.**

- Aucun contrôleur HTTP ni endpoint API : le module n'a pas de dossier
  `controllers/`.
- Aucun champ de code, aucun modèle de validation par code, aucun écran ou
  formulaire de saisie de code.
- Aucun lien entre une DSS et un écran Elecrow ESP32.
- Les techniciens n'ont pas de rôle dédié pour cette validation.

**Classement.** Pas fait (les éléments existants sont le groupe Sécurité et
sa consultation, sans rapport avec l'API ni le code).

## 2. AM-08 — Clôture à la sortie, retour en DSS distincte, Bon final

**Périmètre prévu.** La DSS de sortie est clôturée dès que le matériel sort.
Le retour éventuel fait l'objet d'une DSS distincte liée à la première. Un
« Bon final » est produit.

**Ce qui existe déjà (comportement en vigueur, pas AM-08).**

- Le circuit **Basculement** (`models/dss_request_workflow.py`,
  `views/dss_request_views.xml`) garde la DSS ouverte entre la sortie et le
  retour : états `attente_retour`, `saisie_retour`, `retour_effectue`, puis
  clôture.
- Le retour de matériel est traité par le type `retour_materiel` et le wizard
  de clôture.
- Le transfert de retour à la clôture est créé par le module
  (`models/dss_request_stock.py`).
- Un bon de livraison PDF et un bon de retour PDF existent
  (`report/dss_report.xml`, `models/dss_request_bon_livraison.py`).

**Ce qui manque.**

- Aucune clôture automatique de la DSS à la sortie du matériel.
- Aucune création de DSS de retour distincte liée à la DSS d'origine.
- Aucun « Bon final ».

**Classement.** Pas fait. Le circuit Basculement reste documenté comme le
comportement en vigueur.

## 3. AM-09 — Fiche de retour

**Périmètre prévu.** Une fiche de retour décrit le matériel revenu.

**Ce qui existe déjà.**

- Le bon de retour PDF du circuit Basculement
  (`report.dss_v2.report_bon_retour_document`,
  `models/dss_request_bon_livraison.py`).
- Les quantités retournées sont saisies dans le wizard de clôture
  (`qty_retour`).

**Ce qui manque.**

- Aucune « fiche de retour » distincte. Le bon de retour existant est le
  document du circuit Basculement, pas la fiche demandée par AM-09.

**Classement.** Pas fait.

## 4. AM-10 — Numéro de la DSS dans la fiche

**Périmètre prévu.** Le numéro de la DSS figure sur la fiche (de retour).

**Ce qui existe déjà.**

- La DSS porte un nom séquentiel `name` (séquence `data/dss_sequence.xml`),
  affiché dans le formulaire et sur les rapports PDF.
- Aucune fiche de retour AM-09 n'existe, donc aucune fiche à laquelle
  rattacher ce numéro.

**Ce qui manque.**

- La fiche de retour (AM-09) et l'emplacement exact du numéro de DSS sur
  celle-ci.

**Classement.** Pas fait (dépend d'AM-09).

## 5. AM-11 — Champ « Retournée » alimenté et cumulé

**Périmètre prévu.** Un champ « Retournée » est alimenté et cumulé.

**Ce qui existe déjà.**

- `qty_retour` sur `dss.request.line` et dans le wizard de clôture
  (`models/dss_request_line.py`, `models/dss_cloture_wizard.py`).
- Un booléen `retourne_par_validation_finale` sur `dss.request` et un filtre
  « Retournées » dans la vue de recherche
  (`views/dss_request_search_views.xml`). Ce booléen signale un **retour au
  magasin** lors de la double validation ; ce n'est pas un cumul de matériel
  retourné.

**Ce qui manque.**

- Aucun champ « Retournée » alimenté et cumulé.
- Le libellé « Retournées » du filtre existant ne doit pas être confondu avec
  ce futur champ.

**Classement.** Pas fait.

## 6. Fiche de mémorisation

| Repère | À retenir |
|---|---|
| Statut | AM-07 à AM-11 : prévu, non réalisé : phase suivante. |
| À ne pas présenter comme fait | API ESP32, clôture à la sortie, DSS de retour distincte, Bon final, fiche de retour, champ « Retournée » cumulé. |
| Code existant à ne pas confondre | Groupe Sécurité (consultation), circuit Basculement, bon de retour Basculement, filtre « Retournées » = retour au magasin. |
| En vigueur | Le circuit actuel (Basculement, retours, double validation, alertes) reste le comportement documenté. |
