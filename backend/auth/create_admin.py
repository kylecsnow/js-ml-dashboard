"""Create the local admin account file.

Run from the ``backend/`` directory:

    python -m auth.create_admin --username kyle

Prints the JSON to stdout so you can paste it into AWS Secrets Manager or the
App Runner ``ADMIN_ACCOUNT_JSON`` environment variable.
"""

from argparse import ArgumentParser
from getpass import getpass
import sys

from auth.store import (
    AccountExistsError,
    InvalidCredentialsError,
    create_account,
    dump_account_json,
    resolve_credentials_path,
)


def main(argv: list[str] | None = None) -> int:
    parser = ArgumentParser(description="Create the local admin account file.")
    parser.add_argument("--username", required=True)
    parser.add_argument(
        "--password",
        help="Admin password. Omit to be prompted (recommended).",
    )
    parser.add_argument(
        "--path",
        help="Override the admin.json path. Defaults to backend/data/admin.json.",
    )
    args = parser.parse_args(argv)
    password = args.password if args.password else getpass("Password: ")
    path = resolve_credentials_path(args.path)
    try:
        account = create_account(path, args.username, password)
    except InvalidCredentialsError as exc:
        print(str(exc), file=sys.stderr)
        return 1
    except AccountExistsError:
        print(
            f"Admin account already exists at {path}. "
            "Delete that file to choose a new username and password.",
            file=sys.stderr,
        )
        return 1
    sys.stdout.write(dump_account_json(account))
    print(f"Wrote {path}", file=sys.stderr)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
