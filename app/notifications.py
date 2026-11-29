"""Zero-cost notifications (Web Push VAPID, WhatsApp links, optional ntfy & SMTP)."""
from __future__ import annotations

import base64
import json
import logging
import os
import re
import smtplib
import urllib.parse
import urllib.request
from email.message import EmailMessage
from typing import Any

from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import ec
from py_vapid import Vapid
from pywebpush import WebPushException, webpush

from app.auth import make_order_token
from app.config import get_settings
from app.database import delete_push_subscription, list_push_subscriptions

logger = logging.getLogger("maguette.notifications")


def normalize_whatsapp_phone(phone: str) -> str:
    """Normalize French & international phone numbers for wa.me links (digits only, no '+')."""
    if not phone:
        return ""
    cleaned = re.sub(r"[\s.\-()/]+", "", phone.strip())
    if cleaned.startswith("+"):
        cleaned = cleaned[1:]
    if cleaned.startswith("00"):
        cleaned = cleaned[2:]
    # French 10-digit national number starting with 0 (e.g. 06 12 34 56 78 -> 33612345678)
    if len(cleaned) == 10 and cleaned.startswith("0") and cleaned[1] in "123456789":
        cleaned = "33" + cleaned[1:]
    digits = re.sub(r"\D", "", cleaned)
    return digits if len(digits) >= 8 else ""


def format_items_summary(items: list[dict[str, Any]]) -> str:
    parts = [f"{int(it['quantity'])}x {it['perfume_name']}" for it in items]
    return ", ".join(parts)


def build_buyer_whatsapp_url(order: dict[str, Any], items: list[dict[str, Any]]) -> str | None:
    """Link on confirmation page allowing buyer to send reservation to Mom via WhatsApp (NO prices)."""
    mom_num = normalize_whatsapp_phone(get_settings().mom_whatsapp_number)
    if not mom_num:
        return None
    lines = [
        f"Bonjour Maguette, je viens de réserver sur votre boutique (commande {order['order_code']}) :",
    ]
    for it in items:
        lines.append(f"- {int(it['quantity'])}x {it['perfume_name']} ({it['brand']}, {int(it['volume_ml'])} ml)")
    lines.append(f"Nom : {order['customer_name']}")
    if order.get("customer_phone"):
        lines.append(f"Téléphone : {order['customer_phone']}")
    if order.get("customer_note"):
        lines.append(f"Message : {order['customer_note']}")
    text = "\n".join(lines)
    return f"https://wa.me/{mom_num}?text={urllib.parse.quote(text)}"


def build_mom_whatsapp_url(order: dict[str, Any], items: list[dict[str, Any]]) -> str | None:
    """Link in /admin allowing Mom to contact the buyer directly on WhatsApp."""
    buyer_num = normalize_whatsapp_phone(order.get("customer_phone", ""))
    if not buyer_num:
        return None
    summary = format_items_summary(items)
    text = (
        f"Bonjour {order['customer_name']}, c'est Maguette. "
        f"J'ai bien reçu votre réservation {order['order_code']} ({summary}). "
        "Quand souhaitez-vous qu'on s'organise pour le tarif et la remise ?"
    )
    return f"https://wa.me/{buyer_num}?text={urllib.parse.quote(text)}"


