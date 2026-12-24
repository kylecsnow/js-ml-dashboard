"""Stateless HMAC-signed admin session cookies."""

import base64
from dataclasses import dataclass
import hashlib
import hmac
import json
import time
from typing import Any, Literal

SESSION_COOKIE_NAME = "ml_dashboard_session"

Role = Literal["admin"]


@dataclass(frozen=True)
class AuthUser:
    role: Role
    name: str = "Admin"

    @property
    def is_admin(self) -> bool:
        return self.role == "admin"

    def to_public_dict(self) -> dict[str, str]:
        return {"role": self.role, "name": self.name}


def _b64url_encode(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode("ascii")


def _b64url_decode(data: str) -> bytes | None:
    padding = "=" * (-len(data) % 4)
    try:
        return base64.urlsafe_b64decode((data + padding).encode("ascii"))
    except (ValueError, UnicodeEncodeError):
        return None


def _sign_payload(
    payload: dict[str, Any],
    *,
    secret: str,
    max_age_seconds: int,
    now: float | None = None,
) -> str:
    if not secret:
        raise ValueError("Signing secret must not be empty.")
    issued_at = int(time.time() if now is None else now)
    body = {
        **payload,
        "typ": "session",
        "iat": issued_at,
        "exp": issued_at + max_age_seconds,
    }
    encoded_body = _b64url_encode(
        json.dumps(body, separators=(",", ":"), sort_keys=True).encode("utf-8")
    )
    signature = hmac.new(
        secret.encode("utf-8"),
        encoded_body.encode("ascii"),
        hashlib.sha256,
    ).digest()
    return f"{encoded_body}.{_b64url_encode(signature)}"


def create_session_token(
    user: AuthUser,
    secret: str,
    max_age_seconds: int,
    *,
    now: float | None = None,
) -> str:
    return _sign_payload(
        {"role": user.role, "name": user.name},
        secret=secret,
        max_age_seconds=max_age_seconds,
        now=now,
    )


def verify_session_token(
    token: str,
    secret: str,
    *,
    now: float | None = None,
) -> AuthUser | None:
    if not token or not secret or "." not in token:
        return None
    parts = token.split(".")
    if len(parts) != 2:
        return None

    encoded_body, encoded_sig = parts
    expected_sig = _b64url_encode(
        hmac.new(
            secret.encode("utf-8"),
            encoded_body.encode("ascii"),
            hashlib.sha256,
        ).digest()
    )
    if not hmac.compare_digest(encoded_sig, expected_sig):
        return None

    raw_body = _b64url_decode(encoded_body)
    if raw_body is None:
        return None

    try:
        parsed = json.loads(raw_body.decode("utf-8"))
    except (ValueError, UnicodeDecodeError):
        return None

    if not isinstance(parsed, dict) or parsed.get("typ") != "session":
        return None

    exp = parsed.get("exp")
    current_time = time.time() if now is None else now
    if not isinstance(exp, int) or exp <= current_time:
        return None

    role = parsed.get("role")
    name = parsed.get("name")
    if role != "admin" or not isinstance(name, str) or not name:
        return None
    return AuthUser(role="admin", name=name)


def password_matches(submitted: str, expected: str) -> bool:
    """Constant-time compare after hashing so length does not leak."""
    if not expected:
        return False
    submitted_digest = hashlib.sha256(submitted.encode("utf-8")).digest()
    expected_digest = hashlib.sha256(expected.encode("utf-8")).digest()
    return hmac.compare_digest(submitted_digest, expected_digest)


def sanitize_next_path(raw: str | None) -> str:
    """Allow only relative internal redirect targets."""
    if not raw:
        return "/"
    candidate = raw.strip()
    if not candidate.startswith("/") or candidate.startswith("//"):
        return "/"
    if "\\" in candidate or any(ord(ch) < 32 for ch in candidate):
        return "/"
    return candidate
