"""SQLite database layer with atomic stock reservation & order management."""
from __future__ import annotations

import re
import sqlite3
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
from typing import Any, Iterator

from app.config import get_settings


class StockError(Exception):
    """Raised when an action violates stock or order state constraints."""


PAYMENT_METHODS: list[tuple[str, str]] = [
    ("especes", "Espèces"),
    ("virement", "Virement"),
    ("wero", "Wero / Paylib"),
    ("lydia", "Lydia / Sumeria"),
    ("carte", "Carte bancaire"),
    ("cheque", "Chèque"),
    ("autre", "Autre"),
]
VALID_PAYMENT_METHOD_KEYS = {k for k, _ in PAYMENT_METHODS}


def utc_now() -> datetime:
    return datetime.now(timezone.utc)


def iso_utc(dt: datetime) -> str:
    return dt.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def parse_iso(val: str | None) -> datetime | None:
    if not val:
        return None
    cleaned = val.strip()
    if cleaned.endswith("Z"):
        cleaned = cleaned[:-1] + "+00:00"
    return datetime.fromisoformat(cleaned)


def slugify(text: str) -> str:
    replacements = {
        "à": "a", "â": "a", "ä": "a",
        "é": "e", "è": "e", "ê": "e", "ë": "e",
        "î": "i", "ï": "i",
        "ô": "o", "ö": "o",
        "ù": "u", "û": "u", "ü": "u",
        "ç": "c", "°": "", "'": "-", "’": "-",
    }
    s = text.lower().strip()
    for src, dst in replacements.items():
        s = s.replace(src, dst)
    s = re.sub(r"[^a-z0-9]+", "-", s)
    return s.strip("-") or "parfum"


def get_connection() -> sqlite3.Connection:
    settings = get_settings()
    conn = sqlite3.connect(
        str(settings.db_path),
        timeout=15.0,
        isolation_level=None,  # Explicit transaction control
        check_same_thread=False,
    )
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON;")
    conn.execute("PRAGMA busy_timeout = 10000;")
    return conn


@contextmanager
def write_tx() -> Iterator[sqlite3.Connection]:
    conn = get_connection()
    try:
        conn.execute("BEGIN IMMEDIATE;")
        yield conn
        conn.execute("COMMIT;")
    except Exception:
        try:
            conn.execute("ROLLBACK;")
        except sqlite3.Error:
            pass
        raise
    finally:
        conn.close()


@contextmanager
def read_conn() -> Iterator[sqlite3.Connection]:
    conn = get_connection()
    try:
        yield conn
    finally:
        conn.close()


def init_db() -> None:
    conn = get_connection()
    try:
        conn.execute("PRAGMA journal_mode = WAL;")
        conn.executescript(
            """
            CREATE TABLE IF NOT EXISTS perfumes (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                slug TEXT NOT NULL UNIQUE,
                name TEXT NOT NULL,
                brand TEXT NOT NULL,
                concentration TEXT NOT NULL DEFAULT 'Eau de Parfum',
                volume_ml INTEGER NOT NULL DEFAULT 100,
                gender TEXT NOT NULL DEFAULT 'femme',
                description TEXT NOT NULL DEFAULT '',
                image_url TEXT NOT NULL DEFAULT '',
                buying_price_cents INTEGER NOT NULL DEFAULT 0,
                selling_price_cents INTEGER NOT NULL DEFAULT 0,
                retail_price_cents INTEGER NOT NULL DEFAULT 0,
                stock_quantity INTEGER NOT NULL DEFAULT 0,
                reserved_quantity INTEGER NOT NULL DEFAULT 0,
                active INTEGER NOT NULL DEFAULT 1,
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS orders (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                order_code TEXT NOT NULL UNIQUE,
                customer_name TEXT NOT NULL,
                customer_phone TEXT NOT NULL DEFAULT '',
                customer_note TEXT NOT NULL DEFAULT '',
                status TEXT NOT NULL DEFAULT 'pending',
                total_selling_cents INTEGER NOT NULL DEFAULT 0,
                total_buying_cents INTEGER NOT NULL DEFAULT 0,
                paid_cents INTEGER NOT NULL DEFAULT 0,
                is_historical INTEGER NOT NULL DEFAULT 0,
                created_at TEXT NOT NULL,
                expires_at TEXT,
                confirmed_at TEXT,
                cancelled_at TEXT
            );

            CREATE TABLE IF NOT EXISTS order_items (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                order_id INTEGER NOT NULL,
                perfume_id INTEGER,
                perfume_name TEXT NOT NULL,
                brand TEXT NOT NULL,
                volume_ml INTEGER NOT NULL DEFAULT 100,
                quantity INTEGER NOT NULL,
                paid_quantity INTEGER NOT NULL DEFAULT 0,
                unit_selling_cents INTEGER NOT NULL,
                unit_buying_cents INTEGER NOT NULL,
                FOREIGN KEY (order_id) REFERENCES orders(id) ON DELETE CASCADE,
                FOREIGN KEY (perfume_id) REFERENCES perfumes(id) ON DELETE SET NULL
            );

            CREATE TABLE IF NOT EXISTS order_payments (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                order_id INTEGER NOT NULL,
                amount_cents INTEGER NOT NULL,
                payment_method TEXT NOT NULL DEFAULT 'especes',
                note TEXT NOT NULL DEFAULT '',
                paid_at TEXT NOT NULL,
                FOREIGN KEY (order_id) REFERENCES orders(id) ON DELETE CASCADE
            );

            CREATE TABLE IF NOT EXISTS order_payment_items (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                payment_id INTEGER NOT NULL,
                order_item_id INTEGER,
                perfume_name TEXT NOT NULL,
                quantity INTEGER NOT NULL,
                FOREIGN KEY (payment_id) REFERENCES order_payments(id) ON DELETE CASCADE,
                FOREIGN KEY (order_item_id) REFERENCES order_items(id) ON DELETE SET NULL
            );

            CREATE TABLE IF NOT EXISTS push_subscriptions (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                endpoint TEXT NOT NULL UNIQUE,
                p256dh TEXT NOT NULL,
                auth TEXT NOT NULL,
                user_agent TEXT NOT NULL DEFAULT '',
                created_at TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS schema_migrations (
                id TEXT PRIMARY KEY,
                applied_at TEXT NOT NULL
            );

            CREATE INDEX IF NOT EXISTS idx_perfumes_brand ON perfumes(brand);
            CREATE INDEX IF NOT EXISTS idx_orders_status ON orders(status);
            CREATE INDEX IF NOT EXISTS idx_order_items_order_id ON order_items(order_id);
            CREATE INDEX IF NOT EXISTS idx_order_payments_order_id ON order_payments(order_id);
            CREATE INDEX IF NOT EXISTS idx_order_payment_items_payment_id ON order_payment_items(payment_id);
            """
        )
    finally:
        conn.close()


def _perfume_row_to_dict(row: sqlite3.Row) -> dict[str, Any]:
    d = dict(row)
    d["available_quantity"] = max(0, int(d["stock_quantity"]) - int(d["reserved_quantity"]))
    retail = int(d.get("retail_price_cents") or 0)
    sell = int(d.get("selling_price_cents") or 0)
    if retail > 0 and sell > 0:
        d["discount_pct"] = round((1.0 - (sell / retail)) * 100.0, 1)
        d["savings_cents"] = max(0, retail - sell)
    else:
        d["discount_pct"] = None
        d["savings_cents"] = 0
    return d


def _perfume_row_to_public_dict(row: sqlite3.Row) -> dict[str, Any]:
    """Strictly public view: NO buying or selling prices exposed."""
    avail = max(0, int(row["stock_quantity"]) - int(row["reserved_quantity"]))
    return {
        "id": int(row["id"]),
        "slug": row["slug"],
        "name": row["name"],
        "brand": row["brand"],
        "concentration": row["concentration"],
        "volume_ml": int(row["volume_ml"]),
        "gender": row["gender"],
        "description": row["description"],
        "image_url": row["image_url"],
        "available_quantity": avail,
        "active": int(row["active"]),
    }


def expire_stale_reservations(conn: sqlite3.Connection | None = None) -> int:
    """Release reserved stock for pending orders past expires_at. Returns count expired."""
    now_str = iso_utc(utc_now())

    def _run(c: sqlite3.Connection) -> int:
        stale = c.execute(
            """
            SELECT id FROM orders
            WHERE status = 'pending' AND expires_at IS NOT NULL AND expires_at <= ?
            """,
            (now_str,),
        ).fetchall()
        if not stale:
            return 0
        for row in stale:
            oid = row["id"]
            items = c.execute(
                "SELECT perfume_id, quantity FROM order_items WHERE order_id = ?",
                (oid,),
            ).fetchall()
            for it in items:
                if it["perfume_id"] is not None:
                    c.execute(
                        """
                        UPDATE perfumes
                        SET reserved_quantity = MAX(0, reserved_quantity - ?),
                            updated_at = ?
                        WHERE id = ?
                        """,
                        (int(it["quantity"]), now_str, int(it["perfume_id"])),
                    )
            c.execute(
                "UPDATE orders SET status = 'expired' WHERE id = ?",
                (oid,),
            )
        return len(stale)

    if conn is not None:
        return _run(conn)
    with write_tx() as tx_conn:
        return _run(tx_conn)


