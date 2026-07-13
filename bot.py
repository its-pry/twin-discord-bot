import argparse
import asyncio
import logging
import random
import re
import signal
import time
from collections import deque
from typing import Dict, List, Optional, Tuple

import discord
from openai import OpenAI

from archive import build_archive, load_gif_library, load_style_examples_from_archive
from config import (
    API_MAX_RETRIES,
    API_RETRY_BASE_DELAY,
    BASE_DELAY_PER_CHAR,
    COMMAND_PREFIX,
    CONTEXT_FILE,
    DEEPSEEK_MODEL,
    GIF_AFTER_TEXT_PROBABILITY,
    GIF_BASE_PROBABILITY,
    GIF_KEYWORD_BOOST,
    GIF_MAX_PROBABILITY,
    GIF_ONLY_MAX_USER_WORDS,
    MAX_CONTEXT_LENGTH,
    MAX_RESPONSE_SENTENCES,
    MAX_TOKENS,
    MESSAGES_DIR,
    MIN_DELAY,
    MIN_TYPING_DURATION,
    SAY_READ_DELAY_MAX,
    SAY_READ_DELAY_MIN,
    SENTENCE_MESSAGE_DELAY_MAX,
    SENTENCE_MESSAGE_DELAY_MIN,
    TEMPERATURE,
    CONTEXT_TIMEOUT,
    VERSION,
    PROJECT_NAME,
)
from doctor import run_doctor
from games import (
    eight_ball,
    handle_guess_command,
    pick_option,
    random_rizz_line,
)
from modes import (
    conv_style_fallback,
    conv_style_prompt,
    DEFAULT_CONV_STYLE,
    extract_conv_style,
)
from ui import (
    embed_8ball,
    embed_clear,
    embed_error,
    embed_games,
    embed_guess,
    embed_help,
    embed_ignore,
    embed_mirror,
    embed_mirror_transcript,
    embed_mode,
    embed_owner_denied,
    embed_pick,
    embed_reload,
    embed_rizz,
    embed_say_sent,
    embed_start_conv,
    embed_usage,
)
from env_loader import (
    get_cooldown_seconds,
    get_dm_only,
    get_ignore_probability,
    get_name_trigger_probability,
    get_owner_id,
    load_env,
)
from logging_setup import setup_logging
from settings import ensure_settings_file, reload_settings, save_settings
from setup_cli import ensure_ready, ensure_messages_folder, run_archive_scan, run_setup, show_banner
from status_cli import run_status

logger = logging.getLogger(__name__)


# ---------------------------------------------------------------------------
# Per-user conversation memory
# ---------------------------------------------------------------------------

class UserContext:
    def __init__(self, maxlen: int = MAX_CONTEXT_LENGTH):
        self.history = deque(maxlen=maxlen)
        self.last_interaction = time.monotonic()

    def add_message(self, role: str, content: str):
        self.history.append({"role": role, "content": content})
        self.last_interaction = time.monotonic()

    def get_context(self) -> List[Dict]:
        return list(self.history)

    def is_old(self) -> bool:
        return time.monotonic() - self.last_interaction > CONTEXT_TIMEOUT

    def clear(self):
        self.history.clear()


user_contexts: Dict[int, UserContext] = {}
last_save_time = time.monotonic()
last_reply_at: Dict[int, float] = {}
ignored_user_ids: set[int] = set()


def save_contexts():
    global last_save_time
    try:
        import json

        data = {str(uid): list(ctx.history) for uid, ctx in user_contexts.items()}
        with CONTEXT_FILE.open("w", encoding="utf-8") as handle:
            json.dump(data, handle, indent=2, ensure_ascii=False)
        last_save_time = time.monotonic()
        logger.info(f"Saved contexts for {len(user_contexts)} users")
    except Exception as exc:
        logger.error(f"Context save error: {exc}")


def load_contexts():
    if not CONTEXT_FILE.exists():
        return
    try:
        import json

        with CONTEXT_FILE.open("r", encoding="utf-8") as handle:
            data = json.load(handle)
        for uid_str, hist in data.items():
            ctx = UserContext()
            for msg in hist[-MAX_CONTEXT_LENGTH:]:
                ctx.history.append(msg)
            user_contexts[int(uid_str)] = ctx
        logger.info(f"Loaded {len(user_contexts)} user contexts")
    except Exception as exc:
        logger.error(f"Context load error: {exc}")


