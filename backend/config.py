"""Load the repository-root .env file into the process environment.

Importing this module loads `.env` if it exists. Variables already set in the
real environment are left unchanged, so Docker, Kubernetes, and App Runner
keep precedence over the file.
"""

from pathlib import Path

from dotenv import load_dotenv

ENV_FILE = Path(__file__).resolve().parent.parent / ".env"


def load_app_env() -> None:
    load_dotenv(ENV_FILE)


load_app_env()
