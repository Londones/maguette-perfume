"""Application configuration loaded from environment variables and optional .env."""
from __future__ import annotations

import logging
import os
import secrets
from functools import lru_cache
from pathlib import Path

logger = logging.getLogger("maguette.config")

BASE_DIR = Path(__file__).resolve().parent.parent


def _load_dotenv() -> None:
    env_path = BASE_DIR / ".env"
    if not env_path.is_file():
        return
    for raw_line in env_path.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, val = line.split("=", 1)
        key = key.strip()
        val = val.strip().strip('"').strip("'")
        os.environ.setdefault(key, val)


def _resolve_data_dir() -> Path:
    raw = os.environ.get("DATA_DIR")
    if raw:
        p = Path(raw)
    elif Path("/data").exists() and os.access("/data", os.W_OK):
        p = Path("/data")
    else:
        p = BASE_DIR / "data"
    p.mkdir(parents=True, exist_ok=True)
    (p / "uploads").mkdir(parents=True, exist_ok=True)
    return p


def _resolve_secret_key(data_dir: Path) -> str:
    env_secret = os.environ.get("SECRET_KEY", "").strip()
    if env_secret:
        return env_secret
    secret_file = data_dir / "secret.key"
    if secret_file.is_file():
        saved = secret_file.read_text(encoding="utf-8").strip()
        if saved:
            return saved
    generated = secrets.token_urlsafe(48)
    secret_file.write_text(generated, encoding="utf-8")
    logger.warning(
        "SECRET_KEY absent de l'environnement : une cle locale a ete generee dans %s. "
        "Definissez SECRET_KEY dans vos variables d'environnement en production.",
        secret_file,
    )
    return generated


class Settings:
    def __init__(self) -> None:
        _load_dotenv()
        self.data_dir: Path = _resolve_data_dir()
        self.uploads_dir: Path = self.data_dir / "uploads"
        self.db_path: Path = self.data_dir / "maguette.db"
        self.vapid_path: Path = self.data_dir / "vapid.json"

        self.site_url: str = os.environ.get("SITE_URL", "https://maguette.awain.tech").rstrip("/")
        self.admin_username: str = os.environ.get("ADMIN_USERNAME", "maguette")
        self.admin_password: str = os.environ.get("ADMIN_PASSWORD", "maguette-admin-2026")
        self.secret_key: str = _resolve_secret_key(self.data_dir)

        try:
            self.reservation_hours: int = max(1, int(os.environ.get("RESERVATION_HOURS", "48")))
        except ValueError:
            self.reservation_hours = 48

        self.mom_whatsapp_number: str = os.environ.get("MOM_WHATSAPP_NUMBER", "").strip()

        # Optional free backup notification channels
        self.ntfy_url: str = os.environ.get("NTFY_URL", "").strip()
        self.smtp_host: str = os.environ.get("SMTP_HOST", "").strip()
        try:
            self.smtp_port: int = int(os.environ.get("SMTP_PORT", "587"))
        except ValueError:
            self.smtp_port = 587
        self.smtp_user: str = os.environ.get("SMTP_USER", "").strip()
        self.smtp_pass: str = os.environ.get("SMTP_PASS", "").strip()
        self.notify_email: str = os.environ.get("NOTIFY_EMAIL", "").strip()

        # Optional inbound SMS webhook secret
        self.sms_webhook_secret: str = os.environ.get("SMS_WEBHOOK_SECRET", "").strip()

        # Optional pre-configured VAPID keys
        self.vapid_private_key: str = os.environ.get("VAPID_PRIVATE_KEY", "").strip()
        self.vapid_public_key: str = os.environ.get("VAPID_PUBLIC_KEY", "").strip()
        self.vapid_subject: str = os.environ.get("VAPID_SUBJECT", "mailto:contact@awain.tech").strip()


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    return Settings()
