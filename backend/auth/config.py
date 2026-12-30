"""Configuration loading for OAuth and session cookies."""

from collections.abc import Mapping
from dataclasses import dataclass
import os

from config import load_app_env

load_app_env()

DEFAULT_SESSION_MAX_AGE_SECONDS = 60 * 60 * 24 * 7


@dataclass(frozen=True)
class ProviderCredentials:
    client_id: str
    client_secret: str


@dataclass(frozen=True)
class AuthSettings:
    session_secret: str
    admin_emails: frozenset[str]
    allowed_emails: frozenset[str]
    redirect_base_url: str
    session_max_age_seconds: int
    cookie_secure: bool | None
    google: ProviderCredentials | None
    github: ProviderCredentials | None

    def provider_credentials(self, provider_id: str) -> ProviderCredentials | None:
        if not self.session_secret:
            return None
        if provider_id == "google":
            return self.google
        if provider_id == "github":
            return self.github
        return None

    def configured_providers(self) -> list[dict[str, str]]:
        if not self.session_secret:
            return []
        providers: list[dict[str, str]] = []
        if self.google is not None:
            providers.append({"id": "google", "label": "Google"})
        if self.github is not None:
            providers.append({"id": "github", "label": "GitHub"})
        return providers

    def is_admin_email(self, email: str) -> bool:
        normalized = email.strip().lower()
        return bool(normalized) and normalized in self.admin_emails

    def is_email_allowed(self, email: str) -> bool:
        normalized = email.strip().lower()
        if not normalized:
            return False
        if not self.allowed_emails:
            return True
        return normalized in self.allowed_emails or normalized in self.admin_emails


def _env(environ: Mapping[str, str], key: str) -> str:
    return (environ.get(key) or "").strip()


def _parse_email_set(raw: str) -> frozenset[str]:
    if not raw:
        return frozenset()
    return frozenset(item.strip().lower() for item in raw.split(",") if item.strip())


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
        raise ValueError("OAUTH_SESSION_MAX_AGE_SECONDS must be positive.")
    return value


def _load_provider(
    environ: Mapping[str, str], client_id_key: str, client_secret_key: str
) -> ProviderCredentials | None:
    client_id = _env(environ, client_id_key)
    client_secret = _env(environ, client_secret_key)
    if client_id and client_secret:
        return ProviderCredentials(client_id=client_id, client_secret=client_secret)
    return None


def load_auth_settings(environ: Mapping[str, str] | None = None) -> AuthSettings:
    """Read OAuth configuration from environment variables."""
    env = os.environ if environ is None else environ
    return AuthSettings(
        session_secret=_env(env, "OAUTH_SESSION_SECRET"),
        admin_emails=_parse_email_set(_env(env, "OAUTH_ADMIN_EMAILS")),
        allowed_emails=_parse_email_set(_env(env, "OAUTH_ALLOWED_EMAILS")),
        redirect_base_url=_env(env, "OAUTH_REDIRECT_BASE_URL").rstrip("/"),
        session_max_age_seconds=_parse_positive_int(
            _env(env, "OAUTH_SESSION_MAX_AGE_SECONDS"),
            DEFAULT_SESSION_MAX_AGE_SECONDS,
        ),
        cookie_secure=_parse_optional_bool(_env(env, "OAUTH_COOKIE_SECURE")),
        google=_load_provider(
            env, "GOOGLE_OAUTH_CLIENT_ID", "GOOGLE_OAUTH_CLIENT_SECRET"
        ),
        github=_load_provider(
            env, "GITHUB_OAUTH_CLIENT_ID", "GITHUB_OAUTH_CLIENT_SECRET"
        ),
    )
