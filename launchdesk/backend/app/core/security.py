"""Password hashing and JWT-free signed token helpers.

Uses HMAC-signed tokens so the project has zero native dependencies
(no bcrypt/passlib build issues) while remaining tamper-proof.
In production, Supabase Auth can front the same API; the backend
verifies its own signed session tokens for the demo/portfolio flow.
"""
import base64
import hashlib
import hmac
import json
import secrets
import time

from app.core.config import settings


def hash_password(password: str) -> str:
    salt = secrets.token_hex(16)
    digest = hashlib.pbkdf2_hmac("sha256", password.encode(), salt.encode(), 200_000)
    return f"pbkdf2_sha256${salt}${digest.hex()}"


def verify_password(password: str, stored: str) -> bool:
    try:
        _algo, salt, digest_hex = stored.split("$")
    except ValueError:
        return False
    digest = hashlib.pbkdf2_hmac("sha256", password.encode(), salt.encode(), 200_000)
    return hmac.compare_digest(digest.hex(), digest_hex)


def create_token(user_id: int, role: str, expires_minutes: int | None = None) -> str:
    minutes = expires_minutes or settings.ACCESS_TOKEN_EXPIRE_MINUTES
    jti = secrets.token_hex(8)  # token id reserved for future revocation support
    payload = {"sub": str(user_id), "role": role, "exp": int(time.time()) + minutes * 60, "jti": jti}
    raw = base64.urlsafe_b64encode(json.dumps(payload).encode()).decode().rstrip("=")
    sig = hmac.new(settings.SECRET_KEY.encode(), raw.encode(), hashlib.sha256).hexdigest()
    return f"{raw}.{sig}"


def decode_token(token: str) -> dict | None:
    try:
        raw, sig = token.rsplit(".", 1)
        expected = hmac.new(settings.SECRET_KEY.encode(), raw.encode(), hashlib.sha256).hexdigest()
        if not hmac.compare_digest(sig, expected):
            return None
        padded = raw + "=" * (-len(raw) % 4)
        payload = json.loads(base64.urlsafe_b64decode(padded))
        if not isinstance(payload, dict):
            return None
        exp = payload.get("exp", 0)
        if not isinstance(exp, (int, float)) or exp < time.time():
            return None
        if not str(payload.get("sub", "")).isdigit():
            return None
        return payload
    except Exception:
        return None


def sign_payload(payload: dict, secret: str) -> str:
    """HMAC-SHA256 signature for outgoing webhook events."""
    body = json.dumps(payload, sort_keys=True, separators=(",", ":")).encode()
    return hmac.new(secret.encode(), body, hashlib.sha256).hexdigest()