def get_user_context(user_id: int) -> UserContext:
    if user_id not in user_contexts:
        user_contexts[user_id] = UserContext()
    return user_contexts[user_id]


def is_on_cooldown(user_id: int) -> bool:
    last = last_reply_at.get(user_id)
    if last is None:
        return False
    return time.monotonic() - last < get_cooldown_seconds()


def mark_replied(user_id: int) -> None:
    last_reply_at[user_id] = time.monotonic()


def is_owner(author_id: int, owner_id: int) -> bool:
    return owner_id != 0 and author_id == owner_id


def bot_display_names(client_user: discord.ClientUser) -> List[str]:
    names: List[str] = []
    if client_user.name:
        names.append(client_user.name)
    display = getattr(client_user, "display_name", None) or getattr(client_user, "global_name", None)
    if display:
        names.append(display)
    return [name.lower() for name in names if name]


def content_calls_bot_name(content: str, client_user: discord.ClientUser) -> bool:
    lower = content.lower()
    for name in bot_display_names(client_user):
        if re.search(rf"\b{re.escape(name)}\b", lower):
            return True
    return False


def strip_bot_mention(content: str, client_user: discord.ClientUser) -> str:
    cleaned = content.replace(client_user.mention, "").strip()
    for name in bot_display_names(client_user):
        cleaned = re.sub(rf"(?i)\b{re.escape(name)}\b", "", cleaned).strip()
    return cleaned


def log_exchange(author_label: str, incoming: str, outgoing_parts: List[str], gif_url: Optional[str] = None) -> None:
    logger.info(f"IN  | {author_label}: {incoming}")
    for part in outgoing_parts:
        logger.info(f"OUT | Twin -> {author_label}: {part}")
    if gif_url:
        logger.info(f"OUT | Twin -> {author_label}: [gif] {gif_url}")


async def mirror_dm_to_owner(
    client: discord.Client,
    owner_id: int,
    mirror_enabled: bool,
    author: discord.User,
    incoming: str,
    outgoing_parts: List[str],
    gif_url: Optional[str] = None,
) -> None:
    if not mirror_enabled or not owner_id:
        return
    if author.id == owner_id:
        return

    try:
        owner = await client.fetch_user(owner_id)
        owner_dm = await owner.create_dm()
    except Exception as exc:
        logger.error(f"Mirror fetch error: {exc}")
        return

    try:
        await owner_dm.send(
            embed=embed_mirror_transcript(
                author.display_name,
                incoming,
                outgoing_parts,
                gif_url,
            )
        )
    except Exception as exc:
        logger.error(f"Mirror send error: {exc}")


async def resolve_target_user(
    client: discord.Client,
    message: discord.Message,
    args: List[str],
) -> Optional[discord.User]:
    if message.mentions:
        return message.mentions[0]
    if args and args[0].isdigit():
        try:
            return await client.fetch_user(int(args[0]))
        except (discord.NotFound, discord.HTTPException):
            return None
    return None


def extract_say_text(content: str, target: discord.User) -> str:
    text = content
    text = text.replace(f"{COMMAND_PREFIX}say", "", 1).strip()
    text = text.replace(target.mention, "", 1).strip()
    if str(target.id) in text.split():
        text = text.replace(str(target.id), "", 1).strip()
    return text


# ---------------------------------------------------------------------------
# GIF reply selection
# ---------------------------------------------------------------------------

def _message_words(*texts: str) -> set[str]:
    combined = " ".join(texts).lower()
    return set(re.findall(r"[a-z]{3,}", combined))


def pick_gif(user_message: str, ai_response: str, library: Dict) -> Optional[str]:
    gifs = library.get("gifs", [])
    if not gifs:
        return None

    words = _message_words(user_message, ai_response)
    scored: List[tuple[float, str]] = []

    for gif in gifs:
        tags = set(gif.get("tags", []))
        overlap = len(words & tags)
        score = float(gif["count"])
        if overlap:
            score += overlap * 15
        scored.append((score, gif["url"]))

    max_overlap = max((len(words & set(gif.get("tags", []))) for gif in gifs), default=0)
    probability = min(GIF_MAX_PROBABILITY, GIF_BASE_PROBABILITY + max_overlap * GIF_KEYWORD_BOOST)

    if random.random() > probability:
        return None

    total = sum(score for score, _ in scored)
    roll = random.uniform(0, total)
    upto = 0.0
    for score, url in scored:
        upto += score
        if roll <= upto:
            return url
    return scored[-1][1]


