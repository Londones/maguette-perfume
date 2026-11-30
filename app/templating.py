"""Shared Jinja2 Templates configuration and French formatting filters."""
from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

from fastapi.templating import Jinja2Templates

from app.database import parse_iso

TEMPLATES_DIR = Path(__file__).resolve().parent / "templates"
templates = Jinja2Templates(directory=str(TEMPLATES_DIR))

PARIS_TZ = ZoneInfo("Europe/Paris")


def format_euros(cents: int | float | None) -> str:
    if cents is None:
        return "0 €"
    val = int(cents) / 100.0
    if val.is_integer():
        return f"{int(val)} €"
    return f"{val:.2f}".replace(".", ",") + " €"


def format_euros_input(cents: int | float | None) -> str:
    if cents is None:
        return "0"
    val = int(cents) / 100.0
    if val.is_integer():
        return str(int(val))
    return f"{val:.2f}"


def format_dt_fr(iso_str: str | None) -> str:
    if not iso_str:
        return "-"
    dt = parse_iso(iso_str)
    if dt is None:
        return iso_str
    local = dt.astimezone(PARIS_TZ)
    return local.strftime("%d/%m/%Y à %H:%M")


def status_label(status: str) -> str:
    return {
        "pending": "En attente",
        "partial": "Partiellement payée",
        "paid": "Payée",
        "cancelled": "Annulée",
        "expired": "Expirée",
    }.get(status, status)


def payment_method_label(method: str) -> str:
    return {
        "especes": "Espèces",
        "virement": "Virement",
        "wero": "Wero / Paylib",
        "lydia": "Lydia / Sumeria",
        "carte": "Carte bancaire",
        "cheque": "Chèque",
        "autre": "Autre",
    }.get(method, method)


def gender_label(gender: str) -> str:
    return {
        "femme": "Femme",
        "homme": "Homme",
        "mixte": "Mixte",
    }.get(gender, gender)


templates.env.filters["euros"] = format_euros
templates.env.filters["euros_input"] = format_euros_input
templates.env.filters["dt_fr"] = format_dt_fr
templates.env.filters["status_fr"] = status_label
templates.env.filters["gender_fr"] = gender_label
templates.env.filters["payment_fr"] = payment_method_label
