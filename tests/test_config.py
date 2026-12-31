"""Tests for configuration parsing."""

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from passbolt.config import PassboltConfig, _parse_bool, load_config


class ConfigTests(unittest.TestCase):
    def test_parse_bool(self) -> None:
        self.assertTrue(_parse_bool("true"))
        self.assertFalse(_parse_bool("false"))

    def test_auth_method_validation(self) -> None:
        with self.assertRaises(ValueError):
            PassboltConfig(
                {
                    "server_url": "https://example.com",
                    "username": "user@example.com",
                    "private_key_path": "/tmp/key.asc",
                    "auth_method": "oauth",
                }
            )

    def test_jwt_requires_user_id(self) -> None:
        with self.assertRaises(ValueError):
            PassboltConfig(
                {
                    "server_url": "https://example.com",
                    "username": "user@example.com",
                    "private_key_path": "/tmp/key.asc",
                    "auth_method": "jwt",
                }
            )

    def test_server_url_without_scheme_rejected(self) -> None:
        with self.assertRaises(ValueError):
            PassboltConfig(
                {
                    "server_url": "passbolt.example.com",
                    "username": "user@example.com",
                    "private_key_path": "/tmp/key.asc",
                }
            )

    def test_negative_clipboard_timeout_rejected(self) -> None:
        with self.assertRaises(ValueError):
            PassboltConfig(
                {
                    "server_url": "https://example.com",
                    "username": "user@example.com",
                    "private_key_path": "/tmp/key.asc",
                    "clipboard_timeout": "-5",
                }
            )

    def test_non_integer_clipboard_timeout_rejected(self) -> None:
        with self.assertRaises(ValueError):
            PassboltConfig(
                {
                    "server_url": "https://example.com",
                    "username": "user@example.com",
                    "private_key_path": "/tmp/key.asc",
                    "clipboard_timeout": "soon",
                }
            )

    def test_percent_in_passphrase_is_not_interpolated(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "config.ini"
            path.write_text(
                "[passbolt]\n"
                "server_url = https://example.com\n"
                "username = user@example.com\n"
                "private_key_path = /tmp/key.asc\n"
                "passphrase = 100%secret%\n"
            )
            config = load_config(path)
            self.assertEqual(config.passphrase, "100%secret%")


if __name__ == "__main__":
    unittest.main()