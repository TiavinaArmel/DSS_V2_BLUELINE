# -*- coding: utf-8 -*-
"""Migre les numéros de série existants vers le Many2many lot_ids."""

import logging


_logger = logging.getLogger(__name__)


def migrate(cr, installed_version):
    cr.execute(
        """
        SELECT column_name
          FROM information_schema.columns
         WHERE table_schema = 'public'
           AND table_name = 'dss_request_line'
           AND column_name = 'lot_id'
        """
    )
    if not cr.fetchone():
        return

    cr.execute(
        """
        SELECT count(*)
          FROM dss_request_line
         WHERE lot_id IS NOT NULL
        """
    )
    lignes_migrees = cr.fetchone()[0]
    cr.execute(
        """
        INSERT INTO dss_request_line_lot_rel (line_id, lot_id)
        SELECT id, lot_id
          FROM dss_request_line
         WHERE lot_id IS NOT NULL
        ON CONFLICT DO NOTHING
        """
    )
    cr.execute("ALTER TABLE dss_request_line DROP COLUMN lot_id")
    _logger.info(
        "DSS migration 2.35: %s ligne(s) avec numéro(s) transférée(s) vers lot_ids.",
        lignes_migrees,
    )
