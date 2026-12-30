"""On-disk admin account: hashed password plus a session signing secret."""

from dataclasses import dataclass
import hashlib
import hmac
import json
import os
from pathlib import Path
import re
import secrets

DEFAULT_CREDENTIALS_PATH = (
    Path(__file__).resolve().parent.parent / "data" / "admin.json"
)
PBKDF2_ITERATIONS = 600_000
MIN_PASSWORD_LENGTH = 8
_USERNAME_RE = re.compile(r"^[A-Za-z0-9._-]{1,64}$")


@dataclass(frozen=True)
class AdminAccount:
    username: str
    password_hash: str
    session_secret: str


class AccountExistsError(Exception):
    """Raised when setup is attempted but an admin file already exists."""


class InvalidCredentialsError(ValueError):
    """Raised when a username or password fails local validation."""


def resolve_credentials_path(raw: str | None = None) -> Path:
    if raw:
        return Path(raw)
    return DEFAULT_CREDENTIALS_PATH


def parse_account_payload(data: object) -> AdminAccount | None:
    if not isinstance(data, dict):
        return None
    username = data.get("username")
    password_hash = data.get("password_hash")
    session_secret = data.get("session_secret")
    if (
        not isinstance(username, str)
        or not isinstance(password_hash, str)
        or not isinstance(session_secret, str)
        or not username
        or not password_hash
        or not session_secret
    ):
        return None
    return AdminAccount(
        username=username,
        password_hash=password_hash,
        session_secret=session_secret,
    )


def parse_account_json(raw: str) -> AdminAccount | None:
    try:
        parsed: object = json.loads(raw)
    except ValueError:
        return None
    return parse_account_payload(parsed)


def load_account(path: Path) -> AdminAccount | None:
    try:
        raw = path.read_text(encoding="utf-8")
    except OSError:
        return None
    return parse_account_json(raw)


def dump_account_json(account: AdminAccount) -> str:
    payload = {
        "username": account.username,
        "password_hash": account.password_hash,
        "session_secret": account.session_secret,
    }
    return json.dumps(payload, indent=2, sort_keys=True) + "\n"


def hash_password(
    password: str, *, salt: bytes | None = None, iterations: int | None = None
) -> str:
    iters = PBKDF2_ITERATIONS if iterations is None else iterations
    salt_bytes = os.urandom(16) if salt is None else salt
    digest = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt_bytes, iters)
    return f"pbkdf2_sha256${iters}${salt_bytes.hex()}${digest.hex()}"


def verify_password(submitted: str, encoded: str) -> bool:
    parts = encoded.split("$")
    if len(parts) != 4 or parts[0] != "pbkdf2_sha256":
        return False
    try:
        iterations = int(parts[1])
        salt = bytes.fromhex(parts[2])
        expected = bytes.fromhex(parts[3])
    except ValueError:
        return False
    digest = hashlib.pbkdf2_hmac("sha256", submitted.encode("utf-8"), salt, iterations)
    return hmac.compare_digest(digest, expected)


def _usernames_match(submitted: str, expected: str) -> bool:
    submitted_digest = hashlib.sha256(
        submitted.strip().lower().encode("utf-8")
    ).digest()
    expected_digest = hashlib.sha256(expected.strip().lower().encode("utf-8")).digest()
    return hmac.compare_digest(submitted_digest, expected_digest)


def verify_login(username: str, password: str, account: AdminAccount) -> bool:
    user_ok = _usernames_match(username, account.username)
    pass_ok = verify_password(password, account.password_hash)
    return user_ok and pass_ok


def validate_username(username: str) -> str:
    cleaned = username.strip()
    if not _USERNAME_RE.fullmatch(cleaned):
        raise InvalidCredentialsError(
            "Username must be 1-64 letters, digits, dots, underscores, or hyphens."
        )
    return cleaned


def validate_password(password: str) -> str:
    if len(password) < MIN_PASSWORD_LENGTH:
        raise InvalidCredentialsError(
            f"Password must be at least {MIN_PASSWORD_LENGTH} characters."
        )
    if len(password) > 256:
        raise InvalidCredentialsError("Password is too long.")
    return password


def create_account(path: Path, username: str, password: str) -> AdminAccount:
    cleaned_username = validate_username(username)
    cleaned_password = validate_password(password)
    account = AdminAccount(
        username=cleaned_username,
        password_hash=hash_password(cleaned_password),
        session_secret=secrets.token_urlsafe(32),
    )
    encoded = dump_account_json(account)
    path.parent.mkdir(parents=True, exist_ok=True)
    flags = os.O_CREAT | os.O_EXCL | os.O_WRONLY
    try:
        fd = os.open(path, flags, 0o600)
    except FileExistsError as exc:
        raise AccountExistsError("Admin account already exists.") from exc
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            handle.write(encoded)
    except Exception:
        path.unlink(missing_ok=True)
        raise
    return account
