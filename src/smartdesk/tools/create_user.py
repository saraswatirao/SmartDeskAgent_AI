"""Create a local login account. Passwords are prompted, never passed on the command line."""

import argparse
from getpass import getpass

from smartdesk.auth import AccountStore
from smartdesk.config import load_settings


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--email", required=True)
    args = parser.parse_args()
    password = getpass("Password (10-16 characters): ")
    if password != getpass("Confirm password: "):
        parser.exit(1, "Passwords do not match.\n")
    try:
        store = AccountStore(load_settings(check_provider=False).auth_db_path)
        store.create_user(args.email, password)
    except ValueError as exc:
        parser.exit(1, str(exc) + "\n")
    print("Account created. You can now sign in to SmartDesk.")


if __name__ == "__main__":
    main()
