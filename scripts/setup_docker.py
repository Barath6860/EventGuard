"""Create the private Compose secret files once, without modifying Windows auth."""

import argparse
import getpass
import json
import os
from pathlib import Path
import secrets

from backend.app.passwords import hash_password


def write_new(path: Path, value: str, mode: int) -> None:
    try:
        with os.fdopen(os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, mode), "w", encoding="utf-8", newline="\n") as file:
            file.write(value + "\n")
    except FileExistsError:
        return


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--directory", type=Path,
                        default=Path(os.getenv("EVENTGUARD_DOCKER_SECRETS_DIR", ".env.docker-local")))
    parser.add_argument("--display-name", default="Barath")
    parser.add_argument("--generate", action="store_true", help="Save a generated operator password for automated demos.")
    args = parser.parse_args()

    name = args.display_name.strip()
    if not 1 <= len(name) <= 64:
        parser.error("Use a display name of 1 to 64 characters.")
    directory = args.directory
    directory.mkdir(parents=True, exist_ok=True, mode=0o700)
    login = directory / "local-login.json"
    config = directory / "local-auth.json"
    if not config.exists() and login.exists():
        parser.error("A login file already exists without its matching auth config. Restore the matching config first.")

    if not config.exists():
        password = secrets.token_urlsafe(24) if args.generate else getpass.getpass("Choose a Docker operator password: ")
        if not 12 <= len(password) <= 256:
            parser.error("Use a password of 12 to 256 characters.")
        salt = secrets.token_bytes(16)
        write_new(config, json.dumps({
            "username": "operator", "display_name": name, "salt": salt.hex(),
            "password_digest": hash_password(password, salt).hex(), "signing_key": secrets.token_hex(32),
        }, indent=2), 0o644)
        if args.generate:
            write_new(login, json.dumps({"username": "operator", "password": password}, indent=2), 0o600)

    # Compose file secrets retain the source file mode. The private parent directory protects them on the host.
    write_new(directory / "postgres-password", secrets.token_urlsafe(32), 0o644)
    write_new(directory / "proxy-token", secrets.token_hex(32), 0o644)
    write_new(directory / "lab-token", secrets.token_hex(32), 0o644)
    write_new(directory / "webhook-signing-key", secrets.token_hex(32), 0o644)
    print(f"Docker secrets are ready in {directory}. Existing files were preserved.")
    if login.is_file():
        print("The generated operator login is in local-login.json. Keep it private.")


if __name__ == "__main__":
    main()
