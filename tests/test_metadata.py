"""Tests for metadata normalization helpers."""

from __future__ import annotations

import unittest
from unittest.mock import MagicMock

from passbolt.metadata import MetadataService, _resource_uri


class MetadataHelperTests(unittest.TestCase):
    def test_resource_uri_prefers_uri_field(self) -> None:
        self.assertEqual(_resource_uri({"uri": "https://example.com"}), "https://example.com")

    def test_resource_uri_falls_back_to_uris_array(self) -> None:
        self.assertEqual(
            _resource_uri({"uris": ["https://first.example", "https://second.example"]}),
            "https://first.example",
        )

    def test_normalize_v4_resource_unchanged(self) -> None:
        service = MetadataService(MagicMock(), MagicMock(), "user-id")
        resource = {"id": "1", "name": "GitHub", "username": "alice"}
        self.assertEqual(service.normalize_resource(resource), resource)

    def test_one_bad_resource_does_not_break_bulk_normalize(self) -> None:
        service = MetadataService(MagicMock(), MagicMock(), "user-id")
        service.gpg.decrypt.side_effect = [
            ValueError("bad decrypt"),
            '{"name": "Ok", "username": "alice", "uri": "https://example.com"}',
        ]
        resources = [
            {"id": "bad", "metadata": "cipher-1", "metadata_key_type": "user_key"},
            {"id": "good", "metadata": "cipher-2", "metadata_key_type": "user_key"},
        ]
        normalized = service.normalize_resources(resources)
        self.assertEqual(len(normalized), 2)
        self.assertEqual(normalized[0]["metadata"], "cipher-1")  # kept as-is
        self.assertEqual(normalized[1]["name"], "Ok")

    def test_prefetch_tolerates_non_dict_entries(self) -> None:
        http = MagicMock()
        http.request.return_value = ["junk", 42, {"data": "cipher"}, {"nope": True}]
        gpg = MagicMock()
        gpg.decrypt.return_value = "not json"
        service = MetadataService(http, gpg, "user-id")
        self.assertEqual(service.prefetch_session_keys(), 0)


if __name__ == "__main__":
    unittest.main()