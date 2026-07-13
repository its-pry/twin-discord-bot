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
    SENTENCE_MESSAGE_DELAY_MAX,
    SENTENCE_MESSAGE_DELAY_MIN,
    TEMPERATURE,
    CONTEXT_TIMEOUT,
    VERSION,
    PROJECT_NAME,
)
from doctor import run_doctor
from env_loader import get_cooldown_seconds, get_dm_only, get_ignore_probability, get_owner_id, load_env
from logging_setup import setup_logging
from settings import ensure_settings_file, reload_settings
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


async def send_sentence_replies(channel, sentences: List[str]) -> None:
    for index, sentence in enumerate(sentences):
        if index > 0:
            await asyncio.sleep(random.uniform(SENTENCE_MESSAGE_DELAY_MIN, SENTENCE_MESSAGE_DELAY_MAX))
            async with channel.typing():
                await asyncio.sleep(random.uniform(0.3, 0.9))

        payload = sentence if len(sentence) <= 1950 else sentence[:1950] + "..."
        await channel.send(payload)


# ---------------------------------------------------------------------------
# Bot commands
# ---------------------------------------------------------------------------

def _command_help() -> str:
    return (
        f"{COMMAND_PREFIX}help - show this message\n"
        f"{COMMAND_PREFIX}clear - reset your conversation context\n"
        f"{COMMAND_PREFIX}reload - rebuild style archive (owner only)"
    )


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
) -> bool:
    parsed = _parse_command(content)
    if not parsed:
        return False

    command, _args = parsed

    if command == "help":
        await message.channel.send(_command_help())
        return True

    if command == "clear":
        get_user_context(message.author.id).clear()
        await message.channel.send("Context cleared.")
        return True

    if command == "reload":
        if owner_id and message.author.id != owner_id:
            await message.channel.send("Owner only.")
            return True

        scan = build_archive(MESSAGES_DIR, force=True)
        archive_state["style_examples"] = scan.style_examples
        archive_state["gif_library"] = scan.gif_library
        await message.channel.send(
            f"Archive reloaded. {scan.channels} channels, {len(scan.style_examples)} style examples."
        )
        logger.info("Archive reloaded via command")
        return True

    return False


# ---------------------------------------------------------------------------
# Discord bot
# ---------------------------------------------------------------------------

def build_discord_client(
    deepseek_client: OpenAI,
    style_examples: List[str],
    gif_library: Dict,
    owner_id: int,
) -> discord.Client:
    intents = discord.Intents.default()
    intents.message_content = True
    client = discord.Client(intents=intents)
    archive_state = {"style_examples": style_examples, "gif_library": gif_library}
    dm_only = get_dm_only()

    @client.event
    async def on_ready():
        logger.info(f"Bot started as {client.user}")
        if owner_id:
            logger.info(f"Owner ID: {owner_id}")
        if dm_only:
            logger.info("DM-only mode enabled")

    @client.event
    async def on_message(message: discord.Message):
        global last_save_time

        if message.author == client.user:
            return

        is_dm = isinstance(message.channel, discord.DMChannel)
        mentioned = client.user.mentioned_in(message)

        if dm_only and not is_dm:
            return

        if not (is_dm or mentioned):
            return

        content = message.content.strip()
        if client.user.mention in content:
            content = content.replace(client.user.mention, "").strip()
        if not content:
            return

        if await _handle_command(message, content, owner_id, archive_state):
            return

        if is_on_cooldown(message.author.id):
            logger.info(f"Cooldown active for {message.author}")
            return

        if random.random() < get_ignore_probability():
            return

        logger.info(f"Message from {message.author}: {content[:70]}...")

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

        await asyncio.sleep(max(MIN_DELAY, len(content) * BASE_DELAY_PER_CHAR + random.uniform(-0.3, 0.7)))

        try:
            if gif_only:
                await message.channel.send(gif_url)
                logger.info(f"Sent GIF-only reply: {gif_url[:70]}...")
            else:
                await send_sentence_replies(message.channel, sentences)
                logger.info(f"Sent {len(sentences)} message(s)")

                if gif_url:
                    await asyncio.sleep(random.uniform(0.4, 1.2))
                    await message.channel.send(gif_url)
                    logger.info(f"Sent follow-up GIF: {gif_url[:70]}...")

            mark_replied(message.author.id)
        except Exception as exc:
            logger.error(f"Send error: {exc}")

        if time.monotonic() - last_save_time > 40:
            save_contexts()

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