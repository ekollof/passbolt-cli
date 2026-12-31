"""Tests for wallust theme loading robustness."""

from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

from passbolt.theme import load_wallust_theme


class WallustThemeTests(unittest.TestCase):
    def _write(self, payload: str) -> Path:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        path = Path(tmp.name) / "colors.json"
        path.write_text(payload)
        return path

    def test_non_dict_json_returns_none(self) -> None:
        self.assertIsNone(load_wallust_theme(self._write('["not", "a", "dict"]')))

    def test_missing_file_returns_none(self) -> None:
        self.assertIsNone(load_wallust_theme(Path("/nonexistent/colors.json")))

    def test_invalid_color_values_fall_back_to_defaults(self) -> None:
        path = self._write(json.dumps({
            "special": {"background": "#000000", "foreground": "#ffffff"},
            "colors": {"color4": "not-a-color!!", "color2": 42},
        }))
        theme = load_wallust_theme(path)
        self.assertIsNotNone(theme)
        assert theme is not None
        self.assertEqual(theme.primary, "#757E97")
        self.assertEqual(theme.success, "#8C7A5D")

    def test_non_dict_sections_return_none_without_crash(self) -> None:
        path = self._write(json.dumps({"special": "nope", "colors": [1, 2]}))
        self.assertIsNone(load_wallust_theme(path))


if __name__ == "__main__":
    unittest.main()
