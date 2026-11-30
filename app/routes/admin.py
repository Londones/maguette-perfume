"""Admin panel routes (/admin): dashboard, orders, internal prices, CRUD, and Web Push."""
from __future__ import annotations

import re
import uuid
from pathlib import Path
from typing import Any
from urllib.parse import quote

from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import HTMLResponse, JSONResponse, RedirectResponse
from pydantic import BaseModel
from starlette.datastructures import UploadFile

from app.auth import (
    clear_admin_cookie,
    clear_failed_logins,
    get_authenticated_admin,
    get_client_ip,
    is_rate_limited,
    make_order_token,
    record_failed_login,
    set_admin_cookie,
    verify_admin_credentials,
)
from app.config import get_settings
from app.database import (
    PAYMENT_METHODS,
    StockError,
    add_order_item,
    adjust_perfume_stock,
    cancel_order,
    confirm_order_payment,
    count_push_subscriptions,
    create_manual_order,
    create_perfume,
    delete_order_payment,
    delete_perfume,
    delete_push_subscription,
    get_dashboard_analytics,
    get_dashboard_stats,
    get_order_by_id,
    get_perfume,
    list_admin_perfumes,
    list_all_brands,
    list_order_payments,
    list_orders,
    record_order_payment,
    update_order_customer,
    update_order_item_prices,
    update_order_items,
    update_perfume,
    upsert_push_subscription,
)
from app.notifications import (
    build_mom_whatsapp_url,
    ensure_vapid_keys,
    send_web_push_to_all,
)
from app.templating import templates

router = APIRouter(prefix="/admin")

ALLOWED_IMAGE_EXTENSIONS = {".jpg", ".jpeg", ".png", ".webp"}
MAX_UPLOAD_BYTES = 5 * 1024 * 1024  # 5 MB


def _require_admin(request: Request) -> str | RedirectResponse:
    user = get_authenticated_admin(request)
    if not user:
        return RedirectResponse(url="/admin/connexion", status_code=303)
    return user


def _require_admin_api(request: Request) -> str:
    user = get_authenticated_admin(request)
    if not user:
        raise HTTPException(status_code=401, detail="Authentification requise.")
    return user


def _parse_euro_to_cents(raw: str, field_label: str = "Prix") -> int:
    cleaned = raw.strip().replace("€", "").replace(" ", "").replace(",", ".")
    if not cleaned:
        raise StockError(f"{field_label} manquant.")
    try:
        val = float(cleaned)
    except ValueError as exc:
        raise StockError(f"{field_label} invalide.") from exc
    if val < 0:
        raise StockError(f"{field_label} ne peut pas être négatif.")
    return int(round(val * 100))


def _extract_prices_from_form(form_data: Any) -> dict[int, int]:
    prices: dict[int, int] = {}
    for key, value in form_data.items():
        if key.startswith("item_price_") and isinstance(value, str):
            try:
                item_id = int(key.removeprefix("item_price_"))
            except ValueError:
                continue
            cleaned = value.strip()
            if not cleaned:
                continue
            prices[item_id] = _parse_euro_to_cents(cleaned, "Prix de vente")
    return prices


def _tel_href(phone: str) -> str:
    cleaned = re.sub(r"[^\d+]", "", phone or "")
    return f"tel:{cleaned}" if cleaned else ""


def _enrich_order_links(order: dict[str, Any]) -> dict[str, Any]:
    items = order.get("items", [])
    order["whatsapp_url"] = build_mom_whatsapp_url(order, items)
    order["tel_href"] = _tel_href(order.get("customer_phone", ""))
    order["confirm_token"] = make_order_token(int(order["id"]))
    return order