def _b64url(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode("ascii")


def ensure_vapid_keys() -> tuple[str, str]:
    """Return (private_pem_or_b64, public_key_b64url), generating & persisting P-256 keys if needed."""
    settings = get_settings()
    if settings.vapid_private_key and settings.vapid_public_key:
        return settings.vapid_private_key, settings.vapid_public_key

    vapid_file = settings.vapid_path
    if vapid_file.is_file():
        try:
            saved = json.loads(vapid_file.read_text(encoding="utf-8"))
            if saved.get("private_pem") and saved.get("public_key"):
                return saved["private_pem"], saved["public_key"]
        except Exception:
            logger.warning("Impossible de lire %s, regeneration des cles VAPID.", vapid_file)

    private_key = ec.generate_private_key(ec.SECP256R1())
    private_pem = private_key.private_bytes(
        encoding=serialization.Encoding.PEM,
        format=serialization.PrivateFormat.PKCS8,
        encryption_algorithm=serialization.NoEncryption(),
    ).decode("ascii")

    public_bytes = private_key.public_key().public_bytes(
        encoding=serialization.Encoding.X962,
        format=serialization.PublicFormat.UncompressedPoint,
    )
    public_b64 = _b64url(public_bytes)

    vapid_file.write_text(
        json.dumps({"private_pem": private_pem, "public_key": public_b64}, indent=2),
        encoding="utf-8",
    )
    return private_pem, public_b64


def _build_vapid(private_key_str: str) -> Vapid:
    """Deserialize PEM, file path, or raw base64url VAPID private key."""
    if "BEGIN" in private_key_str:
        return Vapid.from_pem(private_key_str.encode("utf-8"))
    if os.path.isfile(private_key_str):
        return Vapid.from_file(private_key_str)
    return Vapid.from_string(private_key_str)


def send_web_push_to_all(title: str, body: str, url: str) -> tuple[int, int, list[str]]:
    """Send Web Push notification to all subscribed admin devices. Returns (sent, failed, errors)."""
    subs = list_push_subscriptions()
    if not subs:
        return 0, 0, []

    settings = get_settings()
    private_key, _ = ensure_vapid_keys()
    vapid = _build_vapid(private_key)
    payload = json.dumps({"title": title, "body": body, "url": url})
    sent = 0
    failed = 0
    errors: list[str] = []

    for sub in subs:
        sub_info = {
            "endpoint": sub["endpoint"],
            "keys": {"p256dh": sub["p256dh"], "auth": sub["auth"]},
        }
        try:
            webpush(
                subscription_info=sub_info,
                data=payload,
                vapid_private_key=vapid,
                vapid_claims={"sub": settings.vapid_subject},
                ttl=86400,
            )
            sent += 1
        except WebPushException as exc:
            failed += 1
            status = getattr(getattr(exc, "response", None), "status_code", None)
            if status in (404, 410):
                delete_push_subscription(sub["endpoint"])
            err_msg = f"HTTP {status or 'erreur'}: {exc}"
            errors.append(err_msg)
            logger.error("WebPush echoue (%s) : %s", status, exc)
        except Exception as exc:
            failed += 1
            errors.append(str(exc))
            logger.error("WebPush erreur inattendue : %s", exc, exc_info=True)
    return sent, failed, errors


def send_ntfy(order: dict[str, Any], items: list[dict[str, Any]], confirm_url: str) -> None:
    ntfy_url = get_settings().ntfy_url
    if not ntfy_url:
        return
    summary = format_items_summary(items)
    body = (
        f"Client : {order['customer_name']} ({order.get('customer_phone') or 'sans téléphone'})\n"
        f"Articles : {summary}\n"
        f"Confirmation rapide : {confirm_url}"
    )
    req = urllib.request.Request(
        ntfy_url,
        data=body.encode("utf-8"),
        headers={
            "Title": f"Nouvelle reservation {order['order_code']}",
            "Click": confirm_url,
        },
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=8):
            pass
    except Exception as exc:
        logger.warning("Notification ntfy echouee : %s", exc)


def send_smtp_email(order: dict[str, Any], items: list[dict[str, Any]], confirm_url: str) -> None:
    s = get_settings()
    if not (s.smtp_host and s.notify_email):
        return
    msg = EmailMessage()
    msg["Subject"] = f"Chez Maguette - Nouvelle réservation {order['order_code']}"
    msg["From"] = s.smtp_user or s.notify_email
    msg["To"] = s.notify_email

    lines = [
        f"Nouvelle réservation reçue : {order['order_code']}",
        f"Client : {order['customer_name']}",
        f"Téléphone : {order.get('customer_phone') or 'Non renseigné'}",
        "",
        "Articles réservés :",
    ]
    for it in items:
        lines.append(f"- {int(it['quantity'])}x {it['perfume_name']} ({it['brand']}, {int(it['volume_ml'])} ml)")
    if order.get("customer_note"):
        lines.extend(["", f"Note du client : {order['customer_note']}"])
    lines.extend(["", f"Confirmer le paiement ou annuler : {confirm_url}"])
    msg.set_content("\n".join(lines))

    try:
        with smtplib.SMTP(s.smtp_host, s.smtp_port, timeout=10) as smtp:
            smtp.starttls()
            if s.smtp_user and s.smtp_pass:
                smtp.login(s.smtp_user, s.smtp_pass)
            smtp.send_message(msg)
    except Exception as exc:
        logger.warning("Envoi email SMTP echoue : %s", exc)


def notify_new_order(order: dict[str, Any], items: list[dict[str, Any]]) -> None:
    """Dispatch all enabled zero-cost notification channels for a new reservation."""
    settings = get_settings()
    token = make_order_token(int(order["id"]))
    confirm_url = f"{settings.site_url}/confirmer/{int(order['id'])}/{token}"
    admin_order_url = f"/admin/commandes/{int(order['id'])}"
    summary = format_items_summary(items)

    # 1. Native PWA Web Push
    title = f"Nouvelle réservation {order['order_code']}"
    body = f"{order['customer_name']} : {summary}"
    send_web_push_to_all(title=title, body=body, url=admin_order_url)

    # 2. Optional ntfy.sh backup
    send_ntfy(order, items, confirm_url)

    # 3. Optional SMTP email backup
    send_smtp_email(order, items, confirm_url)
