"""Admin login, session cookies, and feature-gating primitives."""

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
    sanitize_next_path,
    verify_session_token,
)
from auth.store import (
    AccountExistsError,
    AdminAccount,
    InvalidCredentialsError,
    create_account,
    dump_account_json,
    hash_password,
    load_account,
    parse_account_json,
    verify_login,
    verify_password,
)

__all__ = [
    "AccessLevel",
    "AccountExistsError",
    "AdminAccount",
    "AuthSettings",
    "AuthUser",
    "FEATURE_POLICIES",
    "FeaturePolicy",
    "InvalidCredentialsError",
    "Role",
    "SESSION_COOKIE_NAME",
    "create_account",
    "create_session_token",
    "describe_feature_policies",
    "dump_account_json",
    "evaluate_features",
    "get_auth_settings",
    "get_current_user",
    "hash_password",
    "is_feature_allowed",
    "load_account",
    "load_auth_settings",
    "parse_account_json",
    "require_admin",
    "require_feature",
    "resolve_feature_policies",
    "sanitize_next_path",
    "verify_login",
    "verify_password",
    "verify_session_token",
]
