"""Loopback-exempt LAN PIN bearer token authentication helpers."""
from __future__ import annotations

from typing import Optional

from fastapi import HTTPException, Request, WebSocket

from app.config import is_loopback_request, validate_lan_token
from app.db.repositories import get_setting


def _request_is_loopback(request: Request) -> bool:
    client_host = request.client.host if request.client else None
    forwarded_for = request.headers.get("x-forwarded-for")
    proxy_secret = request.headers.get("x-proxy-loopback-secret")
    return is_loopback_request(client_host, forwarded_for, proxy_secret)


def ws_is_loopback(ws: WebSocket) -> bool:
    client_host = ws.client.host if ws.client else None
    forwarded_for = ws.headers.get("x-forwarded-for")
    proxy_secret = ws.headers.get("x-proxy-loopback-secret")
    return is_loopback_request(client_host, forwarded_for, proxy_secret)


def require_lan_auth(request: Request) -> None:
    """Allow loopback desktop automatically; enforce bearer token on LAN when PIN is enabled."""
    if _request_is_loopback(request):
        return
    pin_enabled = bool(get_setting("lan_pin_enabled", False))
    if not pin_enabled:
        return
    auth_header = request.headers.get("authorization", "")
    token: Optional[str] = None
    if auth_header.lower().startswith("bearer "):
        token = auth_header[7:].strip()
    if not validate_lan_token(token):
        raise HTTPException(status_code=401, detail="LAN PIN authentication required.")


def require_localhost_only(request: Request) -> None:
    """Restrict sensitive operations (PIN management, wipe, vision template capture) to desktop loopback."""
    if not _request_is_loopback(request):
        raise HTTPException(status_code=403, detail="This action is restricted to the local desktop host.")
