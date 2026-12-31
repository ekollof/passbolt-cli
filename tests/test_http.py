"""Tests for the authenticated HTTP transport."""

from __future__ import annotations

import unittest

import requests

from passbolt.http import AuthState, PassboltHTTPClient

SUCCESS = {"header": {"status": "success", "code": 200, "url": "/x"}, "body": []}


def make_jar(**cookies: str) -> requests.cookies.RequestsCookieJar:
    jar = requests.cookies.RequestsCookieJar()
    for name, value in cookies.items():
        jar.set(name, value)
    return jar


class FakeResponse:
    def __init__(self, payload, status_code=200, cookies=None):
        self._payload = payload
        self.status_code = status_code
        self.cookies = cookies if cookies is not None else make_jar()
        self.text = str(payload)

    def json(self):
        return self._payload

    def raise_for_status(self):
        if self.status_code >= 400:
            raise requests.exceptions.HTTPError(f"{self.status_code} error")


class FakeSession:
    """Queue-driven stand-in for requests.Session."""

    def __init__(self, items):
        self.items = list(items)
        self.calls: list[dict] = []
        self.cookies = make_jar()

    def request(self, method, url, params=None, json=None, headers=None, timeout=None):
        self.calls.append({"method": method, "params": params, "json": json})
        if not self.items:
            raise AssertionError("FakeSession ran out of queued responses")
        item = self.items.pop(0)
        if isinstance(item, Exception):
            raise item
        return item


def make_client(items, **state_kwargs):
    session = FakeSession(items)
    state = AuthState(session=session, csrf_token="csrf-0", **state_kwargs)
    return PassboltHTTPClient("https://example.com", state), state, session


def page(body, *, count, limit, page_no=1):
    return FakeResponse(
        {
            "header": {
                "status": "success",
                "code": 200,
                "url": "/resources.json",
                "pagination": {"count": count, "limit": limit, "page": page_no},
            },
            "body": body,
        }
    )


class PaginationTests(unittest.TestCase):
    def test_paginated_collects_all_pages(self) -> None:
        client, _state, session = make_client(
            [page([{"id": "1"}, {"id": "2"}], count=3, limit=2),
             page([{"id": "3"}], count=3, limit=2, page_no=2)]
        )
        result = client.request_paginated("GET", "/resources.json")
        self.assertEqual([r["id"] for r in result], ["1", "2", "3"])
        self.assertEqual([c["params"]["page"] for c in session.calls], [1, 2])

    def test_paginated_handles_mfa_challenge(self) -> None:
        mfa_payload = {
            "header": {"status": "error", "code": 403, "message": "MFA",
                       "url": "/mfa/verify/error.json"},
            "body": {"providers": {"totp": True}},
        }
        client, state, _session = make_client(
            [FakeResponse(mfa_payload, status_code=403),
             page([{"id": "1"}], count=1, limit=10)]
        )
        challenges: list = []
        state.handle_mfa = lambda challenge: challenges.append(challenge)
        result = client.request_paginated("GET", "/resources.json")
        self.assertEqual(result, [{"id": "1"}])
        self.assertEqual(len(challenges), 1)
        self.assertTrue(state.mfa_verified)

    def test_paginated_reauthenticates_on_401(self) -> None:
        unauthorized = {
            "header": {"status": "error", "code": 401, "message": "expired", "url": "/x"},
            "body": None,
        }
        client, state, _session = make_client(
            [FakeResponse(unauthorized, status_code=401),
             page([{"id": "1"}], count=1, limit=10)]
        )
        reauth_calls: list = []
        state.reauthenticate = lambda: reauth_calls.append(True)
        result = client.request_paginated("GET", "/resources.json")
        self.assertEqual(result, [{"id": "1"}])
        self.assertEqual(len(reauth_calls), 1)

    def test_paginated_tolerates_malformed_count(self) -> None:
        bad = FakeResponse(
            {
                "header": {"status": "success", "code": 200, "url": "/x",
                           "pagination": {"count": "lots", "limit": 2}},
                "body": [{"id": "1"}],
            }
        )
        client, _state, _session = make_client([bad])
        self.assertEqual(client.request_paginated("GET", "/resources.json"), [{"id": "1"}])


class RetryTests(unittest.TestCase):
    def test_get_retries_connection_errors(self) -> None:
        client, _state, session = make_client(
            [requests.exceptions.ConnectionError("down")] * 3
        )
        with self.assertRaises(Exception) as ctx:
            client.request("GET", "/users/me.json")
        self.assertIn("3 attempt(s)", str(ctx.exception))
        self.assertEqual(len(session.calls), 3)

    def test_post_is_not_retried(self) -> None:
        client, _state, session = make_client(
            [requests.exceptions.ConnectionError("down")] * 3
        )
        with self.assertRaises(Exception):
            client.request("POST", "/auth/jwt/refresh.json", json={"x": 1})
        self.assertEqual(len(session.calls), 1)


class CsrfTests(unittest.TestCase):
    def test_csrf_rotated_via_session_jar_is_picked_up(self) -> None:
        client, state, session = make_client([FakeResponse(SUCCESS)])
        session.cookies.set("csrfToken", "rotated")
        client.request("GET", "/users/me.json")
        self.assertEqual(state.csrf_token, "rotated")


if __name__ == "__main__":
    unittest.main()
