"""Base entity for the Dynacord VZX integration."""

from typing import override

from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .const import CONF_FIRMWARE, DOMAIN, MANUFACTURER, MODEL
from .coordinator import VzxCoordinator
from .open_interface import ZoneState


class VzxZoneEntity(CoordinatorEntity[VzxCoordinator]):
    """An entity of one zone of a mixer."""

    _attr_has_entity_name = True

    def __init__(self, coordinator: VzxCoordinator, zone: int) -> None:
        """Initialize the entity."""
        super().__init__(coordinator)
        self._zone = zone
        entry = coordinator.config_entry
        identity = entry.unique_id or entry.entry_id
        self._attr_unique_id = f"{identity}_zone_{zone}"
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, identity)},
            name=coordinator.data.name or MODEL,
            manufacturer=MANUFACTURER,
            model=MODEL,
            serial_number=entry.unique_id,
            sw_version=entry.data.get(CONF_FIRMWARE),
        )

    @property
    def zone(self) -> ZoneState:
        """Return the state of the zone."""
        return self.coordinator.data.zones[self._zone]

    @property
    @override
    def available(self) -> bool:
        """Return whether the mixer is connected and ready."""
        return super().available and self.coordinator.data.ready
