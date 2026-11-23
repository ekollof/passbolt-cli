#!/usr/bin/env python3
"""Render a screenshot of the Passbolt TUI using fictional demo data.

The TUI is driven headlessly with Textual's test pilot and exported as SVG,
then converted to PNG. No Passbolt server, account, or GPG key is used; every
resource, username and password below is fake.

Usage (from the repository root, in an environment with the project deps)::

    python scripts/screenshot.py

    # Custom size / output
    python scripts/screenshot.py --columns 150 --rows 28 --output docs/tui.png

Converting the SVG requires one of: rsvg-convert, inkscape, or ImageMagick.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import shutil
import subprocess
import sys
import tempfile
import time
import uuid
from pathlib import Path
from typing import Any

from textual.widgets import DataTable

REPO_ROOT = Path(__file__).resolve().parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

import passbolt.tui as tui_module
from passbolt.config import PassboltConfig

# Password + TOTP resource type (v4), see passbolt.secret.TOTP_RESOURCE_TYPE_IDS
PASSWORD_TYPE_ID = "669f8c64-242a-59fb-92fc-81f660975fd3"
PASSWORD_TOTP_TYPE_ID = "8cca88d9-a3f6-56df-b860-3ef08de5c5c4"

# (name, username, uri, description, has_totp)
DEMO_RESOURCES: list[tuple[str, str, str, str, bool]] = [
    ("AWS Production", "ops@nimbus.example", "https://console.aws.amazon.com", "Break-glass account", False),
    ("Bank", "ada.lovelace", "https://bank.example.com", "", False),
    ("Cloudflare", "ada@nimbus.example", "https://dash.cloudflare.com", "", False),
    ("GitHub", "ada@nimbus.example", "https://github.com", "Work account", True),
    ("GitLab", "ada@nimbus.example", "https://gitlab.com", "", False),
    ("Gmail", "ada.lovelace@mail.example", "https://mail.google.com", "", True),
    ("Grafana", "admin", "https://grafana.nimbus.example", "", False),
    ("Home Assistant", "ada", "http://homeassistant.local:8123", "", False),
    ("NAS", "admin", "https://nas.local", "", False),
    ("Netflix", "family@example.com", "https://netflix.com", "", False),
    ("Production Database", "dbadmin", "postgres.nimbus.example:5432", "Read-only role", False),
    ("Proton Mail", "ada.lovelace@proton.example", "https://mail.proton.example", "", False),
    ("Router", "admin", "http://192.168.1.1", "", False),
    ("SSH (staging)", "deploy", "deploy@staging.nimbus.example", "", False),
    ("Work VPN", "ada@nimbus.example", "https://vpn.nimbus.example", "", True),
    ("Wifi (home)", "nimbus-house", "", "", False),
]

DEMO_PASSWORDS = [
    "Tr0ub4dor&3-nimbus",
    "correct-horse-battery-staple",
    "nimbus-lantern-42",
    "s3cret-demo-value",
    "not-a-real-password",
]

DEMO_TOTP_SECRET = "JBSWY3DPEHPK3PXP"  # example secret from RFC 4226 era demos


def build_demo_data() -> tuple[list[dict[str, Any]], dict[str, str]]:
    """Return (resources, secrets) for the fictional demo account."""
    resources: list[dict[str, Any]] = []
    secrets: dict[str, str] = {}
    for index, (name, username, uri, description, totp) in enumerate(DEMO_RESOURCES):
        resource_id = str(uuid.uuid5(uuid.NAMESPACE_URL, f"https://passbolt.example/demo/{name}"))
        resources.append(
            {
                "id": resource_id,
                "name": name,
                "username": username,
                "uri": uri,
                "description": description,
                "resource_type_id": PASSWORD_TOTP_TYPE_ID if totp else PASSWORD_TYPE_ID,
            }
        )
        secret = {"password": DEMO_PASSWORDS[index % len(DEMO_PASSWORDS)]}
        if totp:
            secret["totp"] = {
                "secret_key": DEMO_TOTP_SECRET,
                "algorithm": "SHA1",
                "digits": 6,
                "period": 30,
            }
        secrets[resource_id] = json.dumps(secret)
    return resources, secrets


class DemoClient:
    """Minimal stand-in for PassboltClient backed by fictional data."""

    def __init__(self) -> None:
        self.resources, self.secrets = build_demo_data()

    def list_resources(self) -> list[dict[str, Any]]:
        return sorted(self.resources, key=lambda resource: resource["name"].lower())

    def get_secret(self, resource_id: str) -> str:
        return self.secrets[resource_id]


def demo_config() -> PassboltConfig:
    return PassboltConfig(
        {
            "server_url": "https://passbolt.example.com",
            "username": "ada@nimbus.example",
            "private_key_path": "~/.passbolt/private_key.asc",
        }
    )


def convert_svg(svg_path: Path, png_path: Path, width: int) -> bool:
    """Convert an SVG to PNG with whatever converter is available."""
    if shutil.which("rsvg-convert"):
        subprocess.run(
            ["rsvg-convert", "-w", str(width), "-o", str(png_path), str(svg_path)],
            check=True,
        )
        return True
    if shutil.which("inkscape"):
        subprocess.run(
            [
                "inkscape",
                str(svg_path),
                "--export-type=png",
                f"--export-filename={png_path}",
                f"--export-width={width}",
            ],
            check=True,
            stdout=subprocess.DEVNULL,
        )
        return True
    if shutil.which("magick") or shutil.which("convert"):
        converter = "magick" if shutil.which("magick") else "convert"
        subprocess.run([converter, str(svg_path), str(png_path)], check=True)
        return True
    return False


async def capture(svg_path: Path, columns: int, rows: int) -> None:
    # Screenshots should not depend on the local wallpaper palette.
    tui_module.load_wallust_theme = lambda: None  # type: ignore[assignment]

    app = tui_module.PassboltTUI(DemoClient(), demo_config())  # type: ignore[arg-type]
    app.title = "passbolt tui"
    app.ENABLE_COMMAND_PALETTE = False

    async with app.run_test(size=(columns, rows)) as pilot:
        # Let the background resource load finish.
        for _ in range(50):
            await pilot.pause(0.1)
            if app.resources:
                break

        table = app.query_one("#resource-table", DataTable)
        if not table.row_count:
            raise SystemExit("Demo resources did not load")

        # Highlight the GitHub entry (it has a live TOTP code in the detail panel).
        for row, resource in enumerate(app.resources):
            if resource["name"] == "GitHub":
                table.move_cursor(row=row)
                break

        # Wait for the TOTP countdown to be mid-period so the progress bar
        # is roughly half filled in the screenshot.
        deadline = time.monotonic() + 32
        while time.monotonic() < deadline:
            await pilot.pause(0.2)
            remaining = 30 - (int(time.time()) % 30)
            detail = app.query_one("#detail", tui_module.ResourceDetail)
            if 13 <= remaining <= 17 and detail.totp_display:
                break

        svg_path.write_text(app.export_screenshot(title="passbolt tui"), encoding="utf-8")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--columns", type=int, default=150, help="terminal columns (default: 150)")
    parser.add_argument("--rows", type=int, default=28, help="terminal rows (default: 28)")
    parser.add_argument("--output", type=Path, default=Path("docs/tui.png"), help="PNG path")
    parser.add_argument(
        "--pixel-width", type=int, default=1600, help="width of the generated PNG in pixels"
    )
    parser.add_argument(
        "--keep-svg", action="store_true", help="keep the intermediate SVG next to the PNG"
    )
    args = parser.parse_args()

    args.output.parent.mkdir(parents=True, exist_ok=True)
    if args.keep_svg:
        svg_path = args.output.with_suffix(".svg")
        temp_dir = None
    else:
        temp_dir = tempfile.TemporaryDirectory()
        svg_path = Path(temp_dir.name) / "tui.svg"

    try:
        asyncio.run(capture(svg_path, args.columns, args.rows))
        if not convert_svg(svg_path, args.output, args.pixel_width):
            fallback = args.output.with_suffix(".svg")
            shutil.copyfile(svg_path, fallback)
            sys.exit(
                f"No SVG converter found (rsvg-convert, inkscape, or ImageMagick). "
                f"Wrote {fallback} instead."
            )
        print(f"Wrote {args.output}")
    finally:
        if temp_dir is not None:
            temp_dir.cleanup()


if __name__ == "__main__":
    main()
