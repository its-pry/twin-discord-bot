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
    env_value = os.environ.get("COOLDOWN_SECONDS", "").strip()
    if env_value:
        try:
            return float(env_value)
        except ValueError:
            pass
    from settings import get_settings

    return float(get_settings().get("cooldown_seconds", 3.0))


def get_dm_only() -> bool:
    env_value = os.environ.get("DM_ONLY", "").strip().lower()
    if env_value in {"1", "true", "yes"}:
        return True
    if env_value in {"0", "false", "no"}:
        return False
    from settings import get_settings

    return bool(get_settings().get("dm_only", False))


def get_ignore_probability() -> float:
    from settings import get_settings

    return float(get_settings().get("ignore_probability", 0.035))


def get_name_trigger_probability() -> float:
    from settings import get_settings

    return float(get_settings().get("name_trigger_probability", 0.10))