"""LAN PIN configuration, verification, QR pairing payload, and app settings routes."""
from __future__ import annotations

from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field

from app.api.auth_deps import _request_is_loopback, require_lan_auth, require_localhost_only
from app.config import (
    check_pin_rate_limit,
    clear_pin_failures,
    generate_random_pin,
    get_lan_ip,
    hash_pin,
    issue_lan_token,
    record_pin_failure,
    revoke_all_lan_tokens,
    validate_lan_token,
    verify_pin_hash,
)
from app.db import repositories as repo
from app.session.ws_hub import hub

router = APIRouter(prefix="/api", tags=["auth-and-settings"])

# Keep plaintext of current session PIN in RAM only (for desktop display/QR), never stored plaintext in SQLite
_CURRENT_PLAINTEXT_PIN: Optional[str] = None


class PinConfigRequest(BaseModel):
    enabled: bool
    pin: Optional[str] = Field(None, min_length=4, max_length=6, pattern=r"^\d{4,6}$")
    rotate: bool = False


class VerifyPinRequest(BaseModel):
    pin: str = Field(..., min_length=4, max_length=6)


class SettingsUpdateRequest(BaseModel):
    ocr_confidence_min: Optional[float] = Field(None, ge=0.5, le=0.99)
    audio_alerts_enabled: Optional[bool] = None
    incognito_default: Optional[bool] = None
    companion_read_only: Optional[bool] = None


@router.get("/auth/status")
def get_auth_status(request: Request):
    is_local = _request_is_loopback(request)
    pin_enabled = bool(repo.get_setting("lan_pin_enabled", False))

    auth_header = request.headers.get("authorization", "")
    token = auth_header[7:].strip() if auth_header.lower().startswith("bearer ") else None
    authenticated = is_local or (not pin_enabled) or validate_lan_token(token)

    lan_ip = get_lan_ip()
    lan_url = f"http://{lan_ip}:5173"
    resp = {
        "is_localhost": is_local,
        "pin_enabled": pin_enabled,
        "authenticated": authenticated,
        "lan_url": lan_url,
    }
    if is_local and pin_enabled and _CURRENT_PLAINTEXT_PIN:
        resp["current_pin"] = _CURRENT_PLAINTEXT_PIN
        resp["qr_url"] = f"{lan_url}/?pin={_CURRENT_PLAINTEXT_PIN}"
    return resp


@router.post("/auth/pin-config", dependencies=[Depends(require_localhost_only)])
def configure_lan_pin(req: PinConfigRequest):
    global _CURRENT_PLAINTEXT_PIN
    repo.set_setting("lan_pin_enabled", req.enabled)

    if not req.enabled:
        _CURRENT_PLAINTEXT_PIN = None
        revoke_all_lan_tokens()
        return {
            "pin_enabled": False,
            "lan_url": f"http://{get_lan_ip()}:5173",
            "current_pin": None,
            "qr_url": None,
        }

    existing_hash = str(repo.get_setting("lan_pin_hash", "") or "")
    if req.pin:
        chosen_pin = req.pin
        repo.set_setting("lan_pin_hash", hash_pin(chosen_pin))
        _CURRENT_PLAINTEXT_PIN = chosen_pin
        revoke_all_lan_tokens()
    elif req.rotate or not existing_hash or not _CURRENT_PLAINTEXT_PIN:
        chosen_pin = generate_random_pin()
        repo.set_setting("lan_pin_hash", hash_pin(chosen_pin))
        _CURRENT_PLAINTEXT_PIN = chosen_pin
        revoke_all_lan_tokens()

    lan_url = f"http://{get_lan_ip()}:5173"
    return {
        "pin_enabled": True,
        "lan_url": lan_url,
        "current_pin": _CURRENT_PLAINTEXT_PIN,
        "qr_url": f"{lan_url}/?pin={_CURRENT_PLAINTEXT_PIN}",
    }


@router.post("/auth/verify-pin")
def verify_lan_pin(req: VerifyPinRequest, request: Request):
    # Behind the Vite proxy the TCP peer is always loopback; the proxy appends the real peer last.
    forwarded = request.headers.get("x-forwarded-for", "")
    client_ip = (
        forwarded.split(",")[-1].strip()
        if forwarded
        else (request.client.host if request.client else "unknown")
    )
    if not check_pin_rate_limit(client_ip):
        raise HTTPException(status_code=429, detail="Too many failed PIN attempts. Wait 60 seconds and try again.")

    pin_enabled = bool(repo.get_setting("lan_pin_enabled", False))
    if not pin_enabled:
        token, ttl = issue_lan_token()
        return {"token": token, "expires_in_sec": ttl}

    stored_hash = str(repo.get_setting("lan_pin_hash", "") or "")
    if not verify_pin_hash(req.pin, stored_hash):
        record_pin_failure(client_ip)
        raise HTTPException(status_code=401, detail="Incorrect LAN PIN.")

    clear_pin_failures(client_ip)
    token, ttl = issue_lan_token()
    return {"token": token, "expires_in_sec": ttl}


@router.get("/settings", dependencies=[Depends(require_lan_auth)])
def get_settings():
    settings = repo.get_all_settings()
    settings.pop("lan_pin_hash", None)
    return settings


@router.put("/settings", dependencies=[Depends(require_localhost_only)])
async def update_settings(req: SettingsUpdateRequest):
    if req.ocr_confidence_min is not None:
        repo.set_setting("ocr_confidence_min", req.ocr_confidence_min)
        hub.vision.confidence_threshold = req.ocr_confidence_min
    if req.audio_alerts_enabled is not None:
        repo.set_setting("audio_alerts_enabled", req.audio_alerts_enabled)
    if req.incognito_default is not None:
        repo.set_setting("incognito_default", req.incognito_default)
    if req.companion_read_only is not None:
        repo.set_setting("companion_read_only", req.companion_read_only)
        hub.shoe.set_companion_read_only(req.companion_read_only)
        await hub.broadcast_state()
    return get_settings()