def list_public_perfumes() -> list[dict[str, Any]]:
    expire_stale_reservations()
    with read_conn() as conn:
        rows = conn.execute(
            """
            SELECT id, slug, name, brand, concentration, volume_ml, gender,
                   description, image_url, stock_quantity, reserved_quantity, active
            FROM perfumes
            WHERE active = 1
            ORDER BY
                CASE WHEN (stock_quantity - reserved_quantity) > 0 THEN 0 ELSE 1 END,
                brand COLLATE NOCASE ASC,
                name COLLATE NOCASE ASC
            """
        ).fetchall()
        return [_perfume_row_to_public_dict(r) for r in rows]


def list_public_brands() -> list[str]:
    with read_conn() as conn:
        rows = conn.execute(
            "SELECT DISTINCT brand FROM perfumes WHERE active = 1 ORDER BY brand COLLATE NOCASE ASC"
        ).fetchall()
        return [r["brand"] for r in rows]


def list_admin_perfumes(
    search: str = "",
    brand: str = "",
    gender: str = "",
    stock_filter: str = "",
    sort: str = "brand",
) -> list[dict[str, Any]]:
    expire_stale_reservations()
    clauses: list[str] = []
    params: list[Any] = []
    if search.strip():
        like = f"%{search.strip()}%"
        clauses.append("(p.name LIKE ? OR p.brand LIKE ? OR p.concentration LIKE ?)")
        params.extend([like, like, like])
    if brand.strip():
        clauses.append("p.brand = ?")
        params.append(brand.strip())
    if gender.strip():
        clauses.append("p.gender = ?")
        params.append(gender.strip())
    if stock_filter == "in_stock":
        clauses.append("(p.stock_quantity - p.reserved_quantity) > 0")
    elif stock_filter == "low":
        clauses.append("(p.stock_quantity - p.reserved_quantity) = 1")
    elif stock_filter == "reserved":
        clauses.append("p.reserved_quantity > 0")
    elif stock_filter == "out":
        clauses.append("(p.stock_quantity - p.reserved_quantity) <= 0")

    where_sql = f"WHERE {' AND '.join(clauses)}" if clauses else ""
    order_map = {
        "brand": "p.brand COLLATE NOCASE ASC, p.name COLLATE NOCASE ASC",
        "name": "p.name COLLATE NOCASE ASC",
        "stock_asc": "(p.stock_quantity - p.reserved_quantity) ASC, p.brand COLLATE NOCASE ASC",
        "stock_desc": "(p.stock_quantity - p.reserved_quantity) DESC, p.brand COLLATE NOCASE ASC",
        "price_desc": "p.selling_price_cents DESC, p.brand COLLATE NOCASE ASC",
        "sold_desc": "sold_quantity DESC, p.brand COLLATE NOCASE ASC, p.name COLLATE NOCASE ASC",
    }
    order_sql = order_map.get(sort, order_map["brand"])

    with read_conn() as conn:
        rows = conn.execute(
            f"""
            SELECT p.*, COALESCE(s.sold_qty, 0) AS sold_quantity
            FROM perfumes p
            LEFT JOIN (
                SELECT oi.perfume_id, COALESCE(SUM(oi.paid_quantity), 0) AS sold_qty
                FROM order_items oi
                JOIN orders o ON o.id = oi.order_id
                WHERE o.status IN ('paid', 'partial')
                  AND oi.perfume_id IS NOT NULL
                GROUP BY oi.perfume_id
            ) s ON s.perfume_id = p.id
            {where_sql}
            ORDER BY {order_sql}
            """,
            params,
        ).fetchall()
        result: list[dict[str, Any]] = []
        for r in rows:
            d = _perfume_row_to_dict(r)
            d["sold_quantity"] = int(r["sold_quantity"])
            result.append(d)
        return result


def list_all_brands() -> list[str]:
    with read_conn() as conn:
        rows = conn.execute(
            "SELECT DISTINCT brand FROM perfumes ORDER BY brand COLLATE NOCASE ASC"
        ).fetchall()
        return [r["brand"] for r in rows]


def get_perfume(perfume_id: int) -> dict[str, Any] | None:
    with read_conn() as conn:
        row = conn.execute("SELECT * FROM perfumes WHERE id = ?", (perfume_id,)).fetchone()
        return _perfume_row_to_dict(row) if row else None


def _unique_slug(conn: sqlite3.Connection, base_slug: str, exclude_id: int | None = None) -> str:
    candidate = base_slug
    idx = 2
    while True:
        row = conn.execute(
            "SELECT id FROM perfumes WHERE slug = ?",
            (candidate,),
        ).fetchone()
        if row is None or (exclude_id is not None and int(row["id"]) == exclude_id):
            return candidate
        candidate = f"{base_slug}-{idx}"
        idx += 1


def create_perfume(data: dict[str, Any]) -> int:
    now_str = iso_utc(utc_now())
    with write_tx() as conn:
        base_slug = slugify(f"{data['name']}-{data['brand']}")
        slug = _unique_slug(conn, base_slug)
        cur = conn.execute(
            """
            INSERT INTO perfumes (
                slug, name, brand, concentration, volume_ml, gender,
                description, image_url, buying_price_cents, selling_price_cents,
                retail_price_cents, stock_quantity, reserved_quantity, active, created_at, updated_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 0, ?, ?, ?)
            """,
            (
                slug,
                data["name"].strip(),
                data["brand"].strip(),
                data["concentration"].strip(),
                int(data["volume_ml"]),
                data["gender"],
                data["description"].strip(),
                data["image_url"].strip(),
                int(data["buying_price_cents"]),
                int(data["selling_price_cents"]),
                int(data.get("retail_price_cents", 0)),
                int(data["stock_quantity"]),
                1 if data.get("active", True) else 0,
                now_str,
                now_str,
            ),
        )
        return int(cur.lastrowid)


def update_perfume(perfume_id: int, data: dict[str, Any]) -> None:
    now_str = iso_utc(utc_now())
    with write_tx() as conn:
        row = conn.execute("SELECT * FROM perfumes WHERE id = ?", (perfume_id,)).fetchone()
        if row is None:
            raise StockError("Parfum introuvable.")
        reserved = int(row["reserved_quantity"])
        new_stock = int(data["stock_quantity"])
        if new_stock < reserved:
            raise StockError(
                f"Impossible de fixer le stock a {new_stock} : {reserved} flacon(s) sont actuellement reserves."
            )
        conn.execute(
            """
            UPDATE perfumes SET
                name = ?,
                brand = ?,
                concentration = ?,
                volume_ml = ?,
                gender = ?,
                description = ?,
                image_url = ?,
                buying_price_cents = ?,
                selling_price_cents = ?,
                retail_price_cents = ?,
                stock_quantity = ?,
                active = ?,
                updated_at = ?
            WHERE id = ?
            """,
            (
                data["name"].strip(),
                data["brand"].strip(),
                data["concentration"].strip(),
                int(data["volume_ml"]),
                data["gender"],
                data["description"].strip(),
                data["image_url"].strip(),
                int(data["buying_price_cents"]),
                int(data["selling_price_cents"]),
                int(data.get("retail_price_cents", 0)),
                new_stock,
                1 if data.get("active", True) else 0,
                now_str,
                perfume_id,
            ),
        )


def adjust_perfume_stock(perfume_id: int, delta: int) -> dict[str, Any]:
    now_str = iso_utc(utc_now())
    with write_tx() as conn:
        expire_stale_reservations(conn)
        row = conn.execute("SELECT * FROM perfumes WHERE id = ?", (perfume_id,)).fetchone()
        if row is None:
            raise StockError("Parfum introuvable.")
        new_stock = int(row["stock_quantity"]) + delta
        reserved = int(row["reserved_quantity"])
        if new_stock < 0:
            raise StockError("Le stock ne peut pas etre negatif.")
        if new_stock < reserved:
            raise StockError(
                f"Impossible de descendre sous {reserved} : des commandes en attente reservent ces flacons."
            )
        conn.execute(
            "UPDATE perfumes SET stock_quantity = ?, updated_at = ? WHERE id = ?",
            (new_stock, now_str, perfume_id),
        )
        updated = conn.execute("SELECT * FROM perfumes WHERE id = ?", (perfume_id,)).fetchone()
        return _perfume_row_to_dict(updated)


