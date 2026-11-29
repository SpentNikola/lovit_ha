"""Diagnostics support for the Lovit integration."""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

from homeassistant.core import HomeAssistant

from .const import CONF_SCAN_INTERVAL, DEFAULT_SCAN_INTERVAL

if TYPE_CHECKING:
    from . import LovitConfigEntry


async def async_get_config_entry_diagnostics(
    hass: HomeAssistant, entry: LovitConfigEntry
) -> dict[str, Any]:
    """Report which account fields are available without exposing their values."""
    data = entry.runtime_data.data
    account: dict[str, Any] = {}
    if data is not None:
        account = {
            "has_contract": data.login is not None,
            "has_balance": data.balance is not None,
            "has_payment": data.payment is not None,
            "has_paid_till": data.paid_till is not None,
            "paid_till_type": data.paid_till_type,
        }

    return {
        "entry": {
            "scan_interval": entry.options.get(
                CONF_SCAN_INTERVAL, DEFAULT_SCAN_INTERVAL
            ),
        },
        "account": account,
    }
