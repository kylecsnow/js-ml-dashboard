"""Tests for admin login, sessions, and feature policies."""

import json
from pathlib import Path

from fastapi.testclient import TestClient
import pytest

from auth.config import load_auth_settings
from auth.create_admin import main as create_admin_main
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
    isolated_admin_credentials: Path,
    *,
    username: str = TEST_USERNAME,
    password: str = TEST_PASSWORD,
) -> None:
    create_account(isolated_admin_credentials, username, password)


def test_load_auth_settings_defaults() -> None:
    settings = load_auth_settings({})
    assert settings.cookie_secure is None
    assert settings.session_max_age_seconds == 60 * 60 * 24 * 7
    assert settings.credentials_path.name == "admin.json"
    assert settings.credentials_path.parent.name == "backend"
    assert settings.account_json == ""


def test_load_auth_settings_parses_values(tmp_path: Path) -> None:
    credentials = tmp_path / "custom-admin.json"
    settings = load_auth_settings(
        {
            "AUTH_CREDENTIALS_PATH": str(credentials),
            "ADMIN_ACCOUNT_JSON": '{"username":"kyle"}',
            "AUTH_COOKIE_SECURE": "true",
            "AUTH_SESSION_MAX_AGE_SECONDS": "3600",
        }
    )
    assert settings.credentials_path == credentials
    assert settings.account_json == '{"username":"kyle"}'
    assert settings.cookie_secure is True
    assert settings.session_max_age_seconds == 3600
    assert settings.load_account() is None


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


def test_create_admin_cli_writes_file_and_prints_json(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    path = tmp_path / "admin.json"
    assert (
        create_admin_main(
            [
                "--username",
                TEST_USERNAME,
                "--password",
                TEST_PASSWORD,
                "--path",
                str(path),
            ]
        )
        == 0
    )
    loaded = load_account(path)
    assert loaded is not None
    printed = capsys.readouterr().out
    assert json.loads(printed)["username"] == TEST_USERNAME
    assert (
        create_admin_main(
            ["--username", "other", "--password", TEST_PASSWORD, "--path", str(path)]
        )
        == 1
    )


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
    assert "setup_required" not in data
    assert data["user"] is None
    assert data["features"]["admin.page"] is False
    assert data["features"]["schemas.write"] is True


def test_setup_endpoint_is_removed(client: TestClient) -> None:
    response = client.post(
        "/api/auth/setup",
        json={"username": TEST_USERNAME, "password": TEST_PASSWORD},
    )
    assert response.status_code == 404


def test_login_without_account_looks_like_wrong_password(client: TestClient) -> None:
    missing = client.post(
        "/api/auth/login",
        json={"username": TEST_USERNAME, "password": TEST_PASSWORD},
    )
    assert missing.status_code == 401
    assert missing.json()["detail"] == "Incorrect username or password."


def test_login_logout_and_admin_status_flow(
    client: TestClient, isolated_admin_credentials: Path
) -> None:
    _setup_admin(isolated_admin_credentials)

    empty = client.post("/api/auth/login", json={"username": "", "password": ""})
    assert empty.status_code == 422
    wrong = client.post(
        "/api/auth/login",
        json={"username": TEST_USERNAME, "password": "wrong-password"},
    )
    assert wrong.status_code == 401
    assert client.get("/api/auth/me").json()["mode"] == "guest"

    login = client.post(
        "/api/auth/login",
        json={"username": TEST_USERNAME, "password": TEST_PASSWORD},
    )
    assert login.status_code == 200
    body = login.json()
    assert body["mode"] == "authenticated"
    assert body["is_admin"] is True
    assert body["user"]["name"] == TEST_USERNAME
    assert SESSION_COOKIE_NAME in login.cookies

    me = client.get("/api/auth/me")
    assert me.json()["is_admin"] is True

    status_resp = client.get("/api/admin/status")
    assert status_resp.status_code == 200
    assert status_resp.json()["user"]["name"] == TEST_USERNAME

    logout = client.post("/api/auth/logout")
    assert logout.status_code == 200
    assert client.get("/api/auth/me").json()["mode"] == "guest"
    assert client.get("/api/admin/status").status_code == 401


def test_login_from_admin_account_json(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    payload = {
        "username": TEST_USERNAME,
        "password_hash": hash_password(TEST_PASSWORD),
        "session_secret": TEST_SECRET,
    }
    monkeypatch.setenv("ADMIN_ACCOUNT_JSON", json.dumps(payload))

    login = client.post(
        "/api/auth/login",
        json={"username": TEST_USERNAME, "password": TEST_PASSWORD},
    )
    assert login.status_code == 200
    assert login.json()["user"]["name"] == TEST_USERNAME


def test_file_account_wins_over_admin_account_json(
    client: TestClient,
    isolated_admin_credentials: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _setup_admin(isolated_admin_credentials)
    other = {
        "username": "intruder",
        "password_hash": hash_password("other-password-ok"),
        "session_secret": TEST_SECRET,
    }
    monkeypatch.setenv("ADMIN_ACCOUNT_JSON", json.dumps(other))

    stolen = client.post(
        "/api/auth/login",
        json={"username": "intruder", "password": "other-password-ok"},
    )
    assert stolen.status_code == 401
    real = client.post(
        "/api/auth/login",
        json={"username": TEST_USERNAME, "password": TEST_PASSWORD},
    )
    assert real.status_code == 200


def test_feature_gate_enforces_admin_when_schemas_write_flagged(
    client: TestClient,
    isolated_admin_credentials: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("AUTH_ADMIN_ONLY_FEATURES", "schemas.write")
    _setup_admin(isolated_admin_credentials)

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
