"""Admin session cookies, rate limiting, and signed order confirmation tokens."""
from __future__ import annotations

import hashlib
import hmac
import time
from collections import defaultdict

from fastapi import Request, Response
from itsdangerous import BadSignature, SignatureExpired, URLSafeTimedSerializer

from app.config import get_settings

COOKIE_NAME = "maguette_admin_session"
COOKIE_MAX_AGE = 90 * 86400  # 90 days

# Simple in-memory IP rate limit for login failures
_FAILED_LOGINS: dict[str, list[float]] = defaultdict(list)
_MAX_ATTEMPTS = 10
_WINDOW_SECONDS = 900  # 15 minutes


def _serializer() -> URLSafeTimedSerializer:
    return URLSafeTimedSerializer(get_settings().secret_key, salt="maguette-admin-auth")


def get_client_ip(request: Request) -> str:
    xff = request.headers.get("x-forwarded-for", "").strip()
    if xff:
        return xff.split(",")[0].strip()
    return request.client.host if request.client else "unknown"


def is_rate_limited(ip: str) -> bool:
    now = time.monotonic()
    recent = [t for t in _FAILED_LOGINS[ip] if now - t < _WINDOW_SECONDS]
    _FAILED_LOGINS[ip] = recent
    return len(recent) >= _MAX_ATTEMPTS


def record_failed_login(ip: str) -> None:
    _FAILED_LOGINS[ip].append(time.monotonic())


def clear_failed_logins(ip: str) -> None:
    _FAILED_LOGINS.pop(ip, None)


def verify_admin_credentials(username: str, password: str) -> bool:
    settings = get_settings()
    u_ok = hmac.compare_digest(username.strip().encode("utf-8"), settings.admin_username.encode("utf-8"))
    p_ok = hmac.compare_digest(password.encode("utf-8"), settings.admin_password.encode("utf-8"))
    return u_ok and p_ok


def is_https_request(request: Request) -> bool:
    xfp = request.headers.get("x-forwarded-proto", "").lower()
    if xfp:
        return xfp == "https"
    return request.url.scheme == "https"


def set_admin_cookie(response: Response, request: Request, username: str) -> None:
    token = _serializer().dumps({"u": username})
    response.set_cookie(
        key=COOKIE_NAME,
        value=token,
        max_age=COOKIE_MAX_AGE,
        httponly=True,
        samesite="lax",
        secure=is_https_request(request),
        path="/",
    )


def clear_admin_cookie(response: Response) -> None:
    response.delete_cookie(key=COOKIE_NAME, path="/")


def get_authenticated_admin(request: Request) -> str | None:
    token = request.cookies.get(COOKIE_NAME)
    if not token:
        return None
    try:
        data = _serializer().loads(token, max_age=COOKIE_MAX_AGE)
    except (BadSignature, SignatureExpired):
        return None
    username = data.get("u")
    if isinstance(username, str) and hmac.compare_digest(
        username.encode("utf-8"), get_settings().admin_username.encode("utf-8")
    ):
        return username
    return None


def make_order_token(order_id: int) -> str:
    secret = get_settings().secret_key.encode("utf-8")
    msg = f"confirm-order:{int(order_id)}".encode("utf-8")
    return hmac.new(secret, msg, hashlib.sha256).hexdigest()[:32]


def verify_order_token(order_id: int, token: str) -> bool:
    expected = make_order_token(order_id)
    return hmac.compare_digest(expected.encode("utf-8"), token.strip().encode("utf-8"))