async def _save_uploaded_image(upload: UploadFile) -> str:
    filename = upload.filename or ""
    ext = Path(filename).suffix.lower()
    if ext not in ALLOWED_IMAGE_EXTENSIONS:
        raise StockError("Format d'image non supporté (utilisez JPG, PNG ou WebP).")
    content = await upload.read()
    if not content:
        raise StockError("Le fichier image est vide.")
    if len(content) > MAX_UPLOAD_BYTES:
        raise StockError("L'image dépasse la taille maximale de 5 Mo.")
    # Basic magic byte check
    is_jpeg = content.startswith(b"\xff\xd8\xff")
    is_png = content.startswith(b"\x89PNG\r\n\x1a\n")
    is_webp = content.startswith(b"RIFF") and b"WEBP" in content[:16]
    if not (is_jpeg or is_png or is_webp):
        raise StockError("Le fichier envoyé n'est pas une image valide.")

    new_name = f"{uuid.uuid4().hex}{ext}"
    dest = get_settings().uploads_dir / new_name
    dest.write_bytes(content)
    return f"/uploads/{new_name}"


# --- Auth ---

@router.get("/connexion", response_class=HTMLResponse)
def admin_login_page(request: Request) -> HTMLResponse:
    if get_authenticated_admin(request):
        return RedirectResponse(url="/admin", status_code=303)
    return templates.TemplateResponse(request, "admin/login.html", {"error": "", "username": ""})


@router.post("/connexion", response_class=HTMLResponse)
async def admin_login_submit(request: Request) -> HTMLResponse:
    ip = get_client_ip(request)
    if is_rate_limited(ip):
        return templates.TemplateResponse(
            request,
            "admin/login.html",
            {"error": "Trop de tentatives. Réessayez dans quelques minutes.", "username": ""},
            status_code=429,
        )

    form = await request.form()
    username = str(form.get("username", "")).strip()
    password = str(form.get("password", ""))
    if verify_admin_credentials(username, password):
        clear_failed_logins(ip)
        resp = RedirectResponse(url="/admin", status_code=303)
        set_admin_cookie(resp, request, get_settings().admin_username)
        return resp

    record_failed_login(ip)
    return templates.TemplateResponse(
        request,
        "admin/login.html",
        {"error": "Identifiant ou mot de passe incorrect.", "username": username},
        status_code=401,
    )


@router.post("/deconnexion")
def admin_logout() -> RedirectResponse:
    resp = RedirectResponse(url="/admin/connexion", status_code=303)
    clear_admin_cookie(resp)
    return resp


# --- Dashboard ---

@router.get("", response_class=HTMLResponse)
def admin_dashboard(request: Request) -> HTMLResponse:
    auth = _require_admin(request)
    if isinstance(auth, RedirectResponse):
        return auth

    stats = get_dashboard_stats()
    analytics = get_dashboard_analytics()
    pending_orders = [_enrich_order_links(o) for o in list_orders(status_filter="pending")]
    partial_orders = [_enrich_order_links(o) for o in list_orders(status_filter="partial")]
    _, vapid_public_key = ensure_vapid_keys()
    push_count = count_push_subscriptions()
    flash = request.query_params.get("msg", "")
    error = request.query_params.get("err", "")

    return templates.TemplateResponse(
        request,
        "admin/dashboard.html",
        {
            "active_nav": "dashboard",
            "stats": stats,
            "analytics": analytics,
            "pending_orders": pending_orders,
            "partial_orders": partial_orders,
            "vapid_public_key": vapid_public_key,
            "push_count": push_count,
            "flash": flash,
            "error": error,
        },
    )


# --- Orders ---

@router.get("/commandes", response_class=HTMLResponse)
def admin_orders(request: Request) -> HTMLResponse:
    auth = _require_admin(request)
    if isinstance(auth, RedirectResponse):
        return auth

    status = request.query_params.get("statut", "all").strip()
    q = request.query_params.get("q", "").strip()
    orders = [_enrich_order_links(o) for o in list_orders(status_filter=status, search=q)]
    perfumes = list_admin_perfumes(stock_filter="in_stock", sort="brand")
    flash = request.query_params.get("msg", "")
    error = request.query_params.get("err", "")

    return templates.TemplateResponse(
        request,
        "admin/orders.html",
        {
            "active_nav": "orders",
            "orders": orders,
            "perfumes": perfumes,
            "payment_methods": PAYMENT_METHODS,
            "reservation_hours": get_settings().reservation_hours,
            "status_filter": status,
            "search": q,
            "flash": flash,
            "error": error,
        },
    )


