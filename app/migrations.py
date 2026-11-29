"""Idempotent startup migrations run on every deployment."""
from __future__ import annotations

import logging

from app.database import iso_utc, utc_now, write_tx
from app.seed import (
    INITIAL_PERFUMES,
    MIGRATION_HISTORICAL_V2,
    MIGRATION_RETAIL_PRICES,
    insert_historical_orders,
)

logger = logging.getLogger("maguette.migrations")


def run_migrations() -> None:
    """Apply pending database migrations atomically."""
    now_str = iso_utc(utc_now())
    with write_tx() as conn:
        applied_v1 = conn.execute(
            "SELECT 1 FROM schema_migrations WHERE id = ?",
            (MIGRATION_HISTORICAL_V2,),
        ).fetchone()
        if applied_v1 is None:
            conn.execute("DELETE FROM orders WHERE is_historical = 1")
            insert_historical_orders(conn, now_str)
            conn.execute(
                "INSERT INTO schema_migrations (id, applied_at) VALUES (?, ?)",
                (MIGRATION_HISTORICAL_V2, now_str),
            )
            logger.info("Migration %s appliquée avec succès.", MIGRATION_HISTORICAL_V2)

        applied_v2 = conn.execute(
            "SELECT 1 FROM schema_migrations WHERE id = ?",
            (MIGRATION_RETAIL_PRICES,),
        ).fetchone()
        if applied_v2 is None:
            cols = {
                row["name"]
                for row in conn.execute("PRAGMA table_info(perfumes)").fetchall()
            }
            if "retail_price_cents" not in cols:
                conn.execute(
                    "ALTER TABLE perfumes ADD COLUMN retail_price_cents INTEGER NOT NULL DEFAULT 0"
                )
            for p in INITIAL_PERFUMES:
                conn.execute(
                    """
                    UPDATE perfumes
                    SET retail_price_cents = ?
                    WHERE slug = ? AND retail_price_cents = 0
                    """,
                    (p["retail_price_cents"], p["slug"]),
                )
            conn.execute(
                "INSERT INTO schema_migrations (id, applied_at) VALUES (?, ?)",
                (MIGRATION_RETAIL_PRICES, now_str),
            )
            logger.info("Migration %s appliquée avec succès.", MIGRATION_RETAIL_PRICES)
