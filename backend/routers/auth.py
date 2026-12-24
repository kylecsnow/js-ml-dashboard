"""Passphrase login, logout, session, and admin status endpoints."""

from typing import Any

from fastapi import APIRouter, Body, Depends, HTTPException, Request, Response, status

from auth.config import AuthSettings
from auth.dependencies import get_auth_settings, get_current_user, require_admin
from auth.policy import describe_feature_policies, evaluate_features
from auth.session import (
    AuthUser,
    SESSION_COOKIE_NAME,
    create_session_token,
    password_matches,
)

router = APIRouter()


def _is_https_request(request: Request, settings: AuthSettings) -> bool:
    if settings.cookie_secure is not None:
        return settings.cookie_secure
    forwarded_proto = (request.headers.get("x-forwarded-proto") or "").split(",")[0]
    if forwarded_proto.strip().lower() == "https":
        return True
    return request.url.scheme == "https"


def _session_payload(user: AuthUser | None, settings: AuthSettings) -> dict[str, Any]:
    return {
        "mode": "authenticated" if user is not None else "guest",
        "authenticated": user is not None,
        "is_admin": user.is_admin if user is not None else False,
        "login_configured": settings.login_configured,
        "user": user.to_public_dict() if user is not None else None,
        "features": evaluate_features(user),
    }


@router.get("/api/auth/me")
async def auth_me(
    response: Response,
    user: AuthUser | None = Depends(get_current_user),
    settings: AuthSettings = Depends(get_auth_settings),
) -> dict[str, Any]:
    response.headers["Cache-Control"] = "no-store"
    return _session_payload(user, settings)


@router.post("/api/auth/login")
async def auth_login(
    request: Request,
    response: Response,
    body: dict[str, Any] = Body(...),
    settings: AuthSettings = Depends(get_auth_settings),
) -> dict[str, Any]:
    if not settings.login_configured:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Admin sign-in is not configured.",
        )

    submitted = body.get("password")
    if not isinstance(submitted, str) or not submitted:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Password is required.",
        )
    if not password_matches(submitted, settings.admin_password):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Incorrect password.",
        )

    user = AuthUser(role="admin")
    token = create_session_token(
        user, settings.session_secret, settings.session_max_age_seconds
    )
    response.headers["Cache-Control"] = "no-store"
    response.set_cookie(
        key=SESSION_COOKIE_NAME,
        value=token,
        max_age=settings.session_max_age_seconds,
        httponly=True,
        samesite="lax",
        secure=_is_https_request(request, settings),
        path="/",
    )
    return _session_payload(user, settings)


@router.post("/api/auth/logout")
async def auth_logout(response: Response) -> dict[str, bool]:
    response.delete_cookie(key=SESSION_COOKIE_NAME, path="/")
    response.headers["Cache-Control"] = "no-store"
    return {"ok": True}


@router.get("/api/admin/status")
async def admin_status(
    response: Response,
    user: AuthUser = Depends(require_admin),
) -> dict[str, Any]:
    response.headers["Cache-Control"] = "no-store"
    return {
        "user": user.to_public_dict(),
        "policies": describe_feature_policies(),
    }
