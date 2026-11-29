"""Idempotent startup migrations run on every deployment."""
from __future__ import annotations

import logging

from app.database import iso_utc, utc_now, write_tx
from app.seed import MIGRATION_HISTORICAL_V2, insert_historical_orders

logger = logging.getLogger("maguette.migrations")


def run_migrations() -> None:
    """Apply pending database migrations atomically."""
    now_str = iso_utc(utc_now())
    with write_tx() as conn:
        applied = conn.execute(
            "SELECT 1 FROM schema_migrations WHERE id = ?",
            (MIGRATION_HISTORICAL_V2,),
        ).fetchone()
        if applied is None:
            conn.execute("DELETE FROM orders WHERE is_historical = 1")
            insert_historical_orders(conn, now_str)
            conn.execute(
                "INSERT INTO schema_migrations (id, applied_at) VALUES (?, ?)",
                (MIGRATION_HISTORICAL_V2, now_str),
            )
            logger.info("Migration %s appliquée avec succès.", MIGRATION_HISTORICAL_V2)