# ---------------------------------------------------------------------------
# Response formatting
# ---------------------------------------------------------------------------

def split_response_sentences(text: str) -> List[str]:
    text = text.strip()
    if not text:
        return ["Got it."]

    lines = [re.sub(r"^\d+\)\s*", "", line.strip()) for line in text.splitlines()]
    lines = [line for line in lines if line]

    if len(lines) > 1:
        return lines[:MAX_RESPONSE_SENTENCES]

    return [text]


# ---------------------------------------------------------------------------
# AI response generation
# ---------------------------------------------------------------------------

def create_deepseek_client(api_key: str) -> OpenAI:
    return OpenAI(api_key=api_key, base_url="https://api.deepseek.com")


async def _call_deepseek(client: OpenAI, messages: List[Dict]) -> str:
    last_error: Optional[Exception] = None

    for attempt in range(API_MAX_RETRIES):
        try:
            response = await asyncio.to_thread(
                client.chat.completions.create,
                model=DEEPSEEK_MODEL,
                messages=messages,
                max_tokens=MAX_TOKENS,
                temperature=TEMPERATURE,
            )
            return response.choices[0].message.content.strip()
        except Exception as exc:
            last_error = exc
            delay = API_RETRY_BASE_DELAY * (2 ** attempt)
            logger.warning(f"API attempt {attempt + 1} failed: {exc}")
            if attempt < API_MAX_RETRIES - 1:
                await asyncio.sleep(delay)

    raise last_error or RuntimeError("API request failed")


async def generate_response(
    client: OpenAI,
    user_message: str,
    user_id: int,
    style_examples: List[str],
    gif_library: Dict,
) -> tuple[List[str], Optional[str]]:
    ctx = get_user_context(user_id)

    if ctx.is_old():
        ctx.clear()

    ctx.add_message("user", user_message)

    system_prompt = (
        "You are an AI that perfectly copies the user's writing style. "
        "Study the provided examples of the user's own messages carefully. "
        "Match tone, vocabulary, emoji usage, punctuation, slang, and personality. "
        "Respond naturally as if you are the user himself. "
        f"Reply with 1 to {MAX_RESPONSE_SENTENCES} sentences total, never more. "
        "Use exactly one sentence for short casual replies "
        "(example: 'Hey! I'm pretty fine wbu?' stays on one line). "
        "If you need 2 or 3 sentences, put each sentence on its own line with no numbering. "
        "Do not use bullet points or paragraph blocks."
    )

    messages = [{"role": "system", "content": system_prompt}]

    style_lines: List[str] = []
    if style_examples:
        style_lines.extend(random.sample(style_examples, min(7, len(style_examples))))

    gif_examples = gif_library.get("gifs", [])
    if gif_examples:
        for gif in random.sample(gif_examples, min(2, len(gif_examples))):
            style_lines.append(f"[gif] {gif['url']}")

    if style_lines:
        examples_text = "\n".join([f"- {line}" for line in style_lines])
        messages.append({
            "role": "system",
            "content": (
                f"User's real message examples:\n{examples_text}\n\n"
                "Respond in exactly this style. Do not paste GIF URLs yourself; "
                "the bot may attach one separately."
            ),
        })

    messages.extend(ctx.get_context())

    try:
        raw_answer = await _call_deepseek(client, messages)
        sentences = split_response_sentences(raw_answer)
        full_answer = "\n".join(sentences)
        gif_url = pick_gif(user_message, full_answer, gif_library)
        ctx.add_message(
            "assistant",
            full_answer if not gif_url else f"{full_answer}\n[gif] {gif_url}",
        )
        return sentences, gif_url
    except Exception as exc:
        logger.error(f"API error: {exc}")
        return ["Got it."], None


def typing_delay_for_text(text: str) -> float:
    return max(
        MIN_DELAY,
        MIN_TYPING_DURATION,
        len(text) * BASE_DELAY_PER_CHAR + random.uniform(0.3, 1.0),
    )