@router.post("/commandes/nouvelle")
@router.post("/commandes/vente-directe")
async def admin_create_manual_order(request: Request) -> RedirectResponse:
    auth = _require_admin(request)
    if isinstance(auth, RedirectResponse):
        return auth

    form = await request.form()
    try:
        perfume_ids = form.getlist("perfume_id")
        quantities = form.getlist("quantity")
        unit_prices = form.getlist("unit_selling_euros")
        paid_quantities = form.getlist("paid_quantity")
        if not (len(perfume_ids) == len(quantities) == len(unit_prices)):
            raise ValueError("Lignes de commande invalides.")
        if paid_quantities and len(paid_quantities) != len(perfume_ids):
            raise ValueError("Lignes de commande invalides.")

        items: list[tuple[int, int, int, int]] = []
        for idx, (pid_raw, qty_raw, price_raw) in enumerate(
            zip(perfume_ids, quantities, unit_prices)
        ):
            pid_str = str(pid_raw).strip()
            if not pid_str:
                continue
            pid = int(pid_str)
            qty = int(str(qty_raw).strip() or "1")
            unit_price_cents = _parse_euro_to_cents(
                str(price_raw), "Prix de vente unitaire"
            )
            paid_qty = (
                int(str(paid_quantities[idx]).strip() or "0")
                if idx < len(paid_quantities)
                else 0
            )
            items.append((pid, qty, unit_price_cents, paid_qty))

        payment_method = str(form.get("payment_method", "especes")).strip() or "especes"
        paid_raw = str(form.get("paid_euros", "")).strip()
        initial_paid_cents = (
            _parse_euro_to_cents(paid_raw, "Montant encaissé") if paid_raw else None
        )
        initial_status_raw = str(form.get("initial_status", "")).strip()
        if initial_status_raw:
            initial_status = initial_status_raw
        else:
            initial_status = "paid" if initial_paid_cents is None else "partial"
        auto_expire = str(form.get("auto_expire", "")).strip().lower() in {
            "1",
            "true",
            "on",
            "yes",
        }

        customer_name = str(form.get("customer_name", "")).strip()
        customer_phone = str(form.get("customer_phone", "")).strip()
        customer_note = str(form.get("customer_note", "")).strip()
        order = create_manual_order(
            customer_name=customer_name,
            customer_phone=customer_phone,
            customer_note=customer_note,
            items=items,
            payment_method=payment_method,
            initial_status=initial_status,
            initial_paid_cents=initial_paid_cents,
            auto_expire=auto_expire,
        )
        return RedirectResponse(
            url=f"/admin/commandes/{order['id']}?msg={quote('Commande enregistrée.')}",
            status_code=303,
        )
    except (ValueError, StockError) as exc:
        return RedirectResponse(
            url=f"/admin/commandes?err={quote(str(exc))}",
            status_code=303,
        )


@router.get("/commandes/{order_id}", response_class=HTMLResponse)
def admin_order_detail(request: Request, order_id: int) -> HTMLResponse:
    auth = _require_admin(request)
    if isinstance(auth, RedirectResponse):
        return auth

    res = get_order_by_id(order_id)
    if res is None:
        raise HTTPException(status_code=404, detail="Commande introuvable.")
    order, items = res
    order["items"] = items
    order["remaining_cents"] = max(
        0, int(order["total_selling_cents"]) - int(order.get("paid_cents") or 0)
    )
    _enrich_order_links(order)
    payments = list_order_payments(order_id)
    available_perfumes = list_admin_perfumes(stock_filter="in_stock", sort="brand")
    flash = request.query_params.get("msg", "")
    error = request.query_params.get("err", "")

    return templates.TemplateResponse(
        request,
        "admin/order_detail.html",
        {
            "active_nav": "orders",
            "order": order,
            "items": items,
            "payments": payments,
            "payment_methods": PAYMENT_METHODS,
            "available_perfumes": available_perfumes,
            "flash": flash,
            "error": error,
        },
    )


