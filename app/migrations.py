"""Idempotent startup migrations run on every deployment."""
from __future__ import annotations

import logging

from app.database import iso_utc, utc_now, write_tx
from app.seed import (
    INITIAL_PERFUMES,
    MIGRATION_ADD_CHANEL_COCO_V5,
    MIGRATION_HISTORICAL_V2,
    MIGRATION_ITEM_PAID_QTY_V4,
    MIGRATION_PAYMENTS_V3,
    MIGRATION_RETAIL_PRICES,
    insert_historical_orders,
)

logger = logging.getLogger("maguette.migrations")


def run_migrations() -> None:
    """Apply pending database migrations atomically."""
    now_str = iso_utc(utc_now())
    with write_tx() as conn:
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

        applied_v3 = conn.execute(
            "SELECT 1 FROM schema_migrations WHERE id = ?",
            (MIGRATION_PAYMENTS_V3,),
        ).fetchone()
        if applied_v3 is None:
            order_cols = {
                row["name"]
                for row in conn.execute("PRAGMA table_info(orders)").fetchall()
            }
            if "paid_cents" not in order_cols:
                conn.execute(
                    "ALTER TABLE orders ADD COLUMN paid_cents INTEGER NOT NULL DEFAULT 0"
                )
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS order_payments (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    order_id INTEGER NOT NULL,
                    amount_cents INTEGER NOT NULL,
                    payment_method TEXT NOT NULL DEFAULT 'especes',
                    note TEXT NOT NULL DEFAULT '',
                    paid_at TEXT NOT NULL,
                    FOREIGN KEY (order_id) REFERENCES orders(id) ON DELETE CASCADE
                )
                """
            )
            conn.execute(
                "CREATE INDEX IF NOT EXISTS idx_order_payments_order_id ON order_payments(order_id)"
            )

            paid_orders = conn.execute(
                """
                SELECT id, total_selling_cents, created_at, confirmed_at
                FROM orders
                WHERE status = 'paid'
                """
            ).fetchall()
            for o in paid_orders:
                oid = int(o["id"])
                total_sell = int(o["total_selling_cents"])
                conn.execute(
                    "UPDATE orders SET paid_cents = ? WHERE id = ?",
                    (total_sell, oid),
                )
                has_payment = conn.execute(
                    "SELECT 1 FROM order_payments WHERE order_id = ? LIMIT 1",
                    (oid,),
                ).fetchone()
                if has_payment is None and total_sell > 0:
                    paid_at = o["confirmed_at"] or o["created_at"] or now_str
                    conn.execute(
                        """
                        INSERT INTO order_payments (
                            order_id, amount_cents, payment_method, note, paid_at
                        ) VALUES (?, ?, 'especes', 'Paiement initial', ?)
                        """,
                        (oid, total_sell, paid_at),
                    )

            conn.execute(
                "INSERT INTO schema_migrations (id, applied_at) VALUES (?, ?)",
                (MIGRATION_PAYMENTS_V3, now_str),
            )
            logger.info("Migration %s appliquée avec succès.", MIGRATION_PAYMENTS_V3)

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

        applied_v4 = conn.execute(
            "SELECT 1 FROM schema_migrations WHERE id = ?",
            (MIGRATION_ITEM_PAID_QTY_V4,),
        ).fetchone()
        if applied_v4 is None:
            item_cols = {
                row["name"]
                for row in conn.execute("PRAGMA table_info(order_items)").fetchall()
            }
            if "paid_quantity" not in item_cols:
                conn.execute(
                    "ALTER TABLE order_items ADD COLUMN paid_quantity INTEGER NOT NULL DEFAULT 0"
                )
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS order_payment_items (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    payment_id INTEGER NOT NULL,
                    order_item_id INTEGER,
                    perfume_name TEXT NOT NULL,
                    quantity INTEGER NOT NULL,
                    FOREIGN KEY (payment_id) REFERENCES order_payments(id) ON DELETE CASCADE,
                    FOREIGN KEY (order_item_id) REFERENCES order_items(id) ON DELETE SET NULL
                )
                """
            )
            conn.execute(
                "CREATE INDEX IF NOT EXISTS idx_order_payment_items_payment_id ON order_payment_items(payment_id)"
            )
            conn.execute(
                """
                UPDATE order_items
                SET paid_quantity = quantity
                WHERE order_id IN (SELECT id FROM orders WHERE status IN ('paid', 'partial'))
                  AND paid_quantity = 0
                """
            )
            conn.execute(
                "INSERT INTO schema_migrations (id, applied_at) VALUES (?, ?)",
                (MIGRATION_ITEM_PAID_QTY_V4, now_str),
            )
            logger.info("Migration %s appliquée avec succès.", MIGRATION_ITEM_PAID_QTY_V4)

        applied_v5 = conn.execute(
            "SELECT 1 FROM schema_migrations WHERE id = ?",
            (MIGRATION_ADD_CHANEL_COCO_V5,),
        ).fetchone()
        if applied_v5 is None:
            coco = next(
                (p for p in INITIAL_PERFUMES if p["slug"] == "chanel-coco-edp"),
                None,
            )
            if coco is not None:
                exists = conn.execute(
                    "SELECT 1 FROM perfumes WHERE slug = ?",
                    (coco["slug"],),
                ).fetchone()
                if exists is None:
                    conn.execute(
                        """
                        INSERT INTO perfumes (
                            slug, name, brand, concentration, volume_ml, gender,
                            description, image_url, buying_price_cents, selling_price_cents,
                            retail_price_cents, stock_quantity, reserved_quantity, active,
                            created_at, updated_at
                        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 0, 1, ?, ?)
                        """,
                        (
                            coco["slug"],
                            coco["name"],
                            coco["brand"],
                            coco["concentration"],
                            coco["volume_ml"],
                            coco["gender"],
                            coco["description"],
                            coco["image_url"],
                            coco["buying_price_cents"],
                            coco["selling_price_cents"],
                            coco["retail_price_cents"],
                            coco["stock_quantity"],
                            now_str,
                            now_str,
                        ),
                    )
            conn.execute(
                "INSERT INTO schema_migrations (id, applied_at) VALUES (?, ?)",
                (MIGRATION_ADD_CHANEL_COCO_V5, now_str),
            )
            logger.info("Migration %s appliquée avec succès.", MIGRATION_ADD_CHANEL_COCO_V5)
