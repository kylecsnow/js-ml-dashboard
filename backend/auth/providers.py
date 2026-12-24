"""OAuth 2.0 Authorization Code + PKCE provider adapters (Google and GitHub)."""

from dataclasses import dataclass
from typing import Any
from urllib.parse import urlencode

import httpx

from auth.config import ProviderCredentials

OAUTH_HTTP_TIMEOUT_SECONDS = 15.0


class OAuthProviderError(Exception):
    """Raised when an upstream OAuth provider returns an invalid response."""


@dataclass(frozen=True)
class OAuthUserProfile:
    sub: str
    email: str
    name: str
    avatar_url: str | None


@dataclass(frozen=True)
class OAuthProviderSpec:
    provider_id: str
    label: str
    authorize_url: str
    token_url: str
    scopes: tuple[str, ...]


PROVIDERS: dict[str, OAuthProviderSpec] = {
    "google": OAuthProviderSpec(
        provider_id="google",
        label="Google",
        authorize_url="https://accounts.google.com/o/oauth2/v2/auth",
        token_url="https://oauth2.googleapis.com/token",
        scopes=("openid", "email", "profile"),
    ),
    "github": OAuthProviderSpec(
        provider_id="github",
        label="GitHub",
        authorize_url="https://github.com/login/oauth/authorize",
        token_url="https://github.com/login/oauth/access_token",
        scopes=("read:user", "user:email"),
    ),
}


def build_authorize_url(
    *,
    provider_id: str,
    client_id: str,
    redirect_uri: str,
    state: str,
    code_challenge: str,
) -> str:
    spec = PROVIDERS.get(provider_id)
    if spec is None:
        raise OAuthProviderError(f"Unsupported OAuth provider: {provider_id}")

    params: dict[str, str] = {
        "client_id": client_id,
        "redirect_uri": redirect_uri,
        "response_type": "code",
        "scope": " ".join(spec.scopes),
        "state": state,
        "code_challenge": code_challenge,
        "code_challenge_method": "S256",
    }
    if provider_id == "google":
        params["prompt"] = "select_account"

    return f"{spec.authorize_url}?{urlencode(params)}"


async def _fetch_google_profile(
    client: httpx.AsyncClient,
    *,
    code: str,
    code_verifier: str,
    redirect_uri: str,
    credentials: ProviderCredentials,
) -> OAuthUserProfile:
    spec = PROVIDERS["google"]
    token_response = await client.post(
        spec.token_url,
        data={
            "grant_type": "authorization_code",
            "code": code,
            "code_verifier": code_verifier,
            "redirect_uri": redirect_uri,
            "client_id": credentials.client_id,
            "client_secret": credentials.client_secret,
        },
        headers={"Accept": "application/json"},
    )
    if token_response.status_code != 200:
        raise OAuthProviderError("Google token exchange failed.")

    token_data = token_response.json()
    access_token = token_data.get("access_token")
    if not isinstance(access_token, str) or not access_token:
        raise OAuthProviderError("Google response omitted access_token.")

    profile_response = await client.get(
        "https://openidconnect.googleapis.com/v1/userinfo",
        headers={"Authorization": f"Bearer {access_token}"},
    )
    if profile_response.status_code != 200:
        raise OAuthProviderError("Google userinfo request failed.")

    info = profile_response.json()
    email = info.get("email")
    sub = info.get("sub")
    if (
        not isinstance(email, str)
        or not email
        or info.get("email_verified") is not True
    ):
        raise OAuthProviderError("Google account does not have a verified email.")
    if not isinstance(sub, str) or not sub:
        raise OAuthProviderError("Google response omitted subject identifier.")

    name = info.get("name")
    avatar = info.get("picture")
    return OAuthUserProfile(
        sub=sub,
        email=email.strip().lower(),
        name=name if isinstance(name, str) and name.strip() else email,
        avatar_url=avatar if isinstance(avatar, str) and avatar.strip() else None,
    )


def _select_github_email(emails_payload: Any) -> str | None:
    if not isinstance(emails_payload, list):
        return None
    primary_verified: str | None = None
    fallback_verified: str | None = None
    for entry in emails_payload:
        if not isinstance(entry, dict):
            continue
        email = entry.get("email")
        if not isinstance(email, str) or not email.strip():
            continue
        if entry.get("verified") is not True:
            continue
        if entry.get("primary") is True:
            primary_verified = email.strip().lower()
            break
        if fallback_verified is None:
            fallback_verified = email.strip().lower()
    return primary_verified or fallback_verified


async def _fetch_github_profile(
    client: httpx.AsyncClient,
    *,
    code: str,
    code_verifier: str,
    redirect_uri: str,
    credentials: ProviderCredentials,
) -> OAuthUserProfile:
    spec = PROVIDERS["github"]
    token_response = await client.post(
        spec.token_url,
        data={
            "code": code,
            "code_verifier": code_verifier,
            "redirect_uri": redirect_uri,
            "client_id": credentials.client_id,
            "client_secret": credentials.client_secret,
        },
        headers={"Accept": "application/json"},
    )
    if token_response.status_code != 200:
        raise OAuthProviderError("GitHub token exchange failed.")

    token_data = token_response.json()
    access_token = token_data.get("access_token")
    if not isinstance(access_token, str) or not access_token:
        raise OAuthProviderError("GitHub response omitted access_token.")

    api_headers = {
        "Authorization": f"Bearer {access_token}",
        "Accept": "application/vnd.github+json",
    }
    user_response = await client.get("https://api.github.com/user", headers=api_headers)
    if user_response.status_code != 200:
        raise OAuthProviderError("GitHub user request failed.")
    user_info = user_response.json()

    emails_response = await client.get(
        "https://api.github.com/user/emails",
        headers=api_headers,
    )
    if emails_response.status_code != 200:
        raise OAuthProviderError("GitHub emails request failed.")
    email = _select_github_email(emails_response.json())
    if email is None:
        raise OAuthProviderError("GitHub account does not have a verified email.")

    user_id = user_info.get("id")
    if user_id is None:
        raise OAuthProviderError("GitHub response omitted user id.")

    raw_name = user_info.get("name") or user_info.get("login") or email
    avatar = user_info.get("avatar_url")
    return OAuthUserProfile(
        sub=str(user_id),
        email=email,
        name=str(raw_name),
        avatar_url=avatar if isinstance(avatar, str) and avatar.strip() else None,
    )


async def exchange_code_for_profile(
    *,
    provider_id: str,
    code: str,
    code_verifier: str,
    redirect_uri: str,
    credentials: ProviderCredentials,
    http_client: httpx.AsyncClient | None = None,
) -> OAuthUserProfile:
    if provider_id not in PROVIDERS:
        raise OAuthProviderError(f"Unsupported OAuth provider: {provider_id}")

    async def _run(client: httpx.AsyncClient) -> OAuthUserProfile:
        if provider_id == "google":
            return await _fetch_google_profile(
                client,
                code=code,
                code_verifier=code_verifier,
                redirect_uri=redirect_uri,
                credentials=credentials,
            )
        return await _fetch_github_profile(
            client,
            code=code,
            code_verifier=code_verifier,
            redirect_uri=redirect_uri,
            credentials=credentials,
        )

    try:
        if http_client is not None:
            return await _run(http_client)
        async with httpx.AsyncClient(timeout=OAUTH_HTTP_TIMEOUT_SECONDS) as client:
            return await _run(client)
    except httpx.HTTPError as exc:
        raise OAuthProviderError("Failed to contact OAuth provider.") from exc
