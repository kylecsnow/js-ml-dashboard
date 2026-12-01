import os
from pathlib import Path

import pytest

from config import ENV_FILE, load_app_env


def test_env_file_is_repo_root_dotenv() -> None:
    repo_root = Path(__file__).resolve().parents[2]
    assert ENV_FILE == repo_root / ".env"


def test_load_app_env_does_not_override_existing_vars(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("GROQ_API_KEY", "already-set")
    load_app_env()
    assert os.environ["GROQ_API_KEY"] == "already-set"
