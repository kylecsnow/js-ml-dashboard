"""OAuth login/callback/logout endpoints and admin status endpoint."""

import hmac
import logging
from typing import Any
from urllib.parse import urlencode

from fastapi import APIRouter, Depends, Query, Request, Response
from fastapi.responses import RedirectResponse

from auth.config import AuthSettings
from auth.dependencies import get_auth_settings, get_current_user, require_admin
from auth.policy import describe_feature_policies, evaluate_features
from auth.providers import (
    OAuthProviderError,
    PROVIDERS,
    build_authorize_url,
    exchange_code_for_profile,
)
from auth.session import (
    AuthUser,
    OAUTH_STATE_COOKIE_NAME,
    OAUTH_STATE_MAX_AGE_SECONDS,
    OAuthStatePayload,
    Role,
    SESSION_COOKIE_NAME,
    compute_code_challenge,
    create_oauth_state_token,
    create_session_token,
    generate_code_verifier,
    generate_oauth_state,
    sanitize_next_path,
    verify_oauth_state_token,
)

logger = logging.getLogger(__name__)

router = APIRouter()


def _is_https_request(request: Request, settings: AuthSettings) -> bool:
    if settings.cookie_secure is not None:
        return settings.cookie_secure
    if settings.redirect_base_url.startswith("https://"):
        return True
    forwarded_proto = (request.headers.get("x-forwarded-proto") or "").split(",")[0]
    if forwarded_proto.strip().lower() == "https":
        return True
    return request.url.scheme == "https"


def _resolve_base_url(request: Request, settings: AuthSettings) -> str:
    if settings.redirect_base_url:
        return settings.redirect_base_url
    proto = (
        (request.headers.get("x-forwarded-proto") or "").split(",")[0].strip()
        or request.url.scheme
        or "http"
    )
    host = (
        (request.headers.get("x-forwarded-host") or "").split(",")[0].strip()
        or (request.headers.get("host") or "").strip()
        or request.url.netloc
    )
    return f"{proto}://{host}".rstrip("/")


def _login_error_redirect(
    error_code: str, next_path: str | None = None
) -> RedirectResponse:
    params: dict[str, str] = {"error": error_code}
    safe_next = sanitize_next_path(next_path)
    if safe_next != "/":
        params["next"] = safe_next
    return RedirectResponse(url=f"/login?{urlencode(params)}", status_code=302)


@router.get("/api/auth/me")
async def auth_me(
    response: Response,
    user: AuthUser | None = Depends(get_current_user),
    settings: AuthSettings = Depends(get_auth_settings),
) -> dict[str, Any]:
    response.headers["Cache-Control"] = "no-store"
    return {
        "mode": "authenticated" if user is not None else "guest",
        "authenticated": user is not None,
        "is_admin": user.is_admin if user is not None else False,
        "user": user.to_public_dict() if user is not None else None,
        "providers": settings.configured_providers(),
        "features": evaluate_features(user),
    }


@router.get("/api/auth/login/{provider}")
async def auth_login(
    provider: str,
    request: Request,
    next_path: str | None = Query(default=None, alias="next"),
    settings: AuthSettings = Depends(get_auth_settings),
) -> RedirectResponse:
    safe_next = sanitize_next_path(next_path)
    if provider not in PROVIDERS:
        return _login_error_redirect("unknown_provider", safe_next)

    credentials = settings.provider_credentials(provider)
    if credentials is None or not settings.session_secret:
        return _login_error_redirect("provider_not_configured", safe_next)

    state = generate_oauth_state()
    code_verifier = generate_code_verifier()
    code_challenge = compute_code_challenge(code_verifier)
    redirect_uri = (
        f"{_resolve_base_url(request, settings)}/api/auth/callback/{provider}"
    )

    authorize_url = build_authorize_url(
        provider_id=provider,
        client_id=credentials.client_id,
        redirect_uri=redirect_uri,
        state=state,
        code_challenge=code_challenge,
    )
    state_token = create_oauth_state_token(
        OAuthStatePayload(
            state=state,
            provider=provider,
            code_verifier=code_verifier,
            next_path=safe_next,
        ),
        settings.session_secret,
    )

    redirect = RedirectResponse(url=authorize_url, status_code=302)
    redirect.headers["Cache-Control"] = "no-store"
    redirect.set_cookie(
        key=OAUTH_STATE_COOKIE_NAME,
        value=state_token,
        max_age=OAUTH_STATE_MAX_AGE_SECONDS,
        httponly=True,
        samesite="lax",
        secure=_is_https_request(request, settings),
        path="/api/auth",
    )
    return redirect