@router.post("/commandes/{order_id}/infos")
async def admin_update_order_infos(request: Request, order_id: int) -> RedirectResponse:
    auth = _require_admin(request)
    if isinstance(auth, RedirectResponse):
        return auth

    form = await request.form()
    try:
        update_order_customer(
            order_id,
            customer_name=str(form.get("customer_name", "")),
            customer_phone=str(form.get("customer_phone", "")),
            customer_note=str(form.get("customer_note", "")),
        )
        return RedirectResponse(
            url=f"/admin/commandes/{order_id}?msg={quote('Informations client mises à jour.')}",
            status_code=303,
        )
    except StockError as exc:
        return RedirectResponse(
            url=f"/admin/commandes/{order_id}?err={quote(str(exc))}",
            status_code=303,
        )


@router.post("/commandes/{order_id}/articles")
async def admin_update_order_articles(request: Request, order_id: int) -> RedirectResponse:
    auth = _require_admin(request)
    if isinstance(auth, RedirectResponse):
        return auth

    form = await request.form()
    try:
        updates: dict[int, dict[str, int]] = {}
        for key, value in form.items():
            if not isinstance(value, str):
                continue
            if key.startswith("item_price_"):
                try:
                    iid = int(key.removeprefix("item_price_"))
                except ValueError:
                    continue
                if value.strip():
                    updates.setdefault(iid, {})["unit_selling_cents"] = _parse_euro_to_cents(
                        value, "Prix de vente"
                    )
            elif key.startswith("item_qty_"):
                try:
                    iid = int(key.removeprefix("item_qty_"))
                    qty = int(value.strip())
                except ValueError as exc:
                    raise StockError("Quantité invalide.") from exc
                updates.setdefault(iid, {})["quantity"] = qty
        if not updates:
            raise StockError("Aucune modification à enregistrer.")
        update_order_items(order_id, updates)
        return RedirectResponse(
            url=f"/admin/commandes/{order_id}?msg={quote('Articles et totaux mis à jour.')}",
            status_code=303,
        )
    except StockError as exc:
        return RedirectResponse(
            url=f"/admin/commandes/{order_id}?err={quote(str(exc))}",
            status_code=303,
        )


@router.post("/commandes/{order_id}/articles/ajouter")
async def admin_add_order_article(request: Request, order_id: int) -> RedirectResponse:
    auth = _require_admin(request)
    if isinstance(auth, RedirectResponse):
        return auth

    form = await request.form()
    try:
        perfume_id = int(form.get("perfume_id", "0"))
        quantity = int(form.get("quantity", "1"))
        unit_price_cents = _parse_euro_to_cents(
            str(form.get("unit_selling_euros", "")), "Prix de vente unitaire"
        )
        add_order_item(order_id, perfume_id, quantity, unit_price_cents)
        return RedirectResponse(
            url=f"/admin/commandes/{order_id}?msg={quote('Article ajouté à la commande.')}",
            status_code=303,
        )
    except (ValueError, StockError) as exc:
        return RedirectResponse(
            url=f"/admin/commandes/{order_id}?err={quote(str(exc))}",
            status_code=303,
        )


