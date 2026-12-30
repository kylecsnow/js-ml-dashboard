"""Configuration loading for admin login and session cookies."""

from collections.abc import Mapping
from dataclasses import dataclass
import os
from pathlib import Path

from auth.store import (
    AdminAccount,
    load_account,
    resolve_credentials_path,
)
from config import load_app_env

load_app_env()

DEFAULT_SESSION_MAX_AGE_SECONDS = 60 * 60 * 24 * 7


@dataclass(frozen=True)
class AuthSettings:
    credentials_path: Path
    session_max_age_seconds: int
    cookie_secure: bool | None

    def load_account(self) -> AdminAccount | None:
        return load_account(self.credentials_path)

    @property
    def setup_required(self) -> bool:
        return not self.credentials_path.is_file()


def _env(environ: Mapping[str, str], key: str) -> str:
    return (environ.get(key) or "").strip()


def _parse_optional_bool(raw: str) -> bool | None:
    if not raw:
        return None
    lowered = raw.lower()
    if lowered in {"1", "true", "yes"}:
        return True
    if lowered in {"0", "false", "no"}:
        return False
    raise ValueError(f"Invalid boolean setting value: {raw!r}")


def _parse_positive_int(raw: str, default: int) -> int:
    if not raw:
        return default
    value = int(raw)
    if value <= 0:
        raise ValueError("AUTH_SESSION_MAX_AGE_SECONDS must be positive.")
    return value


def load_auth_settings(environ: Mapping[str, str] | None = None) -> AuthSettings:
    """Read optional cookie settings and the admin-account file path."""
    env = os.environ if environ is None else environ
    return AuthSettings(
        credentials_path=resolve_credentials_path(_env(env, "AUTH_CREDENTIALS_PATH")),
        session_max_age_seconds=_parse_positive_int(
            _env(env, "AUTH_SESSION_MAX_AGE_SECONDS"),
            DEFAULT_SESSION_MAX_AGE_SECONDS,
        ),
        cookie_secure=_parse_optional_bool(_env(env, "AUTH_COOKIE_SECURE")),
    )