def delete_perfume(perfume_id: int) -> None:
    with write_tx() as conn:
        row = conn.execute("SELECT reserved_quantity FROM perfumes WHERE id = ?", (perfume_id,)).fetchone()
        if row is None:
            raise StockError("Parfum introuvable.")
        if int(row["reserved_quantity"]) > 0:
            raise StockError("Impossible de supprimer un parfum ayant des reservations en cours.")
        conn.execute("DELETE FROM perfumes WHERE id = ?", (perfume_id,))


def _next_order_code(conn: sqlite3.Connection) -> str:
    row = conn.execute("SELECT COALESCE(MAX(id), 0) AS max_id FROM orders").fetchone()
    next_num = int(row["max_id"]) + 1
    return f"CMD-{next_num:04d}"


def create_order_reservation(
    customer_name: str,
    customer_phone: str,
    customer_note: str,
    items: list[dict[str, int]],
) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    """Atomically reserve stock for a buyer cart and create a pending order."""
    if not items:
        raise StockError("Votre panier est vide.")

    # Merge duplicate perfume_ids cleanly
    merged: dict[int, int] = {}
    for it in items:
        pid = int(it["perfume_id"])
        qty = int(it["quantity"])
        if qty <= 0:
            raise StockError("La quantite doit etre superieure a zero.")
        merged[pid] = merged.get(pid, 0) + qty

    settings = get_settings()
    now = utc_now()
    now_str = iso_utc(now)
    expires_str = iso_utc(now + timedelta(hours=settings.reservation_hours))

    with write_tx() as conn:
        expire_stale_reservations(conn)

        resolved_items: list[dict[str, Any]] = []
        total_selling = 0
        total_buying = 0

        for pid, qty in merged.items():
            p = conn.execute("SELECT * FROM perfumes WHERE id = ? AND active = 1", (pid,)).fetchone()
            if p is None:
                raise StockError("Un des parfums selectionnes n'est plus disponible.")
            avail = int(p["stock_quantity"]) - int(p["reserved_quantity"])
            if avail < qty:
                if avail <= 0:
                    raise StockError(f"{p['name']} ({p['brand']}) vient d'etre epuise.")
                raise StockError(
                    f"Stock insuffisant pour {p['name']} ({p['brand']}) : {avail} disponible(s)."
                )
            unit_sell = int(p["selling_price_cents"])
            unit_buy = int(p["buying_price_cents"])
            total_selling += unit_sell * qty
            total_buying += unit_buy * qty
            resolved_items.append(
                {
                    "perfume_id": pid,
                    "perfume_name": p["name"],
                    "brand": p["brand"],
                    "volume_ml": int(p["volume_ml"]),
                    "quantity": qty,
                    "unit_selling_cents": unit_sell,
                    "unit_buying_cents": unit_buy,
                }
            )

        # Reserve stock
        for it in resolved_items:
            conn.execute(
                """
                UPDATE perfumes
                SET reserved_quantity = reserved_quantity + ?, updated_at = ?
                WHERE id = ?
                """,
                (it["quantity"], now_str, it["perfume_id"]),
            )

        # Insert order with temporary code, then update using assigned ID
        temp_code = f"TMP-{now.timestamp()}"
        cur = conn.execute(
            """
            INSERT INTO orders (
                order_code, customer_name, customer_phone, customer_note,
                status, total_selling_cents, total_buying_cents,
                is_historical, created_at, expires_at
            ) VALUES (?, ?, ?, ?, 'pending', ?, ?, 0, ?, ?)
            """,
            (
                temp_code,
                customer_name.strip(),
                customer_phone.strip(),
                customer_note.strip(),
                total_selling,
                total_buying,
                now_str,
                expires_str,
            ),
        )
        order_id = int(cur.lastrowid)
        order_code = f"CMD-{order_id:04d}"
        conn.execute("UPDATE orders SET order_code = ? WHERE id = ?", (order_code, order_id))

        for it in resolved_items:
            conn.execute(
                """
                INSERT INTO order_items (
                    order_id, perfume_id, perfume_name, brand, volume_ml,
                    quantity, unit_selling_cents, unit_buying_cents
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    order_id,
                    it["perfume_id"],
                    it["perfume_name"],
                    it["brand"],
                    it["volume_ml"],
                    it["quantity"],
                    it["unit_selling_cents"],
                    it["unit_buying_cents"],
                ),
            )

        order_row = conn.execute("SELECT * FROM orders WHERE id = ?", (order_id,)).fetchone()
        item_rows = conn.execute(
            "SELECT * FROM order_items WHERE order_id = ? ORDER BY id ASC", (order_id,)
        ).fetchall()
        return dict(order_row), [dict(r) for r in item_rows]


def _apply_item_prices_in_tx(
    conn: sqlite3.Connection,
    order_id: int,
    prices_by_item_id: dict[int, int] | None,
) -> None:
    if not prices_by_item_id:
        return
    items = conn.execute(
        "SELECT id, quantity, unit_selling_cents FROM order_items WHERE order_id = ?",
        (order_id,),
    ).fetchall()
    if not items:
        return
    new_total_selling = 0
    for it in items:
        iid = int(it["id"])
        unit_sell = prices_by_item_id.get(iid, int(it["unit_selling_cents"]))
        if unit_sell < 0:
            raise StockError("Le prix de vente ne peut pas etre negatif.")
        if iid in prices_by_item_id:
            conn.execute(
                "UPDATE order_items SET unit_selling_cents = ? WHERE id = ?",
                (unit_sell, iid),
            )
        new_total_selling += unit_sell * int(it["quantity"])
    conn.execute(
        "UPDATE orders SET total_selling_cents = ? WHERE id = ?",
        (new_total_selling, order_id),
    )


def _recompute_order_totals_and_status(
    conn: sqlite3.Connection,
    order_id: int,
    now_str: str,
) -> dict[str, Any]:
    """Recalculate order totals from items & payments and keep partial/paid status consistent."""
    totals = conn.execute(
        """
        SELECT
            COALESCE(SUM(quantity * unit_selling_cents), 0) AS total_selling_cents,
            COALESCE(SUM(quantity * unit_buying_cents), 0) AS total_buying_cents
        FROM order_items
        WHERE order_id = ?
        """,
        (order_id,),
    ).fetchone()
    paid_row = conn.execute(
        "SELECT COALESCE(SUM(amount_cents), 0) AS paid_cents FROM order_payments WHERE order_id = ?",
        (order_id,),
    ).fetchone()

    total_sell = int(totals["total_selling_cents"])
    total_buy = int(totals["total_buying_cents"])
    paid_cents = int(paid_row["paid_cents"])

    order = conn.execute("SELECT status, confirmed_at FROM orders WHERE id = ?", (order_id,)).fetchone()
    status = order["status"]
    confirmed_at = order["confirmed_at"]

    if status in ("partial", "paid"):
        if paid_cents >= total_sell and total_sell > 0:
            status = "paid"
            if not confirmed_at:
                confirmed_at = now_str
        else:
            status = "partial"

    conn.execute(
        """
        UPDATE orders
        SET total_selling_cents = ?,
            total_buying_cents = ?,
            paid_cents = ?,
            status = ?,
            confirmed_at = ?
        WHERE id = ?
        """,
        (total_sell, total_buy, paid_cents, status, confirmed_at, order_id),
    )
    return dict(conn.execute("SELECT * FROM orders WHERE id = ?", (order_id,)).fetchone())


def _deduct_item_quantities_in_tx(
    conn: sqlite3.Connection,
    order_id: int,
    status: str,
    qty_by_item_id: dict[int, int],
    now_str: str,
) -> list[tuple[int, str, int]]:
    """Deduct specific unpaid item quantities from physical stock and mark them paid_quantity.

    Returns list of (order_item_id, perfume_name, deducted_qty).
    """
    if not qty_by_item_id:
        return []
    rows = conn.execute(
        "SELECT * FROM order_items WHERE order_id = ? ORDER BY id ASC",
        (order_id,),
    ).fetchall()
    by_id = {int(r["id"]): r for r in rows}

    deducted: list[tuple[int, str, int]] = []
    # Validate all requested quantities first
    for iid, pay_qty in qty_by_item_id.items():
        if pay_qty <= 0:
            continue
        it = by_id.get(int(iid))
        if it is None:
            raise StockError("Article introuvable dans cette commande.")
        unpaid = max(0, int(it["quantity"]) - int(it["paid_quantity"]))
        if pay_qty > unpaid:
            raise StockError(
                f"Quantité encaissée trop élevée pour {it['perfume_name']} ({unpaid} restant à encaisser)."
            )
        if status == "expired":
            if it["perfume_id"] is None:
                raise StockError(f"Le parfum {it['perfume_name']} a ete supprime du catalogue.")
            p = conn.execute(
                "SELECT name, stock_quantity, reserved_quantity FROM perfumes WHERE id = ?",
                (int(it["perfume_id"]),),
            ).fetchone()
            if p is None:
                raise StockError(f"Le parfum {it['perfume_name']} n'existe plus.")
            avail = int(p["stock_quantity"]) - int(p["reserved_quantity"])
            if avail < pay_qty:
                raise StockError(
                    f"Stock insuffisant pour confirmer {p['name']} apres expiration ({avail} disponible)."
                )
        deducted.append((int(iid), str(it["perfume_name"]), int(pay_qty)))

    for iid, _, pay_qty in deducted:
        it = by_id[iid]
        if it["perfume_id"] is not None:
            pid = int(it["perfume_id"])
            if status == "expired":
                conn.execute(
                    "UPDATE perfumes SET stock_quantity = MAX(0, stock_quantity - ?), updated_at = ? WHERE id = ?",
                    (pay_qty, now_str, pid),
                )
            else:
                conn.execute(
                    """
                    UPDATE perfumes
                    SET stock_quantity = MAX(0, stock_quantity - ?),
                        reserved_quantity = MAX(0, reserved_quantity - ?),
                        updated_at = ?
                    WHERE id = ?
                    """,
                    (pay_qty, pay_qty, now_str, pid),
                )
        conn.execute(
            "UPDATE order_items SET paid_quantity = paid_quantity + ? WHERE id = ?",
            (pay_qty, iid),
        )
    return deducted


def _record_payment_items_in_tx(
    conn: sqlite3.Connection,
    payment_id: int,
    deducted: list[tuple[int, str, int]],
) -> None:
    for iid, pname, qty in deducted:
        conn.execute(
            """
            INSERT INTO order_payment_items (payment_id, order_item_id, perfume_name, quantity)
            VALUES (?, ?, ?, ?)
            """,
            (payment_id, iid, pname, qty),
        )


def update_order_item_prices(order_id: int, prices_by_item_id: dict[int, int]) -> dict[str, Any]:
    """Update per-item selling prices on an order and recalculate totals/status."""
    now_str = iso_utc(utc_now())
    with write_tx() as conn:
        order = conn.execute("SELECT * FROM orders WHERE id = ?", (order_id,)).fetchone()
        if order is None:
            raise StockError("Commande introuvable.")
        _apply_item_prices_in_tx(conn, order_id, prices_by_item_id)
        return _recompute_order_totals_and_status(conn, order_id, now_str)


def confirm_order_payment(
    order_id: int,
    prices_by_item_id: dict[int, int] | None = None,
    payment_method: str = "especes",
) -> dict[str, Any]:
    """Mark order fully paid (recording remaining balance) and permanently deduct unpaid stock."""
    if payment_method not in VALID_PAYMENT_METHOD_KEYS:
        raise StockError("Moyen de paiement invalide.")
    now_str = iso_utc(utc_now())
    with write_tx() as conn:
        order = conn.execute("SELECT * FROM orders WHERE id = ?", (order_id,)).fetchone()
        if order is None:
            raise StockError("Commande introuvable.")
        status = order["status"]
        if status == "cancelled":
            raise StockError("Impossible de confirmer une commande deja annulee.")

        _apply_item_prices_in_tx(conn, order_id, prices_by_item_id)
        items = conn.execute("SELECT * FROM order_items WHERE order_id = ?", (order_id,)).fetchall()
        unpaid_map = {
            int(it["id"]): int(it["quantity"]) - int(it["paid_quantity"])
            for it in items
            if int(it["quantity"]) > int(it["paid_quantity"])
        }
        deducted = _deduct_item_quantities_in_tx(conn, order_id, status, unpaid_map, now_str)

        if status in ("pending", "expired"):
            conn.execute(
                "UPDATE orders SET status = 'partial', expires_at = NULL WHERE id = ?",
                (order_id,),
            )

        updated = _recompute_order_totals_and_status(conn, order_id, now_str)
        remaining = max(0, int(updated["total_selling_cents"]) - int(updated["paid_cents"]))
        if remaining > 0:
            cur = conn.execute(
                """
                INSERT INTO order_payments (order_id, amount_cents, payment_method, note, paid_at)
                VALUES (?, ?, ?, ?, ?)
                """,
                (order_id, remaining, payment_method, "Paiement complet", now_str),
            )
            _record_payment_items_in_tx(conn, int(cur.lastrowid), deducted)
            updated = _recompute_order_totals_and_status(conn, order_id, now_str)
        elif deducted:
            # Edge case: already paid in money, remaining bottles deducted
            cur = conn.execute(
                """
                INSERT INTO order_payments (order_id, amount_cents, payment_method, note, paid_at)
                VALUES (?, 0, ?, ?, ?)
                """,
                (order_id, payment_method, "Remise des flacons", now_str),
            )
            _record_payment_items_in_tx(conn, int(cur.lastrowid), deducted)
        return updated


def record_order_payment(
    order_id: int,
    amount_cents: int | None = None,
    payment_method: str = "especes",
    note: str = "",
    paid_items: dict[int, int] | None = None,
) -> dict[str, Any]:
    """Record a partial or full payment, deducting only the selected perfumes from physical stock."""
    if payment_method not in VALID_PAYMENT_METHOD_KEYS:
        raise StockError("Moyen de paiement invalide.")
    now_str = iso_utc(utc_now())

    with write_tx() as conn:
        order = conn.execute("SELECT * FROM orders WHERE id = ?", (order_id,)).fetchone()
        if order is None:
            raise StockError("Commande introuvable.")
        status = order["status"]
        if status == "cancelled":
            raise StockError("Impossible d'encaisser une commande annulee.")
        if status == "paid":
            raise StockError("Cette commande est deja entierement payee.")

        clean_items = {int(k): int(v) for k, v in (paid_items or {}).items() if int(v) > 0}
        if amount_cents is None:
            if not clean_items:
                raise StockError("Indiquez un montant ou sélectionnez au moins un parfum encaissé.")
            items = conn.execute("SELECT id, unit_selling_cents FROM order_items WHERE order_id = ?", (order_id,)).fetchall()
            price_by_id = {int(r["id"]): int(r["unit_selling_cents"]) for r in items}
            amount_cents = sum(price_by_id.get(iid, 0) * qty for iid, qty in clean_items.items())

        if amount_cents <= 0:
            raise StockError("Le montant encaisse doit etre superieur a zero.")

        remaining = max(0, int(order["total_selling_cents"]) - int(order["paid_cents"]))
        if remaining > 0 and amount_cents > remaining:
            raise StockError(
                f"Le montant depasse le reste a encaisser ({remaining / 100:.2f} €)."
            )

        deducted = _deduct_item_quantities_in_tx(conn, order_id, status, clean_items, now_str)
        if status in ("pending", "expired"):
            conn.execute(
                "UPDATE orders SET status = 'partial', expires_at = NULL WHERE id = ?",
                (order_id,),
            )

        cur = conn.execute(
            """
            INSERT INTO order_payments (order_id, amount_cents, payment_method, note, paid_at)
            VALUES (?, ?, ?, ?, ?)
            """,
            (order_id, amount_cents, payment_method, note.strip(), now_str),
        )
        payment_id = int(cur.lastrowid)
        _record_payment_items_in_tx(conn, payment_id, deducted)

        updated = _recompute_order_totals_and_status(conn, order_id, now_str)
        if updated["status"] == "paid":
            # Auto-settle any remaining unpaid bottles when the order becomes 100% paid
            items_after = conn.execute(
                "SELECT * FROM order_items WHERE order_id = ?", (order_id,)
            ).fetchall()
            leftover = {
                int(it["id"]): int(it["quantity"]) - int(it["paid_quantity"])
                for it in items_after
                if int(it["quantity"]) > int(it["paid_quantity"])
            }
            if leftover:
                extra = _deduct_item_quantities_in_tx(conn, order_id, "partial", leftover, now_str)
                _record_payment_items_in_tx(conn, payment_id, extra)
        return updated


def delete_order_payment(order_id: int, payment_id: int) -> dict[str, Any]:
    """Remove a recorded payment, restore its paid perfume quantities back to reserved, and recompute."""
    now_str = iso_utc(utc_now())
    with write_tx() as conn:
        order = conn.execute("SELECT * FROM orders WHERE id = ?", (order_id,)).fetchone()
        if order is None:
            raise StockError("Commande introuvable.")
        if order["status"] == "cancelled":
            raise StockError("Impossible de modifier les paiements d'une commande annulee.")

        existing = conn.execute(
            "SELECT id FROM order_payments WHERE id = ? AND order_id = ?",
            (payment_id, order_id),
        ).fetchone()
        if existing is None:
            raise StockError("Encaissement introuvable.")

        linked_items = conn.execute(
            "SELECT order_item_id, quantity FROM order_payment_items WHERE payment_id = ?",
            (payment_id,),
        ).fetchall()
        for li in linked_items:
            if li["order_item_id"] is None:
                continue
            it = conn.execute(
                "SELECT id, perfume_id, paid_quantity FROM order_items WHERE id = ? AND order_id = ?",
                (int(li["order_item_id"]), order_id),
            ).fetchone()
            if it is None:
                continue
            revert_qty = min(int(li["quantity"]), int(it["paid_quantity"]))
            if revert_qty > 0:
                conn.execute(
                    "UPDATE order_items SET paid_quantity = paid_quantity - ? WHERE id = ?",
                    (revert_qty, int(it["id"])),
                )
                if it["perfume_id"] is not None:
                    conn.execute(
                        """
                        UPDATE perfumes
                        SET stock_quantity = stock_quantity + ?,
                            reserved_quantity = reserved_quantity + ?,
                            updated_at = ?
                        WHERE id = ?
                        """,
                        (revert_qty, revert_qty, now_str, int(it["perfume_id"])),
                    )

        conn.execute(
            "DELETE FROM order_payments WHERE id = ? AND order_id = ?",
            (payment_id, order_id),
        )
        return _recompute_order_totals_and_status(conn, order_id, now_str)


def update_order_customer(
    order_id: int,
    customer_name: str,
    customer_phone: str,
    customer_note: str,
) -> dict[str, Any]:
    """Edit customer info and note on an existing order."""
    clean_name = customer_name.strip()
    if len(clean_name) < 2:
        raise StockError("Le nom du client doit contenir au moins 2 caracteres.")
    with write_tx() as conn:
        order = conn.execute("SELECT * FROM orders WHERE id = ?", (order_id,)).fetchone()
        if order is None:
            raise StockError("Commande introuvable.")
        if order["status"] == "cancelled":
            raise StockError("Impossible de modifier une commande annulee.")
        conn.execute(
            """
            UPDATE orders
            SET customer_name = ?, customer_phone = ?, customer_note = ?
            WHERE id = ?
            """,
            (clean_name, customer_phone.strip(), customer_note.strip(), order_id),
        )
        return dict(conn.execute("SELECT * FROM orders WHERE id = ?", (order_id,)).fetchone())


def update_order_items(
    order_id: int,
    updates_by_item_id: dict[int, dict[str, int]],
) -> dict[str, Any]:
    """Edit quantities and selling prices of existing items on a pending, partial, or paid order."""
    now_str = iso_utc(utc_now())
    with write_tx() as conn:
        expire_stale_reservations(conn)
        order = conn.execute("SELECT * FROM orders WHERE id = ?", (order_id,)).fetchone()
        if order is None:
            raise StockError("Commande introuvable.")
        status = order["status"]
        if status not in ("pending", "partial", "paid"):
            raise StockError("Impossible de modifier les articles d'une commande annulee ou expiree.")

        items = conn.execute(
            "SELECT * FROM order_items WHERE order_id = ? ORDER BY id ASC",
            (order_id,),
        ).fetchall()
        if not items:
            raise StockError("Aucun article dans cette commande.")

        remaining_lines = 0
        deltas: list[tuple[sqlite3.Row, int, int]] = []
        for it in items:
            iid = int(it["id"])
            upd = updates_by_item_id.get(iid)
            new_qty = int(upd["quantity"]) if upd and "quantity" in upd else int(it["quantity"])
            new_price = (
                int(upd["unit_selling_cents"])
                if upd and "unit_selling_cents" in upd
                else int(it["unit_selling_cents"])
            )
            if new_qty < 0:
                raise StockError("La quantite ne peut pas etre negative.")
            if new_price < 0:
                raise StockError("Le prix de vente ne peut pas etre negatif.")
            if new_qty > 0:
                remaining_lines += 1
            deltas.append((it, new_qty, new_price))

        if remaining_lines == 0:
            raise StockError(
                "Une commande doit contenir au moins un article. Annulez la commande pour tout retirer."
            )

        # First validate any stock increases
        for it, new_qty, _ in deltas:
            old_qty = int(it["quantity"])
            diff = new_qty - old_qty
            if diff > 0:
                if it["perfume_id"] is None:
                    raise StockError(f"Le parfum {it['perfume_name']} a ete supprime du catalogue.")
                p = conn.execute(
                    "SELECT name, stock_quantity, reserved_quantity FROM perfumes WHERE id = ?",
                    (int(it["perfume_id"]),),
                ).fetchone()
                if p is None:
                    raise StockError(f"Le parfum {it['perfume_name']} n'existe plus.")
                avail = int(p["stock_quantity"]) - int(p["reserved_quantity"])
                if avail < diff:
                    raise StockError(
                        f"Stock insuffisant pour ajouter {diff}x {p['name']} ({avail} disponible)."
                    )

        # Apply stock adjustments and item updates using per-item paid_quantity invariant
        for it, new_qty, new_price in deltas:
            iid = int(it["id"])
            old_qty = int(it["quantity"])
            paid_qty = int(it["paid_quantity"])
            diff = new_qty - old_qty

            if diff > 0:
                if it["perfume_id"] is not None:
                    conn.execute(
                        """
                        UPDATE perfumes
                        SET reserved_quantity = reserved_quantity + ?, updated_at = ?
                        WHERE id = ?
                        """,
                        (diff, now_str, int(it["perfume_id"])),
                    )
            elif diff < 0:
                reduce = -diff
                unpaid = max(0, old_qty - paid_qty)
                release_reserved = min(unpaid, reduce)
                restore_stock = reduce - release_reserved
                if it["perfume_id"] is not None:
                    pid = int(it["perfume_id"])
                    if release_reserved > 0:
                        conn.execute(
                            """
                            UPDATE perfumes
                            SET reserved_quantity = MAX(0, reserved_quantity - ?), updated_at = ?
                            WHERE id = ?
                            """,
                            (release_reserved, now_str, pid),
                        )
                    if restore_stock > 0:
                        conn.execute(
                            """
                            UPDATE perfumes
                            SET stock_quantity = stock_quantity + ?, updated_at = ?
                            WHERE id = ?
                            """,
                            (restore_stock, now_str, pid),
                        )
                if restore_stock > 0:
                    conn.execute(
                        "UPDATE order_items SET paid_quantity = MAX(0, paid_quantity - ?) WHERE id = ?",
                        (restore_stock, iid),
                    )

            if new_qty == 0:
                conn.execute("DELETE FROM order_items WHERE id = ?", (iid,))
            else:
                conn.execute(
                    "UPDATE order_items SET quantity = ?, unit_selling_cents = ? WHERE id = ?",
                    (new_qty, new_price, iid),
                )

        return _recompute_order_totals_and_status(conn, order_id, now_str)


def add_order_item(
    order_id: int,
    perfume_id: int,
    quantity: int,
    unit_selling_cents: int,
) -> dict[str, Any]:
    """Add a perfume line to an existing pending, partial, or paid order."""
    if quantity <= 0:
        raise StockError("La quantite doit etre superieure a zero.")
    if unit_selling_cents < 0:
        raise StockError("Le prix de vente ne peut pas etre negatif.")
    now_str = iso_utc(utc_now())

    with write_tx() as conn:
        expire_stale_reservations(conn)
        order = conn.execute("SELECT * FROM orders WHERE id = ?", (order_id,)).fetchone()
        if order is None:
            raise StockError("Commande introuvable.")
        status = order["status"]
        if status not in ("pending", "partial", "paid"):
            raise StockError("Impossible d'ajouter un article a cette commande.")

        p = conn.execute("SELECT * FROM perfumes WHERE id = ?", (perfume_id,)).fetchone()
        if p is None:
            raise StockError("Parfum introuvable.")
        avail = int(p["stock_quantity"]) - int(p["reserved_quantity"])
        if avail < quantity:
            raise StockError(f"Stock insuffisant pour {p['name']} ({avail} disponible).")

        # Newly added bottles are unpaid until paid -> hold them in reserved_quantity
        conn.execute(
            "UPDATE perfumes SET reserved_quantity = reserved_quantity + ?, updated_at = ? WHERE id = ?",
            (quantity, now_str, perfume_id),
        )

        conn.execute(
            """
            INSERT INTO order_items (
                order_id, perfume_id, perfume_name, brand, volume_ml,
                quantity, paid_quantity, unit_selling_cents, unit_buying_cents
            ) VALUES (?, ?, ?, ?, ?, ?, 0, ?, ?)
            """,
            (
                order_id,
                perfume_id,
                p["name"],
                p["brand"],
                int(p["volume_ml"]),
                quantity,
                unit_selling_cents,
                int(p["buying_price_cents"]),
            ),
        )
        return _recompute_order_totals_and_status(conn, order_id, now_str)


def cancel_order(order_id: int) -> dict[str, Any]:
    """Cancel a pending, partial, or paid order and restore/release stock accordingly."""
    now_str = iso_utc(utc_now())
    with write_tx() as conn:
        order = conn.execute("SELECT * FROM orders WHERE id = ?", (order_id,)).fetchone()
        if order is None:
            raise StockError("Commande introuvable.")
        status = order["status"]
        if status == "cancelled":
            return dict(order)
        if status == "expired":
            conn.execute(
                "UPDATE orders SET status = 'cancelled', cancelled_at = ? WHERE id = ?",
                (now_str, order_id),
            )
            return dict(conn.execute("SELECT * FROM orders WHERE id = ?", (order_id,)).fetchone())

        items = conn.execute("SELECT * FROM order_items WHERE order_id = ?", (order_id,)).fetchall()
        for it in items:
            if it["perfume_id"] is None:
                continue
            pid = int(it["perfume_id"])
            qty = int(it["quantity"])
            paid_qty = int(it["paid_quantity"])
            unpaid_qty = max(0, qty - paid_qty)
            if paid_qty > 0:
                conn.execute(
                    "UPDATE perfumes SET stock_quantity = stock_quantity + ?, updated_at = ? WHERE id = ?",
                    (paid_qty, now_str, pid),
                )
            if unpaid_qty > 0:
                conn.execute(
                    "UPDATE perfumes SET reserved_quantity = MAX(0, reserved_quantity - ?), updated_at = ? WHERE id = ?",
                    (unpaid_qty, now_str, pid),
                )

        conn.execute(
            "UPDATE orders SET status = 'cancelled', cancelled_at = ? WHERE id = ?",
            (now_str, order_id),
        )
        return dict(conn.execute("SELECT * FROM orders WHERE id = ?", (order_id,)).fetchone())


def create_manual_order(
    customer_name: str,
    customer_phone: str,
    customer_note: str,
    items: list[tuple[int, int, int] | tuple[int, int, int, int]],
    payment_method: str = "especes",
    initial_status: str = "paid",
    initial_paid_cents: int | None = None,
    auto_expire: bool = False,
) -> dict[str, Any]:
    """Create a manual multi-perfume order or sale from the admin panel."""
    if not items:
        raise StockError("Sélectionnez au moins un parfum.")
    if initial_status not in {"paid", "partial", "pending"}:
        raise StockError("Statut initial invalide.")
    if payment_method not in VALID_PAYMENT_METHOD_KEYS:
        raise StockError("Moyen de paiement invalide.")

    normalized_items: list[tuple[int, int, int, int]] = []
    qty_by_perfume: dict[int, int] = {}
    for row in items:
        if len(row) == 3:
            perfume_id, quantity, unit_selling_cents = row
            paid_qty = 0
        elif len(row) == 4:
            perfume_id, quantity, unit_selling_cents, paid_qty = row
        else:
            raise StockError("Format d'article invalide.")
        if quantity <= 0:
            raise StockError("La quantité doit être supérieure à zéro.")
        if unit_selling_cents < 0:
            raise StockError("Le prix de vente ne peut pas être négatif.")
        if paid_qty < 0 or paid_qty > quantity:
            raise StockError("La quantité déjà payée ne peut pas dépasser la quantité commandée.")
        normalized_items.append((perfume_id, quantity, unit_selling_cents, paid_qty))
        qty_by_perfume[perfume_id] = qty_by_perfume.get(perfume_id, 0) + quantity

    now_dt = utc_now()
    now_str = iso_utc(now_dt)

    with write_tx() as conn:
        expire_stale_reservations(conn)
        perfume_rows: dict[int, Any] = {}
        for perfume_id, needed_qty in qty_by_perfume.items():
            p = conn.execute("SELECT * FROM perfumes WHERE id = ?", (perfume_id,)).fetchone()
            if p is None:
                raise StockError("Parfum introuvable.")
            avail = int(p["stock_quantity"]) - int(p["reserved_quantity"])
            if avail < needed_qty:
                raise StockError(
                    f"Stock disponible insuffisant pour {p['name']} ({avail} disponible)."
                )
            perfume_rows[perfume_id] = p

        total_sell = 0
        total_buy = 0
        selected_paid_items_total = 0
        resolved_items: list[tuple[int, Any, int, int, int, int]] = []
        for perfume_id, quantity, unit_selling_cents, item_paid_qty in normalized_items:
            p = perfume_rows[perfume_id]
            unit_buy = int(p["buying_price_cents"])
            total_sell += unit_selling_cents * quantity
            total_buy += unit_buy * quantity
            selected_paid_items_total += unit_selling_cents * item_paid_qty
            resolved_items.append(
                (perfume_id, p, quantity, unit_selling_cents, unit_buy, item_paid_qty)
            )

        if initial_status == "pending":
            paid_now = 0
            status = "pending"
            is_fully_paid = False
            expires_at: str | None = (
                iso_utc(now_dt + timedelta(hours=get_settings().reservation_hours))
                if auto_expire
                else None
            )
            confirmed_at: str | None = None
        elif initial_status == "paid":
            paid_now = total_sell
            is_fully_paid = True
            status = "paid"
            expires_at = None
            confirmed_at = now_str
        else:
            paid_now = (
                selected_paid_items_total
                if initial_paid_cents is None
                else int(initial_paid_cents)
            )
            if paid_now < 0:
                raise StockError("Le montant encaissé ne peut pas être négatif.")
            if total_sell > 0 and paid_now > total_sell:
                raise StockError("Le montant encaissé dépasse le total de la commande.")
            if selected_paid_items_total > 0 and paid_now == 0:
                raise StockError(
                    "Indiquez le montant encaissé pour les parfums marqués comme payés."
                )
            is_fully_paid = total_sell > 0 and paid_now >= total_sell
            status = "paid" if is_fully_paid else "partial"
            expires_at = None
            confirmed_at = now_str if is_fully_paid else None

        deduct_by_perfume: dict[int, int] = {}
        reserve_by_perfume: dict[int, int] = {}
        item_effective_paid: list[int] = []
        for perfume_id, _, quantity, _, _, item_paid_qty in resolved_items:
            if is_fully_paid:
                eff_paid = quantity
            elif status == "pending":
                eff_paid = 0
            else:
                eff_paid = item_paid_qty
            item_effective_paid.append(eff_paid)
            if eff_paid > 0:
                deduct_by_perfume[perfume_id] = deduct_by_perfume.get(perfume_id, 0) + eff_paid
            unpaid_qty = quantity - eff_paid
            if unpaid_qty > 0:
                reserve_by_perfume[perfume_id] = (
                    reserve_by_perfume.get(perfume_id, 0) + unpaid_qty
                )

        for perfume_id in perfume_rows:
            deduct_q = deduct_by_perfume.get(perfume_id, 0)
            reserve_q = reserve_by_perfume.get(perfume_id, 0)
            if deduct_q > 0 and reserve_q > 0:
                conn.execute(
                    """
                    UPDATE perfumes
                    SET stock_quantity = stock_quantity - ?,
                        reserved_quantity = reserved_quantity + ?,
                        updated_at = ?
                    WHERE id = ?
                    """,
                    (deduct_q, reserve_q, now_str, perfume_id),
                )
            elif deduct_q > 0:
                conn.execute(
                    "UPDATE perfumes SET stock_quantity = stock_quantity - ?, updated_at = ? WHERE id = ?",
                    (deduct_q, now_str, perfume_id),
                )
            elif reserve_q > 0:
                conn.execute(
                    "UPDATE perfumes SET reserved_quantity = reserved_quantity + ?, updated_at = ? WHERE id = ?",
                    (reserve_q, now_str, perfume_id),
                )

        default_name = "Commande manuelle" if status == "pending" else "Vente directe"
        cur = conn.execute(
            """
            INSERT INTO orders (
                order_code, customer_name, customer_phone, customer_note,
                status, total_selling_cents, total_buying_cents, paid_cents,
                is_historical, created_at, expires_at, confirmed_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, 0, ?, ?, ?)
            """,
            (
                f"TMP-{now_str}",
                customer_name.strip() or default_name,
                customer_phone.strip(),
                customer_note.strip(),
                status,
                total_sell,
                total_buy,
                paid_now,
                now_str,
                expires_at,
                confirmed_at,
            ),
        )
        oid = int(cur.lastrowid)
        code = f"CMD-{oid:04d}"
        conn.execute("UPDATE orders SET order_code = ? WHERE id = ?", (code, oid))

        deducted_records: list[tuple[int, str, int]] = []
        for (perfume_id, p, quantity, unit_selling_cents, unit_buy, _), paid_qty in zip(
            resolved_items, item_effective_paid
        ):
            item_cur = conn.execute(
                """
                INSERT INTO order_items (
                    order_id, perfume_id, perfume_name, brand, volume_ml,
                    quantity, paid_quantity, unit_selling_cents, unit_buying_cents
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    oid,
                    perfume_id,
                    p["name"],
                    p["brand"],
                    int(p["volume_ml"]),
                    quantity,
                    paid_qty,
                    unit_selling_cents,
                    unit_buy,
                ),
            )
            if paid_qty > 0:
                deducted_records.append((int(item_cur.lastrowid), p["name"], paid_qty))

        if paid_now > 0:
            pay_cur = conn.execute(
                """
                INSERT INTO order_payments (order_id, amount_cents, payment_method, note, paid_at)
                VALUES (?, ?, ?, ?, ?)
                """,
                (
                    oid,
                    paid_now,
                    payment_method,
                    "Paiement complet" if is_fully_paid else "Acompte initial",
                    now_str,
                ),
            )
            if deducted_records:
                _record_payment_items_in_tx(conn, int(pay_cur.lastrowid), deducted_records)
        return dict(conn.execute("SELECT * FROM orders WHERE id = ?", (oid,)).fetchone())


