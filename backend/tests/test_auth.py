"""Tests for OAuth authentication, stateless sessions, and feature policies."""

from urllib.parse import parse_qs, urlparse

from fastapi.testclient import TestClient
import httpx
import pytest

from auth.config import ProviderCredentials, load_auth_settings
from auth.policy import (
    describe_feature_policies,
    evaluate_features,
    is_feature_allowed,
)
from auth.providers import (
    OAuthProviderError,
    OAuthUserProfile,
    build_authorize_url,
    exchange_code_for_profile,
)
from auth.session import (
    AuthUser,
    OAUTH_STATE_COOKIE_NAME,
    OAuthStatePayload,
    SESSION_COOKIE_NAME,
    compute_code_challenge,
    create_oauth_state_token,
    create_session_token,
    sanitize_next_path,
    verify_oauth_state_token,
    verify_session_token,
)
import routers.auth as auth_router

TEST_SECRET = "test-session-secret-0123456789abcdef"


def _configure_google_env(
    monkeypatch: pytest.MonkeyPatch,
    *,
    admin_emails: str = "admin@example.com",
    allowed_emails: str = "",
    admin_only_features: str = "",
) -> None:
    monkeypatch.setenv("OAUTH_SESSION_SECRET", TEST_SECRET)
    monkeypatch.setenv("GOOGLE_OAUTH_CLIENT_ID", "google-client-id")
    monkeypatch.setenv("GOOGLE_OAUTH_CLIENT_SECRET", "google-client-secret")
    monkeypatch.setenv("OAUTH_ADMIN_EMAILS", admin_emails)
    if allowed_emails:
        monkeypatch.setenv("OAUTH_ALLOWED_EMAILS", allowed_emails)
    else:
        monkeypatch.delenv("OAUTH_ALLOWED_EMAILS", raising=False)
    if admin_only_features:
        monkeypatch.setenv("OAUTH_ADMIN_ONLY_FEATURES", admin_only_features)
    else:
        monkeypatch.delenv("OAUTH_ADMIN_ONLY_FEATURES", raising=False)


def test_load_auth_settings_guest_defaults() -> None:
    settings = load_auth_settings({})
    assert settings.session_secret == ""
    assert settings.configured_providers() == []
    assert settings.provider_credentials("google") is None
    assert settings.is_admin_email("anyone@example.com") is False
    assert settings.is_email_allowed("anyone@example.com") is True


def test_load_auth_settings_requires_session_secret_to_advertise_providers() -> None:
    settings = load_auth_settings(
        {
            "GOOGLE_OAUTH_CLIENT_ID": "cid",
            "GOOGLE_OAUTH_CLIENT_SECRET": "csecret",
        }
    )
    assert settings.configured_providers() == []
    assert settings.provider_credentials("google") is None


def test_load_auth_settings_parses_providers_and_allowlists() -> None:
    settings = load_auth_settings(
        {
            "OAUTH_SESSION_SECRET": TEST_SECRET,
            "OAUTH_ADMIN_EMAILS": " Admin@Example.com , second@example.com ",
            "OAUTH_ALLOWED_EMAILS": "viewer@example.com",
            "GOOGLE_OAUTH_CLIENT_ID": "gid",
            "GOOGLE_OAUTH_CLIENT_SECRET": "gsec",
            "GITHUB_OAUTH_CLIENT_ID": "ghid",
            "GITHUB_OAUTH_CLIENT_SECRET": "ghsec",
            "OAUTH_COOKIE_SECURE": "true",
            "OAUTH_SESSION_MAX_AGE_SECONDS": "3600",
        }
    )
    assert [p["id"] for p in settings.configured_providers()] == ["google", "github"]
    assert settings.is_admin_email("admin@example.com") is True
    assert settings.is_admin_email("viewer@example.com") is False
    assert settings.is_email_allowed("viewer@example.com") is True
    assert settings.is_email_allowed("admin@example.com") is True
    assert settings.is_email_allowed("stranger@example.com") is False
    assert settings.cookie_secure is True
    assert settings.session_max_age_seconds == 3600


