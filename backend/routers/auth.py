"""Admin setup, login, logout, session, and status endpoints."""

from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Request, Response, status
from pydantic import BaseModel, Field

from auth.config import AuthSettings
from auth.dependencies import get_auth_settings, get_current_user, require_admin
from auth.policy import describe_feature_policies, evaluate_features
from auth.session import (
    AuthUser,
    SESSION_COOKIE_NAME,
    create_session_token,
)
from auth.store import (
    AccountExistsError,
    InvalidCredentialsError,
    create_account,
    verify_login,
)

router = APIRouter()


class AuthCredentials(BaseModel):
    username: str = Field(min_length=1, max_length=64)
    password: str = Field(min_length=1, max_length=256)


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
        "setup_required": settings.setup_required,
        "user": user.to_public_dict() if user is not None else None,
        "features": evaluate_features(user),
    }


def _set_session_cookie(
    request: Request,
    response: Response,
    user: AuthUser,
    settings: AuthSettings,
    secret: str,
) -> None:
    token = create_session_token(user, secret, settings.session_max_age_seconds)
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


@router.get("/api/auth/me")
async def auth_me(
    response: Response,
    user: AuthUser | None = Depends(get_current_user),
    settings: AuthSettings = Depends(get_auth_settings),
) -> dict[str, Any]:
    response.headers["Cache-Control"] = "no-store"
    return _session_payload(user, settings)


@router.post("/api/auth/setup")
async def auth_setup(
    request: Request,
    response: Response,
    body: AuthCredentials,
    settings: AuthSettings = Depends(get_auth_settings),
) -> dict[str, Any]:
    if not settings.setup_required:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Admin account already exists.",
        )
    try:
        account = create_account(
            settings.credentials_path, body.username, body.password
        )
    except InvalidCredentialsError as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(exc),
        ) from exc
    except AccountExistsError as exc:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Admin account already exists.",
        ) from exc

    user = AuthUser(role="admin", name=account.username)
    _set_session_cookie(request, response, user, settings, account.session_secret)
    return _session_payload(user, settings)


@router.post("/api/auth/login")
async def auth_login(
    request: Request,
    response: Response,
    body: AuthCredentials,
    settings: AuthSettings = Depends(get_auth_settings),
) -> dict[str, Any]:
    account = settings.load_account()
    if account is None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Create an admin account first.",
        )
    if not verify_login(body.username, body.password, account):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Incorrect username or password.",
        )

    user = AuthUser(role="admin", name=account.username)
    _set_session_cookie(request, response, user, settings, account.session_secret)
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
