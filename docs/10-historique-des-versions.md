# Historique des versions

## 1. Versions vérifiables dans les sources

| Version ou repère | Information vérifiable |
|---|---|
| `2.33` | AM-03 — numéros de série : `dss.request.line` gagne `tracking` (lié) et `lot_id` (`stock.production.lot`). Une ligne d'article `serial` qui consomme du stock demande exactement `1` unité. Quatre contraintes serveur contrôlent l'unité, l'article du numéro, le suivi de l'article et l'unicité sur les DSS ouvertes. Le numéro doit être libre dans l'emplacement source ; `_dss_verifier_series_avant_validation()` le contrôle et verrouille les quants (`SELECT ... FOR UPDATE`) à la validation Magasin, puis une seconde fois avant les mouvements et à la validation finale. Le `stock.move` porte `restrict_lot_id` et les opérations de transfert reçoivent `pack_lot_ids`. La disponibilité d'une ligne à numéro vaut `1` ou `0` dans `qty_dispo`, `manque_enreg`, `stock_suffisant` et le filtre SQL. `action_scinder()` envoie une ligne dont le numéro n'est plus libre en entier dans le reliquat, avec `lot_id` vidé et un message citant le numéro. Cinq ACL de lecture sur `stock.production.lot` couvrent les groupes DSS. Le bon de livraison gagne une colonne « N° SÉRIE », remplie seulement pour un article suivi par numéro, et trie ces lignes en premier. AM-02 — templates de matériel : `dss.template` (titre unique par service, emplacement interne facultatif, `sequence`) et `dss.template.line` (article unique, quantité > 0, entier pour un article `serial`) ; le service est forcé à la création et immuable hors administrateur. `dss.request.appliquer_template()` copie les lignes dans une DSS en brouillon qui consomme du stock, additionne les quantités des articles non sérialisés, crée N lignes de quantité 1 sans numéro pour un article sérialisé, remplit un emplacement vide, ignore les articles archivés et poste un message récapitulatif. Quatre règles limitent chaque utilisateur aux templates de son service. L'onglet Articles passe en deux colonnes (60 % tableau, 40 % panneau, empilement sous 992 px) avec un panneau de cards (Utiliser, Modifier, Supprimer) et un assistant de confirmation pour la suppression. Le panneau vide affiche « Aucun template pour votre service. ». La création passe par le menu DSS › Templates : Odoo 10 ne recharge pas le formulaire à la fermeture d'une fenêtre, et un bouton de formulaire enregistrerait la DSS avant d'agir (`special="1"` l'en empêche, mais les cards ne se rafraîchissent pas). Les colonnes « Qte manquante » et « Motif de l'écart » sont masquées dans l'onglet Articles (`invisible="1"`), Odoo 10 n'ayant pas `column_invisible`. Tests du module déplacés en post-installation (`at_install = False`, `post_install = True`) pour charger `purchase` avant les `setUp`. |
| `2.32` | AM-12 — cron horaire des alertes de stock, consultation en liste/formulaire réservée aux groupes Magasin et Chef Magasin, et corrections de l’expéditeur et de l’encodage des courriels. |
| `2.31` | AM-04 — rupture de stock signalée au magasin : `dss.request._dss_notify_rupture_stock()` est appelée par `_rafraichir_alerte_stock()` dès qu'une demande **engagée** (tout état sauf `brouillon`, `cloture`, `rejete`) manque de stock et que son sens consomme du stock. Le courriel `rupture_stock_<rang>_<empreinte>` part vers les groupes Magasin et Chef Magasin, avec un tableau par article (nom, quantité demandée, disponible, manque) et la mention « Rupture de stock » quand le disponible est nul, puis la demande explicite de réapprovisionner l'emplacement source. `rupture_signature` mémorise la dernière rupture notifiée : une resauvegarde sans changement ne renvoie rien, un article ajouté ou une quantité modifiée produit un courriel à jour. Quand le manque disparaît (réapprovisionnement ou quantités servies), la signature est effacée : une rupture ultérieure, même identique, repart avec un rang supérieur et le magasin est de nouveau prévenu. |
| `2.30` | AM-04 — quantité manquante du reliquat : `dss.request._dss_qty_attendue_origine()` renvoie la quantité que les DSS d'origine doivent encore sortir, par article (toute la chaîne, arrêtée dès qu'un ancêtre a sorti son stock ou quitté le circuit). `_dss_qty_disponible()` la déduit sur un reliquat, donc `qty_dispo`, `qty_manquante`, `manque_enreg`, `stock_suffisant` et le plafond des sorties portent sur ce qui reste réellement au reliquat : après une scission, sa quantité manquante vaut le reste transféré au lieu de `0`, et sa validation Stock reste refusée tant que le réapprovisionnement ne couvre pas l'origine et le reliquat. `a_scinder` n'est vrai que si une ligne peut encore être servie (`dispo > 0`) : un reliquat en attente n'affiche plus un bouton de scission inutilisable. Le filtre `_search_stock_suffisant()` déduit la même réserve (CTE récursive `arbre` et `reserve`), donc filtre et champ calculé restent d'accord. |
| `2.29` | AM-04 après sauvegarde : l'`@api.onchange` d'avertissement sur `qty_demandee` est supprimé. Le contrôle de stock n'est plus affiché en direct mais **écrit** à la sauvegarde par `dss.request._rafraichir_alerte_stock()`, en `sudo()` et sous la clé de contexte `dss_alerte_stock_refresh` : nouveaux champs stockés `manque_enreg`, `alerte_enreg`, `qty_demandee_origine` sur la ligne, `a_scinder` et `resume_alerte` sur la demande. Le déclenchement couvre `create()` / `write()` des deux modèles et `unlink()` d'une ligne, donc aussi un changement d'emplacement source ou un ajout de ligne. Le bandeau lit `resume_alerte` (plus `stock_alert`), les lignes sont rouges sur `manque_enreg > 0` et le bouton « Scinder la demande » n'apparaît que si `a_scinder`. `action_scinder()` relit le stock au clic, déplace une ligne dont le disponible est nul, refuse une scission qui laisserait l'origine vide, crée le reliquat en `valide_chef` au lieu de `brouillon`, avance l'origine par le chemin normal (`action_soumettre()` dans l'environnement du demandeur), envoie au Chef DSS le courriel de soumission du reliquat (`_dss_notify_submission()`) et rafraîchit les deux fiches. |
| `2.28` | AM-04 — stock insuffisant : la saisie d'une quantité supérieure au stock n'est plus bloquée. `dss.request.line` gagne `qty_dispo`, `qty_manquante` et `stock_alert` (calculés, non stockés), plus un `@api.onchange('qty_demandee')` d'avertissement ; le formulaire affiche un bandeau `alert alert-danger` et signale en rouge les lignes en manque. `action_scinder()` crée un reliquat (`dss_origine_id`, `is_reliquat`) et ramène la demande d'origine au disponible. `stock_suffisant` (calculé, filtrable) permet de refuser la validation Stock d'un reliquat non réapprovisionné (« Stock insuffisant : en attente de réapprovisionnement. ») ; une demande ordinaire est plafonnée au disponible et aucun mouvement ne dépasse le stock. Tâche planifiée quotidienne « DSS - Notification des reliquats réapprovisionnés » (`notifie_stock`, événement `reliquat_stock_disponible`). Filtres « Reliquats en attente » et « Stock disponible », décorations verte/rouge dans la liste. |
| `2.27` | Phase 4 câblée : le renvoi au demandeur passe par `_dss_role_actor("chef_service")` (Chef assigné ou suppléant actif, titulaire en délégation bloqué) et trace la suppléance dans le chatter ; l'assistant `dss.auto_validation.wizard` permet au Chef demandeur de valider sa propre demande (brouillon → `valide_magasin`, `auto_validee_chef`, courriel `chef_auto_validation` vers le Magasin) ; nouveau champ `validation_chef_pour_id` repris par le PDF (« Validé par X à la place de Y ») ; filtres « Retournées » et « Auto-validées » et décorations `warning`/`info` dans la liste. Le service d'une demande se résout aussi par `dss_chef_id` ; « Soumettre » enchaîne l'auto-validation du Chef demandeur (et rattache un brouillon hérité sans service) ; `action_valider_chef()` termine les demandes déjà bloquées en `valide_chef`. |
| `2.26` | Rejet final et verrouillage des délégations : un rejet du magasinier à l'état `attente_validation_finale` renvoie directement la demande en brouillon (motif conservé, `double_validation_requise` remis à zéro, courriel au demandeur, alerte informative au Chef DSS) ; le circuit de rejet normal reste inchangé. La création d'une délégation est réservée aux groupes Chef DSS / Chef Magasin / administrateur, le titulaire et le rôle sont forcés côté serveur hors administration, le suppléant est limité par domaine et par contrainte au service du titulaire. Pendant sa délégation active, le titulaire ne peut plus valider ni rejeter lui-même (`AccessError`), et les boutons Chef sont masqués. |
| `2.25` | Délégations finalisées : le formulaire préremplit et verrouille le titulaire pour un utilisateur normal, déduit rôle et service du titulaire choisi (administrateur), ne propose que les suppléants du même service et du même rôle, et refuse la suppléance d'un utilisateur non affilié. Le Chef DSS suppléant peut valider ou rejeter pendant la période (fonction centrale `_dss_role_actor`), la trace du chatter précise « à la place de ». Un Chef Magasin désigné suppléant n'agit que pendant sa période ; la synchro des suppléances passe à 5 minutes. |
| `2.24` | Double validation opérationnelle : le déclencheur mémorise l'exigence de l'emplacement à la validation Stock (état `attente_validation_finale`, sans mouvement ni bon), les boutons « Validation Finale » et « Retourner au Magasin » sont réservés au Chef Magasin, la validation finale génère le mouvement et le PDF, le retour exige un motif et ramène la demande en `valide_magasin`. |
| `2.23` | Fondations de la double validation, sans logique de flux : groupe Chef Magasin autonome, ACL et règles de visibilité, indicateur `stock.location.double_validation_requise`, état `attente_validation_finale`, huit champs sur `dss.request`, modèle `dss.delegation` et fonction `_dss_role_actor()`, verrou des champs de validation, `dss_chef_id` réservé à l'administrateur, état exposé dans les vues, filtres et menus. |
| `2.22` | Le motif d'écart prérempli « Stock insuffisant » suffit à justifier une correction de quantité : `action_valider()` ne bloque plus une ligne dont le motif est resté au texte par défaut, seul un motif vidé est refusé. |
| `2.21` | Améliorations AM-01 et AM-05 : le BCI reste en lecture seule tant que le type d'intervention n'est pas choisi (acquis en 2.20), et le motif d'écart du wizard Stock est prérempli avec « Stock insuffisant ». Ce texte par défaut, laissé tel quel, ne justifie aucun écart : la confirmation est refusée dès que la quantité sortie diffère de la demande. |
| `2.20` | Durcissement de sécurité issu de l'audit (corrections P0) : règles `attrs` du BCI et du wizard de clôture rendues valides, verrou d'état serveur sur `dss.request` et `dss.request.line`, suppression d'un `dss.service` réservée à son Chef, réinitialisation des traces du circuit au renvoi au demandeur. |
| `2.19` | Nouveau circuit **Basculement client** : sortie seule à la validation Stock, états `attente_retour`, `saisie_retour`, `retour_effectue`, transfert entrant différé, lignes supplémentaires protégées, bon combiné sortie/retour et clôture réservée au Magasin. Les anciennes DSS déjà `approuve` ou `cloture` restent inchangées. |
| `2.18` | Cohérence fonctionnelle : libellés de sélection accentués, bandeau de rejet, renommage du menu Sécurité en consultation et pré-migration de normalisation/contrôle des BCI. |
| `2.17` | Suppression de la méthode fantôme `action_open_wizard_approuver()`, qui ouvrait une fenêtre sur le modèle inexistant `dss.validation.approuver.wizard`. Aucun bouton ne l'appelait. |
| `2.16` | Retrait du circuit DSS parallèle porté par `stock.picking` et `product.template` : jamais utilisé, il pouvait bloquer la validation de n'importe quel transfert de stock. Le module ne modifie plus le comportement de l'application Stock. |
| `2.15` | Fiabilité : contrainte serveur interdisant les quantités négatives, exigence d'une quantité strictement positive à la soumission, fusion des deux conditions d'affichage de la quantité sortie, purge quotidienne des courriels de plus de 60 jours. |
| `2.14` | Sécurisation : ACL rattachées à chaque rôle, dix règles d'enregistrement, interdiction d'écrire l'état hors workflow, contrôles serveur du rôle Magasin et de l'étape d'ajustement, blocage de l'auto-validation par le Chef, ACL des assistants de confirmation. |
| `2.13` | Courriels : détection des adresses de bouclage pour ne plus envoyer de logo ni de lien cassés, statut affiché sous forme de libellé, texte d'action propre à chaque événement, motifs échappés, sujet enrichi du type d'intervention, adresse de réponse de la société et pied de page dynamique. |
| `2.12` | Le `depannage` suit le parcours de clôture calculé de la nouvelle installation : `qty_installee` préremplie à `qty_sortie`, retour saisi à la clôture et entrée de stock générée à ce moment. Le `basculement` reste en saisie manuelle. |
| `2.11` | L'approvisionnement distant (`appro_distant`) suit le parcours de clôture de la nouvelle installation : `qty_installee` préremplie à `qty_sortie`, retour éventuel saisi à la clôture et transféré par un picking interne de `location_dest_id` vers `location_id`. |
| `2.10` | Harmonisation des messages du chatter : libellés accentués, échappement HTML des noms et des motifs, fusion des deux messages de validation Stock et sous-type `mail.mt_note` explicite. |
| `2.9` | Parcours dédié de retour de matériel : correction motivée à Stock et clôture de confirmation en lecture seule. |
| `2.8` | Version précédant le parcours dédié de retour de matériel. |
| `2.7` | Retrait de `hr` des dépendances du module. |
| `2.6` | Version du manifeste précédant le retrait de `hr` en `2.7`. |
| `2.2` | Répertoire de migration contenant le renommage conditionnel de l'identifiant externe du format papier. |

Les fichiers présents ne fournissent pas un journal complet des changements pour les versions `2.0` à `2.19`. Les changements intermédiaires ne sont donc pas détaillés ici sans source vérifiable.

## 2. État actuel du manifeste

| Clé | Valeur |
|---|---|
| Nom | DSS V2 - Demande de Sortie de Stock |
| Version | `2.33` |
| Auteur | Tiavina Armel |
| Dépendances | `web`, `stock`, `mail` |
| Installable | Oui (`installable=True`) |

## 3. Évolutions récentes vérifiées (10-13 novembre 2026)

Les commits présents dans l'historique du module et les sources actuelles confirment les évolutions suivantes :

| Domaine | Changement documenté |
|---|---|
| Quantités | La validation directe reprend la demande en sortie; le wizard Stock peut ajuster les quantités et doit justifier les écarts par article. |
| Chatter Stock | Le message de modification affiche les quantités demandée/sortie et le motif. La puce Unicode est rendue comme `•`, et non comme le texte littéral `\u2022`. |
| BCI | Les espaces extérieurs sont normalisés et un même BCI non vide ne peut pas être utilisé sur plusieurs demandes. |
| Services | Le flux DSS lie la demande à un service, contrôle les demandeurs autorisés et le Chef affecté, et trace les corrections administratives du service. |
| Clôture | Le demandeur peut clôturer une demande approuvée; le Chef possède une clôture exceptionnelle avec motif obligatoire. |
| Courriels | Les événements du workflow disposent de notifications avec destinataires, journal de déduplication et template HTML. L'approbation Stock transmet le motif d'écart par article. |
| Stock local | La disponibilité d'un article est calculée dans l'emplacement source exact, sans agréger ses sous-emplacements. |
| Retour de matériel | La quantité retournée est préremplie à Stock; toute correction nécessite un motif. La clôture confirme sans réécrire les quantités ni générer un second mouvement. |

Les messages de quantité utilisent des chaînes Unicode explicites pour rester compatibles avec l'environnement Odoo 10/Python 2 lorsque les noms contiennent des accents.

## 4. Amélioration de clôture documentée le 13 novembre 2026

Pour les interventions `nouvelle_installation` et `installation_interne` (sens `Sortie`), la clôture initialise la quantité installée à la quantité sortie et le retour à zéro. L'utilisateur choisit par ligne de saisir l'installation ou le retour; l'autre quantité est calculée, et la quantité saisie ne peut pas dépasser la sortie. Les champs sont verrouillés hors du wizard de clôture. Un retour positif crée un mouvement entrant vers l'emplacement source d'origine, référencé par `picking_retour_cloture_id` et mentionné dans le chatter et l'e-mail. Les autres types d'intervention gardent leur flux de clôture actuel.

## 4 bis. Retour différé du Basculement en 2.19

Le Basculement ne crée plus son entrée en même temps que la sortie lors des nouvelles validations Stock. Le Magasin initie le retour, saisit les quantités et observations dans une vue dédiée, peut ajouter des articles supplémentaires, puis confirme un vrai `stock.picking` entrant. Les lignes initiales sont plafonnées par leur sortie ; les suppléments n'ont pas de plafond. `picking_id` conserve la sortie et `picking_retour_id` le retour. Le bon PDF combiné et la clôture Magasin deviennent accessibles après confirmation.

Cette évolution ajoute des champs et des états mais ne réécrit aucune donnée historique. Aucun script de migration n'est requis : la mise à jour du module crée les nouvelles colonnes ORM et charge les vues et le rapport. Les DSS Basculement déjà `approuve` ou `cloture` conservent leur ancien circuit.

## 5. Convention de versioning

La version `2.7` retire `hr` des dépendances du module et supprime le fichier de données vide `data/dss_department_data.xml`. La migration 2.5 est conservée pour transférer les données RH historiques lorsque leurs tables existent. La version `2.8` inclut explicitement `is_sortie_only` dans les valeurs initiales des lignes du wizard Stock, afin que le client Odoo puisse évaluer les règles `attrs` dès l'ouverture. La version `2.9` ajoute les contrôles de quantité et de motif au parcours « Retour de matériel », ainsi qu'une clôture de confirmation en lecture seule. La version `2.10` ne modifie aucune donnée ni aucun état du workflow : elle uniformise le rendu des messages de chatter et déclare explicitement leur sous-type, sans migration de base nécessaire. La version `2.11` étend le parcours de clôture des interventions de sens `Sortie` au transfert interne `appro_distant`, et adapte le mouvement de retour à la source réelle du matériel (`location_dest_id`). La version `2.12` applique le même parcours au `depannage`, dont l'entrée de stock est désormais créée à la clôture à partir de la quantité retournée, et laisse le `basculement` en saisie manuelle. La version `2.13` ne modifie ni le workflow ni les quantités : elle corrige les liens des courriels et rend leur contenu explicite, sans migration de base. La version `2.14` ne change aucune règle métier du circuit : elle ajoute uniquement des contrôles d'accès et des garde-fous serveur, donc aucune migration de données n'est nécessaire. La version `2.15` ajoute des contraintes de quantité et une tâche planifiée de purge : aucun changement de schéma, mais un upgrade du module est nécessaire pour créer la tâche planifiée. La version `2.16` retire un circuit parallèle inutilisé : aucun changement de comportement visible, mais un upgrade est nécessaire pour que Odoo cesse de charger les extensions de `stock.picking` et `product.template`. La version `2.17` supprime une méthode qui visait un modèle inexistant : aucun changement fonctionnel, uniquement de la propreté de code.

Le manifeste expose un numéro de version, mais les sources auditées ne documentent pas de règle de versioning complète ni un changelog exhaustif. Ajouter une entrée datée et sourcée lors d'une évolution future permettrait d'établir cet historique sans le reconstruire par supposition.

## 6. Corrections de sécurité P0 (version 2.20)

L'audit de sécurité a identifié quatre failles critiques, corrigées sans modification du schéma de base. Un `-u dss_v2` est nécessaire : les deux vues corrigées et les contrôles Python sont rechargés, mais aucune migration de données n'est requise.

| Référence | Correction appliquée | Fichier |
|---|---|---|
| `attrs` du BCI | Le domaine était syntaxiquement invalide (parenthèse et guillemet manquants sur `type_intervention`). Il est remplacé par un OU explicite : lecture seule hors `brouillon` **ou** tant que le type d'intervention n'est pas choisi. | `views/dss_request_views.xml` |
| `attrs` du wizard de clôture | Les domaines de `qty_installee` et `qty_retour` étaient mal formés (`&amp;` isolé entre deux conditions). Ils sont réécrits en notation préfixée valide : lecture seule si retour de matériel, ou si intervention de sortie seule et que l'autre quantité est celle saisie. | `views/dss_cloture_wizard_views.xml` |
| Verrou d'état (S1) | `write()` refuse désormais toute modification d'une demande hors `brouillon`. Restent autorisés : le superutilisateur, les administrateurs système (corrections d'affectation tracées), le Magasin à `valide_magasin` (et la saisie `line_ids` du retour Basculement), les compteurs techniques `message_*` du chatter et les écritures internes marquées par le contexte `dss_workflow_write` ou `dss_return_confirmation`. | `models/dss_request.py` |
| Verrou des quantités (S1) | `write()` de la ligne refuse toute modification de `qty_demandee`, `qty_sortie`, `qty_installee`, `qty_retour` ou `motif_ecart` hors `brouillon` et `valide_magasin`, à l'exception de `qty_retour` pendant `saisie_retour` d'un Basculement et des écritures internes du workflow. | `models/dss_request_line.py` |
| Suppression d'un service (S3) | `unlink()` est surchargé : hors superutilisateur, seul le Chef affecté au service peut le supprimer, sinon `AccessError("Seul le Chef de ce service peut le supprimer.")`. L'ACL accordait auparavant cette suppression à tout le groupe Chef. | `models/dss_service.py` |
| Réinitialisation au renvoi (14.2) | `action_renvoyer_demandeur()` remet à zéro `has_ecart`, `is_qty_modified`, `motif_rejet`, `signataire_chef_id`, `date_validation_chef`, `signataire_magasin_id` et `date_validation_magasin` : une demande renvoyée repart en brouillon sans conserver l'écart, le motif de rejet ni les signatures de l'essai précédent. | `models/dss_request_workflow.py` |

Les actions du circuit écrivent leurs champs techniques avec `_dss_write_workflow()`, qui pose le contexte `dss_workflow_write`. Ce chemin est réservé aux méthodes qui ont déjà contrôlé l'acteur et l'état ; il n'est jamais alimenté par le client Web. Les wizards de rejet et de clôture l'utilisent également pour reporter le motif de rejet et les quantités de clôture.

## 6 bis. Améliorations AM-01 et AM-05 (version 2.21)

Deux améliorations fonctionnelles sont livrées sans changement de schéma. Un `-u dss_v2` suffit : aucune migration de données n'est nécessaire.

| Référence | État et contenu | Fichier |
|---|---|---|
| AM-01 — BCI après le type d'intervention | `attrs` du champ `bci` : lecture seule hors `brouillon` **ou** tant que `type_intervention` est vide ; le domaine est le OU explicite de ces deux conditions, identique à celui livré en 2.20. Le champ reste facultatif (`required=False`) : une DSS sans BCI reste acceptable à la saisie, la soumission exigeant toujours un BCI non vide. Cette règle était déjà en place avec la livraison 2.20. | `views/dss_request_views.xml`, `models/dss_request.py` |
| AM-05 — Motif d'écart par défaut | `motif_ecart` de `dss.qty.sortie.wizard.line` reçoit `default=u"Stock insuffisant"` via la constante `MOTIF_ECART_DEFAUT`. `default_get()` préremplit ce motif (et la valeur initiale associée) uniquement lorsque la ligne DSS n'en porte pas déjà un. | `models/dss_qty_sortie_wizard.py` |
| AM-05 — Correction de l'audit | `action_valider()` refuse un motif vide ou exactement « Stock insuffisant » dès que `qty_sortie` diffère de `qty_demandee`, avec `ValidationError(u"Veuillez confirmer ou modifier le motif de l'écart pour justifier la modification.")`. Cette exigence est assouplie en 2.22 (voir § 6 ter) : le motif par défaut est désormais accepté. La même exigence s'appliquait à une variation de `qty_retour` d'un retour de matériel. Le motif n'est recopié sur la ligne DSS que si celle-ci est réellement modifiée, afin qu'aucune ligne sans écart ne conserve le texte par défaut. | `models/dss_qty_sortie_wizard.py` |

Le préremplissage ne crée pas de faux écart : `has_ecart` reste calculé sur les seules quantités, et `motif_ecart_initial` vaut le motif affiché, donc l'ouverture du wizard ne marque aucune ligne comme modifiée.

## 6 ter. Motif d'écart par défaut accepté (version 2.22)

La garde introduite avec AM-05 en 2.21 obligeait le magasinier à réécrire le motif dès qu'il corrigeait une quantité, ce qui déclenchait une fenêtre d'erreur lors d'une simple correction laissant le texte prérempli. La règle est assouplie : `MOTIF_ECART_DEFAUT` (« Stock insuffisant ») est accepté tel quel et justifie l'écart.

| Référence | Correction appliquée | Fichier |
|---|---|---|
| Motif par défaut | `_motif_ecart_absent()` remplace `_motif_ecart_non_justifie()` : seul un motif vide (ou réduit à des espaces) est refusé. Le contrôle s'applique toujours à une `qty_sortie` différente de `qty_demandee` et à une variation de `qty_retour` d'un retour de matériel, avec les messages `Le motif de l'écart est obligatoire pour l'article ...` et `Le motif de modification de la quantité retournée est obligatoire pour l'article ...`. | `models/dss_qty_sortie_wizard.py` |

Le préremplissage, la mémorisation dans `motif_ecart_initial` et l'écriture du motif limitée aux lignes réellement modifiées sont inchangés. Aucun changement de schéma : un `-u dss_v2` suffit, sans migration de données.

## 6 quater. Fondations de la double validation (version 2.23)

| Commit | Contenu |
|---|---|
| `615b69b` | 2.1 — groupe Chef Magasin indépendant, ACL (demande R/W, lignes R), règles de visibilité. |
| `06e597c` | 2.2 — indicateur sur `stock.location`, état `attente_validation_finale`, 8 champs. |
| `7497d38` | 2.3 — modèle `dss.delegation` et fonction centrale `_dss_role_actor()`. |
| `32e0ecb` | 2.4 — verrou des champs de validation et de `state`. |
| `0235468` | 2.5 — `dss_chef_id` réservé à l'administrateur. |
| `d7d7453` | 2.6 — état dans les vues, filtres et menus. |
| `2307999` | 2.3 (correction) — visibilité du suppléant par Many2many stocké sur le service + tâche planifiée. |
| `f168bee` | Tests des fondations et journal de progression. |

Le manifeste passe à la version `2.23` ; les tests sont ajoutés au manifeste et à `tests/__init__.py`.

## 6 quinquies. Rejet final et verrouillage du titulaire (version 2.26)

| Référence | Correction appliquée | Fichier |
|---|---|---|
| Rejet final (3.5) | À l'état `attente_validation_finale` avec `double_validation_requise`, `action_rejeter()` remet l'indicateur à zéro puis passe directement à `brouillon` au lieu de `rejete`. Le motif reste dans `motif_rejet` ; le chatter reçoit la note de rejet et le message de retour au brouillon. La notification `final_validation_rejection` part au demandeur et `final_validation_rejection_alert` au Chef DSS. Le rejet depuis `valide_chef` ou `valide_magasin` est inchangé. | `models/dss_request_workflow.py`, `models/dss_notification.py` |
| Création des délégations (4) | `create()` force `titulaire_id` à l'utilisateur courant hors administration et déduit `role`/`service_id` ; la contrainte `_check_delegation` refuse un suppléant hors du service du titulaire. Le champ calculé `suppleant_ids` porte le domaine du champ Suppléant dans la vue. | `models/dss_delegation.py`, `views/dss_delegation_views.xml` |
| Verrou du titulaire (4) | `_dss_check_titulaire_delegue()` vérifie `_dss_active_delegation_as_titulaire()` et lève `AccessError` avant `action_valider_chef()` et dans `_check_rejet_access()`. Le champ calculé `current_user_titulaire_absent` masque « Valider Chef » et « Rejeter ». Le suppléant n'est pas visé. | `models/dss_delegation.py`, `models/dss_request.py`, `models/dss_request_workflow.py`, `views/dss_request_views.xml` |

Aucun changement de schéma : ni champ stocké ni migration de données. Un `-u dss_v2` suffit à recharger les modèles et les vues.

## 6 sexies. Phase 4 câblée (version 2.27)

| Référence | Correction appliquée | Fichier |
|---|---|---|
| Renvoi délégué | `action_renvoyer_demandeur()` n'utilise plus `has_group` seul : il appelle `_dss_check_titulaire_delegue()` puis `_dss_role_actor("chef_service", check_separation=False)`. Un Chef non assigné est refusé, le suppléant actif accepté, le titulaire en délégation bloqué. Le chatter précise « renvoi effectué à la place de [titulaire], absent ». Le paramètre `check_separation` neutralise les contrôles de séparation des tâches, qui bloqueraient à tort un Chef ayant déjà signé une étape de la même demande : un renvoi n'est pas une validation. | `models/dss_request_workflow.py`, `models/dss_delegation.py` |
| Auto-validation | Nouvel assistant `dss.auto_validation.wizard` (confirmation seule). Le bouton « Valider ma propre demande » est visible pour un utilisateur qui est à la fois le demandeur et le Chef du service, hors délégation active (`can_auto_valider_chef`). `action_auto_valider_chef()` contrôle l'identité côté serveur, exige le brouillon et au moins une ligne, passe à `valide_magasin`, renseigne `signataire_chef_id`, `date_validation_chef`, `auto_validee_chef`, poste le message « a créé et validé sa propre demande » et appelle `_dss_notify_auto_validation()` : événement `chef_auto_validation` réservé au groupe Magasin, dont le texte indique que le Chef a créé la DSS et auto-soumis sa validation, et que la demande attend sa validation et vérification. La transition est factorisée dans `_dss_valider_par_chef_demandeur()`, partagée avec `Soumettre` et le filet de `action_valider_chef()`. | `models/dss_auto_validation_wizard.py`, `models/dss_request_workflow.py`, `models/dss_request.py`, `views/` |
| Soumission du Chef demandeur | `create()` résout le service par `_dss_service_for_user()` (affiliation, sinon `dss_chef_id`) : une demande du Chef n'est plus orpheline. `action_soumettre()` accepte le Chef comme demandeur, rattache le service d'un brouillon hérité (`sudo()` + `invalidate_cache`) et, si `can_auto_valider_chef` est vrai, enchaîne `_dss_valider_par_chef_demandeur()` après le message de soumission. `action_valider_chef()` applique le même chemin à une demande déjà bloquée en `valide_chef`. | `models/dss_request.py`, `models/dss_request_workflow.py`, `views/dss_request_views.xml` |
| PDF | Nouveau champ protégé `validation_chef_pour_id`, écrit par `action_valider_chef()` quand le suppléant agit. La colonne CHEF DSS affiche « Validé par [signataire] à la place de [titulaire] » ; une mention « Validation finale : X à la place de Y » est ajoutée quand `validation_finale_pour_id` est renseigné. | `models/dss_request.py`, `models/dss_request_workflow.py`, `report/dss_report.xml` |
| Vues | Filtres « Retournées » (`retourne_par_validation_finale = True`) et « Auto-validées » (`auto_validee_chef = True`) ; la liste porte `decoration-warning="retourne_par_validation_finale"` et `decoration-info="auto_validee_chef"` ; le formulaire affiche « Validation Chef à la place de ». | `views/dss_request_search_views.xml`, `views/dss_request_views.xml` |

Un champ stocké est ajouté (`validation_chef_pour_id`) : un `-u dss_v2` crée la colonne, sans script de migration ni réécriture des données existantes.

## 6 septies. Stock insuffisant, scission et reliquat (version 2.28)

Remplacée en 2.29 pour l'affichage de l'alerte et le circuit du reliquat : l'`onchange` `warning` n'existe plus, et le reliquat naît désormais en Validation Chef (voir § 6 octies).

| Référence | Contenu | Fichier |
|---|---|---|
| Alerte non bloquante | `qty_dispo` (quants relus à la lecture), `qty_manquante` (`max(0, demandée - dispo)`) et `stock_alert` sur la ligne; `stock_alert` agrégé sur la demande pour le bandeau. `_onchange_qty_demandee_stock_alert()` retourne un `warning`, sans refus. Aucune contrainte nouvelle sur `qty_demandee`. | `models/dss_request_line.py`, `models/dss_request.py` |
| Scission | `action_scinder()` : contrôles de type, d'état et d'acteur; reliquat en brouillon avec `dss_origine_id` et `is_reliquat`; BCI suffixé `-R1`, `-R2`… ; lignes d'origine ramenées à `qty_dispo` via `_dss_write_workflow()`; ouverture de la nouvelle DSS. | `models/dss_request_workflow.py` |
| Reliquat | `stock_suffisant` (calculé, filtrable) et `notifie_stock`; validation Stock refusée tant que le stock manque. | `models/dss_request.py`, `models/dss_request_stock.py` |
| Plafond de sortie | `_dss_plafonner_sorties()` remplace l'ancien `ValidationError` « Quantite insuffisante » ; les générateurs de mouvements rejouent le plafond avant de créer le picking. | `models/dss_request_stock.py` |
| Filtre | `_search_stock_suffisant()` : une CTE agrège `stock_quant` pour les emplacements DSS, puis `EXISTS` / `NOT EXISTS` corrélé. Aucun parcours Python, aucune lecture ORM de `stock.quant`, donc aucun `AccessError` pour un demandeur. Les `ir.rule` restent appliquées par `search()`. | `models/dss_request.py` |
| Tâche planifiée | « DSS - Notification des reliquats réapprovisionnés », quotidienne, `_dss_cron_notifier_reliquats()` : reliquats non clôturés triés par `create_date`, message « Le stock est disponible pour la DSS X », événement `reliquat_stock_disponible` (Groupes Chef Magasin et Magasin) et `notifie_stock = True`. | `data/dss_cron.xml`, `models/dss_request_stock.py`, `models/dss_notification.py` |
| Vues | Bandeau `alert alert-danger`, bouton « Scinder la demande », onglet « Reliquats », `decoration-danger` sur les lignes en manque, `decoration-success` / `decoration-danger` dans la liste; filtres « Reliquats en attente » et « Stock disponible ». | `views/dss_request_views.xml`, `views/dss_request_search_views.xml` |

Aucun script de migration : `-u dss_v2` crée les colonnes (`dss_origine_id`, `is_reliquat`, `notifie_stock`) et charge la tâche planifiée. `qty_dispo`, `qty_manquante`, `stock_alert` et `stock_suffisant` ne sont pas stockés.

Choix de périmètre : le refus strict de validation ne vise que les reliquats. Une demande ordinaire non suffisante est plafonnée, car `stock_suffisant` se calcule sur `qty_demandee` : un refus général rendrait inutilisable l'ajustement « Modifier Qte » (AM-05), où le magasinier corrige `qty_sortie` sans changer la demande.

## 6 octies. AM-04 après sauvegarde, scission relue et reliquat soumis (versions 2.29 et 2.30)

| Référence | Contenu | Fichier |
|---|---|---|
| Alerte écrite | `_rafraichir_alerte_stock()` écrit `manque_enreg` et `alerte_enreg` sur chaque ligne, puis `a_scinder` et `resume_alerte` sur la demande. Disponibilité relue par `_dss_qty_disponible()` en `sudo()`, écritures en `sudo()`, clé `dss_alerte_stock_refresh` contre la récursion. Appelée après `super()` dans `create()` / `write()` de `dss.request`, dans `create()` / `write()` / `unlink()` de `dss.request.line`. | `models/dss_request.py`, `models/dss_request_line.py` |
| Saisie | Plus aucun `@api.onchange` sur `qty_demandee` : aucune alerte, aucun popup, aucune couleur avant l'enregistrement. | `models/dss_request_line.py` |
| Scission | Stock relu au clic; ligne partiellement servie ramenée à `servie` (`qty_demandee_origine` mémorisée), ligne au disponible nul déplacée (`unlink()`); refus si aucune ligne ne peut être servie. Écritures en `sudo()` avec `dss_alerte_stock_refresh`. | `models/dss_request_workflow.py` |
| Reliquat | Créé en `valide_chef` avec `signataire_demandeur_id` et `date_soumission`, `dss_origine_id`, `is_reliquat`; `_dss_notify_submission()` lui envoie le courriel de soumission sans rejouer la transition. Sa validation Stock reste refusée tant que `stock_suffisant` est faux. | `models/dss_request_workflow.py`, `models/dss_notification.py` |
| Origine | Un brouillon est soumis par `action_soumettre()` exécuté dans l'environnement du demandeur (`sudo(demandeur)`); `valide_chef` et `valide_magasin` sont conservés : la validation finale du Chef Magasin (AM-06) n'est pas contournée. | `models/dss_request_workflow.py` |
| Vues | Bandeau `alert alert-danger` sur `a_scinder`, détail par `resume_alerte`, `decoration-danger="manque_enreg > 0"` sur les lignes, bouton « Scinder la demande » sur `a_scinder` + état modifiable. `qty_manquante` et `stock_alert` ne sont plus affichés. | `views/dss_request_views.xml` |
| Migration | `-u dss_v2` crée `manque_enreg`, `alerte_enreg`, `qty_demandee_origine`, `a_scinder` et `resume_alerte`. Aucun script : les DSS existantes restent à `a_scinder = False` / `manque_enreg = 0` jusqu'à leur prochaine sauvegarde. | `__manifest__.py` |

## 6 nonies. Courriel de rupture de stock au magasin (version 2.31)

| Référence | Contenu | Fichier |
|---|---|---|
| Déclencheur | `_rafraichir_alerte_stock()` rassemble les lignes dont `manque > 0` (nom, demandée, disponible, manque, rupture ou non) et appelle `_dss_notify_rupture_stock()` après avoir écrit les champs d'alerte. | `models/dss_request.py` |
| Périmètre | Courriel seulement pour une demande engagée : `_DSS_STATES_SANS_ALERTE_RUPTURE = ("brouillon", "cloture", "rejete")`, et pour un sens qui consomme du stock (`_dss_sortie_consomme_stock()`). Un brouillon non soumis et un retour de matériel ne demandent aucun réapprovisionnement. | `models/dss_request.py` |
| Destinataires | Groupes `dss_v2.group_dss_magasin` et `dss_v2.group_dss_chef_magasin`, résolus par `_dss_group_emails()` (adresses actives, sans doublon). | `models/dss_notification.py` |
| Déduplication | Signature `rupture_signature` (champ stocké de `dss.request`) = couples `(product_id, manque)` triés. Clé d'événement `rupture_stock_<rang>_<sha1 12>` : une resauvegarde identique ne crée pas de second courriel ; un changement d'article ou de manque crée un nouvel événement. Le journal `dss.notification.log` conserve la trace. | `models/dss_request.py`, `models/dss_notification.py` |
| Résolution | Dès qu'une sauvegarde ne trouve plus aucun manque, `_dss_notify_rupture_stock([])` efface `rupture_signature` (sans courriel). Une nouvelle rupture identique n'est donc plus bloquée par l'ancien journal : le rang augmente et le courriel repart. Seule une resauvegarde pendant que le manque est inchangé reste silencieuse. | `models/dss_request.py`, `models/dss_notification.py` |
| Contenu | Template `dss_v2.mail_template_dss_workflow`, contexte `dss_rupture_lines` : introduction « un réapprovisionnement est nécessaire avant sa validation », tableau Article / Demandé / Disponible / Manque, mention « Rupture de stock » à disponible nul, et consigne de réapprovisionner l'emplacement `location_id`. | `data/dss_mail_templates.xml` |
| Envoi | `mail.mail` en file (`model=False`, `res_id=False`, `auto_delete=False`), comme les autres notifications : aucun envoi SMTP immédiat. | `models/dss_notification.py` |
| Migration | `-u dss_v2` crée `rupture_signature` et recharge le template. Les DSS existantes ont une signature vide : leur prochaine sauvegarde en manque notifie une nouvelle fois. Les événements déjà journalisés ne sont pas rejoués. | `__manifest__.py` |

## 7. Fiche de mémorisation

| Repère | À retenir |
|---|---|
| Version actuelle | `2.31`, lue dans `__manifest__.py`. |
| Historique antérieur | Non reconstituable de manière fiable avec les seuls fichiers audités. |
| Migrations | Scripts conservés dans `migrations/2.2/`, `migrations/2.5/`, `migrations/2.6/` et `migrations/2.18/`. Aucun script spécifique en 2.19 à 2.31. |