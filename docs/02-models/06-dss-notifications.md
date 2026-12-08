# Notifications du workflow DSS

## 1. Rôle

`models/dss_notification.py` ajoute un journal persistant `dss.notification.log` et une extension de `dss.request` qui résout les destinataires, rend le template et crée un `mail.mail` en file. La création ne déclenche pas directement l'envoi SMTP.

## 2. Modèles et champs

| Élément | Rôle |
|---|---|
| `dss.notification.log.request_id` | Demande concernée; suppression en cascade. |
| `event_key` | Identifiant stable de l'événement notifié. |
| `mail_id` | Courriel Odoo associé au journal. |
| `recipient_emails` | Destinataires consignés sous forme de texte. |
| Contrainte SQL | Unicité de `(request_id, event_key)`. |

Le template est `dss_v2.mail_template_dss_workflow`. La matrice des événements, les destinataires et la file sont documentés dans [Courriels, chatter et SMTP](../06-integrations/01-email-smtp.md).

Lors de l'événement `stock_approval`, le motif de modification des quantités est construit par article à partir de `dss.request.line.motif_ecart`. Il est transmis au template via `dss_motif` et n'est affiché que lorsqu'au moins une ligne possède un motif.

Pour l'événement `rupture_stock_<rang>_<empreinte>` (2.31), le contexte `dss_rupture_lines` contient un dictionnaire par article en manque (`nom`, `demandee`, `dispo`, `manque`, `rupture`) déjà formaté. Le template affiche un tableau Article / Demandé / Disponible / Manque, signale « Rupture de stock » quand le disponible est nul, et demande de réapprovisionner l'emplacement `location_id` avant la validation.

La surveillance de stock AM-12 (2.32) est séparée de ces notifications de workflow : `dss.stock.alert.cron_check_stock` recalcule chaque heure les niveaux par article et emplacement, puis met en file au plus un courriel pour chacun des niveaux `bas` et `rupture`. Elle utilise ses templates QWeb dédiés et n'écrit pas dans `dss.notification.log`; elle ne déclenche aucune transition de `dss.request`. Les détails de l'expéditeur et de l'envoi sont dans [Courriels, chatter et SMTP](../06-integrations/01-email-smtp.md).

Pour l'événement `closure`, le contexte `dss_closure_returns` peut contenir les articles retournés des interventions de sens `Sortie`. Le template liste leur quantité et leur emplacement source d'origine; aucun bloc de retour n'est affiché si aucune quantité positive n'est retournée.

## 3. Rendu et création

Le code transmet au template le libellé d'action, la clé d'événement, le motif, l'état, l'URL de la demande et l'URL du logo. Le lien du logo est construit depuis le paramètre système `web.base.url`, avec le nom de la base et l'identifiant de la société de l'utilisateur courant; si le paramètre est absent, le template conserve le nom de l'entreprise comme solution de repli. Pour que le logo soit visible à l'extérieur, la base URL doit être publiquement accessible aux destinataires et la route Odoo du logo ne doit pas leur demander une authentification inaccessible.

Le code crée `mail.mail` avec `model=False`, `res_id=False` et `auto_delete=False`; le mail est indépendant du chatter, tandis que le journal conserve le lien métier.

## 4. Gestion des erreurs

Sans destinataire valide ou sans template, la méthode n'enfile pas de courriel. Les erreurs de création sont journalisées et interceptées dans `_dss_notify_once()` afin de ne pas interrompre la transition métier. Le succès de création d'un `mail.mail` ne prouve pas la livraison finale.

## 5. Fiche de mémorisation

## 6. Évolution du workflow de clôture

- Après l'approbation Stock (`stock_approval`), le demandeur et le groupe Chef sont informés que la DSS peut être clôturée. Depuis 2.19, cet événement n'est pas émis pour un Basculement à `attente_retour` : sa clôture n'est possible qu'après confirmation du retour par le Magasin.
- Après l'auto-validation du Chef demandeur (`chef_auto_validation`), seul le groupe Magasin est informé, par un courriel distinct de `chef_validation` : il indique que le Chef a créé la DSS et auto-soumis sa validation, et que la demande attend sa validation et vérification. L'auteur de l'action n'a pas besoin de se notifier lui-même ; le chatter conserve la trace.
- Après la clôture (`closure`), le Chef, le Magasin et le demandeur sont informés.
- Après le réapprovisionnement d'un reliquat (`reliquat_stock_disponible`, 2.28), les groupes Chef Magasin et Magasin sont informés que le stock couvre la DSS et qu'elle peut être validée. L'événement est émis par la tâche planifiée quotidienne `_dss_cron_notifier_reliquats()`, et le booléen `notifie_stock` garantit une seule émission par reliquat.
- En cas de rupture de stock (`rupture_stock_<rang>_<empreinte>`, 2.31), les groupes Magasin et Chef Magasin reçoivent la liste des articles à réapprovisionner. L'événement est émis par `_rafraichir_alerte_stock()`, donc à la sauvegarde d'une demande engagée (hors `brouillon`, `cloture`, `rejete`) dont le sens consomme du stock. `rupture_signature` mémorise les couples (article, manque) déjà notifiés : une resauvegarde identique reste silencieuse, toute modification du manque produit un courriel à jour. La signature est effacée dès que le manque disparaît, donc une rupture ultérieure identique repart avec le rang suivant et notifie de nouveau le magasin.
- La clôture normale est réalisée par le demandeur d'origine.
- Le Chef dispose d'une clôture exceptionnelle, ouverte par une action distincte et exigeant un motif.
- Le template utilise `ctx.get('dss_event_key')` pour afficher un message adapté à chaque événement.

| Repère | À retenir |
|---|---|
| Envoi | Le module crée un mail en file; le traitement réel dépend de la file Odoo et du SMTP configuré. |
| Déduplication | Une notification par demande et clé d'événement. |
| Référence détaillée | Consulter la fiche [courriels et SMTP](../06-integrations/01-email-smtp.md). |
| Sources workflow | [`models/dss_notification.py`](../../models/dss_notification.py), [`data/dss_mail_templates.xml`](../../data/dss_mail_templates.xml). |
| Sources AM-12 | [`models/dss_stock_alert.py`](../../models/dss_stock_alert.py), [`data/dss_stock_alert_cron.xml`](../../data/dss_stock_alert_cron.xml), [`data/dss_stock_alert_mail.xml`](../../data/dss_stock_alert_mail.xml). |