"""Runtime configuration, paths, and LAN PIN/token security helpers."""
from __future__ import annotations

import hashlib
import hmac
import json
import os
import secrets
import socket
import time
from pathlib import Path
from typing import Dict, Optional, Tuple

BACKEND_DIR = Path(__file__).resolve().parent.parent
PROJECT_ROOT = BACKEND_DIR.parent
DATA_DIR = BACKEND_DIR / "data"
DB_PATH = Path(os.environ.get("BJ_DB_PATH", str(DATA_DIR / "app.db")))
MATH_TABLES_DIR = DATA_DIR / "math_tables"
STRATEGY_TABLES_DIR = DATA_DIR / "strategy_tables"
CARD_TEMPLATES_DIR = DATA_DIR / "card_templates"

# OpenRouter AI Chatbot configuration (API key stays strictly server-side)
OPENROUTER_BASE_URL = "https://openrouter.ai/api/v1"
OPENROUTER_MODEL = "deepseek/deepseek-v4.1-flash-1214"
_PLACEHOLDER_OPENROUTER_KEYS = {"", "your_openrouter_api_key_here", "changeme", "sk-or-v1-..."}


def _read_dotenv_key(key: str) -> str:
    """Read a single KEY=VALUE entry from root .env or backend/.env without extra dependencies."""
    for env_path in (PROJECT_ROOT / ".env", BACKEND_DIR / ".env"):
        if not env_path.is_file():
            continue
        try:
            for raw_line in env_path.read_text(encoding="utf-8").splitlines():
                line = raw_line.strip()
                if not line or line.startswith("#") or "=" not in line:
                    continue
                k, v = line.split("=", 1)
                if k.strip() == key:
                    val = v.strip()
                    if len(val) >= 2 and val[0] == val[-1] and val[0] in ("'", '"'):
                        val = val[1:-1]
                    return val.strip()
        except OSError:
            continue
    return ""


def get_openrouter_api_key() -> str:
    """Return OPENROUTER_API_KEY from .env (or environment), or '' if unset/placeholder."""
    val = _read_dotenv_key("OPENROUTER_API_KEY") or os.environ.get("OPENROUTER_API_KEY", "").strip()
    if val.lower() in _PLACEHOLDER_OPENROUTER_KEYS:
        return ""
    return val

# Per-process secret used for HMAC LAN session tokens (in-memory only).
TOKEN_SIGNING_SECRET = secrets.token_bytes(32)
TOKEN_TTL_SECONDS = 12 * 3600  # 12 hours

# Optional shared secret passed by Vite dev proxy ONLY for verified loopback peers.
PROXY_LOOPBACK_SECRET = os.environ.get("BJ_PROXY_LOOPBACK_SECRET", "")
PROXY_SECRET_FILE = DATA_DIR / ".proxy_loopback_secret"

# Rate limiting for PIN verification: ip -> list of failure timestamps
_PIN_FAILURES: Dict[str, list] = {}
PIN_MAX_ATTEMPTS = 5
PIN_WINDOW_SECONDS = 60.0

# Active in-memory LAN session tokens: token -> expiry_ts
_ACTIVE_TOKENS: Dict[str, float] = {}


def ensure_data_dirs() -> None:
    """Create local data directories (never stores raw video frames)."""
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    MATH_TABLES_DIR.mkdir(parents=True, exist_ok=True)
    STRATEGY_TABLES_DIR.mkdir(parents=True, exist_ok=True)
    CARD_TEMPLATES_DIR.mkdir(parents=True, exist_ok=True)


def get_lan_ip() -> str:
    """Detect primary local LAN IPv4 address without sending external traffic."""
    try:
        sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        try:
            # Non-routable RFC5737 / LAN connect trick does not emit packets on UDP
            sock.connect(("10.255.255.255", 1))
            ip = sock.getsockname()[0]
            if ip and not ip.startswith("127."):
                return ip
        finally:
            sock.close()
    except OSError:
        pass
    return "127.0.0.1"


def hash_pin(pin: str) -> str:
    """Hash a 4-6 digit PIN with PBKDF2-HMAC-SHA256."""
    salt = secrets.token_bytes(16)
    dk = hashlib.pbkdf2_hmac("sha256", pin.encode("utf-8"), salt, 100_000)
    return f"{salt.hex()}:{dk.hex()}"


def verify_pin_hash(pin: str, stored_hash: str) -> bool:
    """Constant-time verification of a stored PBKDF2 PIN hash."""
    if not stored_hash or ":" not in stored_hash:
        return False
    salt_hex, dk_hex = stored_hash.split(":", 1)
    try:
        salt = bytes.fromhex(salt_hex)
        expected = bytes.fromhex(dk_hex)
    except ValueError:
        return False
    actual = hashlib.pbkdf2_hmac("sha256", pin.encode("utf-8"), salt, 100_000)
    return hmac.compare_digest(actual, expected)


