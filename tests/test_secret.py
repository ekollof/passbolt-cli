"""Tests for secret parsing and TOTP generation."""

from __future__ import annotations

import json
import time
import unittest

from passbolt.secret import (
    extract_totp,
    generate_totp,
    get_password_field,
    has_totp,
    parse_secret,
)


class ParseSecretTests(unittest.TestCase):
    def test_json_secret(self) -> None:
        secret = '{"password": "s3cret", "description": "test"}'
        data = parse_secret(secret)
        self.assertEqual(data["password"], "s3cret")
        self.assertEqual(data["description"], "test")

    def test_plaintext_secret(self) -> None:
        self.assertEqual(parse_secret("plain")["password"], "plain")

    def test_get_password_field(self) -> None:
        self.assertEqual(
            get_password_field('{"password": "abc"}'),
            "abc",
        )
        self.assertEqual(get_password_field("fallback"), "fallback")


class TotpTests(unittest.TestCase):
    def test_has_totp(self) -> None:
        resource = {"resource_type_id": "05ba5c75-504d-5ad6-819a-83af68867d86"}
        self.assertTrue(has_totp(resource))
        self.assertFalse(has_totp({"resource_type_id": "other"}))

    def test_extract_totp(self) -> None:
        secret = (
            '{"password": "x", "totp": {"secret_key": "JBSWY3DPEHPK3PXP", '
            '"algorithm": "SHA1", "digits": 6, "period": 30}}'
        )
        params = extract_totp(secret)
        assert params is not None
        self.assertEqual(params["secret_key"], "JBSWY3DPEHPK3PXP")
        self.assertEqual(params["digits"], 6)

    def test_generate_totp_stable_within_step(self) -> None:
        code_a = generate_totp("JBSWY3DPEHPK3PXP", timestamp=30)
        code_b = generate_totp("JBSWY3DPEHPK3PXP", timestamp=59)
        self.assertEqual(len(code_a), 6)
        self.assertEqual(code_a, code_b)

    def test_generate_totp_changes_over_time(self) -> None:
        now = int(time.time())
        code_a = generate_totp("JBSWY3DPEHPK3PXP", timestamp=now)
        code_b = generate_totp("JBSWY3DPEHPK3PXP", timestamp=now + 30)
        self.assertNotEqual(code_a, code_b)

    def test_generate_totp_accepts_grouped_and_unpadded_secrets(self) -> None:
        canonical = generate_totp("JBSWY3DPEHPK3PXP", timestamp=0)
        self.assertEqual(generate_totp("JBSW Y3DP EHPK 3PXP", timestamp=0), canonical)
        self.assertEqual(generate_totp("JBSW-Y3DP-EHPK-3PXP", timestamp=0), canonical)
        self.assertEqual(generate_totp("jbswy3dpehpk3pxp", timestamp=0), canonical)

    def test_generate_totp_rejects_invalid_parameters(self) -> None:
        with self.assertRaises(ValueError):
            generate_totp("JBSWY3DPEHPK3PXP", period=0, timestamp=0)
        with self.assertRaises(ValueError):
            generate_totp("JBSWY3DPEHPK3PXP", digits=0, timestamp=0)
        with self.assertRaises(ValueError):
            generate_totp("JBSWY3DPEHPK3PXP", algorithm="SHA999", timestamp=0)
        with self.assertRaises(ValueError):
            generate_totp("not!base32!", timestamp=0)

    def test_extract_totp_rejects_malformed_params(self) -> None:
        for totp in (
            {"secret_key": "JBSWY3DPEHPK3PXP", "period": 0},
            {"secret_key": "JBSWY3DPEHPK3PXP", "digits": "six"},
            {"secret_key": "JBSWY3DPEHPK3PXP", "algorithm": "SHA999"},
            {"secret_key": 42},
            {"algorithm": "SHA1"},
        ):
            secret = '{"password": "x", "totp": ' + json.dumps(totp) + "}"
            self.assertIsNone(extract_totp(secret))

    def test_get_password_field_coerces_non_string(self) -> None:
        self.assertEqual(get_password_field('{"password": 1234}'), "1234")
        self.assertEqual(get_password_field('{"password": null}'), "")


if __name__ == "__main__":
    unittest.main()