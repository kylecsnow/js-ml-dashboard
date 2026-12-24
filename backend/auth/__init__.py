"""Passphrase login, session cookies, and feature-gating primitives."""

from auth.config import AuthSettings, load_auth_settings
from auth.dependencies import (
    get_auth_settings,
    get_current_user,
    require_admin,
    require_feature,
)
from auth.policy import (
    AccessLevel,
    FEATURE_POLICIES,
    FeaturePolicy,
    describe_feature_policies,
    evaluate_features,
    is_feature_allowed,
    resolve_feature_policies,
)
from auth.session import (
    AuthUser,
    Role,
    SESSION_COOKIE_NAME,
    create_session_token,
    password_matches,
    sanitize_next_path,
    verify_session_token,
)

__all__ = [
    "AccessLevel",
    "AuthSettings",
    "AuthUser",
    "FEATURE_POLICIES",
    "FeaturePolicy",
    "Role",
    "SESSION_COOKIE_NAME",
    "create_session_token",
    "describe_feature_policies",
    "evaluate_features",
    "get_auth_settings",
    "get_current_user",
    "is_feature_allowed",
    "load_auth_settings",
    "password_matches",
    "require_admin",
    "require_feature",
    "resolve_feature_policies",
    "sanitize_next_path",
    "verify_session_token",
]