async def simulate_typing(
    channel,
    text: str,
    *,
    read_delay: bool = False,
) -> None:
    """Show typing indicator for a human-like duration based on message length."""
    if read_delay:
        await asyncio.sleep(random.uniform(SAY_READ_DELAY_MIN, SAY_READ_DELAY_MAX))

    delay = typing_delay_for_text(text)
    logger.info(f"Typing {delay:.1f}s before sending ({len(text)} chars)")
    remaining = delay
    while remaining > 0:
        chunk = min(remaining, 9.0)
        async with channel.typing():
            await asyncio.sleep(chunk)
        remaining -= chunk


async def send_sentence_replies(channel, sentences: List[str]) -> None:
    for index, sentence in enumerate(sentences):
        if index > 0:
            await asyncio.sleep(random.uniform(SENTENCE_MESSAGE_DELAY_MIN, SENTENCE_MESSAGE_DELAY_MAX))

        payload = sentence if len(sentence) <= 1950 else sentence[:1950] + "..."
        await simulate_typing(channel, payload)
        await channel.send(payload)


async def generate_conversation_opener(
    client: OpenAI,
    style_examples: List[str],
    gif_library: Dict,
    style: str = DEFAULT_CONV_STYLE,
) -> tuple[List[str], Optional[str]]:
    system_prompt = (
        "You are an AI that perfectly copies the user's writing style. "
        "Write a short casual opening DM to start a conversation. "
        f"Use 1 to {MAX_RESPONSE_SENTENCES} sentences total. "
        "Sound natural, not like a bot introducing itself. "
        f"Conversation mode: {conv_style_prompt(style)}"
    )
    messages = [{"role": "system", "content": system_prompt}]

    if style_examples:
        examples = random.sample(style_examples, min(5, len(style_examples)))
        examples_text = "\n".join(f"- {line}" for line in examples)
        messages.append({
            "role": "system",
            "content": f"User's real message examples:\n{examples_text}\n\nMatch this style.",
        })

    messages.append({
        "role": "user",
        "content": "Send a casual opening DM to a friend you have not talked to in a bit.",
    })

    try:
        raw_answer = await _call_deepseek(client, messages)
        sentences = split_response_sentences(raw_answer)
        full_answer = "\n".join(sentences)
        gif_url = pick_gif("hey", full_answer, gif_library)
        return sentences, gif_url
    except Exception as exc:
        logger.error(f"Opener API error: {exc}")
        return [conv_style_fallback(style)], None


# ---------------------------------------------------------------------------
# Bot commands
# ---------------------------------------------------------------------------

def _parse_command(content: str) -> Optional[Tuple[str, List[str]]]:
    if not content.startswith(COMMAND_PREFIX):
        return None
    parts = content[len(COMMAND_PREFIX):].strip().split()
    if not parts:
        return None
    return parts[0].lower(), parts[1:]


