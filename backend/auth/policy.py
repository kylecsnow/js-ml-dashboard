"""Central feature access policy for guest vs admin gating.

Flip a feature's access level to ``"admin"`` here (or add its key to the
``OAUTH_ADMIN_ONLY_FEATURES`` environment variable) to lock both the backend
endpoint dependency and any matching frontend ``<AdminOnly>`` / ``<AdminPageGate>``
controls at once.
"""

from collections.abc import Mapping
from dataclasses import dataclass
import os
from typing import Literal

from auth.session import AuthUser

AccessLevel = Literal["guest", "admin"]


@dataclass(frozen=True)
class FeaturePolicy:
    key: str
    access: AccessLevel
    description: str


FEATURE_POLICIES: tuple[FeaturePolicy, ...] = (
    FeaturePolicy(
        key="admin.page",
        access="admin",
        description="Access the /admin console page and /api/admin/status endpoint.",
    ),
    FeaturePolicy(
        key="schemas.write",
        access="guest",
        description="Create, rename, and delete saved Dataset Generator schemas.",
    ),
    FeaturePolicy(
        key="chat.dataset_generator",
        access="guest",
        description="Send prompts to the Dataset Generator AI assistant.",
    ),
)


def _admin_override_keys(environ: Mapping[str, str] | None = None) -> frozenset[str]:
    env = os.environ if environ is None else environ
    raw = (env.get("OAUTH_ADMIN_ONLY_FEATURES") or "").strip()
    if not raw:
        return frozenset()
    return frozenset(item.strip() for item in raw.split(",") if item.strip())


def resolve_feature_policies(
    environ: Mapping[str, str] | None = None,
) -> dict[str, AccessLevel]:
    overrides = _admin_override_keys(environ)
    resolved: dict[str, AccessLevel] = {}
    for policy in FEATURE_POLICIES:
        resolved[policy.key] = "admin" if policy.key in overrides else policy.access
    for key in overrides:
        resolved.setdefault(key, "admin")
    return resolved


def describe_feature_policies(
    environ: Mapping[str, str] | None = None,
) -> list[dict[str, str]]:
    resolved = resolve_feature_policies(environ)
    descriptions = {policy.key: policy.description for policy in FEATURE_POLICIES}
    return [
        {
            "key": key,
            "access": access,
            "description": descriptions.get(key, "Configured via environment."),
        }
        for key, access in resolved.items()
    ]


def is_feature_allowed(
    feature: str,
    user: AuthUser | None,
    environ: Mapping[str, str] | None = None,
) -> bool:
    """Return True if the visitor/user may use ``feature``.

    Unknown feature keys fail closed (admin-only).
    """
    policies = resolve_feature_policies(environ)
    required = policies.get(feature, "admin")
    if required == "guest":
        return True
    return user is not None and user.is_admin


def evaluate_features(
    user: AuthUser | None,
    environ: Mapping[str, str] | None = None,
) -> dict[str, bool]:
    policies = resolve_feature_policies(environ)
    return {
        key: (access == "guest" or (user is not None and user.is_admin))
        for key, access in policies.items()
    }
