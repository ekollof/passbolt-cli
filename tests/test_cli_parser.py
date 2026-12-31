"""Tests for CLI argument parsing."""

from __future__ import annotations

import io
import unittest
from contextlib import redirect_stdout

from passbolt.argv import KNOWN_COMMANDS, inject_default_copy_command
from passbolt.cli import build_parser


class DefaultCopyInjectionTests(unittest.TestCase):
    def test_injects_copy_for_bare_name(self) -> None:
        result = inject_default_copy_command(["passbolt", "my-login"])
        self.assertEqual(result, ["passbolt", "copy", "my-login"])

    def test_injects_copy_after_global_flags(self) -> None:
        result = inject_default_copy_command(
            ["passbolt", "-q", "-c", "~/.config/passbolt/config.ini", "my-login"]
        )
        self.assertEqual(
            result,
            ["passbolt", "-q", "-c", "~/.config/passbolt/config.ini", "copy", "my-login"],
        )

    def test_leaves_explicit_commands(self) -> None:
        result = inject_default_copy_command(["passbolt", "search", "api"])
        self.assertEqual(result, ["passbolt", "search", "api"])

    def test_known_commands_complete(self) -> None:
        self.assertIn("list", KNOWN_COMMANDS)


class GlobalFlagParsingTests(unittest.TestCase):
    def test_flags_before_subcommand_are_preserved(self) -> None:
        args = build_parser().parse_args(
            ["-c", "custom.ini", "-q", "copy", "gmail"]
        )
        self.assertEqual(args.config, "custom.ini")
        self.assertTrue(args.quiet)
        self.assertEqual(args.command, "copy")

    def test_flags_after_subcommand_are_preserved(self) -> None:
        args = build_parser().parse_args(
            ["copy", "-c", "custom.ini", "-q", "gmail"]
        )
        self.assertEqual(args.config, "custom.ini")
        self.assertTrue(args.quiet)

    def test_flag_defaults_absent_without_flags(self) -> None:
        args = build_parser().parse_args(["list"])
        self.assertIsNone(getattr(args, "config", None))
        self.assertFalse(getattr(args, "quiet", False))

    def test_version_flag_prints_and_exits_zero(self) -> None:
        out = io.StringIO()
        with redirect_stdout(out), self.assertRaises(SystemExit) as ctx:
            build_parser().parse_args(["--version"])
        self.assertEqual(ctx.exception.code, 0)
        self.assertIn("passbolt-cli", out.getvalue())


if __name__ == "__main__":
    unittest.main()