def create_direct_sale(
    customer_name: str,
    customer_phone: str,
    customer_note: str,
    perfume_id: int,
    quantity: int,
    unit_selling_cents: int,
    payment_method: str = "especes",
    initial_paid_cents: int | None = None,
) -> dict[str, Any]:
    """Record an in-person sale (full or partial payment) from the admin panel."""
    return create_manual_order(
        customer_name=customer_name,
        customer_phone=customer_phone,
        customer_note=customer_note,
        items=[(perfume_id, quantity, unit_selling_cents)],
        payment_method=payment_method,
        initial_status="paid" if initial_paid_cents is None else "partial",
        initial_paid_cents=initial_paid_cents,
    )


def list_order_payments(order_id: int) -> list[dict[str, Any]]:
    with read_conn() as conn:
        rows = conn.execute(
            "SELECT * FROM order_payments WHERE order_id = ? ORDER BY id ASC",
            (order_id,),
        ).fetchall()
        payments = [dict(r) for r in rows]
        if payments:
            pids = [p["id"] for p in payments]
            placeholders = ",".join("?" for _ in pids)
            item_rows = conn.execute(
                f"SELECT * FROM order_payment_items WHERE payment_id IN ({placeholders}) ORDER BY id ASC",
                pids,
            ).fetchall()
            by_pid: dict[int, list[dict[str, Any]]] = {pid: [] for pid in pids}
            for ir in item_rows:
                by_pid[int(ir["payment_id"])].append(dict(ir))
            for p in payments:
                p["items"] = by_pid.get(int(p["id"]), [])
        return payments


