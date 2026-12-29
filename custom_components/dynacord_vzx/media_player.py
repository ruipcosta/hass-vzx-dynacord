"""Media players for the zones of a Dynacord VZX mixer."""

from collections.abc import Coroutine
from typing import Any, override

from homeassistant.components.media_player import (
    MediaPlayerDeviceClass,
    MediaPlayerEntity,
    MediaPlayerEntityFeature,
    MediaPlayerState,
)
from homeassistant.core import HomeAssistant, callback
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from .const import (
    CONF_MAX_LEVEL,
    CONF_MIN_LEVEL,
    DEFAULT_MAX_LEVEL,
    DEFAULT_MIN_LEVEL,
    DOMAIN,
)
from .coordinator import VzxConfigEntry, VzxCoordinator
from .entity import VzxZoneEntity
from .open_interface import VzxError
from .volume import VolumeRange

PARALLEL_UPDATES = 0


async def async_setup_entry(
    hass: HomeAssistant,
    entry: VzxConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Set up a media player for each zone."""
    coordinator = entry.runtime_data
    volume_range = VolumeRange(
        entry.options.get(CONF_MIN_LEVEL, DEFAULT_MIN_LEVEL),
        entry.options.get(CONF_MAX_LEVEL, DEFAULT_MAX_LEVEL),
    )
    async_add_entities(
        VzxZoneMediaPlayer(coordinator, zone, volume_range)
        for zone in coordinator.data.zones
    )


class VzxZoneMediaPlayer(VzxZoneEntity, MediaPlayerEntity):
    """A zone of a mixer.

    The mixer does not report whether a zone is playing, so it is always on.
    """

    _attr_device_class = MediaPlayerDeviceClass.SPEAKER
    _attr_state = MediaPlayerState.ON
    _attr_supported_features = (
        MediaPlayerEntityFeature.VOLUME_SET
        | MediaPlayerEntityFeature.VOLUME_STEP
        | MediaPlayerEntityFeature.VOLUME_MUTE
    )

    def __init__(
        self, coordinator: VzxCoordinator, zone: int, volume_range: VolumeRange
    ) -> None:
        """Initialize the media player."""
        super().__init__(coordinator, zone)
        self._volume_range = volume_range
        self._attr_volume_step = volume_range.step
        self._update_attrs()

    @callback
    def _update_attrs(self) -> None:
        zone = self.zone
        self._attr_name = zone.name or f"Zone {self._zone}"
        self._attr_volume_level = self._volume_range.to_volume(zone.level)
        self._attr_is_volume_muted = zone.mute

    @callback
    @override
    def _handle_coordinator_update(self) -> None:
        self._update_attrs()
        super()._handle_coordinator_update()

    @override
    async def async_set_volume_level(self, volume: float) -> None:
        """Set the volume. A muted zone stays muted."""
        await self._async_command(
            self.coordinator.client.set_zone_level(
                self._zone, self._volume_range.to_level(volume)
            )
        )

    @override
    async def async_mute_volume(self, mute: bool) -> None:
        """Mute or unmute the zone."""
        await self._async_command(
            self.coordinator.client.set_zone_mute(self._zone, mute)
        )

    async def _async_command(self, command: Coroutine[Any, Any, None]) -> None:
        """Run a command and publish its result."""
        try:
            await command
        except VzxError as err:
            raise HomeAssistantError(
                translation_domain=DOMAIN,
                translation_key="command_failed",
                translation_placeholders={"error": str(err)},
            ) from err
        self.coordinator.async_publish()
