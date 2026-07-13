import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from archive import validate_archive
from bot import content_calls_bot_name, pick_gif, split_response_sentences, typing_delay_for_text
from games import eight_ball, handle_guess_command, pick_option
from modes import extract_conv_style, is_conv_style
from settings import DEFAULT_SETTINGS, load_settings, save_settings


class SplitSentencesTests(unittest.TestCase):
    def test_single_line_stays_one_message(self):
        self.assertEqual(
            split_response_sentences("Hey! I'm pretty fine wbu?"),
            ["Hey! I'm pretty fine wbu?"],
        )

    def test_multiline_splits_into_messages(self):
        text = "First sentence here\nSecond one\nThird one"
        self.assertEqual(len(split_response_sentences(text)), 3)

    def test_numbering_stripped(self):
        text = "1) alpha\n2) beta"
        self.assertEqual(split_response_sentences(text), ["alpha", "beta"])

    def test_max_three_sentences(self):
        text = "a\nb\nc\nd"
        self.assertEqual(split_response_sentences(text), ["a", "b", "c"])


class ArchiveValidationTests(unittest.TestCase):
    def test_missing_folder_fails(self):
        result = validate_archive(Path("/tmp/definitely-missing-archive-folder"))
        self.assertFalse(result.ok)

    def test_valid_export_passes(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            channel = root / "c123"
            channel.mkdir()
            payload = [{"ID": 1, "Timestamp": "2026-01-01 12:00:00", "Contents": "hello", "Attachments": ""}]
            (channel / "messages.json").write_text(json.dumps(payload), encoding="utf-8")
            result = validate_archive(root)
            self.assertTrue(result.ok)


class PickGifTests(unittest.TestCase):
    def test_empty_library_returns_none(self):
        self.assertIsNone(pick_gif("hello", "hey", {"gifs": []}))

    @patch("bot.random.random", return_value=0.0)
    def test_keyword_match_can_select_gif(self, _random_mock):
        library = {
            "gifs": [
                {"url": "https://tenor.com/view/goodnight-gif-1", "count": 10, "tags": ["goodnight"]},
            ]
        }
        gif = pick_gif("goodnight", "sleep well", library)
        self.assertEqual(gif, "https://tenor.com/view/goodnight-gif-1")


class TypingDelayTests(unittest.TestCase):
    def test_short_text_has_minimum_delay(self):
        with patch("bot.random.uniform", return_value=0.0):
            self.assertGreaterEqual(typing_delay_for_text("hi"), 2.5)

    def test_longer_text_increases_delay(self):
        with patch("bot.random.uniform", return_value=0.0):
            short = typing_delay_for_text("hey")
            long = typing_delay_for_text("hey " * 50)
            self.assertGreater(long, short)


class NameTriggerTests(unittest.TestCase):
    class _FakeUser:
        def __init__(self, name: str, display_name: str | None = None):
            self.name = name
            self.display_name = display_name or name
            self.global_name = display_name
            self.mention = f"<@{name}>"

    def test_detects_plain_name(self):
        user = self._FakeUser("Twin")
        self.assertTrue(content_calls_bot_name("yo Twin whats up", user))

    def test_ignores_partial_match(self):
        user = self._FakeUser("Twin")
        self.assertFalse(content_calls_bot_name("twinkle stars", user))


class ConvStyleTests(unittest.TestCase):
    def test_extract_style_from_args(self):
        style, rest = extract_conv_style(["rizz", "123"])
        self.assertEqual(style, "rizz")
        self.assertEqual(rest, ["123"])

    def test_known_styles(self):
        self.assertTrue(is_conv_style("friendly"))
        self.assertTrue(is_conv_style("wassup"))
        self.assertFalse(is_conv_style("chaos"))


class MiniGameTests(unittest.TestCase):
    def test_pick_requires_two_options(self):
        error, choice, options = pick_option("only one")
        self.assertIsNotNone(error)
        self.assertIsNone(choice)

    def test_eight_ball_needs_question(self):
        error, answer = eight_ball("")
        self.assertIsNotNone(error)
        self.assertIsNone(answer)

    def test_guess_game_flow(self):
        user_id = 999001
        start = handle_guess_command(user_id, ["start"])
        self.assertIn("1", start)
        result = handle_guess_command(user_id, ["quit"])
        self.assertIn("Game over", result)


class SettingsTests(unittest.TestCase):
    def test_defaults_used_when_file_missing(self):
        with patch("settings.SETTINGS_FILE", Path("/tmp/missing-user-settings.json")):
            settings = load_settings()
            self.assertEqual(settings["gif_library_size"], DEFAULT_SETTINGS["gif_library_size"])

    def test_round_trip_save_load(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "user_settings.json"
            with patch("settings.SETTINGS_FILE", path):
                save_settings({"cooldown_seconds": 5.0, "dm_only": True})
                loaded = load_settings()
                self.assertEqual(loaded["cooldown_seconds"], 5.0)
                self.assertTrue(loaded["dm_only"])


if __name__ == "__main__":
    unittest.main()