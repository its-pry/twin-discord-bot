import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from archive import validate_archive
from bot import pick_gif, split_response_sentences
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