async def _handle_command(
    message: discord.Message,
    content: str,
    owner_id: int,
    archive_state: Dict,
    client: discord.Client,
    deepseek_client: OpenAI,
) -> bool:
    parsed = _parse_command(content)
    if not parsed:
        return False

    command, args = parsed
    owner_user = is_owner(message.author.id, owner_id)

    if command == "help":
        await message.channel.send(embed=embed_help(owner_user))
        return True

    if command == "clear":
        get_user_context(message.author.id).clear()
        await message.channel.send(embed=embed_clear())
        return True

    if command in {"reload", "mirror", "start-conv", "say", "ignore", "unignore", "mode"}:
        if not owner_user:
            await message.channel.send(embed=embed_owner_denied())
            return True

    if command == "reload":
        scan = build_archive(MESSAGES_DIR, force=True)
        archive_state["style_examples"] = scan.style_examples
        archive_state["gif_library"] = scan.gif_library
        await message.channel.send(
            embed=embed_reload(scan.channels, len(scan.style_examples))
        )
        logger.info("Archive reloaded via command")
        return True

    if command == "mirror":
        if not args or args[0].lower() not in {"on", "off"}:
            await message.channel.send(
                embed=embed_usage("Mirror", [f"{COMMAND_PREFIX}mirror on", f"{COMMAND_PREFIX}mirror off"])
            )
            return True
        enabled = args[0].lower() == "on"
        archive_state["mirror_enabled"] = enabled
        await message.channel.send(embed=embed_mirror(enabled))
        logger.info(f"Mirror {'enabled' if enabled else 'disabled'}")
        return True

    if command == "mode":
        if not args or args[0].lower() not in {"dm-only", "all"}:
            await message.channel.send(
                embed=embed_usage("Mode", [f"{COMMAND_PREFIX}mode dm-only", f"{COMMAND_PREFIX}mode all"])
            )
            return True
        dm_only = args[0].lower() == "dm-only"
        archive_state["dm_only"] = dm_only
        from settings import get_settings

        settings = get_settings()
        settings["dm_only"] = dm_only
        save_settings(settings)
        reload_settings()
        await message.channel.send(embed=embed_mode(dm_only))
        logger.info(f"Mode set to dm_only={dm_only}")
        return True

    if command in {"ignore", "unignore"}:
        target = await resolve_target_user(client, message, args)
        if not target:
            await message.channel.send(
                embed=embed_usage(command.title(), [f"{COMMAND_PREFIX}{command} @user", f"{COMMAND_PREFIX}{command} <user_id>"])
            )
            return True
        if command == "ignore":
            ignored_user_ids.add(target.id)
            await message.channel.send(embed=embed_ignore(target.display_name, ignoring=True))
            logger.info(f"Ignoring user {target.id}")
        else:
            ignored_user_ids.discard(target.id)
            await message.channel.send(embed=embed_ignore(target.display_name, ignoring=False))
            logger.info(f"Unignored user {target.id}")
        return True

    if command == "say":
        target = await resolve_target_user(client, message, args)
        if not target:
            await message.channel.send(
                embed=embed_usage("Say", [f"{COMMAND_PREFIX}say @user your message here"])
            )
            return True
        text = extract_say_text(message.content.strip(), target)
        if not text:
            await message.channel.send(embed=embed_error("Missing text", "Add a message after the user mention."))
            return True
        try:
            dm_channel = await target.create_dm()
            payload = text[:1950]
            await simulate_typing(dm_channel, payload, read_delay=True)
            await dm_channel.send(payload)
            await message.channel.send(embed=embed_say_sent(target.display_name, payload))
            log_exchange(target.display_name, f"[owner say] {text}", [text])
            await mirror_dm_to_owner(
                client,
                owner_id,
                archive_state["mirror_enabled"],
                target,
                f"[owner say] {text}",
                [text],
            )
        except Exception as exc:
            await message.channel.send(
                embed=embed_error("DM failed", f"Could not message **{target.display_name}**.\n`{exc}`")
            )
            logger.error(f"say command error: {exc}")
        return True

    if command == "start-conv":
        style, style_args = extract_conv_style(args)
        target = await resolve_target_user(client, message, style_args)
        if not target:
            await message.channel.send(
                embed=embed_usage(
                    "Start conversation",
                    [
                        f"{COMMAND_PREFIX}start-conv @user",
                        f"{COMMAND_PREFIX}start-conv @user friendly",
                        f"{COMMAND_PREFIX}start-conv @user wassup",
                        f"{COMMAND_PREFIX}start-conv @user rizz",
                    ],
                )
            )
            return True
        if target.id == client.user.id:
            await message.channel.send(embed=embed_error("Nice try", "The bot cannot DM itself."))
            return True

        try:
            dm_channel = await target.create_dm()
            async with dm_channel.typing():
                sentences, gif_url = await generate_conversation_opener(
                    deepseek_client,
                    archive_state["style_examples"],
                    archive_state["gif_library"],
                    style=style,
                )

            opener = "\n".join(sentences)
            await asyncio.sleep(random.uniform(SAY_READ_DELAY_MIN, SAY_READ_DELAY_MAX))
            await send_sentence_replies(dm_channel, sentences)
            if gif_url:
                await asyncio.sleep(random.uniform(0.4, 1.0))
                await dm_channel.send(gif_url)

            await message.channel.send(embed=embed_start_conv(target.display_name, style, opener))
            log_exchange(target.display_name, f"[start-conv:{style}]", sentences, gif_url)
            await mirror_dm_to_owner(
                client,
                owner_id,
                archive_state["mirror_enabled"],
                target,
                f"[start-conv:{style}]",
                sentences,
                gif_url,
            )
            get_user_context(target.id).add_message(
                "assistant",
                opener if not gif_url else f"{opener}\n[gif] {gif_url}",
            )
            mark_replied(target.id)
        except Exception as exc:
            await message.channel.send(
                embed=embed_error("Start failed", f"Could not reach **{target.display_name}**.\n`{exc}`")
            )
            logger.error(f"start-conv error: {exc}")
        return True

    if command in {"games", "game"}:
        await message.channel.send(embed=embed_games())
        return True

    if command == "8ball":
        question = content[len(f"{COMMAND_PREFIX}8ball"):].strip()
        error, answer = eight_ball(question)
        if error:
            await message.channel.send(embed=embed_error("8-Ball", error))
        else:
            await message.channel.send(embed=embed_8ball(question, answer or ""))
        return True

    if command == "pick":
        raw = content[len(f"{COMMAND_PREFIX}pick"):].strip()
        error, choice, options = pick_option(raw)
        if error:
            await message.channel.send(embed=embed_error("Picker", error))
        else:
            await message.channel.send(embed=embed_pick(options, choice or ""))
        return True

    if command == "rizz":
        await message.channel.send(embed=embed_rizz(random_rizz_line()))
        return True

    if command == "guess":
        result = handle_guess_command(message.author.id, args)
        if result:
            await message.channel.send(embed=embed_guess(result))
        return True

    return False


