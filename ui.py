from __future__ import annotations

from typing import List, Optional, Tuple

import discord

from config import COMMAND_PREFIX, PROJECT_NAME, PROJECT_TAGLINE, REPO_URL, VERSION
from modes import CONV_STYLES

# Twin palette
COLOR_BRAND = 0x8B5CF6
COLOR_SUCCESS = 0x22C55E
COLOR_INFO = 0x3B82F6
COLOR_WARN = 0xF59E0B
COLOR_ERROR = 0xEF4444
COLOR_GAME = 0xEC4899
COLOR_OWNER = 0x6366F1
COLOR_MIRROR = 0x14B8A6

STYLE_EMOJI = {
    "friendly": "💬",
    "wassup": "✌️",
    "rizz": "💫",
}


def _footer() -> str:
    return f"{PROJECT_NAME} v{VERSION}"


def _cmd(name: str) -> str:
    return f"`{COMMAND_PREFIX}{name}`"


def _base_embed(
    *,
    title: str,
    description: str = "",
    color: int = COLOR_BRAND,
) -> discord.Embed:
    embed = discord.Embed(title=title, description=description, color=color)
    embed.set_footer(text=_footer())
    return embed


def embed_help(is_owner: bool) -> discord.Embed:
    embed = _base_embed(
        title=f"✦ {PROJECT_NAME}",
        description=f"*{PROJECT_TAGLINE}*\n\nQuick command reference below.",
        color=COLOR_BRAND,
    )
    embed.add_field(
        name="🧠 General",
        value="\n".join([
            f"{_cmd('help')} — command list",
            f"{_cmd('clear')} — reset your chat memory",
        ]),
        inline=False,
    )
    embed.add_field(
        name="🎮 Mini-Games",
        value="\n".join([
            f"{_cmd('games')} — all games",
            f"{_cmd('8ball')} <question>",
            f"{_cmd('pick')} a | b | c",
            f"{_cmd('guess')} start / <n> / quit",
            f"{_cmd('rizz')} — random rizz line",
        ]),
        inline=False,
    )
    if is_owner:
        styles = "\n".join(
            f"`{key}` {STYLE_EMOJI.get(key, '•')} {data['label']}"
            for key, data in CONV_STYLES.items()
        )
        embed.add_field(
            name="👑 Owner",
            value="\n".join([
                f"{_cmd('mirror')} on|off",
                f"{_cmd('start-conv')} @user [style]",
                f"{_cmd('say')} @user message",
                f"{_cmd('ignore')} / {_cmd('unignore')} @user",
                f"{_cmd('mode')} dm-only|all",
                f"{_cmd('reload')} — rebuild archive",
            ]),
            inline=False,
        )
        embed.add_field(name="🎭 Conversation styles", value=styles, inline=False)
    else:
        embed.add_field(
            name="🔒 Owner only",
            value=f"{_cmd('reload')} and remote-control commands",
            inline=False,
        )
    embed.add_field(name="🔗 Repo", value=f"[GitHub]({REPO_URL})", inline=True)
    return embed


def embed_games() -> discord.Embed:
    embed = _base_embed(
        title="🎮 Mini-Games",
        description="No AI needed — instant fun.",
        color=COLOR_GAME,
    )
    embed.add_field(
        name="🎱 Magic 8-Ball",
        value=f"{_cmd('8ball')} will it work out?",
        inline=False,
    )
    embed.add_field(
        name="🎯 Pick One",
        value=f"{_cmd('pick')} film | nap | touch grass",
        inline=False,
    )
    embed.add_field(
        name="🔢 Guess the Number",
        value="\n".join([
            f"{_cmd('guess')} start — 1 to 100, 7 tries",
            f"{_cmd('guess')} 50 — submit a guess",
            f"{_cmd('guess')} quit — give up",
        ]),
        inline=False,
    )
    embed.add_field(
        name="💫 Rizz Roulette",
        value=f"{_cmd('rizz')} — random smooth line",
        inline=False,
    )
    return embed


def embed_usage(title: str, lines: List[str]) -> discord.Embed:
    body = "\n".join(f"• {line}" for line in lines)
    return _base_embed(title=f"📎 {title}", description=body, color=COLOR_WARN)


def embed_success(title: str, description: str) -> discord.Embed:
    return _base_embed(title=f"✅ {title}", description=description, color=COLOR_SUCCESS)


def embed_error(title: str, description: str) -> discord.Embed:
    return _base_embed(title=f"⛔ {title}", description=description, color=COLOR_ERROR)


