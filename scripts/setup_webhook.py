"""Create the native webhook key once without changing dashboard credentials."""
import secrets

from scripts.setup_docker import write_new
from source.webhook import load_key, secret_path


def main():
    path = secret_path()
    path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    write_new(path, secrets.token_hex(32), 0o600)
    load_key(path)
    print("Native webhook signing key is ready. Existing files were preserved.")


if __name__ == "__main__":
    main()