# ---------------------------------------------------------------------------
# Discord bot
# ---------------------------------------------------------------------------

async def _process_chat_reply(
    message: discord.Message,
    content: str,
    client: discord.Client,
    deepseek_client: OpenAI,
    archive_state: Dict,
    owner_id: int,
) -> None:
    global last_save_time

    if message.author.id in ignored_user_ids:
        logger.info(f"Ignored user {message.author} sent a message")
        return

    if is_on_cooldown(message.author.id):
        logger.info(f"Cooldown active for {message.author}")
        return

    if random.random() < get_ignore_probability():
        logger.info(f"Random ignore for {message.author}")
        return

    author_label = str(message.author)

    async with message.channel.typing():
        sentences, gif_url = await generate_response(
            deepseek_client,
            content,
            message.author.id,
            archive_state["style_examples"],
            archive_state["gif_library"],
        )

    user_words = len(content.split())
    gif_only = (
        gif_url
        and user_words <= GIF_ONLY_MAX_USER_WORDS
        and random.random() > GIF_AFTER_TEXT_PROBABILITY
    )

    reply_preview = " ".join(sentences) if sentences else content
    await simulate_typing(message.channel, reply_preview)

    try:
        if gif_only:
            await message.channel.send(gif_url)
            log_exchange(author_label, content, [], gif_url)
            await mirror_dm_to_owner(
                client,
                owner_id,
                archive_state["mirror_enabled"],
                message.author,
                content,
                [],
                gif_url,
            )
        else:
            await send_sentence_replies(message.channel, sentences)
            log_exchange(author_label, content, sentences, gif_url)
            await mirror_dm_to_owner(
                client,
                owner_id,
                archive_state["mirror_enabled"],
                message.author,
                content,
                sentences,
                gif_url,
            )

            if gif_url:
                await asyncio.sleep(random.uniform(0.4, 1.2))
                await message.channel.send(gif_url)
                logger.info(f"OUT | Twin -> {author_label}: [gif] {gif_url}")

        mark_replied(message.author.id)
    except Exception as exc:
        logger.error(f"Send error: {exc}")

    if time.monotonic() - last_save_time > 40:
        save_contexts()