def embed_info(title: str, description: str) -> discord.Embed:
    return _base_embed(title=f"ℹ️ {title}", description=description, color=COLOR_INFO)


def embed_owner_denied() -> discord.Embed:
    return embed_error("Owner only", "This command is restricted to the bot owner.")


def embed_clear() -> discord.Embed:
    return embed_success("Memory cleared", "Your conversation context has been reset.")


def embed_reload(channels: int, examples: int) -> discord.Embed:
    embed = embed_success("Archive reloaded", "Style library and GIF pool are up to date.")
    embed.add_field(name="Channels", value=str(channels), inline=True)
    embed.add_field(name="Style lines", value=str(examples), inline=True)
    return embed


def embed_mirror(enabled: bool) -> discord.Embed:
    if enabled:
        return embed_success(
            "Mirror enabled",
            "DM conversations will be relayed to your inbox in real time.",
        )
    return embed_info("Mirror disabled", "DM mirror relay is now off.")


def embed_mode(dm_only: bool) -> discord.Embed:
    if dm_only:
        return embed_success("DM-only mode", "The bot will only reply in direct messages.")
    return embed_success("Full mode", "The bot replies in DMs and when @mentioned on servers.")


def embed_ignore(target_name: str, ignoring: bool) -> discord.Embed:
    if ignoring:
        return embed_info("User ignored", f"**{target_name}** will no longer get auto-replies.")
    return embed_success("User unignored", f"**{target_name}** can get auto-replies again.")


def embed_say_sent(target_name: str, preview: str) -> discord.Embed:
    embed = embed_success("Message sent", f"Delivered to **{target_name}**.")
    if preview:
        embed.add_field(name="Preview", value=f"> {preview[:200]}", inline=False)
    return embed


def embed_start_conv(target_name: str, style: str, opener: str) -> discord.Embed:
    emoji = STYLE_EMOJI.get(style, "💬")
    label = CONV_STYLES.get(style, {}).get("label", style.title())
    embed = embed_success(
        "Conversation started",
        f"Opened a DM with **{target_name}**.",
    )
    embed.add_field(name="Mode", value=f"{emoji} **{label}** (`{style}`)", inline=True)
    embed.add_field(name="Opener", value=f"> {opener[:900]}", inline=False)
    return embed


def embed_8ball(question: str, answer: str) -> discord.Embed:
    embed = _base_embed(title="🎱 Magic 8-Ball", color=COLOR_GAME)
    embed.add_field(name="Question", value=f"*{question}*", inline=False)
    embed.add_field(name="Answer", value=f"**{answer}**", inline=False)
    return embed


def embed_pick(options: List[str], choice: str) -> discord.Embed:
    embed = _base_embed(title="🎯 Picker", description="The universe has spoken.", color=COLOR_GAME)
    numbered = "\n".join(f"`{index}.` {option}" for index, option in enumerate(options, 1))
    embed.add_field(name="Options", value=numbered, inline=False)
    embed.add_field(name="Winner", value=f"**{choice}**", inline=False)
    return embed


def embed_rizz(line: str) -> discord.Embed:
    return _base_embed(
        title="💫 Rizz Roulette",
        description=f"*{line}*",
        color=COLOR_GAME,
    )


def embed_guess(text: str) -> discord.Embed:
    lowered = text.lower()
    if "🎉" in text or "got it" in lowered:
        color = COLOR_SUCCESS
        title = "🎉 Winner"
    elif "game over" in lowered or "out of tries" in lowered:
        color = COLOR_ERROR
        title = "💀 Game over"
    elif "start" in lowered or "1-100" in lowered:
        color = COLOR_INFO
        title = "🔢 New game"
    else:
        color = COLOR_GAME
        title = "🔢 Guess"
    return _base_embed(title=title, description=text, color=color)


def embed_mirror_transcript(
    author_name: str,
    incoming: str,
    outgoing_parts: List[str],
    gif_url: Optional[str] = None,
) -> discord.Embed:
    embed = _base_embed(title="📨 DM Mirror", color=COLOR_MIRROR)
    embed.add_field(name=f"From {author_name}", value=incoming[:1020] or "—", inline=False)
    reply = "\n".join(outgoing_parts) if outgoing_parts else "—"
    if gif_url:
        reply = f"{reply}\n[gif]({gif_url})" if reply != "—" else f"[gif]({gif_url})"
    embed.add_field(name="Twin replied", value=reply[:1020], inline=False)
    return embed