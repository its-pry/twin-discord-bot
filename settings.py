import json
from copy import deepcopy
from typing import Any, Dict, Optional

from config import SETTINGS_FILE

DEFAULT_SETTINGS: Dict[str, Any] = {
    "gif_library_size": 80,
    "gif_min_uses": 2,
    "max_style_examples": 500,
    "cooldown_seconds": 3.0,
    "dm_only": False,
    "ignore_probability": 0.035,
    "name_trigger_probability": 0.10,
}

_settings_cache: Optional[Dict[str, Any]] = None


def load_settings() -> Dict[str, Any]:
    settings = deepcopy(DEFAULT_SETTINGS)
    if SETTINGS_FILE.exists():
        try:
            with SETTINGS_FILE.open("r", encoding="utf-8") as handle:
                saved = json.load(handle)
            if isinstance(saved, dict):
                settings.update(saved)
        except Exception:
            pass
    return settings


def save_settings(settings: Dict[str, Any]) -> None:
    with SETTINGS_FILE.open("w", encoding="utf-8") as handle:
        json.dump(settings, handle, indent=2, ensure_ascii=False)


def ensure_settings_file() -> Dict[str, Any]:
    global _settings_cache
    if not SETTINGS_FILE.exists():
        save_settings(DEFAULT_SETTINGS)
    _settings_cache = load_settings()
    return _settings_cache


def get_settings() -> Dict[str, Any]:
    global _settings_cache
    if _settings_cache is None:
        _settings_cache = load_settings()
    return _settings_cache


def reload_settings() -> Dict[str, Any]:
    global _settings_cache
    _settings_cache = load_settings()
    return _settings_cache