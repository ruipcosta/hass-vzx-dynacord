"""Diagnostics for the Dynacord VZX integration."""

from dataclasses import asdict
from typing import Any

from homeassistant.components.diagnostics import async_redact_data
from homeassistant.const import CONF_HOST
from homeassistant.core import HomeAssistant

from .coordinator import VzxConfigEntry


async def async_get_config_entry_diagnostics(
    hass: HomeAssistant, entry: VzxConfigEntry
) -> dict[str, Any]:
    """Return diagnostics for a config entry."""
    coordinator = entry.runtime_data
    return {
        "data": async_redact_data(entry.data, {CONF_HOST}),
        "options": dict(entry.options),
        "has_serial_number": entry.unique_id is not None,
        "connected": coordinator.client.connected,
        "state": async_redact_data(asdict(coordinator.data), {"name"}),
    }
