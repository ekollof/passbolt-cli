"""Authenticated HTTP transport for the Passbolt API."""

from __future__ import annotations

import time
from dataclasses import dataclass, field
from typing import Any, Callable
from urllib.parse import urljoin

import requests

from passbolt.api_response import (
    APIError,
    MFARequiredError,
    ensure_success,
    extract_header,
    is_mfa_challenge,
    pagination_info,
)

REQUEST_TIMEOUT = 30
MAX_RETRIES = 3
RETRY_BACKOFF = 1.0
# Only idempotent methods are retried on connection errors; retrying a POST
# whose response was lost could repeat a non-idempotent operation.
_IDEMPOTENT_METHODS = frozenset({"GET", "HEAD", "OPTIONS"})


def _parse_int(value: Any, default: int) -> int:
    try:
        return int(value)
    except (TypeError, ValueError):
        return default


@dataclass
class AuthState:
    """Mutable authentication state shared across requests."""

    session: requests.Session
    auth_method: str = "gpg"
    csrf_token: str | None = None
    jwt_access_token: str | None = None
    jwt_refresh_token: str | None = None
    user_id: str | None = None
    mfa_verified: bool = False
    reauthenticate: Callable[[], None] | None = field(default=None, repr=False)
    handle_mfa: Callable[[dict[str, Any] | None], None] | None = field(
        default=None, repr=False
    )


class PassboltHTTPClient:
    """HTTP client that adds CSRF, cookies, JWT, MFA, and pagination."""

    def __init__(self, base_url: str, auth_state: AuthState) -> None:
        self.base_url = base_url.rstrip("/")
        self.auth = auth_state

    def _update_csrf_from_response(self, response: requests.Response) -> None:
        for cookie in response.cookies:
            if cookie.name == "csrfToken":
                self.auth.csrf_token = cookie.value

        # The session jar also reflects cookies set across redirects, where
        # response.cookies only carries the final response's cookies.
        jar_token = self.auth.session.cookies.get("csrfToken")
        if jar_token:
            self.auth.csrf_token = jar_token

    def _prepare_headers(self, headers: dict[str, str] | None = None) -> dict[str, str]:
        prepared = {
            "Accept": "application/json",
            "Content-Type": "application/json",
        }
        if headers:
            prepared.update(headers)

        if self.auth.csrf_token:
            prepared["X-CSRF-Token"] = self.auth.csrf_token

        if self.auth.jwt_access_token:
            prepared["Authorization"] = f"Bearer {self.auth.jwt_access_token}"

        return prepared

    def _request_payload(
        self,
        method: str,
        endpoint: str,
        *,
        params: dict[str, Any] | None = None,
        json: Any | None = None,
        timeout: int = REQUEST_TIMEOUT,
        allow_mfa_retry: bool = True,
        allow_reauth: bool = True,
    ) -> Any:
        """Fetch and return the raw JSON payload, handling MFA and re-auth."""
        url = urljoin(self.base_url + "/", endpoint.lstrip("/"))
        attempts = MAX_RETRIES if method.upper() in _IDEMPOTENT_METHODS else 1
        last_exception: Exception | None = None

        for attempt in range(attempts):
            try:
                response = self.auth.session.request(
                    method,
                    url,
                    params=params,
                    json=json,
                    headers=self._prepare_headers(),
                    timeout=timeout,
                )
                self._update_csrf_from_response(response)

                payload: Any
                try:
                    payload = response.json()
                except ValueError:
                    response.raise_for_status()
                    raise APIError(
                        "API returned a non-JSON response",
                        status_code=response.status_code,
                        url=endpoint,
                        body=response.text[:500],
                    ) from None

                header = extract_header(payload)
                if is_mfa_challenge(header):
                    if not allow_mfa_retry or self.auth.handle_mfa is None:
                        raise MFARequiredError(
                            str(header.get("message", "MFA verification required")),
                            status_code=header.get("code"),
                            url=str(header.get("url", "")),
                            body=payload.get("body") if isinstance(payload, dict) else payload,
                        )
                    self.auth.handle_mfa(
                        payload.get("body") if isinstance(payload, dict) else None
                    )
                    self.auth.mfa_verified = True
                    return self._request_payload(
                        method,
                        endpoint,
                        params=params,
                        json=json,
                        timeout=timeout,
                        allow_mfa_retry=False,
                        allow_reauth=allow_reauth,
                    )

                if response.status_code == 401 and allow_reauth:
                    if self.auth.reauthenticate is not None:
                        self.auth.reauthenticate()
                        return self._request_payload(
                            method,
                            endpoint,
                            params=params,
                            json=json,
                            timeout=timeout,
                            allow_mfa_retry=allow_mfa_retry,
                            allow_reauth=False,
                        )

                return payload
            except (requests.exceptions.ConnectionError, requests.exceptions.Timeout) as exc:
                last_exception = exc
                if attempt < attempts - 1:
                    time.sleep(RETRY_BACKOFF * (2**attempt))

        raise APIError(
            f"Request failed after {attempts} attempt(s): {last_exception}",
            url=endpoint,
        )

    def request(
        self,
        method: str,
        endpoint: str,
        *,
        params: dict[str, Any] | None = None,
        json: Any | None = None,
        timeout: int = REQUEST_TIMEOUT,
        allow_mfa_retry: bool = True,
        allow_reauth: bool = True,
    ) -> Any:
        """Make an authenticated API request and return the parsed JSON body."""
        payload = self._request_payload(
            method,
            endpoint,
            params=params,
            json=json,
            timeout=timeout,
            allow_mfa_retry=allow_mfa_retry,
            allow_reauth=allow_reauth,
        )
        return ensure_success(payload)

    def request_paginated(
        self,
        method: str,
        endpoint: str,
        *,
        params: dict[str, Any] | None = None,
        json: Any | None = None,
    ) -> list[Any]:
        """Fetch all pages for a paginated collection endpoint."""
        query = dict(params or {})
        page = _parse_int(query.pop("page", 1), 1) or 1
        collected: list[Any] = []

        while True:
            page_params = dict(query)
            page_params["page"] = page
            payload = self._request_payload(
                method,
                endpoint,
                params=page_params,
                json=json,
                timeout=REQUEST_TIMEOUT,
            )
            body = ensure_success(payload)
            if not isinstance(body, list):
                return body if body is not None else []

            collected.extend(body)
            pagination = pagination_info(extract_header(payload))
            if not pagination:
                break

            total = _parse_int(pagination.get("count"), len(collected))
            limit = _parse_int(pagination.get("limit"), 0)
            if not limit or len(collected) >= total or not body:
                break
            if page >= (total + limit - 1) // limit:
                break
            page += 1

        return collected
