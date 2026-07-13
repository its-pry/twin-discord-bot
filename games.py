from __future__ import annotations

import random
from typing import Dict, List, Optional, Tuple

EIGHT_BALL_ANSWERS = [
    "yeah honestly",
    "nah dont do it lol",
    "absolutely yes",
    "hard no from me",
    "maybe — give it a day",
    "signs point to yes",
    "signs point to you overthinking",
    "100% go for it",
    "trust your gut on this one",
    "ask again when youre less chaotic",
    "lowkey yes",
    "bro no",
    "the universe says maybe",
    "yes but be normal about it",
    "no and you already knew that",
]

RIZZ_LINES = [
    "ok real talk your energy is kinda illegal",
    "i was gonna play it cool but you made that difficult",
    "not flirting just conducting a vibe inspection",
    "you give main character energy ngl",
    "id offer you my hoodie but this is a discord dm",
    "who gave you permission to be this interesting",
    "my rizz budget is low today but youre worth an overdraft",
]

_guess_games: Dict[int, Dict[str, int]] = {}


def eight_ball(question: str) -> Tuple[Optional[str], Optional[str]]:
    if not question.strip():
        return ("Ask me something first.", None)
    return (None, random.choice(EIGHT_BALL_ANSWERS))


def pick_option(raw: str) -> Tuple[Optional[str], Optional[str], List[str]]:
    options = [part.strip() for part in raw.split("|") if part.strip()]
    if len(options) < 2:
        return ("Give me at least 2 options separated by |", None, [])
    return (None, random.choice(options), options)


def random_rizz_line() -> str:
    return random.choice(RIZZ_LINES)


def start_guess_game(user_id: int) -> str:
    _guess_games[user_id] = {
        "secret": random.randint(1, 100),
        "tries": 0,
        "max_tries": 7,
    }
    return "I'm thinking of a number **1–100**. You get **7 tries**.\nSend `!guess <number>`"


def quit_guess_game(user_id: int) -> str:
    if user_id not in _guess_games:
        return "No active guess game."
    secret = _guess_games.pop(user_id)["secret"]
    return f"Game over — the number was **{secret}**"


def play_guess(user_id: int, raw: str) -> Tuple[str, bool]:
    if user_id not in _guess_games:
        return ("Start one with `!guess start`", False)

    raw = raw.strip()
    if not raw.isdigit():
        return ("Send a number like `!guess 50`", False)

    guess = int(raw)
    if guess < 1 or guess > 100:
        return ("1 to 100 only", False)

    state = _guess_games[user_id]
    state["tries"] += 1
    secret = state["secret"]
    tries_left = state["max_tries"] - state["tries"]

    if guess == secret:
        _guess_games.pop(user_id)
        return (f"🎉 Correct — it was **{secret}** in **{state['tries']}** tries!", True)

    if tries_left <= 0:
        _guess_games.pop(user_id)
        hint = "Way too low" if guess < secret else "Way too high"
        return (f"{hint}. Out of tries — the number was **{secret}**", True)

    if guess < secret:
        return (f"📈 Higher than **{guess}** — **{tries_left}** tries left", False)
    return (f"📉 Lower than **{guess}** — **{tries_left}** tries left", False)


def handle_guess_command(user_id: int, args: List[str]) -> Optional[str]:
    if not args:
        return start_guess_game(user_id)

    sub = args[0].lower()
    if sub == "start":
        return start_guess_game(user_id)
    if sub in {"quit", "stop", "end"}:
        return quit_guess_game(user_id)
    if sub.isdigit():
        message, _done = play_guess(user_id, sub)
        return message
    return "Usage: `!guess start`, `!guess 50`, or `!guess quit`"