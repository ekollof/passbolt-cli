"""Tests for GPG helper utilities."""

from __future__ import annotations

import shutil
import tempfile
import unittest
from pathlib import Path

from passbolt.gpg_util import (
    check_auth_token_format,
    decode_gpgauth_header_value,
    make_gpgauth_token,
    normalize_fingerprint,
)


class GPGHelperTests(unittest.TestCase):
    def test_normalize_fingerprint(self) -> None:
        self.assertEqual(
            normalize_fingerprint("ABCD-1234 5678"),
            "ABCD12345678",
        )

    def test_check_auth_token_format_valid(self) -> None:
        token = make_gpgauth_token()
        check_auth_token_format(token)

    def test_check_auth_token_format_invalid(self) -> None:
        with self.assertRaises(ValueError):
            check_auth_token_format("invalid")

    def test_decode_gpgauth_header_value(self) -> None:
        encoded = "abc%2Bdef%0Aghi"
        self.assertEqual(decode_gpgauth_header_value(encoded), "abc+def\nghi")


@unittest.skipUnless(shutil.which("gpg"), "gpg binary not available")
class EphemeralGPGHomeTests(unittest.TestCase):
    def test_helper_uses_ephemeral_home_and_roundtrips(self) -> None:
        try:
            import gnupg
        except ImportError:
            self.skipTest("python-gnupg not installed")

        from passbolt.gpg import GPGHelper

        with tempfile.TemporaryDirectory() as tmp:
            gen_gpg = gnupg.GPG(gnupghome=tmp)
            result = gen_gpg.gen_key(
                gen_gpg.gen_key_input(
                    key_type="RSA",
                    key_length=2048,
                    name_real="Demo User",
                    name_email="demo@example.com",
                    passphrase="test-passphrase-123",
                )
            )
            fingerprint = result.fingerprint
            self.assertTrue(fingerprint)
            secret_key = str(
                gen_gpg.export_keys(
                    fingerprint, secret=True, passphrase="test-passphrase-123"
                )
            )
            self.assertIn("PRIVATE KEY", secret_key)

            helper = GPGHelper(secret_key, passphrase="test-passphrase-123")
            try:
                home = Path(helper.gpg.gnupghome)
                self.assertNotEqual(home, Path.home() / ".gnupg")
                encrypted = helper.encrypt("hello-secret", fingerprint)
                self.assertEqual(helper.decrypt(encrypted), "hello-secret")
            finally:
                helper_home = Path(helper.gpg.gnupghome)
                helper.close()
            self.assertFalse(helper_home.exists())


if __name__ == "__main__":
    unittest.main()