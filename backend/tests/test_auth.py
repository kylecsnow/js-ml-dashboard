"""Tests for passphrase authentication, sessions, and feature policies."""

from fastapi.testclient import TestClient
import pytest

from auth.config import load_auth_settings
from auth.policy import (
    describe_feature_policies,
    evaluate_features,
    is_feature_allowed,
)
from auth.session import (
    AuthUser,
    SESSION_COOKIE_NAME,
    create_session_token,
    password_matches,
    sanitize_next_path,
    verify_session_token,
)

TEST_SECRET = "test-session-secret-0123456789abcdef"
TEST_PASSWORD = "correct-horse-battery"


def _configure_auth(
    monkeypatch: pytest.MonkeyPatch,
    *,
    password: str = TEST_PASSWORD,
    secret: str = TEST_SECRET,
    admin_only_features: str = "",
) -> None:
    monkeypatch.setenv("ADMIN_PASSWORD", password)
    monkeypatch.setenv("AUTH_SESSION_SECRET", secret)
    if admin_only_features:
        monkeypatch.setenv("AUTH_ADMIN_ONLY_FEATURES", admin_only_features)
    else:
        monkeypatch.delenv("AUTH_ADMIN_ONLY_FEATURES", raising=False)


def test_load_auth_settings_guest_defaults() -> None:
    settings = load_auth_settings({})
    assert settings.admin_password == ""
    assert settings.session_secret == ""
    assert settings.login_configured is False
    assert settings.cookie_secure is None


def test_load_auth_settings_parses_values() -> None:
    settings = load_auth_settings(
        {
            "ADMIN_PASSWORD": " secret ",
            "AUTH_SESSION_SECRET": TEST_SECRET,
            "AUTH_COOKIE_SECURE": "true",
            "AUTH_SESSION_MAX_AGE_SECONDS": "3600",
        }
    )
    assert settings.admin_password == "secret"
    assert settings.login_configured is True
    assert settings.cookie_secure is True
    assert settings.session_max_age_seconds == 3600


def test_load_auth_settings_rejects_invalid_values() -> None:
    with pytest.raises(ValueError):
        load_auth_settings({"AUTH_COOKIE_SECURE": "maybe"})
    with pytest.raises(ValueError):
        load_auth_settings({"AUTH_SESSION_MAX_AGE_SECONDS": "0"})


def test_session_token_round_trip_and_tampering() -> None:
    user = AuthUser(role="admin")
    token = create_session_token(user, TEST_SECRET, 600, now=1_000)
    assert verify_session_token(token, TEST_SECRET, now=1_200) == user
    assert verify_session_token(token, TEST_SECRET, now=1_601) is None
    assert verify_session_token(token, "wrong-secret", now=1_200) is None
    assert verify_session_token(token + "x", TEST_SECRET, now=1_200) is None


def test_password_matches_is_constant_time_and_rejects_wrong() -> None:
    assert password_matches(TEST_PASSWORD, TEST_PASSWORD) is True
    assert password_matches("nope", TEST_PASSWORD) is False
    assert password_matches(TEST_PASSWORD, "") is False


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        (None, "/"),
        ("", "/"),
        ("/admin", "/admin"),
        ("/overview?tab=1", "/overview?tab=1"),
        ("//evil.example/phish", "/"),
        ("https://evil.example/phish", "/"),
        ("/\\evil.example", "/"),
        ("/admin\r\nSet-Cookie: bad=1", "/"),
    ],
)
def test_sanitize_next_path(raw: str | None, expected: str) -> None:
    assert sanitize_next_path(raw) == expected


def test_feature_policies_and_env_override() -> None:
    admin = AuthUser(role="admin")

    assert is_feature_allowed("admin.page", None, {}) is False
    assert is_feature_allowed("admin.page", admin, {}) is True
    assert is_feature_allowed("schemas.write", None, {}) is True
    assert is_feature_allowed("unknown.feature", None, {}) is False
    assert is_feature_allowed("unknown.feature", admin, {}) is True

    env = {"AUTH_ADMIN_ONLY_FEATURES": "schemas.write,custom.flag"}
    assert is_feature_allowed("schemas.write", None, env) is False
    assert is_feature_allowed("schemas.write", admin, env) is True
    assert evaluate_features(None, env)["custom.flag"] is False
    assert any(p["key"] == "custom.flag" for p in describe_feature_policies(env))


def test_auth_me_defaults_to_guest_mode(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.delenv("ADMIN_PASSWORD", raising=False)
    monkeypatch.delenv("AUTH_SESSION_SECRET", raising=False)
    response = client.get("/api/auth/me")
    assert response.status_code == 200
    data = response.json()
    assert data["mode"] == "guest"
    assert data["authenticated"] is False
    assert data["is_admin"] is False
    assert data["login_configured"] is False
    assert data["user"] is None
    assert data["features"]["admin.page"] is False
    assert data["features"]["schemas.write"] is True


def test_login_not_configured_and_wrong_password(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.delenv("ADMIN_PASSWORD", raising=False)
    monkeypatch.delenv("AUTH_SESSION_SECRET", raising=False)
    missing = client.post("/api/auth/login", json={"password": "anything"})
    assert missing.status_code == 503

    _configure_auth(monkeypatch)
    empty = client.post("/api/auth/login", json={"password": ""})
    assert empty.status_code == 400
    wrong = client.post("/api/auth/login", json={"password": "wrong"})
    assert wrong.status_code == 401
    assert client.get("/api/auth/me").json()["mode"] == "guest"


def test_login_logout_and_admin_status_flow(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    _configure_auth(monkeypatch)

    login = client.post("/api/auth/login", json={"password": TEST_PASSWORD})
    assert login.status_code == 200
    body = login.json()
    assert body["mode"] == "authenticated"
    assert body["is_admin"] is True
    assert SESSION_COOKIE_NAME in login.cookies

    me = client.get("/api/auth/me")
    assert me.json()["is_admin"] is True

    status_resp = client.get("/api/admin/status")
    assert status_resp.status_code == 200
    assert status_resp.json()["user"]["role"] == "admin"

    logout = client.post("/api/auth/logout")
    assert logout.status_code == 200
    assert client.get("/api/auth/me").json()["mode"] == "guest"
    assert client.get("/api/admin/status").status_code == 401


def test_feature_gate_enforces_admin_when_schemas_write_flagged(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    _configure_auth(monkeypatch, admin_only_features="schemas.write")

    guest_resp = client.post("/api/schemas", json={"name": "gated", "config": {}})
    assert guest_resp.status_code == 401

    client.post("/api/auth/login", json={"password": TEST_PASSWORD})
    admin_resp = client.post(
        "/api/schemas", json={"name": "gated-by-admin", "config": {}}
    )
    assert admin_resp.status_code == 201
    created_id = admin_resp.json()["id"]
    assert client.delete(f"/api/schemas/{created_id}").status_code == 200