@router.post("/commandes/{order_id}/paiements")
async def admin_record_payment(request: Request, order_id: int) -> RedirectResponse:
    auth = _require_admin(request)
    if isinstance(auth, RedirectResponse):
        return auth

    form = await request.form()
    try:
        paid_items: dict[int, int] = {}
        for key, value in form.items():
            if key.startswith("pay_item_") and isinstance(value, str):
                try:
                    iid = int(key.removeprefix("pay_item_"))
                    qty = int(value.strip() or "0")
                except ValueError as exc:
                    raise StockError("Quantité encaissée invalide.") from exc
                if qty < 0:
                    raise StockError("La quantité encaissée ne peut pas être négative.")
                if qty > 0:
                    paid_items[iid] = qty

        amount_raw = str(form.get("amount_euros", "")).strip()
        amount_cents = (
            _parse_euro_to_cents(amount_raw, "Montant encaissé") if amount_raw else None
        )
        payment_method = str(form.get("payment_method", "especes")).strip() or "especes"
        note = str(form.get("note", "")).strip()
        order = record_order_payment(
            order_id,
            amount_cents=amount_cents,
            payment_method=payment_method,
            note=note,
            paid_items=paid_items or None,
        )
        msg = (
            "Paiement complet enregistré."
            if order["status"] == "paid"
            else "Encaissement partiel enregistré."
        )
        return RedirectResponse(
            url=f"/admin/commandes/{order_id}?msg={quote(msg)}",
            status_code=303,
        )
    except StockError as exc:
        return RedirectResponse(
            url=f"/admin/commandes/{order_id}?err={quote(str(exc))}",
            status_code=303,
        )


@router.post("/commandes/{order_id}/paiements/{payment_id}/supprimer")
def admin_delete_payment(request: Request, order_id: int, payment_id: int) -> RedirectResponse:
    auth = _require_admin(request)
    if isinstance(auth, RedirectResponse):
        return auth

    try:
        delete_order_payment(order_id, payment_id)
        return RedirectResponse(
            url=f"/admin/commandes/{order_id}?msg={quote('Encaissement supprimé.')}",
            status_code=303,
        )
    except StockError as exc:
        return RedirectResponse(
            url=f"/admin/commandes/{order_id}?err={quote(str(exc))}",
            status_code=303,
        )


@router.post("/commandes/{order_id}/prix")
async def admin_update_order_prices(request: Request, order_id: int) -> RedirectResponse:
    auth = _require_admin(request)
    if isinstance(auth, RedirectResponse):
        return auth

    form = await request.form()
    try:
        prices = _extract_prices_from_form(form)
        if not prices:
            raise StockError("Aucun prix à enregistrer.")
        update_order_item_prices(order_id, prices)
        return RedirectResponse(
            url=f"/admin/commandes/{order_id}?msg={quote('Prix de vente mis à jour.')}",
            status_code=303,
        )
    except StockError as exc:
        return RedirectResponse(
            url=f"/admin/commandes/{order_id}?err={quote(str(exc))}",
            status_code=303,
        )


@router.post("/commandes/{order_id}/confirmer")
async def admin_confirm_order(request: Request, order_id: int) -> RedirectResponse:
    auth = _require_admin(request)
    if isinstance(auth, RedirectResponse):
        return auth

    form = await request.form()
    next_url = str(form.get("next", f"/admin/commandes/{order_id}")).strip()
    if not next_url.startswith("/admin"):
        next_url = f"/admin/commandes/{order_id}"
    sep = "&" if "?" in next_url else "?"

    try:
        prices = _extract_prices_from_form(form)
        payment_method = str(form.get("payment_method", "especes")).strip() or "especes"
        confirm_order_payment(
            order_id,
            prices_by_item_id=prices or None,
            payment_method=payment_method,
        )
        return RedirectResponse(
            url=f"{next_url}{sep}msg={quote('Paiement confirmé et stock mis à jour.')}",
            status_code=303,
        )
    except StockError as exc:
        return RedirectResponse(
            url=f"{next_url}{sep}err={quote(str(exc))}",
            status_code=303,
        )


@router.post("/commandes/{order_id}/annuler")
async def admin_cancel_order(request: Request, order_id: int) -> RedirectResponse:
    auth = _require_admin(request)
    if isinstance(auth, RedirectResponse):
        return auth

    form = await request.form()
    next_url = str(form.get("next", f"/admin/commandes/{order_id}")).strip()
    if not next_url.startswith("/admin"):
        next_url = f"/admin/commandes/{order_id}"
    sep = "&" if "?" in next_url else "?"

    try:
        cancel_order(order_id)
        return RedirectResponse(
            url=f"{next_url}{sep}msg={quote('Commande annulée et stock rétabli.')}",
            status_code=303,
        )
    except StockError as exc:
        return RedirectResponse(
            url=f"{next_url}{sep}err={quote(str(exc))}",
            status_code=303,
        )