def build_discord_client(
    deepseek_client: OpenAI,
    style_examples: List[str],
    gif_library: Dict,
    owner_id: int,
) -> discord.Client:
    intents = discord.Intents.default()
    intents.message_content = True
    client = discord.Client(intents=intents)
    archive_state = {
        "style_examples": style_examples,
        "gif_library": gif_library,
        "mirror_enabled": False,
        "dm_only": get_dm_only(),
    }

    @client.event
    async def on_ready():
        logger.info(f"Bot started as {client.user}")
        if owner_id:
            logger.info(f"Owner ID: {owner_id}")
        if archive_state["dm_only"]:
            logger.info("DM-only mode enabled")

    @client.event
    async def on_message(message: discord.Message):
        if message.author == client.user:
            return

        raw_content = message.content.strip()
        if not raw_content:
            return

        is_dm = isinstance(message.channel, discord.DMChannel)
        mentioned = client.user.mentioned_in(message)
        owner_user = is_owner(message.author.id, owner_id)
        owner_command = owner_user and raw_content.startswith(COMMAND_PREFIX)
        name_called = (
            not is_dm
            and not mentioned
            and content_calls_bot_name(raw_content, client.user)
            and random.random() < get_name_trigger_probability()
        )

        if archive_state["dm_only"] and not is_dm and not owner_command:
            return

        if not (is_dm or mentioned or name_called or owner_command):
            return

        content = strip_bot_mention(raw_content, client.user) if not owner_command else raw_content
        if not content and not owner_command:
            return

        if await _handle_command(
            message,
            content,
            owner_id,
            archive_state,
            client,
            deepseek_client,
        ):
            return

        if owner_command:
            return

        if not strip_bot_mention(raw_content, client.user) and not is_dm:
            return

        chat_content = strip_bot_mention(raw_content, client.user)
        if not chat_content:
            return

        await _process_chat_reply(
            message,
            chat_content,
            client,
            deepseek_client,
            archive_state,
            owner_id,
        )

    return client


# ---------------------------------------------------------------------------
# Entry point
# ---------------------------------------------------------------------------

async def run_bot(discord_token: str, deepseek_api_key: str, archive_scan):
    ensure_settings_file()
    reload_settings()

    style_examples = archive_scan.style_examples or load_style_examples_from_archive(MESSAGES_DIR)
    gif_library = archive_scan.gif_library or load_gif_library(MESSAGES_DIR)
    owner_id = get_owner_id()

    client = build_discord_client(
        create_deepseek_client(deepseek_api_key),
        style_examples,
        gif_library,
        owner_id,
    )

    load_contexts()
    loop = asyncio.get_running_loop()
    shutting_down = False

    async def shutdown() -> None:
        nonlocal shutting_down
        if shutting_down:
            return
        shutting_down = True
        logger.info("Shutting down gracefully...")
        save_contexts()
        if not client.is_closed():
            await client.close()

    def signal_handler() -> None:
        asyncio.create_task(shutdown())

    for sig in (signal.SIGINT, signal.SIGTERM):
        try:
            loop.add_signal_handler(sig, signal_handler)
        except NotImplementedError:
            pass

    try:
        logger.info(f"Starting {PROJECT_NAME} v{VERSION}")
        await client.start(discord_token)
    except (KeyboardInterrupt, asyncio.CancelledError):
        logger.info("Shutdown requested")
    finally:
        save_contexts()
        if not client.is_closed():
            await client.close()
        logger.info("Bot stopped")


def parse_args():
    parser = argparse.ArgumentParser(description="Discord style imitation bot")
    parser.add_argument(
        "command",
        nargs="?",
        default="run",
        choices=("run", "setup", "scan", "doctor", "status"),
        help="run: start bot, setup: wizard, scan: rebuild archive, doctor: health check, status: show config",
    )
    parser.add_argument("--force", action="store_true", help="Force archive rescan")
    parser.add_argument("--fast", action="store_true", help="Skip console animations and step pauses")
    return parser.parse_args()


def main():
    setup_logging()
    load_env()
    ensure_settings_file()
    args = parse_args()
    animated = not args.fast

    if args.command == "status":
        show_banner(animated=animated)
        run_status(animated=animated)
        return

    if args.command == "doctor":
        show_banner(animated=animated)
        ok = run_doctor(animated=animated)
        raise SystemExit(0 if ok else 1)

    if args.command == "setup":
        run_setup(force_scan=args.force, interactive=True, animated=animated)
        return

    if args.command == "scan":
        show_banner(animated=animated)
        ensure_messages_folder(interactive=False, animated=False)
        run_archive_scan(force=True, animated=animated)
        return

    archive_scan = None
    if args.command == "run":
        discord_token, deepseek_api_key, archive_scan = ensure_ready(
            force_scan=args.force,
            interactive=not args.force,
            animated=animated,
        )
        asyncio.run(run_bot(discord_token, deepseek_api_key, archive_scan))


if __name__ == "__main__":
    main()