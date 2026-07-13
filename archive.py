import json
import logging
import re
from collections import Counter
from dataclasses import dataclass
from pathlib import Path
from typing import Callable, Dict, Iterator, List, Optional

from config import (
    ARCHIVE_MANIFEST_FILE,
    GIF_DOMAINS,
    GIF_LIBRARY_FILE,
    MESSAGES_DIR,
)
from settings import get_settings

logger = logging.getLogger(__name__)


@dataclass
class ArchiveScanResult:
    channels: int
    total_messages: int
    text_messages: int
    gif_messages: int
    unique_gifs: int
    style_examples: List[str]
    gif_library: Dict


@dataclass
class ArchiveValidation:
    ok: bool
    summary: str
    warnings: List[str]
    errors: List[str]


def is_gif_url(content: str) -> bool:
    content = content.strip()
    if not content.startswith("http") or " " in content:
        return False
    return any(domain in content for domain in GIF_DOMAINS)


def extract_gif_tags(url: str) -> List[str]:
    slug = url.split("/view/")[-1] if "/view/" in url else url.rsplit("/", 1)[-1]
    tags = re.split(r"[-_/]+", slug.lower())
    stop = {"gif", "gifs", "view", "www", "https:", "http:", "com"}
    return [tag for tag in tags if len(tag) >= 3 and tag not in stop and not tag.isdigit()]


def iter_channel_messages(messages_dir: Path) -> Iterator[tuple[str, list]]:
    if not messages_dir.is_dir():
        return

    for entry in sorted(messages_dir.iterdir()):
        if not entry.is_dir() or not entry.name.startswith("c"):
            continue

        messages_path = entry / "messages.json"
        if not messages_path.is_file():
            continue

        try:
            with messages_path.open("r", encoding="utf-8") as handle:
                data = json.load(handle)
        except Exception as exc:
            logger.error(f"Failed to load {messages_path}: {exc}")
            continue

        if isinstance(data, list):
            yield entry.name, data


def archive_fingerprint(messages_dir: Path) -> Dict[str, float]:
    files = [messages_dir / "index.json"]
    files.extend(sorted(messages_dir.glob("c*/messages.json")))
    return {str(path.relative_to(messages_dir)): path.stat().st_mtime for path in files if path.exists()}


def needs_archive_rebuild(messages_dir: Path = MESSAGES_DIR) -> bool:
    if not messages_dir.is_dir():
        return False
    if not GIF_LIBRARY_FILE.exists() or not ARCHIVE_MANIFEST_FILE.exists():
        return True

    try:
        with ARCHIVE_MANIFEST_FILE.open("r", encoding="utf-8") as handle:
            saved = json.load(handle)
        return saved.get("fingerprint") != archive_fingerprint(messages_dir)
    except Exception:
        return True


def count_channel_exports(messages_dir: Path = MESSAGES_DIR) -> int:
    return len(list(messages_dir.glob("c*/messages.json"))) if messages_dir.is_dir() else 0


def validate_archive(messages_dir: Path = MESSAGES_DIR) -> ArchiveValidation:
    warnings: List[str] = []
    errors: List[str] = []

    if not messages_dir.is_dir():
        return ArchiveValidation(False, "Messages folder not found", warnings, ["Messages folder not found"])

    channel_files = sorted(messages_dir.glob("c*/messages.json"))
    if not channel_files:
        return ArchiveValidation(
            False,
            "No channel exports found",
            warnings,
            ["Expected Messages/c<channel_id>/messages.json"],
        )

    total_messages = 0
    text_messages = 0
    invalid_files = 0

    for path in channel_files:
        try:
            with path.open("r", encoding="utf-8") as handle:
                data = json.load(handle)
        except Exception as exc:
            invalid_files += 1
            errors.append(f"{path.name}: invalid JSON ({exc})")
            continue

        if not isinstance(data, list):
            invalid_files += 1
            errors.append(f"{path.name}: expected a JSON array")
            continue

        if not data:
            warnings.append(f"{path.parent.name}: empty messages.json")
            continue

        sample = data[0]
        if not isinstance(sample, dict) or "Contents" not in sample:
            invalid_files += 1
            errors.append(f"{path.name}: missing Contents field in messages")
            continue

        for item in data:
            if not isinstance(item, dict):
                continue
            total_messages += 1
            content = item.get("Contents", "").strip()
            if content and not is_gif_url(content):
                text_messages += 1

    if invalid_files:
        errors.append(f"{invalid_files} invalid channel file(s)")

    if total_messages == 0:
        errors.append("Archive contains no messages")

    if text_messages == 0 and not errors:
        warnings.append("No text messages found; style imitation will be weak")

    ok = not errors
    summary = f"{len(channel_files)} channels, {text_messages} text messages"
    return ArchiveValidation(ok, summary, warnings, errors)


