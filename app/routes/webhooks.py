"""Healthcheck, PWA manifest/service worker, and optional SMS inbound webhook."""
from __future__ import annotations

import hmac
import re
from pathlib import Path

from fastapi import APIRouter, HTTPException, Request, Response
from fastapi.responses import JSONResponse

from app.config import get_settings
from app.database import StockError, cancel_order, confirm_order_payment, get_order_by_code

router = APIRouter()

SW_PATH = Path(__file__).resolve().parent.parent / "static" / "sw.js"


@router.get("/health")
def healthcheck() -> JSONResponse:
    return JSONResponse({"status": "ok"})


@router.get("/manifest.webmanifest")
def pwa_manifest() -> JSONResponse:
    return JSONResponse(
        content={
            "name": "Chez Maguette - Administration",
            "short_name": "Maguette",
            "description": "Gestion des commandes et du stock de parfums Chez Maguette.",
            "start_url": "/admin",
            "scope": "/",
            "display": "standalone",
            "background_color": "#FAF7F2",
            "theme_color": "#5B3758",
            "lang": "fr",
            "icons": [
                {
                    "src": "/static/images/icon-192.png",
                    "sizes": "192x192",
                    "type": "image/png",
                    "purpose": "any maskable",
                },
                {
                    "src": "/static/images/icon-512.png",
                    "sizes": "512x512",
                    "type": "image/png",
                    "purpose": "any maskable",
                },
            ],
        },
        media_type="application/manifest+json",
    )


@router.get("/sw.js")
def service_worker() -> Response:
    content = SW_PATH.read_text(encoding="utf-8")
    return Response(
        content=content,
        media_type="application/javascript",
        headers={
            "Service-Worker-Allowed": "/",
            "Cache-Control": "no-cache, no-store, must-revalidate",
        },
    )


@router.post("/api/webhooks/sms")
async def inbound_sms_webhook(request: Request) -> JSONResponse:
    secret = get_settings().sms_webhook_secret
    if not secret:
        raise HTTPException(status_code=503, detail="Webhook SMS non configuré.")

    provided = (
        request.headers.get("x-webhook-secret", "").strip()
        or request.query_params.get("secret", "").strip()
    )

    body_text = ""
    ctype = request.headers.get("content-type", "").lower()
    if "application/json" in ctype:
        data = await request.json()
        body_text = str(data.get("Body") or data.get("body") or data.get("message") or data.get("text") or "")
        if not provided:
            provided = str(data.get("secret", "")).strip()
    else:
        form = await request.form()
        body_text = str(form.get("Body") or form.get("body") or form.get("message") or form.get("text") or "")
        if not provided:
            provided = str(form.get("secret", "")).strip()

    if not provided or not hmac.compare_digest(provided.encode("utf-8"), secret.encode("utf-8")):
        raise HTTPException(status_code=403, detail="Secret invalide.")

    # Match "<CMD-0002> OK" or "<2> OK" or "<CMD-0002> ANNULER"
    match = re.search(r"\b(?:CMD-)?(\d{1,6})\s+(OK|ANNULER|CANCEL)\b", body_text.upper())
    if not match:
        return JSONResponse(
            status_code=400,
            content={"detail": "Format attendu : CMD-0002 OK ou CMD-0002 ANNULER"},
        )

    order_num = int(match.group(1))
    action = match.group(2)
    order_code = f"CMD-{order_num:04d}"

    res = get_order_by_code(order_code)
    if res is None:
        raise HTTPException(status_code=404, detail=f"Commande {order_code} introuvable.")
    order, _ = res

    try:
        if action == "OK":
            confirm_order_payment(int(order["id"]))
            return JSONResponse({"status": "paid", "order_code": order_code})
        cancel_order(int(order["id"]))
        return JSONResponse({"status": "cancelled", "order_code": order_code})
    except StockError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
