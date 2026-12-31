"""Tests for server-key fetching and JWT login response handling."""

from __future__ import annotations

import json
import unittest
from types import SimpleNamespace
from unittest.mock import MagicMock

from passbolt.api_response import APIError
from passbolt.auth import PassboltAuth
from passbolt.http import AuthState


def bare_auth(gpg=None) -> PassboltAuth:
    auth = PassboltAuth.__new__(PassboltAuth)
    auth.config = SimpleNamespace(
        server_url="https://example.com",
        user_id="user-1",
        auth_method="jwt",
        mfa_totp_secret=None,
        csrf_token=None,
    )
    auth.gpg = gpg or MagicMock()
    return auth


class FakeResponse:
    def __init__(self, payload, status_code=200, cookies=None):
        self._payload = payload
        self.status_code = status_code
        self.cookies = cookies or {}
        self.headers = {}

    def json(self):
        return self._payload

    def raise_for_status(self):
        pass


class FakeSession:
    def __init__(self, get_response=None, post_response=None):
        self._get_response = get_response
        self._post_response = post_response
        self.cookies = MagicMock()
        self.cookies.get.return_value = "csrf-token"

    def get(self, url, **kwargs):
        return self._get_response

    def post(self, url, **kwargs):
        return self._post_response


def envelope(body, status="success"):
    return {"header": {"status": status, "code": 200 if status == "success" else 400,
                        "message": "ok" if status == "success" else "broken",
                        "url": "/auth/verify.json"},
            "body": body}


class FetchServerKeyTests(unittest.TestCase):
    def test_error_envelope_raises_api_error_not_key_error(self) -> None:
        auth = bare_auth()
        session = FakeSession(get_response=FakeResponse(envelope(None, status="error")))
        with self.assertRaises(APIError):
            auth._fetch_server_key(session)  # type: ignore[arg-type]

    def test_missing_keydata_raises_value_error(self) -> None:
        auth = bare_auth()
        session = FakeSession(get_response=FakeResponse(envelope({"nope": 1})))
        with self.assertRaises(ValueError):
            auth._fetch_server_key(session)  # type: ignore[arg-type]

    def test_returns_keydata(self) -> None:
        auth = bare_auth()
        session = FakeSession(get_response=FakeResponse(envelope({"keydata": "KEY"})))
        self.assertEqual(auth._fetch_server_key(session), "KEY")  # type: ignore[arg-type]


class JwtLoginTests(unittest.TestCase):
    def test_missing_access_token_raises_value_error(self) -> None:
        gpg = MagicMock()
        gpg.fingerprint_from_armored.return_value = "SERVERFP"
        gpg.sign_and_encrypt.return_value = "encrypted-challenge"
        gpg.decrypt.return_value = json.dumps({"refresh_token": "r"})
        auth = bare_auth(gpg=gpg)
        session = FakeSession(
            get_response=FakeResponse(envelope({"keydata": "KEY"})),
            post_response=FakeResponse(envelope({"challenge": "encrypted-response"})),
        )
        state = AuthState(session=session)  # type: ignore[arg-type]
        with self.assertRaises(ValueError):
            auth._jwt_login(state)

    def test_access_token_stored(self) -> None:
        gpg = MagicMock()
        gpg.fingerprint_from_armored.return_value = "SERVERFP"
        gpg.sign_and_encrypt.return_value = "encrypted-challenge"
        gpg.decrypt.return_value = json.dumps(
            {"access_token": "acc", "refresh_token": "ref"}
        )
        auth = bare_auth(gpg=gpg)
        session = FakeSession(
            get_response=FakeResponse(envelope({"keydata": "KEY"})),
            post_response=FakeResponse(envelope({"challenge": "encrypted-response"})),
        )
        state = AuthState(session=session)  # type: ignore[arg-type]
        auth._jwt_login(state)
        self.assertEqual(state.jwt_access_token, "acc")
        self.assertEqual(state.jwt_refresh_token, "ref")


if __name__ == "__main__":
    unittest.main()
