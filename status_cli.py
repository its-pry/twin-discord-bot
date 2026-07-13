import json
import os
from pathlib import Path

from archive import count_channel_exports, needs_archive_rebuild, validate_archive
from config import ARCHIVE_MANIFEST_FILE, ENV_FILE, GIF_LIBRARY_FILE, MESSAGES_DIR, PROJECT_NAME, VERSION
from env_loader import get_owner_id, load_env
from settings import get_settings

try:
    from rich.console import Console
    from rich.table import Table

    RICH_AVAILABLE = True
except ImportError:
    RICH_AVAILABLE = False


def _mask(value: str) -> str:
    if not value:
        return "missing"
    if len(value) <= 8:
        return "*" * len(value)
    return f"{value[:4]}...{value[-4:]}"


def run_status(animated: bool = True) -> None:
    load_env()
    settings = get_settings()
    rows = [
        ("Version", VERSION),
        ("Environment file", "yes" if ENV_FILE.exists() else "no"),
        ("Discord token", _mask(os.environ.get("DISCORD_TOKEN", ""))),
        ("DeepSeek key", _mask(os.environ.get("DEEPSEEK_API_KEY", ""))),
        ("Owner ID", str(get_owner_id()) if get_owner_id() else "not set"),
        ("Messages folder", "yes" if MESSAGES_DIR.is_dir() else "no"),
        ("Channel exports", str(count_channel_exports(MESSAGES_DIR))),
        ("GIF library", "yes" if GIF_LIBRARY_FILE.exists() else "no"),
        ("Archive manifest", "yes" if ARCHIVE_MANIFEST_FILE.exists() else "no"),
        ("Rebuild needed", "yes" if needs_archive_rebuild(MESSAGES_DIR) else "no"),
        ("Cooldown (sec)", str(settings.get("cooldown_seconds", 3))),
        ("DM only", "yes" if settings.get("dm_only") else "no"),
        ("Name trigger chance", f"{float(settings.get('name_trigger_probability', 0.10)) * 100:.0f}%"),
        ("GIF pool size", str(settings.get("gif_library_size", 80))),
    ]

    validation = validate_archive(MESSAGES_DIR)
    rows.append(("Archive valid", "yes" if validation.ok else "no"))
    rows.append(("Archive summary", validation.summary))

    if GIF_LIBRARY_FILE.exists():
        try:
            library = json.loads(GIF_LIBRARY_FILE.read_text(encoding="utf-8"))
            rows.append(("GIFs in library", str(len(library.get("gifs", [])))))
            rows.append(("GIF send rate", f"{library.get('stats', {}).get('send_rate', 0) * 100:.1f}%"))
        except Exception:
            rows.append(("GIFs in library", "error reading file"))

    if RICH_AVAILABLE and animated:
        console = Console()
        table = Table(title=f"{PROJECT_NAME} v{VERSION}", show_header=True, header_style="bold cyan")
        table.add_column("Setting", style="cyan")
        table.add_column("Value")
        for label, value in rows:
            table.add_row(label, value)
        console.print(table)
    else:
        print(f"{PROJECT_NAME} v{VERSION}")
        for label, value in rows:
            print(f"  {label}: {value}")