# --- Perfumes CRUD ---

@router.get("/parfums", response_class=HTMLResponse)
def admin_perfumes(request: Request) -> HTMLResponse:
    auth = _require_admin(request)
    if isinstance(auth, RedirectResponse):
        return auth

    q = request.query_params.get("q", "").strip()
    brand = request.query_params.get("marque", "").strip()
    gender = request.query_params.get("genre", "").strip()
    stock_filter = request.query_params.get("stock", "").strip()
    sort = request.query_params.get("tri", "brand").strip()

    perfumes = list_admin_perfumes(
        search=q, brand=brand, gender=gender, stock_filter=stock_filter, sort=sort
    )
    brands = list_all_brands()
    flash = request.query_params.get("msg", "")
    error = request.query_params.get("err", "")

    return templates.TemplateResponse(
        request,
        "admin/perfumes.html",
        {
            "active_nav": "perfumes",
            "perfumes": perfumes,
            "brands": brands,
            "q": q,
            "brand": brand,
            "gender": gender,
            "stock_filter": stock_filter,
            "sort": sort,
            "flash": flash,
            "error": error,
        },
    )


@router.post("/parfums/{perfume_id}/stock")
async def admin_adjust_stock(request: Request, perfume_id: int) -> Any:
    user = get_authenticated_admin(request)
    if not user:
        if request.headers.get("x-requested-with") == "fetch":
            return JSONResponse({"detail": "Authentification requise."}, status_code=401)
        return RedirectResponse(url="/admin/connexion", status_code=303)

    form = await request.form()
    try:
        delta = int(form.get("delta", "0"))
    except ValueError:
        delta = 0

    is_fetch = request.headers.get("x-requested-with") == "fetch"
    try:
        updated = adjust_perfume_stock(perfume_id, delta)
        if is_fetch:
            return JSONResponse(
                {
                    "id": updated["id"],
                    "stock_quantity": updated["stock_quantity"],
                    "reserved_quantity": updated["reserved_quantity"],
                    "available_quantity": updated["available_quantity"],
                }
            )
        return RedirectResponse(
            url=f"/admin/parfums?msg={quote('Stock mis à jour.')}",
            status_code=303,
        )
    except StockError as exc:
        if is_fetch:
            return JSONResponse({"detail": str(exc)}, status_code=409)
        return RedirectResponse(
            url=f"/admin/parfums?err={quote(str(exc))}",
            status_code=303,
        )


@router.get("/parfums/nouveau", response_class=HTMLResponse)
def admin_new_perfume_page(request: Request) -> HTMLResponse:
    auth = _require_admin(request)
    if isinstance(auth, RedirectResponse):
        return auth

    return templates.TemplateResponse(
        request,
        "admin/perfume_form.html",
        {
            "active_nav": "perfumes",
            "mode": "create",
            "perfume": {
                "name": "",
                "brand": "",
                "concentration": "Eau de Parfum",
                "volume_ml": 100,
                "gender": "femme",
                "description": "",
                "image_url": "",
                "buying_price_cents": 2500,
                "selling_price_cents": 5000,
                "retail_price_cents": 0,
                "stock_quantity": 1,
                "reserved_quantity": 0,
                "active": 1,
            },
            "brands": list_all_brands(),
            "error": "",
        },
    )