def test_load_auth_settings_rejects_invalid_values() -> None:
    with pytest.raises(ValueError):
        load_auth_settings({"OAUTH_COOKIE_SECURE": "maybe"})
    with pytest.raises(ValueError):
        load_auth_settings({"OAUTH_SESSION_MAX_AGE_SECONDS": "0"})


def test_session_token_round_trip_and_tampering() -> None:
    user = AuthUser(
        sub="123",
        email="admin@example.com",
        name="Kyle",
        provider="google",
        role="admin",
        avatar_url="https://example.com/avatar.png",
    )
    token = create_session_token(user, TEST_SECRET, 600, now=1_000)
    assert verify_session_token(token, TEST_SECRET, now=1_200) == user
    assert verify_session_token(token, TEST_SECRET, now=1_601) is None
    assert verify_session_token(token, "wrong-secret", now=1_200) is None
    assert verify_session_token(token + "x", TEST_SECRET, now=1_200) is None

    state_token = create_oauth_state_token(
        OAuthStatePayload(
            state="abc",
            provider="google",
            code_verifier="verifier",
            next_path="/admin",
        ),
        TEST_SECRET,
        now=1_000,
    )
    # State tokens must never validate as session tokens.
    assert verify_session_token(state_token, TEST_SECRET, now=1_100) is None
    parsed_state = verify_oauth_state_token(state_token, TEST_SECRET, now=1_100)
    assert parsed_state == OAuthStatePayload(
        state="abc",
        provider="google",
        code_verifier="verifier",
        next_path="/admin",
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
    admin = AuthUser(
        sub="1",
        email="admin@example.com",
        name="Admin",
        provider="google",
        role="admin",
    )
    regular = AuthUser(
        sub="2", email="user@example.com", name="User", provider="google", role="user"
    )

    assert is_feature_allowed("admin.page", None, {}) is False
    assert is_feature_allowed("admin.page", regular, {}) is False
    assert is_feature_allowed("admin.page", admin, {}) is True

    assert is_feature_allowed("schemas.write", None, {}) is True
    assert is_feature_allowed("unknown.feature", None, {}) is False
    assert is_feature_allowed("unknown.feature", admin, {}) is True

    env = {"OAUTH_ADMIN_ONLY_FEATURES": "schemas.write,custom.flag"}
    assert is_feature_allowed("schemas.write", None, env) is False
    assert is_feature_allowed("schemas.write", admin, env) is True
    assert evaluate_features(None, env)["custom.flag"] is False
    assert any(p["key"] == "custom.flag" for p in describe_feature_policies(env))


def test_build_authorize_url_includes_pkce() -> None:
    challenge = compute_code_challenge("test-verifier")
    url = build_authorize_url(
        provider_id="google",
        client_id="cid",
        redirect_uri="http://localhost:8777/api/auth/callback/google",
        state="state123",
        code_challenge=challenge,
    )
    parsed = urlparse(url)
    params = parse_qs(parsed.query)
    assert parsed.netloc == "accounts.google.com"
    assert params["code_challenge"] == [challenge]
    assert params["code_challenge_method"] == ["S256"]
    assert params["state"] == ["state123"]


@pytest.mark.anyio
async def test_exchange_google_profile() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/token":
            return httpx.Response(200, json={"access_token": "tok-123"})
        if request.url.path == "/v1/userinfo":
            assert request.headers["Authorization"] == "Bearer tok-123"
            return httpx.Response(
                200,
                json={
                    "sub": "google-sub",
                    "email": "Admin@Example.com",
                    "email_verified": True,
                    "name": "Kyle Snow",
                    "picture": "https://img.example/a.png",
                },
            )
        return httpx.Response(404)

    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as http_client:
        profile = await exchange_code_for_profile(
            provider_id="google",
            code="code-1",
            code_verifier="ver-1",
            redirect_uri="http://localhost:8777/api/auth/callback/google",
            credentials=ProviderCredentials("cid", "csec"),
            http_client=http_client,
        )

    assert profile == OAuthUserProfile(
        sub="google-sub",
        email="admin@example.com",
        name="Kyle Snow",
        avatar_url="https://img.example/a.png",
    )


@pytest.mark.anyio
async def test_exchange_google_rejects_unverified_email() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/token":
            return httpx.Response(200, json={"access_token": "tok-123"})
        return httpx.Response(
            200,
            json={
                "sub": "google-sub",
                "email": "unverified@example.com",
                "email_verified": False,
            },
        )

    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as http_client:
        with pytest.raises(OAuthProviderError):
            await exchange_code_for_profile(
                provider_id="google",
                code="code-1",
                code_verifier="ver-1",
                redirect_uri="http://localhost:8777/api/auth/callback/google",
                credentials=ProviderCredentials("cid", "csec"),
                http_client=http_client,
            )


@pytest.mark.anyio
async def test_exchange_github_picks_primary_verified_email() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/login/oauth/access_token":
            return httpx.Response(200, json={"access_token": "gh-tok"})
        if request.url.path == "/user":
            return httpx.Response(
                200,
                json={
                    "id": 42,
                    "login": "kylecsnow",
                    "name": "Kyle",
                    "avatar_url": "https://avatars.example/42",
                },
            )
        if request.url.path == "/user/emails":
            return httpx.Response(
                200,
                json=[
                    {
                        "email": "unverified@example.com",
                        "primary": True,
                        "verified": False,
                    },
                    {
                        "email": "secondary@example.com",
                        "primary": False,
                        "verified": True,
                    },
                    {"email": "primary@example.com", "primary": True, "verified": True},
                ],
            )
        return httpx.Response(404)

    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as http_client:
        profile = await exchange_code_for_profile(
            provider_id="github",
            code="code-gh",
            code_verifier="ver-gh",
            redirect_uri="http://localhost:8777/api/auth/callback/github",
            credentials=ProviderCredentials("ghid", "ghsec"),
            http_client=http_client,
        )

    assert profile == OAuthUserProfile(
        sub="42",
        email="primary@example.com",
        name="Kyle",
        avatar_url="https://avatars.example/42",
    )


def test_auth_me_defaults_to_guest_mode(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.delenv("OAUTH_SESSION_SECRET", raising=False)
    response = client.get("/api/auth/me")
    assert response.status_code == 200
    data = response.json()
    assert data["mode"] == "guest"
    assert data["authenticated"] is False
    assert data["is_admin"] is False
    assert data["user"] is None
    assert data["providers"] == []
    assert data["features"]["admin.page"] is False
    assert data["features"]["schemas.write"] is True


def test_admin_status_rejects_guest_and_non_admin(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    _configure_google_env(monkeypatch, admin_emails="admin@example.com")

    guest_resp = client.get("/api/admin/status")
    assert guest_resp.status_code == 401

    regular_user = AuthUser(
        sub="u1",
        email="viewer@example.com",
        name="Viewer",
        provider="google",
        role="user",
    )
    user_token = create_session_token(regular_user, TEST_SECRET, 3600)
    client.cookies.set(SESSION_COOKIE_NAME, user_token)
    user_resp = client.get("/api/admin/status")
    assert user_resp.status_code == 403


def test_full_oauth_login_callback_admin_and_logout_flow(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    _configure_google_env(monkeypatch, admin_emails="admin@example.com")

    async def fake_exchange(**_: object) -> OAuthUserProfile:
        return OAuthUserProfile(
            sub="sub-1",
            email="admin@example.com",
            name="Kyle Snow",
            avatar_url=None,
        )

    monkeypatch.setattr(auth_router, "exchange_code_for_profile", fake_exchange)

    login_resp = client.get(
        "/api/auth/login/google?next=/admin",
        follow_redirects=False,
        headers={"x-forwarded-host": "localhost:8777", "x-forwarded-proto": "http"},
    )
    assert login_resp.status_code == 302
    location = urlparse(login_resp.headers["location"])
    params = parse_qs(location.query)
    assert location.netloc == "accounts.google.com"
    assert params["redirect_uri"] == ["http://localhost:8777/api/auth/callback/google"]
    state = params["state"][0]
    assert OAUTH_STATE_COOKIE_NAME in login_resp.cookies

    callback_resp = client.get(
        f"/api/auth/callback/google?code=valid-code&state={state}",
        follow_redirects=False,
    )
    assert callback_resp.status_code == 302
    assert callback_resp.headers["location"] == "/admin"
    assert SESSION_COOKIE_NAME in callback_resp.cookies

    me_resp = client.get("/api/auth/me")
    assert me_resp.status_code == 200
    me_data = me_resp.json()
    assert me_data["mode"] == "authenticated"
    assert me_data["is_admin"] is True
    assert me_data["user"]["email"] == "admin@example.com"
    assert me_data["features"]["admin.page"] is True

    status_resp = client.get("/api/admin/status")
    assert status_resp.status_code == 200
    assert status_resp.json()["user"]["role"] == "admin"

    # Removing the email from OAUTH_ADMIN_EMAILS revokes admin immediately.
    monkeypatch.setenv("OAUTH_ADMIN_EMAILS", "other@example.com")
    assert client.get("/api/admin/status").status_code == 403

    logout_resp = client.post("/api/auth/logout")
    assert logout_resp.status_code == 200
    assert client.get("/api/auth/me").json()["mode"] == "guest"


def test_callback_rejects_mismatched_state_and_disallowed_email(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    _configure_google_env(
        monkeypatch,
        admin_emails="admin@example.com",
        allowed_emails="invited@example.com",
    )

    login_resp = client.get("/api/auth/login/google", follow_redirects=False)
    state = parse_qs(urlparse(login_resp.headers["location"]).query)["state"][0]

    bad_state_resp = client.get(
        "/api/auth/callback/google?code=abc&state=wrong-state",
        follow_redirects=False,
    )
    assert bad_state_resp.status_code == 302
    assert "error=invalid_state" in bad_state_resp.headers["location"]

    # Fresh login, then provider returns an email outside allowed_emails.
    login_resp_2 = client.get("/api/auth/login/google", follow_redirects=False)
    state_2 = parse_qs(urlparse(login_resp_2.headers["location"]).query)["state"][0]

    async def fake_stranger(**_: object) -> OAuthUserProfile:
        return OAuthUserProfile(
            sub="sub-2",
            email="stranger@example.com",
            name="Stranger",
            avatar_url=None,
        )

    monkeypatch.setattr(auth_router, "exchange_code_for_profile", fake_stranger)
    denied_resp = client.get(
        f"/api/auth/callback/google?code=abc&state={state_2}",
        follow_redirects=False,
    )
    assert denied_resp.status_code == 302
    assert "error=not_authorized" in denied_resp.headers["location"]
    assert state != state_2


def test_feature_gate_enforces_admin_when_schemas_write_flagged(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    _configure_google_env(
        monkeypatch,
        admin_emails="admin@example.com",
        admin_only_features="schemas.write",
    )

    # Guest is blocked.
    guest_resp = client.post(
        "/api/schemas",
        json={"name": "gated", "config": {}},
    )
    assert guest_resp.status_code == 401

    # Non-admin user is blocked with 403.
    regular_user = AuthUser(
        sub="u2",
        email="viewer@example.com",
        name="Viewer",
        provider="google",
        role="user",
    )
    client.cookies.set(
        SESSION_COOKIE_NAME,
        create_session_token(regular_user, TEST_SECRET, 3600),
    )
    user_resp = client.post(
        "/api/schemas",
        json={"name": "gated", "config": {}},
    )
    assert user_resp.status_code == 403

    # Admin succeeds.
    admin_user = AuthUser(
        sub="a1",
        email="admin@example.com",
        name="Admin",
        provider="google",
        role="admin",
    )
    client.cookies.set(
        SESSION_COOKIE_NAME,
        create_session_token(admin_user, TEST_SECRET, 3600),
    )
    admin_resp = client.post(
        "/api/schemas",
        json={"name": "gated-by-admin", "config": {}},
    )
    assert admin_resp.status_code == 201
    created_id = admin_resp.json()["id"]
    assert client.delete(f"/api/schemas/{created_id}").status_code == 200
