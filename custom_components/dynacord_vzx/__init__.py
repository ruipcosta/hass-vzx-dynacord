"""The Dynacord VZX integration."""

from typing import Any

from homeassistant.const import Platform
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers import device_registry as dr, entity_registry as er

from .const import DOMAIN
from .coordinator import VzxConfigEntry, VzxCoordinator

PLATFORMS = [Platform.MEDIA_PLAYER]


async def async_setup_entry(hass: HomeAssistant, entry: VzxConfigEntry) -> bool:
    """Set up a mixer from a config entry."""
    await _async_adopt_serial(hass, entry)

    coordinator = VzxCoordinator(hass, entry)
    await coordinator.async_config_entry_first_refresh()
    entry.runtime_data = coordinator

    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    return True


async def async_unload_entry(hass: HomeAssistant, entry: VzxConfigEntry) -> bool:
    """Unload a config entry. The coordinator closes the connection itself."""
    return await hass.config_entries.async_unload_platforms(entry, PLATFORMS)


async def _async_adopt_serial(hass: HomeAssistant, entry: VzxConfigEntry) -> None:
    """Move the device and entities to the serial number once it is known.

    A mixer that was added without a serial number is identified by its entry ID.
    """
    if (serial := entry.unique_id) is None:
        return

    prefix = f"{entry.entry_id}_"

    @callback
    def new_unique_id(entity: er.RegistryEntry) -> dict[str, Any] | None:
        if not entity.unique_id.startswith(prefix):
            return None
        return {"new_unique_id": f"{serial}_{entity.unique_id.removeprefix(prefix)}"}

    await er.async_migrate_entries(hass, entry.entry_id, new_unique_id)

    device_registry = dr.async_get(hass)
    for device in dr.async_entries_for_config_entry(device_registry, entry.entry_id):
        if (DOMAIN, entry.entry_id) in device.identifiers:
            device_registry.async_update_device(
                device.id, new_identifiers={(DOMAIN, serial)}
            )
