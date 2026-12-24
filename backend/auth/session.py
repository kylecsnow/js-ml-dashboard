"""Stateless HMAC-signed session and OAuth state cookie helpers."""

import base64
from dataclasses import dataclass
import hashlib
import hmac
import json
import secrets
import time
from typing import Any, Literal

SESSION_COOKIE_NAME = "ml_dashboard_session"
OAUTH_STATE_COOKIE_NAME = "ml_dashboard_oauth_state"
OAUTH_STATE_MAX_AGE_SECONDS = 600

Role = Literal["admin", "user"]


@dataclass(frozen=True)
class AuthUser:
    sub: str
    email: str
    name: str
    provider: str
    role: Role
    avatar_url: str | None = None

    @property
    def is_admin(self) -> bool:
        return self.role == "admin"

    def to_public_dict(self) -> dict[str, Any]:
        return {
            "sub": self.sub,
            "email": self.email,
            "name": self.name,
            "provider": self.provider,
            "role": self.role,
            "avatar_url": self.avatar_url,
        }


@dataclass(frozen=True)
class OAuthStatePayload:
    state: str
    provider: str
    code_verifier: str
    next_path: str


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
    token_type: str,
    secret: str,
    max_age_seconds: int,
    now: float | None = None,
) -> str:
    if not secret:
        raise ValueError("Signing secret must not be empty.")
    issued_at = int(time.time() if now is None else now)
    body = {
        **payload,
        "typ": token_type,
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


def _verify_payload(
    token: str,
    *,
    expected_type: str,
    secret: str,
    now: float | None = None,
) -> dict[str, Any] | None:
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

    if not isinstance(parsed, dict):
        return None
    if parsed.get("typ") != expected_type:
        return None

    exp = parsed.get("exp")
    current_time = time.time() if now is None else now
    if not isinstance(exp, int) or exp <= current_time:
        return None

    return parsed


def create_session_token(
    user: AuthUser,
    secret: str,
    max_age_seconds: int,
    *,
    now: float | None = None,
) -> str:
    return _sign_payload(
        {
            "sub": user.sub,
            "email": user.email,
            "name": user.name,
            "provider": user.provider,
            "role": user.role,
            "avatar_url": user.avatar_url,
        },
        token_type="session",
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
    parsed = _verify_payload(
        token,
        expected_type="session",
        secret=secret,
        now=now,
    )
    if parsed is None:
        return None

    sub = parsed.get("sub")
    email = parsed.get("email")
    name = parsed.get("name")
    provider = parsed.get("provider")
    role = parsed.get("role")
    avatar_url = parsed.get("avatar_url")

    if not (
        isinstance(sub, str)
        and isinstance(email, str)
        and isinstance(name, str)
        and isinstance(provider, str)
        and role in {"admin", "user"}
        and (avatar_url is None or isinstance(avatar_url, str))
    ):
        return None

    typed_role: Role = "admin" if role == "admin" else "user"
    return AuthUser(
        sub=sub,
        email=email,
        name=name,
        provider=provider,
        role=typed_role,
        avatar_url=avatar_url,
    )


def create_oauth_state_token(
    payload: OAuthStatePayload,
    secret: str,
    *,
    now: float | None = None,
) -> str:
    return _sign_payload(
        {
            "state": payload.state,
            "provider": payload.provider,
            "code_verifier": payload.code_verifier,
            "next_path": sanitize_next_path(payload.next_path),
        },
        token_type="oauth_state",
        secret=secret,
        max_age_seconds=OAUTH_STATE_MAX_AGE_SECONDS,
        now=now,
    )


def verify_oauth_state_token(
    token: str,
    secret: str,
    *,
    now: float | None = None,
) -> OAuthStatePayload | None:
    parsed = _verify_payload(
        token,
        expected_type="oauth_state",
        secret=secret,
        now=now,
    )
    if parsed is None:
        return None

    state = parsed.get("state")
    provider = parsed.get("provider")
    code_verifier = parsed.get("code_verifier")
    next_path = parsed.get("next_path")

    if not (
        isinstance(state, str)
        and isinstance(provider, str)
        and isinstance(code_verifier, str)
        and isinstance(next_path, str)
    ):
        return None

    return OAuthStatePayload(
        state=state,
        provider=provider,
        code_verifier=code_verifier,
        next_path=sanitize_next_path(next_path),
    )


def generate_oauth_state() -> str:
    return secrets.token_urlsafe(32)


def generate_code_verifier() -> str:
    return secrets.token_urlsafe(48)


def compute_code_challenge(code_verifier: str) -> str:
    digest = hashlib.sha256(code_verifier.encode("ascii")).digest()
    return _b64url_encode(digest)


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
