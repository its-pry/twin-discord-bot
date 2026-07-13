import argparse
import asyncio
import logging
import random
import re
import time
from collections import deque
from typing import Dict, List, Optional

import discord
from openai import OpenAI

from archive import build_archive, load_gif_library, load_style_examples_from_archive
from config import (
    BASE_DELAY_PER_CHAR,
    CONTEXT_FILE,
    DEEPSEEK_MODEL,
    GIF_AFTER_TEXT_PROBABILITY,
    GIF_BASE_PROBABILITY,
    GIF_KEYWORD_BOOST,
    GIF_MAX_PROBABILITY,
    GIF_ONLY_MAX_USER_WORDS,
    IGNORE_PROBABILITY,
    MAX_CONTEXT_LENGTH,
    MAX_TOKENS,
    MESSAGES_DIR,
    MIN_DELAY,
    TEMPERATURE,
    CONTEXT_TIMEOUT,
)
from setup_cli import ensure_ready, ensure_messages_folder, run_archive_scan, run_setup, show_banner

# ---------------------------------------------------------------------------
# Logging
# ---------------------------------------------------------------------------

logging.basicConfig(level=logging.INFO, format="%(asctime)s | %(levelname)s | %(message)s")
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
# AI response generation
# ---------------------------------------------------------------------------

def create_deepseek_client(api_key: str) -> OpenAI:
    return OpenAI(api_key=api_key, base_url="https://api.deepseek.com")


async def generate_response(
    client: OpenAI,
    user_message: str,
    user_id: int,
    style_examples: List[str],
    gif_library: Dict,
) -> tuple[str, Optional[str]]:
    ctx = get_user_context(user_id)

    if ctx.is_old():
        ctx.clear()

    ctx.add_message("user", user_message)

    system_prompt = (
        "You are an AI that perfectly copies the user's writing style. "
        "Study the provided examples of the user's own messages carefully. "
        "Match tone, vocabulary, emoji usage, punctuation, slang, and personality. "
        "Respond naturally as if you are the user himself."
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
        response = await asyncio.to_thread(
            client.chat.completions.create,
            model=DEEPSEEK_MODEL,
            messages=messages,
            max_tokens=MAX_TOKENS,
            temperature=TEMPERATURE,
        )
        answer = response.choices[0].message.content.strip()
        gif_url = pick_gif(user_message, answer, gif_library)
        ctx.add_message("assistant", answer if not gif_url else f"{answer}\n[gif] {gif_url}")
        return answer, gif_url
    except Exception as exc:
        logger.error(f"API error: {exc}")
        return "Got it.", None


# ---------------------------------------------------------------------------
# Discord bot
# ---------------------------------------------------------------------------

def build_discord_client(
    deepseek_client: OpenAI,
    style_examples: List[str],
    gif_library: Dict,
) -> discord.Client:
    intents = discord.Intents.default()
    intents.message_content = True
    client = discord.Client(intents=intents)

    @client.event
    async def on_ready():
        logger.info(f"Bot started as {client.user}")

    @client.event
    async def on_message(message: discord.Message):
        nonlocal style_examples, gif_library
        global last_save_time

        if message.author == client.user:
            return

        if not (isinstance(message.channel, discord.DMChannel) or client.user.mentioned_in(message)):
            return

        content = message.content.strip()
        if client.user.mention in content:
            content = content.replace(client.user.mention, "").strip()
        if not content:
            return

        if random.random() < IGNORE_PROBABILITY:
            return

        logger.info(f"Message from {message.author}: {content[:70]}...")

        async with message.channel.typing():
            answer, gif_url = await generate_response(
                deepseek_client,
                content,
                message.author.id,
                style_examples,
                gif_library,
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
                if len(answer) > 1950:
                    answer = answer[:1950] + "..."
                await message.channel.send(answer)

                if gif_url:
                    await asyncio.sleep(random.uniform(0.4, 1.2))
                    await message.channel.send(gif_url)
                    logger.info(f"Sent follow-up GIF: {gif_url[:70]}...")
        except Exception as exc:
            logger.error(f"Send error: {exc}")

        if time.monotonic() - last_save_time > 40:
            save_contexts()

    return client


# ---------------------------------------------------------------------------
# Entry point
# ---------------------------------------------------------------------------

async def run_bot(discord_token: str, deepseek_api_key: str):
    scan = build_archive(MESSAGES_DIR)
    style_examples = scan.style_examples or load_style_examples_from_archive(MESSAGES_DIR)
    gif_library = scan.gif_library or load_gif_library(MESSAGES_DIR)

    client = build_discord_client(create_deepseek_client(deepseek_api_key), style_examples, gif_library)

    load_contexts()
    try:
        await client.start(discord_token)
    finally:
        save_contexts()


def parse_args():
    parser = argparse.ArgumentParser(description="Discord style imitation bot")
    parser.add_argument(
        "command",
        nargs="?",
        default="run",
        choices=("run", "setup", "scan"),
        help="run: start bot, setup: full wizard, scan: rebuild gif_library.json",
    )
    parser.add_argument("--force", action="store_true", help="Force archive rescan")
    parser.add_argument("--fast", action="store_true", help="Skip console animations and step pauses")
    return parser.parse_args()


def main():
    args = parse_args()

    animated = not args.fast

    if args.command == "setup":
        run_setup(force_scan=args.force, interactive=True, animated=animated)
        return

    if args.command == "scan":
        show_banner(animated=animated)
        ensure_messages_folder(interactive=False, animated=False)
        run_archive_scan(force=True, animated=animated)
        return

    discord_token, deepseek_api_key, _scan = ensure_ready(
        force_scan=args.force,
        interactive=not args.force,
        animated=animated,
    )
    asyncio.run(run_bot(discord_token, deepseek_api_key))


if __name__ == "__main__":
    main()