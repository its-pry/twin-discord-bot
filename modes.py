from __future__ import annotations

import random
from typing import Dict, List, Tuple

CONV_STYLES: Dict[str, Dict[str, object]] = {
    "friendly": {
        "label": "Friendly",
        "prompt": (
            "Write a warm, genuine check-in DM. Sound like a real friend who actually cares. "
            "No cringe, no pickup lines — just natural warmth."
        ),
        "fallbacks": [
            "hey! been a minute, how have you been?",
            "yo just checking in, hope lifes treating you good",
            "hii randomly thought of you — whats new?",
        ],
    },
    "wassup": {
        "label": "Wassup",
        "prompt": (
            "Write a super chill DM in slang-heavy 'wassup' energy. "
            "Relaxed, short, casual — like bumping into a homie online."
        ),
        "fallbacks": [
            "yooo wassup",
            "ayyy what you been on lately",
            "heyyy gang you good?",
            "wassgood lol been ages",
        ],
    },
    "rizz": {
        "label": "Rizz",
        "prompt": (
            "Write a playful, confident opening DM with light rizz. "
            "Smooth and funny, not creepy or desperate. Keep it short."
        ),
        "fallbacks": [
            "ok be honest — are you always this interesting or is today special",
            "had to slide in before my confidence patch expired",
            "not to be dramatic but your vibe is kinda unfair",
            "quick poll: coffee date or you just gonna keep being cute in my dms",
        ],
    },
}

DEFAULT_CONV_STYLE = "friendly"


def conv_style_names() -> List[str]:
    return list(CONV_STYLES.keys())


def is_conv_style(value: str) -> bool:
    return value.lower() in CONV_STYLES


def extract_conv_style(args: List[str]) -> Tuple[str, List[str]]:
    style = DEFAULT_CONV_STYLE
    rest: List[str] = []
    for arg in args:
        key = arg.lower().strip(",.")
        if key in CONV_STYLES:
            style = key
        else:
            rest.append(arg)
    return style, rest


def conv_style_prompt(style: str) -> str:
    return str(CONV_STYLES.get(style, CONV_STYLES[DEFAULT_CONV_STYLE])["prompt"])


def conv_style_fallback(style: str) -> str:
    fallbacks = CONV_STYLES.get(style, CONV_STYLES[DEFAULT_CONV_STYLE])["fallbacks"]
    return random.choice(list(fallbacks))  # type: ignore[arg-type]


def conv_styles_help() -> str:
    parts = [f"{name} — {data['label']}" for name, data in CONV_STYLES.items()]
    return ", ".join(parts)