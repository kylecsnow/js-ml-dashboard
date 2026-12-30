"""Shared fixtures for backend tests."""

from collections.abc import Generator
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from main import app


@pytest.fixture(autouse=True)
def isolated_admin_credentials(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """Keep tests from reading or writing the real admin account file."""
    path = tmp_path / "admin.json"
    monkeypatch.setenv("AUTH_CREDENTIALS_PATH", str(path))
    monkeypatch.setattr("auth.store.PBKDF2_ITERATIONS", 1)
    return path


@pytest.fixture
def client() -> Generator[TestClient, None, None]:
    with TestClient(app) as test_client:
        yield test_client
