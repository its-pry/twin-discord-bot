#!/usr/bin/env python3
"""Fix .env and validate Discord bot token. Run in your terminal: python quick_discord_setup.py"""

from __future__ import annotations

import json
import os
import sys
import urllib.error
import urllib.request

from config import ENV_FILE
from env_loader import load_env

INVITE_PERMISSIONS = 68608  # View Channels + Send Messages + Read Message History


def _mask(value: str) -> str:
    if len(value) <= 8:
        return "*" * len(value)
    return f"{value[:4]}...{value[-4:]}"


def token_kind(value: str) -> str:
    if not value:
        return "empty"
    if value.startswith("sk-"):
        return "deepseek"
    if value.count(".") == 2 and len(value) > 50:
        return "discord"
    return "unknown"


def check_discord_token(token: str) -> tuple[bool, str]:
    request = urllib.request.Request(
        "https://discord.com/api/v10/users/@me",
        headers={"Authorization": f"Bot {token}"},
    )
    try:
        with urllib.request.urlopen(request, timeout=15) as response:
            payload = json.loads(response.read().decode("utf-8"))
            username = payload.get("username", "?")
            bot_id = payload.get("id", "?")
            return True, f"@{username} (id {bot_id})"
    except urllib.error.HTTPError as exc:
        if exc.code == 401:
            return False, "Invalid token (401)"
        if exc.code == 403:
            return False, "Forbidden (403) — wrong token type or bot not set up"
        return False, f"HTTP {exc.code}"
    except Exception as exc:
        return False, str(exc)


def read_env_lines() -> list[str]:
    if not ENV_FILE.exists():
        return []
    return ENV_FILE.read_text(encoding="utf-8").splitlines()


def write_env(
    discord_token: str,
    deepseek_api_key: str,
    owner_id: str = "",
    cooldown: str = "3",
    dm_only: str = "0",
) -> None:
    lines = [
        "# Twin bot credentials",
        f"DISCORD_TOKEN={discord_token}",
        f"DEEPSEEK_API_KEY={deepseek_api_key}",
        "",
        "# Your Discord user ID (owner commands: !mirror, !start-conv, etc.)",
        "# Discord -> Settings -> Advanced -> Developer Mode ON",
        "# Right-click your profile -> Copy User ID",
        f"OWNER_ID={owner_id or '0'}",
        "",
        f"COOLDOWN_SECONDS={cooldown}",
        f"DM_ONLY={dm_only}",
        "",
    ]
    ENV_FILE.write_text("\n".join(lines), encoding="utf-8")


def parse_existing_env() -> dict[str, str]:
    values: dict[str, str] = {}
    for line in read_env_lines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        values[key.strip()] = value.strip().strip('"').strip("'")
    return values


def prompt(label: str, *, secret: bool = False, default: str = "") -> str:
    suffix = f" [{_mask(default)}]" if default and secret else (f" [{default}]" if default else "")
    try:
        if secret:
            import getpass

            value = getpass.getpass(f"{label}{suffix}: ").strip()
        else:
            value = input(f"{label}{suffix}: ").strip()
    except (EOFError, KeyboardInterrupt):
        print("\nCancelled.")
        sys.exit(1)
    return value or default


def print_portal_steps() -> None:
    print(
        """
=== Create Discord bot (2 minutes) ===

1. Open: https://discord.com/developers/applications
2. "New Application" -> name it (e.g. Twin) -> Create
3. Left menu: "Bot" -> "Add Bot" -> Yes
4. "Reset Token" -> Copy token (this is DISCORD_TOKEN, NOT DeepSeek)
5. Scroll down -> Privileged Gateway Intents -> enable:
   [x] MESSAGE CONTENT INTENT   <-- required
6. Left menu: "OAuth2" -> "URL Generator"
   Scopes: [x] bot
   Bot Permissions: [x] View Channels, [x] Send Messages, [x] Read Message History
7. Copy generated URL -> open in browser -> invite bot to your test server

Application ID (for invite link) is on "General Information" page.
"""
    )


def main() -> None:
    load_env()
    existing = parse_existing_env()

    deepseek = existing.get("DEEPSEEK_API_KEY", os.environ.get("DEEPSEEK_API_KEY", "")).strip()
    discord = existing.get("DISCORD_TOKEN", os.environ.get("DISCORD_TOKEN", "")).strip()
    owner_id = existing.get("OWNER_ID", os.environ.get("OWNER_ID", "0")).strip()
    cooldown = existing.get("COOLDOWN_SECONDS", "3")
    dm_only = existing.get("DM_ONLY", "0")

    print("Twin — quick Discord setup\n")

    if discord and token_kind(discord) == "deepseek":
        print(f"[!] DISCORD_TOKEN looks like a DeepSeek key ({_mask(discord)}).")
        print("    You probably pasted the same API key into both fields.")
        discord = ""

    if deepseek:
        print(f"[ok] DeepSeek key found ({_mask(deepseek)})")
    else:
        deepseek = prompt("DeepSeek API key", secret=True)

    if discord:
        ok, detail = check_discord_token(discord)
        if ok:
            print(f"[ok] Discord token works -> {detail}")
        else:
            print(f"[!] Saved Discord token failed: {detail}")
            discord = ""

    print_portal_steps()

    if not discord:
        discord = prompt("Paste Discord BOT token", secret=True)

    ok, detail = check_discord_token(discord)
    while not ok:
        print(f"[!] Token check failed: {detail}")
        discord = prompt("Paste Discord BOT token again", secret=True)
        ok, detail = check_discord_token(discord)

    print(f"[ok] Discord bot ready: {detail}")

    if not owner_id or owner_id == "0":
        print("\nOwner ID unlocks !mirror, !start-conv, !say, etc.")
        owner_id = prompt("Your Discord user ID (or Enter to skip)", default="0")

    app_id = prompt("Application ID from Developer Portal (optional, for invite link)", default="")
    if app_id.isdigit():
        invite = (
            "https://discord.com/api/oauth2/authorize"
            f"?client_id={app_id}&permissions={INVITE_PERMISSIONS}&scope=bot"
        )
        print(f"\nInvite link:\n{invite}\n")

    write_env(discord, deepseek, owner_id=owner_id, cooldown=cooldown, dm_only=dm_only)
    print(f"[ok] Saved {ENV_FILE}")
    print("\nNext:")
    print("  python bot.py doctor --fast")
    print("  python bot.py run --fast")
    print("\nTest in DM with the bot:")
    print("  !help")
    print("  !mirror on")


if __name__ == "__main__":
    main()