@router.post("/parfums/nouveau", response_class=HTMLResponse)
async def admin_create_perfume_submit(request: Request) -> Any:
    auth = _require_admin(request)
    if isinstance(auth, RedirectResponse):
        return auth

    form = await request.form()
    image_file = form.get("image_file")
    image_url = str(form.get("image_url", "")).strip()

    raw_data = {
        "name": str(form.get("name", "")).strip(),
        "brand": str(form.get("brand", "")).strip(),
        "concentration": str(form.get("concentration", "Eau de Parfum")).strip(),
        "volume_ml": str(form.get("volume_ml", "100")).strip(),
        "gender": str(form.get("gender", "femme")).strip(),
        "description": str(form.get("description", "")).strip(),
        "image_url": image_url,
        "stock_quantity": str(form.get("stock_quantity", "0")).strip(),
        "active": form.get("active") == "on",
    }

    try:
        if not raw_data["name"] or not raw_data["brand"]:
            raise StockError("Le nom et la marque sont obligatoires.")
        buy_cents = _parse_euro_to_cents(str(form.get("buying_price_euros", "")), "Prix d'achat")
        sell_raw = str(form.get("selling_price_euros", "")).strip()
        sell_cents = _parse_euro_to_cents(sell_raw, "Prix de vente") if sell_raw else buy_cents * 2
        retail_raw = str(form.get("retail_price_euros", "")).strip()
        retail_cents = _parse_euro_to_cents(retail_raw, "Prix boutique habituel") if retail_raw else 0
        volume_ml = max(1, int(raw_data["volume_ml"]))
        stock_qty = max(0, int(raw_data["stock_quantity"]))

        if isinstance(image_file, UploadFile) and image_file.filename:
            image_url = await _save_uploaded_image(image_file)

        create_perfume(
            {
                **raw_data,
                "volume_ml": volume_ml,
                "stock_quantity": stock_qty,
                "buying_price_cents": buy_cents,
                "selling_price_cents": sell_cents,
                "retail_price_cents": retail_cents,
                "image_url": image_url,
            }
        )
        return RedirectResponse(
            url=f"/admin/parfums?msg={quote('Parfum ajouté au catalogue.')}",
            status_code=303,
        )
    except (ValueError, StockError) as exc:
        return templates.TemplateResponse(
            request,
            "admin/perfume_form.html",
            {
                "active_nav": "perfumes",
                "mode": "create",
                "perfume": {
                    **raw_data,
                    "buying_price_cents": 0,
                    "selling_price_cents": 0,
                    "retail_price_cents": 0,
                    "reserved_quantity": 0,
                },
                "brands": list_all_brands(),
                "error": str(exc),
            },
            status_code=400,
        )


@router.get("/parfums/{perfume_id}/modifier", response_class=HTMLResponse)
def admin_edit_perfume_page(request: Request, perfume_id: int) -> HTMLResponse:
    auth = _require_admin(request)
    if isinstance(auth, RedirectResponse):
        return auth

    perfume = get_perfume(perfume_id)
    if perfume is None:
        raise HTTPException(status_code=404, detail="Parfum introuvable.")

    return templates.TemplateResponse(
        request,
        "admin/perfume_form.html",
        {
            "active_nav": "perfumes",
            "mode": "edit",
            "perfume": perfume,
            "brands": list_all_brands(),
            "error": "",
        },
    )


