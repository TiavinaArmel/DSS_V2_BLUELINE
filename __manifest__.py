# -*- coding: utf-8 -*-
{
    # Nom lisible du module affiché dans la liste des applications Odoo
    "name": "DSS V2 - Demande de Sortie de Stock",

    # Version du module DSS
    "version": "2.35",

    # Dépendances Odoo :
    # - web   : assets et rapports QWeb
    # - stock : mouvements de stock (Inventory)
    # - mail  : chatter et notifications internes
    "depends": ["web", "stock", "mail"],

    # Auteur du module
    "author": "Tiavina Armel",

    # Catégorie Odoo (ici Inventory)
    "category": "Inventory",

    # Description fonctionnelle du module
    "description": "Digitalisation des Demandes de Sortie de Stock (DSS) selon cahier des charges",

    # Fichiers XML/CSV chargés par Odoo dans l'ordre :
    # sécurité → données → vues → menus → rapport
    "data": [
        # Sécurité : groupes et droits d'accès
        "security/dss_security.xml",
        "security/ir.model.access.csv",
        # Règles d'enregistrement : périmètre de visibilité par rôle.
        # Chargées après les ACL et les groupes, dont elles dépendent.
        "security/dss_record_rules.xml",
        # Règles d'enregistrement des templates de matériel (AM-02).
        "security/dss_template_rules.xml",

        # Données techniques : séquence de numérotation DSS 
        #Format DSS/XX/XX/XXXX
        "data/dss_sequence.xml",
        "data/dss_stock_alert_data.xml",
        "data/dss_stock_alert_mail.xml",
        "data/dss_stock_alert_cron.xml",
        "data/dss_mail_templates.xml",
        # Tâches planifiées : purge des courriels de notification.
        "data/dss_cron.xml",

        # Vues des assistants (wizards)
        "views/dss_qty_sortie_wizard_views.xml",     # quantité à sortir
        "views/dss_serie_wizard_views.xml",          # numéros de série (AM-03)
        "views/dss_rejet_wizard_views.xml",          # rejet de la DSS
        "views/dss_cloture_wizard_views.xml",        # clôture de la DSS
        "views/dss_validation_wizard_views.xml",     # validation de la DSS
        "views/dss_validation_finale_wizard_views.xml",  # retour du Chef Magasin
        "views/dss_auto_validation_wizard_views.xml",    # auto-validation du Chef

        "views/dss_stock_location_views.xml",
        "views/dss_request_search_views.xml",
        # Vues principales de la DSS
        "views/dss_request_views.xml",
        # Vues de configuration des services DSS
        "views/dss_service_views.xml",
        # Assets backend du Chatter DSS
        "views/assets_backend.xml",

        # Menus et actions
        "views/dss_menu.xml",
        # Templates de matériel par service (AM-02).
        "views/dss_template_views.xml",
        "views/dss_stock_alert_views.xml",
        "views/dss_group_menus.xml",
        # Délégations (suppléance) : après dss_menu.xml, dont elles utilisent le menu racine.
        "views/dss_delegation_views.xml",

        # Vues d'affichage
        "views/dss_request_display_views.xml",

        # Rapport PDF
        "report/dss_report.xml",
    ],

    # Le module apparaît comme une application dans Odoo
    "application": True,

    # Le module peut être installé
    "installable": True,
    "tests": [
        "tests/test_dss_notifications.py",
        "tests/test_dss_stock_location.py",
        "tests/test_dss_service.py",
        "tests/test_dss_closure.py",
        "tests/test_dss_quantities.py",
        "tests/test_dss_security.py",
        "tests/test_dss_no_parallel_circuit.py",
        "tests/test_dss_basculement_retour.py",
        "tests/test_dss_double_validation.py",
        "tests/test_dss_stock_alert.py",
        "tests/test_dss_serial_multi.py",
        "tests/test_dss_am03_series_valide_magasin.py",
        "tests/test_dss_serial_scenarios.py",
    ],
}