@router.get("/api/auth/callback/{provider}")
async def auth_callback(
    provider: str,
    request: Request,
    code: str | None = Query(default=None),
    state: str | None = Query(default=None),
    error: str | None = Query(default=None),
    settings: AuthSettings = Depends(get_auth_settings),
) -> RedirectResponse:
    def _clear_state(resp: RedirectResponse) -> RedirectResponse:
        resp.delete_cookie(key=OAUTH_STATE_COOKIE_NAME, path="/api/auth")
        resp.headers["Cache-Control"] = "no-store"
        return resp

    if error:
        return _clear_state(_login_error_redirect("access_denied"))

    credentials = settings.provider_credentials(provider)
    if credentials is None or not settings.session_secret:
        return _clear_state(_login_error_redirect("provider_not_configured"))

    raw_state_cookie = request.cookies.get(OAUTH_STATE_COOKIE_NAME)
    if not raw_state_cookie or not code or not state:
        return _clear_state(_login_error_redirect("invalid_state"))

    state_payload = verify_oauth_state_token(raw_state_cookie, settings.session_secret)
    if (
        state_payload is None
        or state_payload.provider != provider
        or not hmac.compare_digest(state_payload.state, state)
    ):
        return _clear_state(_login_error_redirect("invalid_state"))

    redirect_uri = (
        f"{_resolve_base_url(request, settings)}/api/auth/callback/{provider}"
    )
    try:
        profile = await exchange_code_for_profile(
            provider_id=provider,
            code=code,
            code_verifier=state_payload.code_verifier,
            redirect_uri=redirect_uri,
            credentials=credentials,
        )
    except OAuthProviderError as exc:
        logger.warning("OAuth callback failed for provider=%s: %s", provider, exc)
        return _clear_state(
            _login_error_redirect("provider_error", state_payload.next_path)
        )

    if not settings.is_email_allowed(profile.email):
        return _clear_state(
            _login_error_redirect("not_authorized", state_payload.next_path)
        )

    role: Role = "admin" if settings.is_admin_email(profile.email) else "user"
    user = AuthUser(
        sub=profile.sub,
        email=profile.email,
        name=profile.name,
        provider=provider,
        role=role,
        avatar_url=profile.avatar_url,
    )
    session_token = create_session_token(
        user,
        settings.session_secret,
        settings.session_max_age_seconds,
    )

    redirect = RedirectResponse(url=state_payload.next_path, status_code=302)
    redirect.set_cookie(
        key=SESSION_COOKIE_NAME,
        value=session_token,
        max_age=settings.session_max_age_seconds,
        httponly=True,
        samesite="lax",
        secure=_is_https_request(request, settings),
        path="/",
    )
    return _clear_state(redirect)


@router.post("/api/auth/logout")
async def auth_logout(response: Response) -> dict[str, bool]:
    response.delete_cookie(key=SESSION_COOKIE_NAME, path="/")
    response.headers["Cache-Control"] = "no-store"
    return {"ok": True}


@router.get("/api/admin/status")
async def admin_status(
    response: Response,
    user: AuthUser = Depends(require_admin),
    settings: AuthSettings = Depends(get_auth_settings),
) -> dict[str, Any]:
    response.headers["Cache-Control"] = "no-store"
    return {
        "user": user.to_public_dict(),
        "policies": describe_feature_policies(),
        "providers": settings.configured_providers(),
    }
