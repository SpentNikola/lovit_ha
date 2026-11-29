"""Async client for the Lovit personal cabinet."""

from __future__ import annotations

import asyncio
from dataclasses import dataclass
from datetime import date
import math
from typing import Any
from uuid import uuid4

import aiohttp

from .const import AUTH_PATH, BASE_URL, PROFILE_PATH

REQUEST_TIMEOUT = aiohttp.ClientTimeout(total=30)
_HEADERS = {
    "Accept": "application/json",
    "Client-Name": "lovit-lk-web",
    "Client-Version": "0.1.0",
    "Client-Platform": "web",
}
_INVALID_LOGIN_CODES = frozenset({"AUTH_005", "AUTH_006", "AUTH_013"})


class LovitError(Exception):
    """Base error raised by the Lovit API client."""


class LovitAuthError(LovitError):
    """Raised when the login or password is rejected."""


class LovitConnectionError(LovitError):
    """Raised when the Lovit API cannot be reached or is temporarily unavailable."""


class _SessionExpired(LovitError):
    """Raised when the profile endpoint rejects the session token."""


def _as_amount(value: Any) -> float | None:
    """Read a finite amount in rubles."""
    if isinstance(value, bool) or not isinstance(value, (str, int, float)):
        return None
    try:
        amount = float(value)
    except (ValueError, OverflowError):
        return None
    return amount if math.isfinite(amount) else None


def _as_date(value: Any) -> date | None:
    """Read the calendar date from a date or timestamp sent by Lovit."""
    if not isinstance(value, str):
        return None
    try:
        return date.fromisoformat(value.strip()[:10])
    except ValueError:
        return None


@dataclass(slots=True)
class LovitAccountData:
    """Account snapshot returned by the home profile endpoint."""

    login: str | None
    balance: float | None
    payment: float | None
    paid_till: date | None
    days_to_off: int | None = None
    frozen: bool | None = None

    @property
    def paid_till_type(self) -> str | None:
        """Return the provider's estimate type for the block date."""
        return "estimated" if self.paid_till is not None else None

    @classmethod
    def from_api(cls, payload: dict[str, Any]) -> LovitAccountData:
        """Read the primary contract, balance, tariff price and estimated date."""
        contracts = payload.get("contracts")
        entries = (
            [item for item in contracts if isinstance(item, dict)]
            if isinstance(contracts, list)
            else []
        )
        contract = next(
            (item for item in entries if item.get("primary") is True),
            entries[0] if entries else {},
        )
        contract_id = contract.get("contractId")
        status = payload.get("accountStatus")
        tariff = payload.get("tariff")
        if not isinstance(status, dict) and not isinstance(tariff, dict):
            raise LovitError("Lovit profile does not contain account or tariff data")

        return cls(
            login=str(contract_id) if isinstance(contract_id, (str, int)) else None,
            balance=(
                _as_amount(status.get("balance")) if isinstance(status, dict) else None
            ),
            payment=(
                _as_amount(tariff.get("price")) if isinstance(tariff, dict) else None
            ),
            paid_till=(
                _as_date(status.get("estimatedBlockDate"))
                if isinstance(status, dict)
                else None
            ),
        )


class LovitClient:
    """Read account data using a bearer token scoped to this client."""

    def __init__(
        self,
        session: aiohttp.ClientSession,
        login: str,
        password: str,
    ) -> None:
        """Store the account credentials and initialise the session state."""
        self._session = session
        self._login = login
        self._password = password
        self._device_id = f"web_{uuid4()}"
        self._token: str | None = None
        self._lock = asyncio.Lock()

    async def async_close(self) -> None:
        """Close the underlying HTTP session."""
        await self._session.close()

    async def async_get_data(self) -> LovitAccountData:
        """Fetch the profile and sign in once if the previous token expired."""
        async with self._lock:
            if self._token is not None:
                try:
                    return await self._async_fetch_profile(self._token)
                except _SessionExpired:
                    self._token = None
            return await self._async_login()

    async def async_login(self) -> LovitAccountData:
        """Sign in and verify that the new token can read the account."""
        async with self._lock:
            return await self._async_login()

    async def _async_login(self) -> LovitAccountData:
        """Get a fresh token and verify it against the profile endpoint."""
        payload = await self._async_request(
            "POST",
            AUTH_PATH,
            body={
                "login": self._login,
                "password": self._password,
                "deviceId": self._device_id,
                "platform": "web",
            },
        )
        data = payload.get("data")
        token = data.get("token") if isinstance(data, dict) else None
        if not token:
            token = payload.get("session_token")
        if not isinstance(token, str) or not token.strip():
            raise LovitError("Lovit sign-in did not return a session token")

        self._token = token
        try:
            return await self._async_fetch_profile(token)
        except _SessionExpired as err:
            self._token = None
            raise LovitConnectionError(
                "Lovit rejected a newly issued session token"
            ) from err

    async def _async_fetch_profile(self, token: str) -> LovitAccountData:
        """Fetch the account data for the current session."""
        payload = await self._async_request("GET", PROFILE_PATH, token=token)
        data = payload.get("data")
        if not isinstance(data, dict):
            raise LovitError("Lovit did not return a profile")
        return LovitAccountData.from_api(data)

    async def _async_request(
        self,
        method: str,
        path: str,
        *,
        body: dict[str, str] | None = None,
        token: str | None = None,
    ) -> dict[str, Any]:
        """Send a request and classify provider failures without logging responses."""
        headers = dict(_HEADERS)
        if token is not None:
            headers["Authorization"] = f"Bearer {token}"
        try:
            async with self._session.request(
                method,
                BASE_URL + path,
                json=body,
                headers=headers,
                allow_redirects=False,
                timeout=REQUEST_TIMEOUT,
            ) as response:
                status = response.status
                if status == 429 or status >= 500:
                    raise LovitConnectionError(f"Lovit returned HTTP {status} for {path}")
                if token is not None and status == 401:
                    raise _SessionExpired
                try:
                    payload = await response.json()
                except (ValueError, aiohttp.ContentTypeError) as err:
                    raise LovitConnectionError(
                        f"Lovit returned an invalid JSON response for {path} (HTTP {status})"
                    ) from err
        except (aiohttp.ClientError, TimeoutError) as err:
            raise LovitConnectionError(f"Could not reach the Lovit API at {path}") from err

        if isinstance(payload, dict):
            error = payload.get("error")
            code = (
                error.get("errorId") if isinstance(error, dict) else payload.get("errorId")
            )
            if token is not None and code == "AUTH_001":
                raise _SessionExpired
            if path == AUTH_PATH and isinstance(code, str):
                if code in _INVALID_LOGIN_CODES:
                    raise LovitAuthError("Lovit rejected the login or password")
                if code == "AUTH_012":
                    raise LovitConnectionError("Lovit temporarily limited sign-in attempts")
            if 200 <= status < 300 and payload.get("success") is not False:
                return payload
        raise LovitConnectionError(f"Lovit API request failed for {path} (HTTP {status})")