@router.post("/parfums/{perfume_id}/modifier", response_class=HTMLResponse)
async def admin_update_perfume_submit(request: Request, perfume_id: int) -> Any:
    auth = _require_admin(request)
    if isinstance(auth, RedirectResponse):
        return auth

    existing = get_perfume(perfume_id)
    if existing is None:
        raise HTTPException(status_code=404, detail="Parfum introuvable.")

    form = await request.form()
    image_file = form.get("image_file")
    image_url = str(form.get("image_url", existing["image_url"])).strip()

    try:
        name = str(form.get("name", "")).strip()
        brand = str(form.get("brand", "")).strip()
        if not name or not brand:
            raise StockError("Le nom et la marque sont obligatoires.")
        buy_cents = _parse_euro_to_cents(str(form.get("buying_price_euros", "")), "Prix d'achat")
        sell_raw = str(form.get("selling_price_euros", "")).strip()
        sell_cents = _parse_euro_to_cents(sell_raw, "Prix de vente") if sell_raw else buy_cents * 2
        retail_raw = str(form.get("retail_price_euros", "")).strip()
        retail_cents = _parse_euro_to_cents(retail_raw, "Prix boutique habituel") if retail_raw else 0
        volume_ml = max(1, int(str(form.get("volume_ml", "100")).strip()))
        stock_qty = max(0, int(str(form.get("stock_quantity", "0")).strip()))

        if isinstance(image_file, UploadFile) and image_file.filename:
            image_url = await _save_uploaded_image(image_file)

        update_perfume(
            perfume_id,
            {
                "name": name,
                "brand": brand,
                "concentration": str(form.get("concentration", "Eau de Parfum")).strip(),
                "volume_ml": volume_ml,
                "gender": str(form.get("gender", "femme")).strip(),
                "description": str(form.get("description", "")).strip(),
                "image_url": image_url,
                "buying_price_cents": buy_cents,
                "selling_price_cents": sell_cents,
                "retail_price_cents": retail_cents,
                "stock_quantity": stock_qty,
                "active": form.get("active") == "on",
            },
        )
        return RedirectResponse(
            url=f"/admin/parfums?msg={quote('Parfum modifié.')}",
            status_code=303,
        )
    except (ValueError, StockError) as exc:
        return templates.TemplateResponse(
            request,
            "admin/perfume_form.html",
            {
                "active_nav": "perfumes",
                "mode": "edit",
                "perfume": existing,
                "brands": list_all_brands(),
                "error": str(exc),
            },
            status_code=400,
        )


@router.post("/parfums/{perfume_id}/supprimer")
def admin_delete_perfume(request: Request, perfume_id: int) -> RedirectResponse:
    auth = _require_admin(request)
    if isinstance(auth, RedirectResponse):
        return auth
    try:
        delete_perfume(perfume_id)
        return RedirectResponse(
            url=f"/admin/parfums?msg={quote('Parfum supprimé.')}",
            status_code=303,
        )
    except StockError as exc:
        return RedirectResponse(
            url=f"/admin/parfums?err={quote(str(exc))}",
            status_code=303,
        )


# --- Web Push Subscriptions ---

class PushKeys(BaseModel):
    p256dh: str
    auth: str


class PushSubscriptionPayload(BaseModel):
    endpoint: str
    keys: PushKeys


class PushUnsubscribePayload(BaseModel):
    endpoint: str


@router.get("/push/vapid-public-key")
def admin_vapid_public_key(request: Request) -> JSONResponse:
    _require_admin_api(request)
    _, pub = ensure_vapid_keys()
    return JSONResponse({"public_key": pub})


@router.post("/push/subscribe")
def admin_push_subscribe(request: Request, payload: PushSubscriptionPayload) -> JSONResponse:
    _require_admin_api(request)
    ua = request.headers.get("user-agent", "")
    upsert_push_subscription(
        endpoint=payload.endpoint,
        p256dh=payload.keys.p256dh,
        auth=payload.keys.auth,
        user_agent=ua,
    )
    return JSONResponse({"status": "ok", "count": count_push_subscriptions()})


@router.post("/push/unsubscribe")
def admin_push_unsubscribe(request: Request, payload: PushUnsubscribePayload) -> JSONResponse:
    _require_admin_api(request)
    delete_push_subscription(payload.endpoint)
    return JSONResponse({"status": "ok", "count": count_push_subscriptions()})


@router.post("/push/test")
def admin_push_test(request: Request) -> JSONResponse:
    _require_admin_api(request)
    sent, failed, errors = send_web_push_to_all(
        title="Test Chez Maguette",
        body="Les alertes de nouvelles commandes fonctionnent sur cet appareil.",
        url="/admin",
    )
    return JSONResponse(
        {
            "sent": sent,
            "failed": failed,
            "count": count_push_subscriptions(),
            "errors": errors,
        }
    )