def get_order_by_code(order_code: str) -> tuple[dict[str, Any], list[dict[str, Any]]] | None:
    expire_stale_reservations()
    with read_conn() as conn:
        row = conn.execute(
            "SELECT * FROM orders WHERE UPPER(order_code) = UPPER(?)",
            (order_code.strip(),),
        ).fetchone()
        if row is None:
            return None
        items = conn.execute(
            "SELECT * FROM order_items WHERE order_id = ? ORDER BY id ASC",
            (int(row["id"]),),
        ).fetchall()
        return dict(row), [dict(it) for it in items]


def get_order_by_id(order_id: int) -> tuple[dict[str, Any], list[dict[str, Any]]] | None:
    expire_stale_reservations()
    with read_conn() as conn:
        row = conn.execute("SELECT * FROM orders WHERE id = ?", (order_id,)).fetchone()
        if row is None:
            return None
        items = conn.execute(
            """
            SELECT oi.*, COALESCE(p.retail_price_cents, 0) AS retail_price_cents
            FROM order_items oi
            LEFT JOIN perfumes p ON p.id = oi.perfume_id
            WHERE oi.order_id = ?
            ORDER BY oi.id ASC
            """,
            (order_id,),
        ).fetchall()
        return dict(row), [dict(it) for it in items]


