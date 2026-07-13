import os
import urllib.error
import urllib.request
from dataclasses import dataclass
from typing import List

from archive import count_channel_exports, needs_archive_rebuild, validate_archive
from config import ARCHIVE_MANIFEST_FILE, DEEPSEEK_MODEL, ENV_FILE, GIF_LIBRARY_FILE, MESSAGES_DIR
from env_loader import load_env

try:
    from rich.console import Console
    from rich.table import Table

    RICH_AVAILABLE = True
except ImportError:
    RICH_AVAILABLE = False


@dataclass
class CheckResult:
    name: str
    status: str
    detail: str


def _mask_secret(value: str, visible: int = 4) -> str:
    if not value:
        return "(missing)"
    if len(value) <= visible * 2:
        return "*" * len(value)
    return f"{value[:visible]}...{value[-visible:]}"


def _check_env() -> List[CheckResult]:
    load_env()
    results = []

    if ENV_FILE.exists():
        results.append(CheckResult("Environment file", "pass", str(ENV_FILE.name)))
    else:
        results.append(CheckResult("Environment file", "fail", f"{ENV_FILE.name} not found"))

    discord_token = os.environ.get("DISCORD_TOKEN", "").strip()
    deepseek_key = os.environ.get("DEEPSEEK_API_KEY", "").strip()
    owner_id = os.environ.get("OWNER_ID", "").strip()

    if discord_token:
        results.append(CheckResult("DISCORD_TOKEN", "pass", _mask_secret(discord_token)))
    else:
        results.append(CheckResult("DISCORD_TOKEN", "fail", "Not set"))

    if deepseek_key:
        results.append(CheckResult("DEEPSEEK_API_KEY", "pass", _mask_secret(deepseek_key)))
    else:
        results.append(CheckResult("DEEPSEEK_API_KEY", "fail", "Not set"))

    if owner_id:
        results.append(CheckResult("OWNER_ID", "pass", owner_id))
    else:
        results.append(CheckResult("OWNER_ID", "warn", "Not set; owner-only commands disabled"))

    results.append(
        CheckResult(
            "Discord intents",
            "warn",
            "Enable Message Content Intent in the Discord Developer Portal",
        )
    )

    return results


def _check_discord_token(token: str) -> CheckResult:
    if not token:
        return CheckResult("Discord API", "fail", "No token to test")

    request = urllib.request.Request(
        "https://discord.com/api/v10/users/@me",
        headers={"Authorization": f"Bot {token}"},
    )
    try:
        with urllib.request.urlopen(request, timeout=10) as response:
            if response.status == 200:
                return CheckResult("Discord API", "pass", "Token is valid")
    except urllib.error.HTTPError as exc:
        return CheckResult("Discord API", "fail", f"HTTP {exc.code}")
    except Exception as exc:
        return CheckResult("Discord API", "fail", str(exc))

    return CheckResult("Discord API", "fail", "Unknown error")


def _check_deepseek(api_key: str) -> CheckResult:
    if not api_key:
        return CheckResult("DeepSeek API", "fail", "No API key to test")

    body = (
        '{"model":"' + DEEPSEEK_MODEL + '","messages":[{"role":"user","content":"ping"}],'
        '"max_tokens":5}'
    ).encode("utf-8")
    request = urllib.request.Request(
        "https://api.deepseek.com/chat/completions",
        data=body,
        headers={
            "Authorization": f"Bearer {api_key}",
            "Content-Type": "application/json",
        },
        method="POST",
    )
    try:
        with urllib.request.urlopen(request, timeout=20) as response:
            if response.status == 200:
                return CheckResult("DeepSeek API", "pass", "API key works")
    except urllib.error.HTTPError as exc:
        return CheckResult("DeepSeek API", "fail", f"HTTP {exc.code}")
    except Exception as exc:
        return CheckResult("DeepSeek API", "fail", str(exc))

    return CheckResult("DeepSeek API", "fail", "Unknown error")


def _check_archive() -> List[CheckResult]:
    results = []
    if not MESSAGES_DIR.is_dir():
        results.append(CheckResult("Messages folder", "fail", "Folder not found"))
        return results

    channels = count_channel_exports(MESSAGES_DIR)
    if channels == 0:
        results.append(CheckResult("Messages folder", "warn", "Folder exists but no channel exports"))
    else:
        results.append(CheckResult("Messages folder", "pass", f"{channels} channels"))

    validation = validate_archive(MESSAGES_DIR)
    if validation.ok:
        results.append(CheckResult("Archive format", "pass", validation.summary))
    else:
        results.append(CheckResult("Archive format", "fail", validation.summary))

    for warning in validation.warnings[:3]:
        results.append(CheckResult("Archive warning", "warn", warning))

    if GIF_LIBRARY_FILE.exists():
        rebuild = "rebuild needed" if needs_archive_rebuild(MESSAGES_DIR) else "up to date"
        results.append(CheckResult("GIF library cache", "pass", rebuild))
    else:
        results.append(CheckResult("GIF library cache", "warn", "Missing; run python bot.py scan"))

    if ARCHIVE_MANIFEST_FILE.exists():
        results.append(CheckResult("Archive manifest", "pass", "Present"))
    else:
        results.append(CheckResult("Archive manifest", "warn", "Missing; run python bot.py scan"))

    return results


def run_doctor(animated: bool = True) -> bool:
    load_env()
    checks = _check_env()
    discord_token = os.environ.get("DISCORD_TOKEN", "").strip()
    deepseek_key = os.environ.get("DEEPSEEK_API_KEY", "").strip()

    checks.append(_check_discord_token(discord_token))
    checks.append(_check_deepseek(deepseek_key))
    checks.extend(_check_archive())

    if RICH_AVAILABLE:
        console = Console()
        table = Table(title="Doctor Report", show_header=True, header_style="bold")
        table.add_column("Check", style="cyan")
        table.add_column("Status")
        table.add_column("Detail", style="dim")

        status_style = {"pass": "[green]pass[/]", "warn": "[yellow]warn[/]", "fail": "[red]fail[/]"}
        for item in checks:
            table.add_row(item.name, status_style.get(item.status, item.status), item.detail)
        console.print(table)
    else:
        print("Doctor Report")
        for item in checks:
            print(f"  [{item.status}] {item.name}: {item.detail}")

    return not any(item.status == "fail" for item in checks)