def generate_random_pin() -> str:
    """Generate a cryptographically random 6-digit PIN."""
    return f"{secrets.randbelow(1_000_000):06d}"


def check_pin_rate_limit(client_ip: str) -> bool:
    """Return True if client_ip is allowed to attempt PIN entry."""
    now = time.time()
    attempts = [t for t in _PIN_FAILURES.get(client_ip, []) if now - t < PIN_WINDOW_SECONDS]
    _PIN_FAILURES[client_ip] = attempts
    return len(attempts) < PIN_MAX_ATTEMPTS


def record_pin_failure(client_ip: str) -> None:
    """Record a failed PIN attempt for rate limiting."""
    now = time.time()
    attempts = [t for t in _PIN_FAILURES.get(client_ip, []) if now - t < PIN_WINDOW_SECONDS]
    attempts.append(now)
    _PIN_FAILURES[client_ip] = attempts


def clear_pin_failures(client_ip: str) -> None:
    _PIN_FAILURES.pop(client_ip, None)


def issue_lan_token() -> Tuple[str, int]:
    """Issue a signed in-memory bearer token for a verified LAN companion."""
    now = int(time.time())
    exp = now + TOKEN_TTL_SECONDS
    nonce = secrets.token_hex(12)
    payload = json.dumps({"sub": "lan_companion", "exp": exp, "n": nonce}, separators=(",", ":")).encode("utf-8")
    sig = hmac.new(TOKEN_SIGNING_SECRET, payload, hashlib.sha256).hexdigest()
    token = f"{payload.hex()}.{sig}"
    _ACTIVE_TOKENS[token] = float(exp)
    return token, TOKEN_TTL_SECONDS


def validate_lan_token(token: Optional[str]) -> bool:
    """Validate an active in-memory signed LAN bearer token."""
    if not token or "." not in token:
        return False
    expiry = _ACTIVE_TOKENS.get(token)
    if expiry is None:
        return False
    if time.time() > expiry:
        _ACTIVE_TOKENS.pop(token, None)
        return False
    payload_hex, sig = token.split(".", 1)
    try:
        payload = bytes.fromhex(payload_hex)
    except ValueError:
        return False
    expected_sig = hmac.new(TOKEN_SIGNING_SECRET, payload, hashlib.sha256).hexdigest()
    return hmac.compare_digest(sig, expected_sig)


def revoke_all_lan_tokens() -> None:
    """Revoke all active LAN tokens (called when PIN is rotated or disabled)."""
    _ACTIVE_TOKENS.clear()


def get_proxy_loopback_secret() -> str:
    """Owner-only secret shared with the Vite dev proxy (env var, else a persistent 0600 file)."""
    env_secret = os.environ.get("BJ_PROXY_LOOPBACK_SECRET", "") or PROXY_LOOPBACK_SECRET
    if env_secret:
        return env_secret
    try:
        if PROXY_SECRET_FILE.exists():
            existing = PROXY_SECRET_FILE.read_text(encoding="utf-8").strip()
            if existing:
                return existing
        ensure_data_dirs()
        generated = secrets.token_hex(32)
        PROXY_SECRET_FILE.write_text(generated, encoding="utf-8")
        os.chmod(PROXY_SECRET_FILE, 0o600)
        return generated
    except OSError:
        return ""


def is_loopback_request(client_host: Optional[str], forwarded_for: Optional[str], proxy_secret: Optional[str]) -> bool:
    """Determine if a request genuinely originated from the local desktop.

    - Via the Vite proxy the TCP peer is always loopback, so it is only trusted when the proxy
      attached the loopback secret (Vite adds it only for real loopback peers and strips any
      client-supplied copy). A spoofed X-Forwarded-For can never grant loopback status.
    - Direct connections (no proxy headers) are judged by the real TCP peer address.
    """
    loopbacks = {"127.0.0.1", "::1", "localhost", "testclient"}
    host = (client_host or "").strip().lower()
    if host.startswith("::ffff:"):
        host = host[len("::ffff:"):]  # IPv4-mapped IPv6 peer (dual-stack sockets)
    if host not in loopbacks:
        return False
    if proxy_secret:
        expected = get_proxy_loopback_secret()
        return bool(expected) and hmac.compare_digest(proxy_secret, expected)
    # Proxied (X-Forwarded-For present) but without a valid secret -> treat as LAN client
    return not forwarded_for