def list_orders(status_filter: str = "", search: str = "") -> list[dict[str, Any]]:
    expire_stale_reservations()
    clauses: list[str] = []
    params: list[Any] = []
    if status_filter and status_filter != "all":
        clauses.append("o.status = ?")
        params.append(status_filter)
    if search.strip():
        like = f"%{search.strip()}%"
        clauses.append("(o.order_code LIKE ? OR o.customer_name LIKE ? OR o.customer_phone LIKE ?)")
        params.extend([like, like, like])
    where_sql = f"WHERE {' AND '.join(clauses)}" if clauses else ""

    with read_conn() as conn:
        rows = conn.execute(
            f"""
            SELECT o.*, COALESCE(SUM(oi.quantity), 0) AS total_bottles
            FROM orders o
            LEFT JOIN order_items oi ON oi.order_id = o.id
            {where_sql}
            GROUP BY o.id
            ORDER BY
                CASE o.status WHEN 'pending' THEN 0 WHEN 'partial' THEN 1 ELSE 2 END,
                o.id DESC
            """,
            params,
        ).fetchall()
        orders = [dict(r) for r in rows]
        if orders:
            ids = [o["id"] for o in orders]
            placeholders = ",".join("?" for _ in ids)
            item_rows = conn.execute(
                f"SELECT * FROM order_items WHERE order_id IN ({placeholders}) ORDER BY id ASC",
                ids,
            ).fetchall()
            by_order: dict[int, list[dict[str, Any]]] = {oid: [] for oid in ids}
            for it in item_rows:
                by_order[int(it["order_id"])].append(dict(it))
            for o in orders:
                o["items"] = by_order.get(int(o["id"]), [])
                o["remaining_cents"] = max(
                    0, int(o["total_selling_cents"]) - int(o.get("paid_cents") or 0)
                )
        return orders