def scan_archive(
    messages_dir: Path = MESSAGES_DIR,
    on_channel: Optional[Callable[[str, int, int], None]] = None,
) -> ArchiveScanResult:
    gif_counts: Counter = Counter()
    examples_with_ts: List[tuple[str, str]] = []
    channels = 0
    total_messages = 0
    channel_total = count_channel_exports(messages_dir)

    for channel_name, channel_messages in iter_channel_messages(messages_dir):
        channels += 1
        if on_channel:
            on_channel(channel_name, channels, channel_total)
        for item in channel_messages:
            if not isinstance(item, dict):
                continue

            total_messages += 1
            content = item.get("Contents", "").strip()
            if not content:
                continue

            if is_gif_url(content):
                gif_counts[content] += 1
            else:
                examples_with_ts.append((item.get("Timestamp", ""), content))

    settings = get_settings()
    max_style_examples = int(settings.get("max_style_examples", 500))
    gif_min_uses = int(settings.get("gif_min_uses", 2))
    gif_library_size = int(settings.get("gif_library_size", 80))

    examples_with_ts.sort(key=lambda row: row[0], reverse=True)
    style_examples = [content for _, content in examples_with_ts[:max_style_examples]]

    gifs = []
    for url, count in gif_counts.most_common():
        if count < gif_min_uses:
            break
        gifs.append({"url": url, "count": count, "tags": extract_gif_tags(url)})
        if len(gifs) >= gif_library_size:
            break

    gif_library = {
        "gifs": gifs,
        "stats": {
            "channels": channels,
            "gif_messages": sum(gif_counts.values()),
            "unique_gifs": len(gif_counts),
            "total_messages": total_messages,
            "text_messages": len(examples_with_ts),
            "send_rate": round(sum(gif_counts.values()) / max(total_messages, 1), 4),
        },
    }

    return ArchiveScanResult(
        channels=channels,
        total_messages=total_messages,
        text_messages=len(examples_with_ts),
        gif_messages=sum(gif_counts.values()),
        unique_gifs=len(gif_counts),
        style_examples=style_examples,
        gif_library=gif_library,
    )


def save_archive_outputs(scan: ArchiveScanResult, messages_dir: Path = MESSAGES_DIR) -> None:
    with GIF_LIBRARY_FILE.open("w", encoding="utf-8") as handle:
        json.dump(scan.gif_library, handle, indent=2, ensure_ascii=False)

    manifest = {
        "messages_dir": str(messages_dir),
        "fingerprint": archive_fingerprint(messages_dir),
        "stats": scan.gif_library["stats"],
    }
    with ARCHIVE_MANIFEST_FILE.open("w", encoding="utf-8") as handle:
        json.dump(manifest, handle, indent=2, ensure_ascii=False)


def build_archive(messages_dir: Path = MESSAGES_DIR, force: bool = False) -> ArchiveScanResult:
    if not force and not needs_archive_rebuild(messages_dir):
        with GIF_LIBRARY_FILE.open("r", encoding="utf-8") as handle:
            gif_library = json.load(handle)

        stats = gif_library.get("stats", {})
        return ArchiveScanResult(
            channels=stats.get("channels", 0),
            total_messages=stats.get("total_messages", 0),
            text_messages=stats.get("text_messages", 0),
            gif_messages=stats.get("gif_messages", 0),
            unique_gifs=stats.get("unique_gifs", 0),
            style_examples=load_style_examples_from_archive(messages_dir),
            gif_library=gif_library,
        )

    scan = scan_archive(messages_dir)
    save_archive_outputs(scan, messages_dir)
    return scan


def load_gif_library(messages_dir: Path = MESSAGES_DIR) -> Dict:
    if needs_archive_rebuild(messages_dir):
        scan = scan_archive(messages_dir)
        save_archive_outputs(scan, messages_dir)
        return scan.gif_library

    with GIF_LIBRARY_FILE.open("r", encoding="utf-8") as handle:
        return json.load(handle)


def load_style_examples_from_archive(messages_dir: Path = MESSAGES_DIR) -> List[str]:
    if not messages_dir.is_dir():
        logger.warning(f"Directory not found: {messages_dir}")
        return []

    examples_with_ts: List[tuple[str, str]] = []
    channels_loaded = 0

    for _channel_name, channel_messages in iter_channel_messages(messages_dir):
        channels_loaded += 1
        for item in channel_messages:
            if not isinstance(item, dict):
                continue
            content = item.get("Contents", "").strip()
            if not content or is_gif_url(content):
                continue
            examples_with_ts.append((item.get("Timestamp", ""), content))

    settings = get_settings()
    max_style_examples = int(settings.get("max_style_examples", 500))

    examples_with_ts.sort(key=lambda row: row[0], reverse=True)
    examples = [content for _, content in examples_with_ts[:max_style_examples]]

    logger.info(
        f"Loaded {len(examples)} style examples from {channels_loaded} channels "
        f"({len(examples_with_ts)} text messages total)"
    )
    return examples