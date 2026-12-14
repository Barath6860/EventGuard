import os
from pathlib import Path


def in_cloud() -> bool:
    return os.getenv("EVENTGUARD_CLOUD_MODE") == "1"


def in_container() -> bool:
    return os.getenv("EVENTGUARD_CONTAINER_MODE") == "1"


def container_db_password() -> str:
    path = Path(os.environ["EVENTGUARD_DB_PASSWORD_FILE"])
    password = path.read_text(encoding="utf-8").strip()
    if not password:
        raise ValueError("The container database password file is empty.")
    return password