def get_dashboard_stats() -> dict[str, Any]:
    expire_stale_reservations()
    with read_conn() as conn:
        paid = conn.execute(
            """
            SELECT
                COALESCE(SUM(total_selling_cents), 0) AS revenue_cents,
                COALESCE(SUM(total_buying_cents), 0) AS cost_cents,
                COALESCE(SUM(paid_cents), 0) AS collected_cents,
                COUNT(*) AS paid_count,
                SUM(CASE WHEN status = 'partial' THEN 1 ELSE 0 END) AS partial_count,
                COALESCE(SUM(CASE WHEN status = 'partial' THEN MAX(0, total_selling_cents - paid_cents) ELSE 0 END), 0) AS remaining_cents
            FROM orders
            WHERE status IN ('paid', 'partial')
            """
        ).fetchone()
        pending = conn.execute(
            """
            SELECT
                COUNT(*) AS pending_count,
                COALESCE(SUM(total_selling_cents), 0) AS pending_value_cents
            FROM orders
            WHERE status = 'pending'
            """
        ).fetchone()
        stock = conn.execute(
            """
            SELECT
                COALESCE(SUM(MAX(0, stock_quantity - reserved_quantity)), 0) AS available_bottles,
                COALESCE(SUM(reserved_quantity), 0) AS reserved_bottles,
                COALESCE(SUM(stock_quantity), 0) AS physical_bottles,
                COALESCE(SUM(stock_quantity * buying_price_cents), 0) AS stock_cost_cents,
                COALESCE(SUM(stock_quantity * selling_price_cents), 0) AS stock_retail_cents,
                SUM(CASE WHEN (stock_quantity - reserved_quantity) <= 0 THEN 1 ELSE 0 END) AS out_of_stock_count,
                COUNT(*) AS total_perfumes
            FROM perfumes
            """
        ).fetchone()

        catalog_discounts = conn.execute(
            """
            SELECT
                AVG((1.0 - (CAST(selling_price_cents AS REAL) / retail_price_cents)) * 100.0) AS avg_disc
            FROM perfumes
            WHERE active = 1 AND retail_price_cents > 0 AND selling_price_cents > 0
            """
        ).fetchone()
        sold_comparison = conn.execute(
            """
            SELECT
                COALESCE(SUM(oi.quantity * p.retail_price_cents), 0) AS sold_retail_cents,
                COALESCE(SUM(oi.quantity * oi.unit_selling_cents), 0) AS sold_actual_cents,
                COALESCE(SUM(oi.quantity * MAX(0, p.retail_price_cents - oi.unit_selling_cents)), 0) AS total_savings_cents
            FROM order_items oi
            JOIN orders o ON o.id = oi.order_id
            JOIN perfumes p ON p.id = oi.perfume_id
            WHERE o.status IN ('paid', 'partial') AND p.retail_price_cents > 0
            """
        ).fetchone()

        rev = int(paid["revenue_cents"])
        cost = int(paid["cost_cents"])
        sold_retail = int(sold_comparison["sold_retail_cents"])
        sold_actual = int(sold_comparison["sold_actual_cents"])
        avg_sold_disc = (
            round((1.0 - (sold_actual / sold_retail)) * 100.0, 1)
            if sold_retail > 0
            else 0.0
        )
        avg_cat_disc = (
            round(float(catalog_discounts["avg_disc"]), 1)
            if catalog_discounts["avg_disc"] is not None
            else 0.0
        )
        return {
            "revenue_cents": rev,
            "cost_cents": cost,
            "profit_cents": rev - cost,
            "collected_cents": int(paid["collected_cents"]),
            "remaining_cents": int(paid["remaining_cents"]),
            "paid_count": int(paid["paid_count"]),
            "partial_count": int(paid["partial_count"] or 0),
            "pending_count": int(pending["pending_count"]),
            "pending_value_cents": int(pending["pending_value_cents"]),
            "available_bottles": int(stock["available_bottles"]),
            "reserved_bottles": int(stock["reserved_bottles"]),
            "physical_bottles": int(stock["physical_bottles"]),
            "stock_cost_cents": int(stock["stock_cost_cents"]),
            "stock_retail_cents": int(stock["stock_retail_cents"]),
            "out_of_stock_count": int(stock["out_of_stock_count"] or 0),
            "total_perfumes": int(stock["total_perfumes"]),
            "avg_catalog_discount_pct": avg_cat_disc,
            "avg_sold_discount_pct": avg_sold_disc,
            "total_customer_savings_cents": int(sold_comparison["total_savings_cents"]),
        }


