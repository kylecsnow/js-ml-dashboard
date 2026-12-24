"""FastAPI dependencies for guest, admin, and feature-gated routes."""

from collections.abc import Callable

from fastapi import Depends, HTTPException, Request, status

from auth.config import AuthSettings, load_auth_settings
from auth.policy import is_feature_allowed
from auth.session import AuthUser, SESSION_COOKIE_NAME, verify_session_token


def get_auth_settings() -> AuthSettings:
    return load_auth_settings()


def get_current_user(
    request: Request,
    settings: AuthSettings = Depends(get_auth_settings),
) -> AuthUser | None:
    """Return the signed-in admin, or None in guest mode."""
    token = request.cookies.get(SESSION_COOKIE_NAME)
    if not token or not settings.session_secret:
        return None
    return verify_session_token(token, settings.session_secret)


def require_admin(
    user: AuthUser | None = Depends(get_current_user),
) -> AuthUser:
    if user is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Authentication required.",
        )
    if not user.is_admin:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Admin access required.",
        )
    return user


def require_feature(feature: str) -> Callable[..., AuthUser | None]:
    """Enforce ``feature``'s policy from ``auth.policy.FEATURE_POLICIES``."""

    def _dependency(
        user: AuthUser | None = Depends(get_current_user),
    ) -> AuthUser | None:
        if is_feature_allowed(feature, user):
            return user
        if user is None:
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Authentication required.",
            )
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Admin access required.",
        )

    return _dependency
