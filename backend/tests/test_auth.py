"""Tests for admin login, sessions, and feature policies."""

from pathlib import Path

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
    sanitize_next_path,
    verify_session_token,
)
from auth.store import (
    AccountExistsError,
    InvalidCredentialsError,
    create_account,
    hash_password,
    load_account,
    verify_login,
    verify_password,
)

TEST_SECRET = "test-session-secret-0123456789abcdef"
TEST_USERNAME = "kyle"
TEST_PASSWORD = "correct-horse-battery"


def _setup_admin(
    client: TestClient,
    *,
    username: str = TEST_USERNAME,
    password: str = TEST_PASSWORD,
) -> None:
    response = client.post(
        "/api/auth/setup", json={"username": username, "password": password}
    )
    assert response.status_code == 200, response.text


def test_load_auth_settings_defaults() -> None:
    settings = load_auth_settings({})
    assert settings.cookie_secure is None
    assert settings.session_max_age_seconds == 60 * 60 * 24 * 7
    assert settings.credentials_path.name == "admin.json"


def test_load_auth_settings_parses_values(tmp_path: Path) -> None:
    credentials = tmp_path / "custom-admin.json"
    settings = load_auth_settings(
        {
            "AUTH_CREDENTIALS_PATH": str(credentials),
            "AUTH_COOKIE_SECURE": "true",
            "AUTH_SESSION_MAX_AGE_SECONDS": "3600",
        }
    )
    assert settings.credentials_path == credentials
    assert settings.cookie_secure is True
    assert settings.session_max_age_seconds == 3600
    assert settings.setup_required is True


def test_load_auth_settings_rejects_invalid_values() -> None:
    with pytest.raises(ValueError):
        load_auth_settings({"AUTH_COOKIE_SECURE": "maybe"})
    with pytest.raises(ValueError):
        load_auth_settings({"AUTH_SESSION_MAX_AGE_SECONDS": "0"})


def test_session_token_round_trip_and_tampering() -> None:
    user = AuthUser(role="admin", name=TEST_USERNAME)
    token = create_session_token(user, TEST_SECRET, 600, now=1_000)
    assert verify_session_token(token, TEST_SECRET, now=1_200) == user
    assert verify_session_token(token, TEST_SECRET, now=1_601) is None
    assert verify_session_token(token, "wrong-secret", now=1_200) is None
    assert verify_session_token(token + "x", TEST_SECRET, now=1_200) is None


def test_password_hash_round_trip_and_rejects_wrong() -> None:
    encoded = hash_password(TEST_PASSWORD, iterations=1)
    assert verify_password(TEST_PASSWORD, encoded) is True
    assert verify_password("nope", encoded) is False
    assert verify_password(TEST_PASSWORD, "not-a-hash") is False


def test_create_account_and_login_verification(tmp_path: Path) -> None:
    path = tmp_path / "admin.json"
    account = create_account(path, f" {TEST_USERNAME} ", TEST_PASSWORD)
    assert account.username == TEST_USERNAME
    loaded = load_account(path)
    assert loaded is not None
    assert verify_login(TEST_USERNAME.upper(), TEST_PASSWORD, loaded) is True
    assert verify_login("wrong", TEST_PASSWORD, loaded) is False
    assert verify_login(TEST_USERNAME, "nope", loaded) is False
    with pytest.raises(AccountExistsError):
        create_account(path, "other", TEST_PASSWORD)
    with pytest.raises(InvalidCredentialsError):
        create_account(tmp_path / "other.json", "bad user", TEST_PASSWORD)
    with pytest.raises(InvalidCredentialsError):
        create_account(tmp_path / "short.json", TEST_USERNAME, "short")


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


def test_auth_me_defaults_to_guest_mode(client: TestClient) -> None:
    response = client.get("/api/auth/me")
    assert response.status_code == 200
    data = response.json()
    assert data["mode"] == "guest"
    assert data["authenticated"] is False
    assert data["is_admin"] is False
    assert data["setup_required"] is True
    assert data["user"] is None
    assert data["features"]["admin.page"] is False
    assert data["features"]["schemas.write"] is True


def test_login_before_setup_and_wrong_credentials(client: TestClient) -> None:
    missing = client.post(
        "/api/auth/login",
        json={"username": TEST_USERNAME, "password": TEST_PASSWORD},
    )
    assert missing.status_code == 409

    _setup_admin(client)
    client.post("/api/auth/logout")

    empty = client.post("/api/auth/login", json={"username": "", "password": ""})
    assert empty.status_code == 422
    wrong = client.post(
        "/api/auth/login",
        json={"username": TEST_USERNAME, "password": "wrong-password"},
    )
    assert wrong.status_code == 401
    assert client.get("/api/auth/me").json()["mode"] == "guest"


def test_setup_login_logout_and_admin_status_flow(client: TestClient) -> None:
    setup = client.post(
        "/api/auth/setup",
        json={"username": TEST_USERNAME, "password": TEST_PASSWORD},
    )
    assert setup.status_code == 200
    body = setup.json()
    assert body["mode"] == "authenticated"
    assert body["is_admin"] is True
    assert body["setup_required"] is False
    assert body["user"]["name"] == TEST_USERNAME
    assert SESSION_COOKIE_NAME in setup.cookies

    duplicate = client.post(
        "/api/auth/setup",
        json={"username": "other", "password": TEST_PASSWORD},
    )
    assert duplicate.status_code == 409

    me = client.get("/api/auth/me")
    assert me.json()["is_admin"] is True
    assert me.json()["setup_required"] is False

    status_resp = client.get("/api/admin/status")
    assert status_resp.status_code == 200
    assert status_resp.json()["user"]["name"] == TEST_USERNAME

    logout = client.post("/api/auth/logout")
    assert logout.status_code == 200
    assert client.get("/api/auth/me").json()["mode"] == "guest"
    assert client.get("/api/admin/status").status_code == 401

    login = client.post(
        "/api/auth/login",
        json={"username": TEST_USERNAME, "password": TEST_PASSWORD},
    )
    assert login.status_code == 200
    assert login.json()["is_admin"] is True


def test_feature_gate_enforces_admin_when_schemas_write_flagged(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("AUTH_ADMIN_ONLY_FEATURES", "schemas.write")
    _setup_admin(client)
    client.post("/api/auth/logout")

    guest_resp = client.post("/api/schemas", json={"name": "gated", "config": {}})
    assert guest_resp.status_code == 401

    client.post(
        "/api/auth/login",
        json={"username": TEST_USERNAME, "password": TEST_PASSWORD},
    )
    admin_resp = client.post(
        "/api/schemas", json={"name": "gated-by-admin", "config": {}}
    )
    assert admin_resp.status_code == 201
    created_id = admin_resp.json()["id"]
    assert client.delete(f"/api/schemas/{created_id}").status_code == 200
