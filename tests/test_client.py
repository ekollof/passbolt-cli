"""Tests for client/commands lookup fallthrough behaviour."""

from __future__ import annotations

import unittest
from types import SimpleNamespace

from passbolt.api_response import APIError
from passbolt.client import PassboltClient
from passbolt.commands import resolve_resource

UUID = "a1b2c3d4-e5f6-7890-abcd-ef1234567890"


def bare_client(**attrs) -> PassboltClient:
    client = PassboltClient.__new__(PassboltClient)
    for key, value in attrs.items():
        object.__setattr__(client, key, value)
    return client


class FindByNameOrIdTests(unittest.TestCase):
    def test_api_error_falls_through_to_name_search(self) -> None:
        def missing(_rid: str):
            raise APIError("not found", status_code=404)

        client = bare_client(
            get_resource_by_id=missing,
            find_resource_by_name=lambda name: [{"id": "x", "name": name}],
        )
        result = client.find_resource_by_name_or_id(UUID)
        self.assertEqual(result, [{"id": "x", "name": UUID}])

    def test_auth_failure_does_not_fall_through(self) -> None:
        def auth_failed(_rid: str):
            raise Exception("Authentication failed: bad key")

        client = bare_client(
            get_resource_by_id=auth_failed,
            find_resource_by_name=lambda name: [{"id": "x", "name": name}],
        )
        with self.assertRaises(Exception):
            client.find_resource_by_name_or_id(UUID)


class ResolveResourceTests(unittest.TestCase):
    def _fake_client(self, get_by_id, find_by_name):
        return SimpleNamespace(
            get_resource_by_id=get_by_id, find_resources_by_name=find_by_name
        )

    def test_api_error_falls_through_to_name_lookup(self) -> None:
        def missing(_rid: str):
            raise APIError("not found", status_code=404)

        client = self._fake_client(missing, lambda name: [{"id": "1", "name": "GitHub"}])
        self.assertEqual(resolve_resource(client, UUID)["name"], "GitHub")  # type: ignore[arg-type]

    def test_authentication_failure_propagates(self) -> None:
        def auth_failed(_rid: str):
            raise Exception("Authentication failed: bad key")

        called: list[str] = []
        client = self._fake_client(
            auth_failed, lambda name: called.append(name) or [{"id": "1"}]
        )
        with self.assertRaises(Exception):
            resolve_resource(client, UUID)  # type: ignore[arg-type]
        self.assertEqual(called, [])


class AuthStateResetTests(unittest.TestCase):
    def test_failed_authentication_resets_partial_state(self) -> None:
        client = bare_client()
        client.config = SimpleNamespace(server_url="https://example.com", user_id=None)
        client.base_url = "https://example.com"
        state_no_user = SimpleNamespace(user_id=None)
        client.auth = SimpleNamespace(authenticate=lambda: state_no_user)
        client._auth_state = None
        client._http = None
        client._metadata = None
        with self.assertRaises(Exception):
            client._authenticate()
        self.assertIsNone(client._http)
        self.assertIsNone(client._auth_state)
        self.assertIsNone(client._metadata)


if __name__ == "__main__":
    unittest.main()
