import os

from config import ENV_FILE


def load_env() -> None:
    if not ENV_FILE.exists():
        return

    for line in ENV_FILE.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        os.environ.setdefault(key.strip(), value.strip().strip('"').strip("'"))


def get_owner_id() -> int:
    raw = os.environ.get("OWNER_ID", "").strip()
    if not raw:
        return 0
    try:
        return int(raw)
    except ValueError:
        return 0


def get_cooldown_seconds() -> float:
    try:
        return float(os.environ.get("COOLDOWN_SECONDS", "3"))
    except ValueError:
        return 3.0


def get_dm_only() -> bool:
    return os.environ.get("DM_ONLY", "0").strip().lower() in {"1", "true", "yes"}