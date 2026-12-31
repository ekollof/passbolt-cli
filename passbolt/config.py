"""Configuration handling for Passbolt CLI"""

from __future__ import annotations

import configparser
import os
import subprocess
from pathlib import Path
from typing import Any
from urllib.parse import urlparse


def _parse_bool(value: str | bool) -> bool:
    if isinstance(value, bool):
        return value
    return str(value).strip().lower() in {"1", "true", "yes", "on"}


def default_config_path() -> Path:
    """Return the default configuration file path."""
    env_path = os.environ.get("PASSBOLT_CONFIG")
    if env_path:
        return Path(env_path).expanduser()
    return Path("~/.config/passbolt/config.ini").expanduser()


class PassboltConfig:
    """Passbolt configuration wrapper"""

    def __init__(self, config_dict: dict[str, Any]) -> None:
        def _clean(key: str) -> str | None:
            value = config_dict.get(key)
            return str(value).strip() or None if value is not None else None

        self.server_url: str | None = _clean("server_url")
        self.username: str | None = _clean("username")
        private_key_path_str: str | None = _clean("private_key_path")
        self.user_fingerprint: str | None = _clean("user_fingerprint")
        self.user_id: str | None = _clean("user_id")
        self.auth_method: str = str(config_dict.get("auth_method") or "auto").lower().strip()
        self.verify_server: bool = _parse_bool(config_dict.get("verify_server", "false"))
        self.mfa_totp_secret: str | None = _clean("mfa_totp_secret")
        self._passphrase_config: str = str(config_dict.get("passphrase", "") or "")
        raw_timeout = config_dict.get("clipboard_timeout", "45")
        try:
            clipboard_timeout = int(raw_timeout)
        except (TypeError, ValueError) as exc:
            raise ValueError(
                f"clipboard_timeout must be an integer, got {raw_timeout!r}"
            ) from exc
        if clipboard_timeout < 0:
            raise ValueError("clipboard_timeout must not be negative")
        self.clipboard_timeout = clipboard_timeout

        if self.auth_method not in {"auto", "gpg", "jwt"}:
            raise ValueError("auth_method must be one of: auto, gpg, jwt")
        if self.auth_method == "jwt" and not self.user_id:
            raise ValueError("user_id is required when auth_method is jwt")

        # Validate required fields
        if not self.server_url:
            raise ValueError("server_url is required in configuration")
        parsed_url = urlparse(self.server_url)
        if parsed_url.scheme not in {"http", "https"} or not parsed_url.netloc:
            raise ValueError(
                f"server_url must be an http(s) URL, got {self.server_url!r}"
            )
        if not self.username:
            raise ValueError("username is required in configuration")
        if not private_key_path_str:
            raise ValueError("private_key_path is required in configuration")

        # Expand paths
        self.private_key_path: Path = Path(private_key_path_str).expanduser()

        # Ensure server URL doesn't end with slash
        self.server_url = self.server_url.rstrip("/")

    @property
    def passphrase(self) -> str:
        """Get passphrase, executing command if needed"""
        if self._passphrase_config.startswith("exec:"):
            # Extract and execute command
            command = self._passphrase_config[5:].strip()
            try:
                result = subprocess.run(
                    command, shell=True, capture_output=True, text=True, timeout=10
                )
                if result.returncode != 0:
                    raise ValueError(f"Passphrase command failed: {result.stderr}")
                # Return stdout, stripping trailing newlines
                return result.stdout.rstrip("\r\n")
            except subprocess.TimeoutExpired:
                raise ValueError("Passphrase command timed out")
            except ValueError:
                raise
            except Exception as e:
                raise ValueError(f"Failed to execute passphrase command: {e}")
        return self._passphrase_config

    @property
    def private_key(self) -> str:
        """Load and return the private key"""
        if not self.private_key_path.exists():
            raise FileNotFoundError(f"Private key not found at {self.private_key_path}")
        return self.private_key_path.read_text()


def load_config(config_path: Path | None = None) -> PassboltConfig:
    """Load configuration from INI file"""
    path = config_path or default_config_path()
    if not path.exists():
        raise FileNotFoundError(f"Configuration file not found: {path}")

    parser = configparser.ConfigParser(interpolation=None)
    parser.read(path)

    if "passbolt" not in parser:
        raise ValueError("Configuration file must contain [passbolt] section")

    config_dict = dict(parser["passbolt"])
    return PassboltConfig(config_dict)