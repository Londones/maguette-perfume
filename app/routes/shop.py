"""Public storefront routes and signed quick-confirmation link."""
from __future__ import annotations

import re
from typing import Any

from fastapi import APIRouter, BackgroundTasks, HTTPException, Request
from fastapi.responses import HTMLResponse, JSONResponse
from pydantic import BaseModel, Field

from app.auth import get_authenticated_admin, verify_order_token
from app.config import get_settings
from app.database import (
    StockError,
    cancel_order,
    confirm_order_payment,
    create_order_reservation,
    get_order_by_code,
    get_order_by_id,
    list_public_brands,
    list_public_perfumes,
)
from app.notifications import build_buyer_whatsapp_url, notify_new_order
from app.templating import templates

router = APIRouter()


class OrderItemPayload(BaseModel):
    perfume_id: int
    quantity: int = Field(ge=1, le=50)


class CreateOrderPayload(BaseModel):
    customer_name: str = Field(min_length=2, max_length=120)
    customer_phone: str = Field(min_length=6, max_length=40)
    customer_note: str = Field(default="", max_length=500)
    items: list[OrderItemPayload] = Field(min_length=1)


def _parse_euro_to_cents(raw: str) -> int | None:
    cleaned = raw.strip().replace("€", "").replace(" ", "").replace(",", ".")
    if not cleaned:
        return None
    try:
        val = float(cleaned)
    except ValueError as exc:
        raise StockError("Prix invalide.") from exc
    if val < 0:
        raise StockError("Le prix ne peut pas être négatif.")
    return int(round(val * 100))


def _extract_prices_from_form(form_data: Any) -> dict[int, int]:
    prices: dict[int, int] = {}
    for key, value in form_data.items():
        if key.startswith("item_price_") and isinstance(value, str):
            try:
                item_id = int(key.removeprefix("item_price_"))
            except ValueError:
                continue
            cents = _parse_euro_to_cents(value)
            if cents is not None:
                prices[item_id] = cents
    return prices


@router.get("/", response_class=HTMLResponse)
def storefront_home(request: Request) -> HTMLResponse:
    settings = get_settings()
    perfumes = list_public_perfumes()
    brands = list_public_brands()
    return templates.TemplateResponse(
        request,
        "shop/index.html",
        {
            "perfumes": perfumes,
            "brands": brands,
            "reservation_hours": settings.reservation_hours,
            "is_admin": bool(get_authenticated_admin(request)),
        },
    )


@router.get("/api/perfumes")
def api_list_perfumes() -> JSONResponse:
    return JSONResponse({"perfumes": list_public_perfumes()})


@router.post("/api/orders", status_code=201)
def api_create_order(payload: CreateOrderPayload, background_tasks: BackgroundTasks) -> JSONResponse:
    name = payload.customer_name.strip()
    phone = payload.customer_phone.strip()
    digits = re.sub(r"\D", "", phone)
    if len(name) < 2:
        raise HTTPException(status_code=400, detail="Merci d'indiquer votre nom complet.")
    if len(digits) < 8:
        raise HTTPException(status_code=400, detail="Merci d'indiquer un numéro de téléphone valide.")

    try:
        order, items = create_order_reservation(
            customer_name=name,
            customer_phone=phone,
            customer_note=payload.customer_note.strip(),
            items=[{"perfume_id": it.perfume_id, "quantity": it.quantity} for it in payload.items],
        )
    except StockError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc

    background_tasks.add_task(notify_new_order, order, items)
    return JSONResponse(
        status_code=201,
        content={
            "order_code": order["order_code"],
            "redirect_url": f"/commande/{order['order_code']}",
        },
    )


@router.get("/commande/{order_code}", response_class=HTMLResponse)
def order_confirmation_page(request: Request, order_code: str) -> HTMLResponse:
    res = get_order_by_code(order_code)
    if res is None:
        raise HTTPException(status_code=404, detail="Commande introuvable.")
    order, items = res
    settings = get_settings()
    buyer_whatsapp_url = build_buyer_whatsapp_url(order, items)
    return templates.TemplateResponse(
        request,
        "shop/confirmation.html",
        {
            "order": order,
            "items": items,
            "buyer_whatsapp_url": buyer_whatsapp_url,
            "reservation_hours": settings.reservation_hours,
            "is_admin": bool(get_authenticated_admin(request)),
        },
    )


@router.get("/confirmer/{order_id}/{token}", response_class=HTMLResponse)
def quick_confirm_view(request: Request, order_id: int, token: str) -> HTMLResponse:
    if not verify_order_token(order_id, token):
        raise HTTPException(status_code=403, detail="Lien de confirmation invalide.")
    res = get_order_by_id(order_id)
    if res is None:
        raise HTTPException(status_code=404, detail="Commande introuvable.")
    order, items = res
    return templates.TemplateResponse(
        request,
        "quick_confirm.html",
        {
            "order": order,
            "items": items,
            "token": token,
            "error": "",
            "message": "",
        },
    )


@router.post("/confirmer/{order_id}/{token}", response_class=HTMLResponse)
async def quick_confirm_action(request: Request, order_id: int, token: str) -> HTMLResponse:
    if not verify_order_token(order_id, token):
        raise HTTPException(status_code=403, detail="Lien de confirmation invalide.")
    form = await request.form()
    action = str(form.get("action", "")).strip()
    if action not in ("confirm", "cancel"):
        raise HTTPException(status_code=400, detail="Action non reconnue.")

    error = ""
    message = ""
    try:
        if action == "confirm":
            prices = _extract_prices_from_form(form)
            confirm_order_payment(order_id, prices_by_item_id=prices or None)
            message = "Paiement confirmé. Le stock a été mis à jour."
        else:
            cancel_order(order_id)
            message = "Commande annulée. Les flacons ont été remis en stock."
    except StockError as exc:
        error = str(exc)

    res = get_order_by_id(order_id)
    if res is None:
        raise HTTPException(status_code=404, detail="Commande introuvable.")
    order, items = res
    return templates.TemplateResponse(
        request,
        "quick_confirm.html",
        {
            "order": order,
            "items": items,
            "token": token,
            "error": error,
            "message": message,
        },
    )