def get_dashboard_analytics() -> dict[str, Any]:
    """Return chart-ready analytics for the admin dashboard."""
    expire_stale_reservations()
    with read_conn() as conn:
        paid_rows = conn.execute(
            """
            SELECT
                o.id,
                o.order_code,
                o.customer_name,
                o.total_selling_cents,
                o.total_buying_cents,
                COALESCE(SUM(oi.quantity), 0) AS bottles
            FROM orders o
            LEFT JOIN order_items oi ON oi.order_id = o.id
            WHERE o.status IN ('paid', 'partial')
            GROUP BY o.id
            ORDER BY o.id ASC
            """
        ).fetchall()

        orders_chart: list[dict[str, Any]] = []
        total_rev = 0
        total_cost = 0
        for r in paid_rows:
            rev_cents = int(r["total_selling_cents"])
            cost_cents = int(r["total_buying_cents"])
            total_rev += rev_cents
            total_cost += cost_cents
            orders_chart.append(
                {
                    "label": r["order_code"],
                    "customer_name": r["customer_name"],
                    "revenue_euros": round(rev_cents / 100.0, 2),
                    "cost_euros": round(cost_cents / 100.0, 2),
                    "profit_euros": round((rev_cents - cost_cents) / 100.0, 2),
                    "bottles": int(r["bottles"]),
                }
            )

        brand_rows = conn.execute(
            """
            SELECT
                brand,
                COALESCE(SUM(MAX(0, stock_quantity - reserved_quantity)), 0) AS available,
                COALESCE(SUM(reserved_quantity), 0) AS reserved
            FROM perfumes
            GROUP BY brand
            ORDER BY (available + reserved) DESC, brand COLLATE NOCASE ASC
            """
        ).fetchall()
        stock_by_brand = [
            {
                "brand": r["brand"],
                "available": int(r["available"]),
                "reserved": int(r["reserved"]),
            }
            for r in brand_rows
        ]

        daily_rows = conn.execute(
            """
            SELECT
                substr(op.paid_at, 1, 10) AS day_iso,
                COALESCE(SUM(op.amount_cents), 0) AS revenue_cents,
                COUNT(op.id) AS payments_count,
                COUNT(DISTINCT op.order_id) AS orders_count
            FROM order_payments op
            JOIN orders o ON o.id = op.order_id
            WHERE o.status IN ('paid', 'partial')
              AND op.paid_at IS NOT NULL
              AND length(op.paid_at) >= 10
            GROUP BY substr(op.paid_at, 1, 10)
            ORDER BY day_iso ASC
            """
        ).fetchall()

        active_by_day: dict[str, dict[str, int]] = {}
        active_days_iso: list[str] = []
        for r in daily_rows:
            day_iso = str(r["day_iso"])
            active_days_iso.append(day_iso)
            active_by_day[day_iso] = {
                "revenue_cents": int(r["revenue_cents"]),
                "payments_count": int(r["payments_count"]),
                "orders_count": int(r["orders_count"]),
            }

        daily_revenue: list[dict[str, Any]] = []
        daily_revenue_table: list[dict[str, Any]] = []
        if active_days_iso:
            first_d = datetime.strptime(active_days_iso[0], "%Y-%m-%d").date()
            last_d = datetime.strptime(active_days_iso[-1], "%Y-%m-%d").date()
            span_days = (last_d - first_d).days
            if 1 <= span_days <= 30:
                timeline_dates = [
                    (first_d + timedelta(days=offset)).isoformat()
                    for offset in range(span_days + 1)
                ]
            else:
                timeline_dates = active_days_iso

            running_cents = 0
            for day_iso in timeline_dates:
                d_obj = datetime.strptime(day_iso, "%Y-%m-%d").date()
                info = active_by_day.get(day_iso)
                rev_c = info["revenue_cents"] if info else 0
                pay_cnt = info["payments_count"] if info else 0
                ord_cnt = info["orders_count"] if info else 0
                running_cents += rev_c
                label_short = d_obj.strftime("%d/%m")
                date_fr = d_obj.strftime("%d/%m/%Y")
                daily_revenue.append(
                    {
                        "date": day_iso,
                        "label": label_short,
                        "date_fr": date_fr,
                        "revenue_euros": round(rev_c / 100.0, 2),
                        "cumulative_euros": round(running_cents / 100.0, 2),
                        "payments_count": pay_cnt,
                        "orders_count": ord_cnt,
                    }
                )
                if info is not None:
                    daily_revenue_table.append(
                        {
                            "date": day_iso,
                            "date_fr": date_fr,
                            "payments_count": pay_cnt,
                            "orders_count": ord_cnt,
                            "revenue_cents": rev_c,
                            "cumulative_cents": running_cents,
                        }
                    )
            daily_revenue_table.reverse()

        top_rows = conn.execute(
            """
            SELECT
                oi.perfume_name,
                oi.brand,
                COALESCE(SUM(oi.paid_quantity), 0) AS quantity,
                COALESCE(SUM(oi.paid_quantity * oi.unit_selling_cents), 0) AS revenue_cents
            FROM order_items oi
            JOIN orders o ON o.id = oi.order_id
            WHERE o.status IN ('paid', 'partial')
            GROUP BY oi.perfume_name, oi.brand
            HAVING quantity > 0
            ORDER BY quantity DESC, revenue_cents DESC, oi.perfume_name COLLATE NOCASE ASC
            LIMIT 8
            """
        ).fetchall()
        top_sold = [
            {
                "label": r["perfume_name"],
                "brand": r["brand"],
                "quantity": int(r["quantity"]),
                "revenue_euros": round(int(r["revenue_cents"]) / 100.0, 2),
            }
            for r in top_rows
        ]

        margin_pct = round(((total_rev - total_cost) / total_rev) * 100.0, 1) if total_rev > 0 else 0.0
        return {
            "orders_chart": orders_chart,
            "daily_revenue": daily_revenue,
            "daily_revenue_table": daily_revenue_table,
            "stock_by_brand": stock_by_brand,
            "top_sold": top_sold,
            "margin_pct": margin_pct,
        }


# --- Push Subscriptions ---

def upsert_push_subscription(endpoint: str, p256dh: str, auth: str, user_agent: str = "") -> None:
    now_str = iso_utc(utc_now())
    with write_tx() as conn:
        conn.execute(
            """
            INSERT INTO push_subscriptions (endpoint, p256dh, auth, user_agent, created_at)
            VALUES (?, ?, ?, ?, ?)
            ON CONFLICT(endpoint) DO UPDATE SET
                p256dh = excluded.p256dh,
                auth = excluded.auth,
                user_agent = excluded.user_agent
            """,
            (endpoint.strip(), p256dh.strip(), auth.strip(), user_agent[:250], now_str),
        )


def delete_push_subscription(endpoint: str) -> None:
    with write_tx() as conn:
        conn.execute("DELETE FROM push_subscriptions WHERE endpoint = ?", (endpoint.strip(),))


def list_push_subscriptions() -> list[dict[str, Any]]:
    with read_conn() as conn:
        rows = conn.execute("SELECT * FROM push_subscriptions ORDER BY id ASC").fetchall()
        return [dict(r) for r in rows]


def count_push_subscriptions() -> int:
    with read_conn() as conn:
        row = conn.execute("SELECT COUNT(*) AS cnt FROM push_subscriptions").fetchone()
        return int(row["cnt"])
