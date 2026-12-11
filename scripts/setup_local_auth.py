"""Create one loopback-only EventGuard account, with no source-controlled secrets."""

import argparse
import getpass
import json
import os
import secrets

from backend.app.auth import auth_directory, hash_password


def write_private(path, data):
    with os.fdopen(os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "w", encoding="utf-8") as handle:
        json.dump(data, handle, indent=2)
        handle.write("\n")


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--generate", action="store_true", help="Save a generated initial password in the local account folder.")
    parser.add_argument("--display-name", default="Barath", help="Name shown in the dashboard account card.")
    args = parser.parse_args()
    display_name = args.display_name.strip()
    if not 1 <= len(display_name) <= 64:
        parser.error("Display name must have between 1 and 64 characters.")
    directory = auth_directory()
    directory.mkdir(parents=True, exist_ok=True, mode=0o700)
    account_path = directory / "local-auth.json"
    login_path = directory / "local-login.json"
    if account_path.exists() or (args.generate and login_path.exists()):
        print("An EventGuard account or initial credential file already exists. Existing files were preserved.")
        return

    username = "operator"
    password = secrets.token_urlsafe(24) if args.generate else getpass.getpass("Choose a password for operator: ")
    if len(password) < 12 or len(password) > 256:
        parser.error("Use a password with 12 to 256 characters.")
    salt = secrets.token_bytes(16)
    write_private(account_path, {
        "username": username,
        "display_name": display_name,
        "salt": salt.hex(),
        "password_digest": hash_password(password, salt).hex(),
        "signing_key": secrets.token_hex(32),
    })
    print("Local account created for operator.")
    if args.generate:
        write_private(login_path, {"username": username, "password": password})
        print(f"Initial credentials saved locally in {login_path}.")


if __name__ == "__main__":
    main()
