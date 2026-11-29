"""Comprehensive integration tests for Chez Maguette."""
from __future__ import annotations

import os
import re
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.auth import make_order_token
from app.config import get_settings
from app.database import (
    get_dashboard_analytics,
    get_dashboard_stats,
    get_order_by_code,
    get_perfume,
    iso_utc,
    list_admin_perfumes,
    list_public_perfumes,
    write_tx,
)
from app.migrations import run_migrations
from app.notifications import build_mom_whatsapp_url, normalize_whatsapp_phone

# Unicode emoji block detector
EMOJI_RE = re.compile(
    "["
    "\U0001F300-\U0001F9FF"
    "\U0001FA00-\U0001FAFF"
    "\u2600-\u26FF"
    "\u2700-\u27BF"
    "]"
)


@pytest.fixture()
def client(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setenv("DATA_DIR", str(tmp_path))
    monkeypatch.setenv("ADMIN_USERNAME", "maguette")
    monkeypatch.setenv("ADMIN_PASSWORD", "test-secret-123")
    monkeypatch.setenv("SECRET_KEY", "test-hmac-secret-key-for-pytest")
    monkeypatch.setenv("SITE_URL", "https://maguette.awain.tech")
    monkeypatch.setenv("MOM_WHATSAPP_NUMBER", "06 11 22 33 44")
    monkeypatch.setenv("SMS_WEBHOOK_SECRET", "sms-secret-xyz")
    monkeypatch.setenv("RESERVATION_HOURS", "48")

    get_settings.cache_clear()
    # Import app.main after setting env so DATA_DIR mounts correctly
    import importlib
    import app.main as main_mod

    importlib.reload(main_mod)
    with TestClient(main_mod.app) as tc:
        yield tc
    get_settings.cache_clear()


def _login_admin(client: TestClient) -> None:
    resp = client.post(
        "/admin/connexion",
        data={"username": "maguette", "password": "test-secret-123"},
        follow_redirects=False,
    )
    assert resp.status_code == 303
    assert resp.headers["location"] == "/admin"


def test_seed_inventory_and_historical_sales(client: TestClient) -> None:
    perfumes = list_admin_perfumes()
    assert len(perfumes) == 19

    stats = get_dashboard_stats()
    assert stats["physical_bottles"] == 29
    assert stats["available_bottles"] == 29
    assert stats["reserved_bottles"] == 0
    assert stats["out_of_stock_count"] == 3
    assert stats["paid_count"] == 2
    assert stats["revenue_cents"] == 53200  # 282 € + 250 €
    assert stats["cost_cents"] == 29600     # 157 € + 139 €
    assert stats["profit_cents"] == 23600   # 125 € + 111 €

    o1, o1_items = get_order_by_code("CMD-0001")
    o2, o2_items = get_order_by_code("CMD-0002")
    assert o1["total_selling_cents"] == 28200
    assert o1["total_buying_cents"] == 15700
    assert sum(it["quantity"] for it in o1_items) == 6
    assert o2["total_selling_cents"] == 25000
    assert o2["total_buying_cents"] == 13900
    assert sum(it["quantity"] for it in o2_items) == 5

    analytics = get_dashboard_analytics()
    assert len(analytics["orders_chart"]) == 2
    assert len(analytics["stock_by_brand"]) > 0
    assert len(analytics["top_sold"]) > 0
    assert analytics["margin_pct"] == 44.4
    assert stats["avg_catalog_discount_pct"] > 50
    assert stats["avg_sold_discount_pct"] > 50
    assert stats["total_customer_savings_cents"] > 0


def test_public_storefront_hides_prices_and_has_no_emojis(client: TestClient) -> None:
    home = client.get("/")
    assert home.status_code == 200
    assert 'lang="fr"' in home.text
    assert "Chez Maguette" in home.text
    assert "€" not in home.text
    assert not EMOJI_RE.search(home.text)

    api = client.get("/api/perfumes")
    assert api.status_code == 200
    items = api.json()["perfumes"]
    assert len(items) == 19
    for p in items:
        assert "buying_price_cents" not in p
        assert "selling_price_cents" not in p
        assert "retail_price_cents" not in p
        assert "available_quantity" in p


def test_reservation_confirm_with_custom_prices_and_cancel(client: TestClient) -> None:
    # Pick Bleu de Chanel (available = 2, buy = 2500, default sell = 5000)
    public = list_public_perfumes()
    bleu = next(p for p in public if p["slug"] == "bleu-de-chanel-edp")
    assert bleu["available_quantity"] == 2

    # 1. Place order for 1 bottle
    res = client.post(
        "/api/orders",
        json={
            "customer_name": "Fatou Sow",
            "customer_phone": "06 12 34 56 78",
            "customer_note": "Dispo demain",
            "items": [{"perfume_id": bleu["id"], "quantity": 1}],
        },
    )
    assert res.status_code == 201
    code = res.json()["order_code"]
    assert code == "CMD-0003"

    # Confirmation page has NO prices & NO emojis, and includes WhatsApp link to mom
    conf = client.get(f"/commande/{code}")
    assert conf.status_code == 200
    assert "48 heures" in conf.text
    assert "€" not in conf.text
    assert "https://wa.me/33611223344" in conf.text
    assert not EMOJI_RE.search(conf.text)

    # Stock decreased temporarily (available 1, physical still 2, reserved 1)
    bleu_after = get_perfume(bleu["id"])
    assert bleu_after["stock_quantity"] == 2
    assert bleu_after["reserved_quantity"] == 1
    assert bleu_after["available_quantity"] == 1

    # Cannot oversell remaining stock (requesting 2 when only 1 left)
    oversell = client.post(
        "/api/orders",
        json={
            "customer_name": "Autre Client",
            "customer_phone": "06 99 88 77 66",
            "items": [{"perfume_id": bleu["id"], "quantity": 2}],
        },
    )
    assert oversell.status_code == 409

    # 2. Admin logs in and confirms payment with custom selling price (45 € instead of 50 €)
    _login_admin(client)
    order, items = get_order_by_code(code)
    item_id = items[0]["id"]

    confirm_resp = client.post(
        f"/admin/commandes/{order['id']}/confirmer",
        data={f"item_price_{item_id}": "45", "next": f"/admin/commandes/{order['id']}"},
        follow_redirects=False,
    )
    assert confirm_resp.status_code == 303

    # Stock permanently deducted
    bleu_paid = get_perfume(bleu["id"])
    assert bleu_paid["stock_quantity"] == 1
    assert bleu_paid["reserved_quantity"] == 0
    assert bleu_paid["available_quantity"] == 1

    # Revenue updated by +45€ (532 + 45 = 577€) and profit by +20€ (236 + 20 = 256€)
    stats = get_dashboard_stats()
    assert stats["revenue_cents"] == 57700
    assert stats["cost_cents"] == 32100
    assert stats["profit_cents"] == 25600

    # 3. Admin updates selling price on already-paid order (e.g. from 45€ to 55€)
    price_resp = client.post(
        f"/admin/commandes/{order['id']}/prix",
        data={f"item_price_{item_id}": "55"},
        follow_redirects=False,
    )
    assert price_resp.status_code == 303
    stats2 = get_dashboard_stats()
    assert stats2["revenue_cents"] == 58700
    assert stats2["profit_cents"] == 26600

    # 4. Cancelling paid order restores physical stock and removes revenue
    cancel_resp = client.post(
        f"/admin/commandes/{order['id']}/annuler",
        data={"next": "/admin/commandes"},
        follow_redirects=False,
    )
    assert cancel_resp.status_code == 303
    bleu_restored = get_perfume(bleu["id"])
    assert bleu_restored["stock_quantity"] == 2
    assert bleu_restored["available_quantity"] == 2
    assert get_dashboard_stats()["revenue_cents"] == 53200


def test_expiration_releases_stock_and_late_confirm(client: TestClient) -> None:
    public = list_public_perfumes()
    miss_dior = next(p for p in public if p["slug"] == "miss-dior-edp")
    assert miss_dior["available_quantity"] == 1

    res = client.post(
        "/api/orders",
        json={
            "customer_name": "Nadia Benali",
            "customer_phone": "07 11 22 33 44",
            "items": [{"perfume_id": miss_dior["id"], "quantity": 1}],
        },
    )
    assert res.status_code == 201
    code = res.json()["order_code"]
    assert get_perfume(miss_dior["id"])["available_quantity"] == 0

    # Force expires_at into the past
    past_iso = iso_utc(datetime.now(timezone.utc) - timedelta(hours=1))
    with write_tx() as conn:
        conn.execute("UPDATE orders SET expires_at = ? WHERE order_code = ?", (past_iso, code))

    # Fetching storefront triggers expiration and returns stock
    api = client.get("/api/perfumes")
    assert api.status_code == 200
    miss_after = next(p for p in api.json()["perfumes"] if p["slug"] == "miss-dior-edp")
    assert miss_after["available_quantity"] == 1
    order, _ = get_order_by_code(code)
    assert order["status"] == "expired"

    # Late confirm via signed magic link still works when stock is available
    token = make_order_token(order["id"])
    get_link = client.get(f"/confirmer/{order['id']}/{token}")
    assert get_link.status_code == 200
    # GET must NOT mutate state
    assert get_order_by_code(code)[0]["status"] == "expired"

    post_link = client.post(
        f"/confirmer/{order['id']}/{token}",
        data={"action": "confirm"},
    )
    assert post_link.status_code == 200
    assert get_order_by_code(code)[0]["status"] == "paid"
    assert get_perfume(miss_dior["id"])["stock_quantity"] == 0


def test_admin_auth_and_crud(client: TestClient) -> None:
    # Unauthenticated redirect
    r = client.get("/admin", follow_redirects=False)
    assert r.status_code == 303
    assert r.headers["location"] == "/admin/connexion"

    # Wrong password fails
    bad = client.post(
        "/admin/connexion",
        data={"username": "maguette", "password": "wrong"},
    )
    assert bad.status_code == 401

    _login_admin(client)

    # Create new perfume with small valid PNG upload
    tiny_png = (
        b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR\x00\x00\x00\x01\x00\x00\x00\x01"
        b"\x08\x06\x00\x00\x00\x1f\x15c4\x00\x00\x00\rIDATx\x9cc`\x00\x00\x00"
        b"\x02\x00\x01H\xaf\xa4q\x00\x00\x00\x00IEND\xaeB`\x82"
    )
    create_resp = client.post(
        "/admin/parfums/nouveau",
        data={
            "name": "Libre Intense",
            "brand": "Yves Saint Laurent",
            "concentration": "Eau de Parfum",
            "volume_ml": "90",
            "gender": "femme",
            "buying_price_euros": "30",
            "selling_price_euros": "",  # auto x2 = 60
            "stock_quantity": "2",
            "description": "Lavande et fleur d'oranger.",
            "active": "on",
        },
        files={"image_file": ("libre.png", tiny_png, "image/png")},
        follow_redirects=False,
    )
    assert create_resp.status_code == 303

    created = next(p for p in list_admin_perfumes() if p["name"] == "Libre Intense")
    assert created["selling_price_cents"] == 6000
    assert created["image_url"].startswith("/uploads/")

    # Quick +1 / -1 stock adjust
    adj = client.post(
        f"/admin/parfums/{created['id']}/stock",
        data={"delta": "1"},
        headers={"X-Requested-With": "fetch"},
    )
    assert adj.status_code == 200
    assert adj.json()["stock_quantity"] == 3

    # Verify uploaded file is served
    img_resp = client.get(created["image_url"])
    assert img_resp.status_code == 200


def test_pwa_push_whatsapp_and_sms_webhook(client: TestClient) -> None:
    assert normalize_whatsapp_phone("06 12 34 56 78") == "33612345678"
    assert normalize_whatsapp_phone("+33 7.98.76.54.32") == "33798765432"

    manifest = client.get("/manifest.webmanifest")
    assert manifest.status_code == 200
    assert manifest.json()["start_url"] == "/admin"

    sw = client.get("/sw.js")
    assert sw.status_code == 200
    assert sw.headers.get("service-worker-allowed") == "/"

    _login_admin(client)
    vapid = client.get("/admin/push/vapid-public-key")
    assert vapid.status_code == 200
    assert len(vapid.json()["public_key"]) > 20

    sub = client.post(
        "/admin/push/subscribe",
        json={
            "endpoint": "https://push.example.test/sub/1",
            "keys": {"p256dh": "abc123", "auth": "xyz789"},
        },
    )
    assert sub.status_code == 200
    assert sub.json()["count"] == 1

    # Place an order and confirm via SMS webhook
    bleu = next(p for p in list_public_perfumes() if p["slug"] == "bleu-de-chanel-edp")
    order_res = client.post(
        "/api/orders",
        json={
            "customer_name": "Koffi Mensah",
            "customer_phone": "06 44 55 66 77",
            "items": [{"perfume_id": bleu["id"], "quantity": 1}],
        },
    )
    code = order_res.json()["order_code"]

    sms_bad = client.post(
        "/api/webhooks/sms",
        data={"Body": f"{code} OK"},
        headers={"X-Webhook-Secret": "wrong"},
    )
    assert sms_bad.status_code == 403

    sms_ok = client.post(
        "/api/webhooks/sms",
        data={"Body": f"{code} OK"},
        headers={"X-Webhook-Secret": "sms-secret-xyz"},
    )
    assert sms_ok.status_code == 200
    assert sms_ok.json()["status"] == "paid"
    assert get_order_by_code(code)[0]["status"] == "paid"


def test_migration_splits_legacy_historical_order(client: TestClient) -> None:
    # Create a real non-historical customer order occupying CMD-0002 to test fallback code handling too
    bleu = next(p for p in list_public_perfumes() if p["slug"] == "bleu-de-chanel-edp")
    client.post(
        "/api/orders",
        json={
            "customer_name": "Client Existant",
            "customer_phone": "06 11 11 11 11",
            "items": [{"perfume_id": bleu["id"], "quantity": 1}],
        },
    )

    # Simulate legacy DB state: 1 single historical order at 59200 cents and migration not yet recorded
    with write_tx() as conn:
        conn.execute("DELETE FROM orders WHERE is_historical = 1")
        conn.execute("DELETE FROM schema_migrations")
        conn.execute(
            """
            INSERT INTO orders (
                order_code, customer_name, customer_phone, customer_note,
                status, total_selling_cents, total_buying_cents,
                is_historical, created_at, confirmed_at
            ) VALUES ('CMD-0001', 'Ventes initiales (historique)', '', 'Legacy', 'paid', 59200, 29600, 1, '2026-11-29T00:00:00Z', '2026-11-29T00:00:00Z')
            """
        )

    assert get_dashboard_stats()["revenue_cents"] == 59200

    # Running migrations splits legacy historical row into the 2 historical orders without touching physical stock
    run_migrations()
    run_migrations()  # Idempotent

    stats = get_dashboard_stats()
    assert stats["physical_bottles"] == 29
    assert stats["revenue_cents"] == 53200
    assert stats["cost_cents"] == 29600
    assert stats["profit_cents"] == 23600


def test_dashboard_charts_and_zero_emojis(client: TestClient) -> None:
    _login_admin(client)
    dash = client.get("/admin")
    assert dash.status_code == 200
    assert "dashboard-analytics-data" in dash.text
    assert "chart-orders-finance" in dash.text
    assert "chart-top-sold" in dash.text
    assert "chart-stock-brand" in dash.text
    assert not EMOJI_RE.search(dash.text)

    chart_js = client.get("/static/js/vendor/chart.umd.min.js")
    assert chart_js.status_code == 200
    assert len(chart_js.content) > 100000

    # Verify zero emojis across all app source/template/static files (excluding vendor)
    app_root = Path(__file__).resolve().parent.parent / "app"
    for p in app_root.rglob("*"):
        if "vendor" in p.parts:
            continue
        if p.is_file() and p.suffix in {".py", ".html", ".css", ".js"}:
            txt = p.read_text(encoding="utf-8", errors="ignore")
            assert not EMOJI_RE.search(txt), f"Emoji found in {p}"


def test_web_push_vapid_signing_and_test_endpoint(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    import base64
    from cryptography.hazmat.primitives import serialization
    from cryptography.hazmat.primitives.asymmetric import ec

    _login_admin(client)

    # Generate real P-256 browser subscription keys + 16-byte auth secret
    priv = ec.generate_private_key(ec.SECP256R1())
    pub_bytes = priv.public_key().public_bytes(
        encoding=serialization.Encoding.X962,
        format=serialization.PublicFormat.UncompressedPoint,
    )
    p256dh = base64.urlsafe_b64encode(pub_bytes).rstrip(b"=").decode("ascii")
    auth = base64.urlsafe_b64encode(os.urandom(16)).rstrip(b"=").decode("ascii")

    sub = client.post(
        "/admin/push/subscribe",
        json={
            "endpoint": "https://fcm.googleapis.com/fcm/send/fake-token-123",
            "keys": {"p256dh": p256dh, "auth": auth},
        },
    )
    assert sub.status_code == 200
    assert sub.json()["count"] == 1

    captured = {}

    class DummyResp:
        status_code = 201
        text = ""

    def fake_post(url, data=None, headers=None, timeout=None):
        captured["url"] = url
        captured["headers"] = headers
        captured["data_len"] = len(data or b"")
        return DummyResp()

    monkeypatch.setattr("pywebpush.requests.post", fake_post)

    res = client.post("/admin/push/test")
    assert res.status_code == 200
    body = res.json()
    assert body == {"sent": 1, "failed": 0, "count": 1, "errors": []}
    assert captured["url"] == "https://fcm.googleapis.com/fcm/send/fake-token-123"
    assert "Authorization" in captured["headers"]
    assert captured["headers"]["Authorization"].startswith("vapid ")
    assert captured["data_len"] > 0


def test_shop_admin_button_and_whatsapp_copy(client: TestClient) -> None:
    import urllib.parse

    # Logged out: no /admin link in shop header
    anon_home = client.get("/")
    assert anon_home.status_code == 200
    assert 'href="/admin"' not in anon_home.text

    # Logged in: Gestion link visible in shop header
    _login_admin(client)
    admin_home = client.get("/")
    assert admin_home.status_code == 200
    assert 'href="/admin"' in admin_home.text
    assert "Gestion" in admin_home.text

    # Mom -> Buyer WhatsApp URL omits CMD code and uses natural pickup copy
    wa_url = build_mom_whatsapp_url(
        {"order_code": "CMD-0042", "customer_name": "Awa", "customer_phone": "06 12 34 56 78"},
        [{"quantity": 1, "perfume_name": "Bleu de Chanel"}],
    )
    assert wa_url is not None
    decoded = urllib.parse.unquote(wa_url)
    assert "CMD-" not in decoded
    assert "Comment voulez-vous qu'on s'organise pour récupérer votre commande ?" in decoded


def test_retail_price_migration_and_admin_crud(client: TestClient) -> None:
    # Simulate an existing DB before retail_price_cents was populated
    with write_tx() as conn:
        conn.execute("UPDATE perfumes SET retail_price_cents = 0")
        conn.execute("DELETE FROM schema_migrations WHERE id = '002_add_retail_price_cents'")

    assert get_dashboard_stats()["avg_catalog_discount_pct"] == 0.0

    # Migration populates all 19 perfumes idempotently
    run_migrations()
    run_migrations()
    stats = get_dashboard_stats()
    assert stats["avg_catalog_discount_pct"] > 50
    assert stats["total_customer_savings_cents"] > 0

    _login_admin(client)
    create_resp = client.post(
        "/admin/parfums/nouveau",
        data={
            "name": "Black Opium",
            "brand": "Yves Saint Laurent",
            "concentration": "Eau de Parfum",
            "volume_ml": "90",
            "gender": "femme",
            "buying_price_euros": "30",
            "selling_price_euros": "60",
            "retail_price_euros": "150",
            "stock_quantity": "2",
            "description": "Café noir et vanille.",
            "active": "on",
        },
        follow_redirects=False,
    )
    assert create_resp.status_code == 303
    created = next(p for p in list_admin_perfumes() if p["name"] == "Black Opium")
    assert created["retail_price_cents"] == 15000
    assert created["discount_pct"] == 60.0
    assert created["savings_cents"] == 9000
