# -*- coding: utf-8 -*-
"""Rapproche la tâche de synchro des suppléances sur les bases existantes.

La tâche est déclarée avec noupdate="1" dans data/dss_cron.xml : la mise à
jour du module ne réécrit donc pas un enregistrement déjà créé. Cette
migration aligne l'intervalle existant sur la nouvelle définition (5 minutes),
pour que la visibilité d'une délégation expirée soit retirée rapidement.
"""


def migrate(cr, version):
    if not version:
        return
    cr.execute(
        """
        UPDATE ir_cron c
           SET interval_number = 5,
               interval_type = 'minutes'
          FROM ir_model_data d
         WHERE d.model = 'ir.cron'
           AND d.module = 'dss_v2'
           AND d.name = 'ir_cron_dss_sync_suppleances'
           AND c.id = d.res_id
        """
    )
