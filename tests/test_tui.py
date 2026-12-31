"""Headless pilot tests for the TUI."""

from __future__ import annotations

import asyncio
import threading
import unittest

import passbolt.tui as tui_module
from passbolt.config import PassboltConfig

TOTP_TYPE = "8cca88d9-a3f6-56df-b860-3ef08de5c5c4"
RESOURCES = [
    {"id": "id-1", "name": "Plain", "username": "bob", "uri": "", "description": "",
     "resource_type_id": "other"},
    {"id": "id-2", "name": "Bracket [red]Entry", "username": "u[1]",
     "uri": "https://x.example", "description": "", "resource_type_id": TOTP_TYPE},
]
SECRETS = {
    "id-1": '{"password": "hunter2"}',
    "id-2": (
        '{"password": "p[a]ss!", "totp": {"secret_key": "JBSWY3DPEHPK3PXP", '
        '"algorithm": "SHA1", "digits": 6, "period": 30}}'
    ),
}


def demo_config() -> PassboltConfig:
    return PassboltConfig(
        {
            "server_url": "https://passbolt.example.com",
            "username": "a@b.c",
            "private_key_path": "/tmp/k.asc",
        }
    )


class DemoClient:
    def __init__(self, gate: threading.Event | None = None) -> None:
        self.gate = gate
        self.secret_calls: list[str] = []

    def list_resources(self):
        return RESOURCES

    def get_secret(self, resource_id: str) -> str:
        self.secret_calls.append(resource_id)
        if self.gate is not None:
            self.gate.wait(timeout=10)
        return SECRETS[resource_id]


async def wait_for_rows(app: tui_module.PassboltTUI, pilot, count: int) -> None:
    for _ in range(100):
        await pilot.pause(0.05)
        if app.query_one("#resource-table").row_count >= count:
            return
    raise AssertionError("resources did not load")


class MarkupEscapingTests(unittest.IsolatedAsyncioTestCase):
    async def test_secret_screen_renders_brackets_literally(self) -> None:
        original = tui_module.load_wallust_theme
        tui_module.load_wallust_theme = lambda: None  # type: ignore[assignment]
        try:
            app = tui_module.PassboltTUI(DemoClient(), demo_config())
            app.ENABLE_COMMAND_PALETTE = False
            async with app.run_test(size=(120, 30)) as pilot:
                await wait_for_rows(app, pilot, 2)
                table = app.query_one("#resource-table")
                table.move_cursor(row=1)
                await pilot.pause(0.5)
                app.action_show_secret()
                for _ in range(50):
                    await pilot.pause(0.1)
                    if len(app.screen_stack) > 1:
                        break
                self.assertGreater(len(app.screen_stack), 1)
                content = app.screen.query_one("#secret-content")
                rendered = str(content.render())
                self.assertIn("p[a]ss!", rendered)
                self.assertIn("Bracket [red]Entry", rendered)
        finally:
            tui_module.load_wallust_theme = original

    async def test_search_status_escapes_query_markup(self) -> None:
        original = tui_module.load_wallust_theme
        tui_module.load_wallust_theme = lambda: None  # type: ignore[assignment]
        try:
            app = tui_module.PassboltTUI(DemoClient(), demo_config())
            app.ENABLE_COMMAND_PALETTE = False
            async with app.run_test(size=(120, 30)) as pilot:
                await wait_for_rows(app, pilot, 2)
                await pilot.click("#search")
                for ch in "[red]":
                    await pilot.press(ch)
                await pilot.pause(0.3)
                status = app.query_one("#status-bar")
                self.assertIn("[red]", str(status.render()))
        finally:
            tui_module.load_wallust_theme = original


class TotpDisplayBlockingTests(unittest.IsolatedAsyncioTestCase):
    async def test_selecting_totp_row_does_not_block_ui(self) -> None:
        original = tui_module.load_wallust_theme
        tui_module.load_wallust_theme = lambda: None  # type: ignore[assignment]
        gate = threading.Event()  # unset: get_secret blocks until released
        client = DemoClient(gate=gate)
        app = tui_module.PassboltTUI(client, demo_config())
        app.ENABLE_COMMAND_PALETTE = False
        try:
            async with app.run_test(size=(120, 30)) as pilot:
                await wait_for_rows(app, pilot, 2)
                # Selecting the TOTP row must not freeze the UI thread while
                # the secret is fetched in the background.
                await asyncio.wait_for(pilot.press("down"), timeout=5)
                self.assertEqual(
                    (app.selected_resource or {}).get("name"), "Bracket [red]Entry"
                )
                gate.set()
                detail = app.query_one("#detail", tui_module.ResourceDetail)
                for _ in range(100):
                    await pilot.pause(0.1)
                    if detail.totp_display:
                        break
                self.assertTrue(detail.totp_display)
                self.assertIn("(", detail.totp_display)  # e.g. "123456 (18s)"
        finally:
            gate.set()
            tui_module.load_wallust_theme = original


if __name__ == "__main__":
    unittest.main()
