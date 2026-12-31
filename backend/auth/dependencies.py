"""FastAPI dependencies for guest, admin, and feature-gated routes."""

from collections.abc import Callable

from fastapi import Depends, HTTPException, Request, status

from auth.config import AuthSettings, load_auth_settings
from auth.policy import is_feature_allowed
from auth.session import AuthUser, SESSION_COOKIE_NAME, verify_session_token
from auth.store import AdminAccount


def get_auth_settings() -> AuthSettings:
    return load_auth_settings()


def get_admin_account(
    settings: AuthSettings = Depends(get_auth_settings),
) -> AdminAccount | None:
    return settings.load_account()


def get_current_user(
    request: Request,
    account: AdminAccount | None = Depends(get_admin_account),
) -> AuthUser | None:
    """Return the signed-in admin, or None in guest mode."""
    token = request.cookies.get(SESSION_COOKIE_NAME)
    if not token or account is None:
        return None
    return verify_session_token(token, account.session_secret)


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
