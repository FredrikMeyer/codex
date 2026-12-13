"""Enable or disable six-character sign-in for one account using local database access."""

import argparse
from getpass import getpass
from pathlib import Path

from .sqlite_storage import SqliteStorage


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("enable", "disable"))
    parser.add_argument(
        "--db",
        required=True,
        type=Path,
        help="Path to the existing application SQLite database",
    )
    args = parser.parse_args()
    if not args.db.is_file():
        parser.error("The SQLite database must already exist")
    code = getpass("Account's six-character code: ").strip().upper()
    if len(code) != 6:
        parser.error("The account code must contain six characters")
    storage = SqliteStorage(args.db)
    try:
        result = storage.admin_set_code_signin(code, enabled=args.action == "enable")
    finally:
        storage.close()
    if result == "missing":
        parser.exit(1, "Account not found.\n")
    if result == "alternatives":
        parser.exit(
            1,
            "Account needs a passkey and a tested recovery-code set with unused codes.\n",
        )
    print(
        f"Code sign-in {args.action}d for the account. Existing sessions are unchanged."
    )


if __name__ == "__main__":
    main()
