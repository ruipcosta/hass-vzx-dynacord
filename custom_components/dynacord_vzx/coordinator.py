"""Coordinator for the Dynacord VZX integration."""

from datetime import timedelta
import logging
from typing import override

from homeassistant.config_entries import ConfigEntry
from homeassistant.const import CONF_HOST
from homeassistant.core import CALLBACK_TYPE, HomeAssistant, callback
from homeassistant.helpers.event import async_call_later
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed

from .const import DOMAIN
from .open_interface import MixerState, VzxClient, VzxConnectionError, VzxError

_LOGGER = logging.getLogger(__name__)

# Changes are pushed. This catches changes the mixer does not push (ADR 0002).
REREAD_INTERVAL = timedelta(seconds=30)

# Dragging a fader pushes dozens of values per second.
PUSH_DELAY = 0.2

type VzxConfigEntry = ConfigEntry[VzxCoordinator]


class VzxCoordinator(DataUpdateCoordinator[MixerState]):
    """Keep the connection to a mixer and its state."""

    config_entry: VzxConfigEntry

    def __init__(self, hass: HomeAssistant, entry: VzxConfigEntry) -> None:
        """Initialize the coordinator."""
        super().__init__(
            hass,
            _LOGGER,
            config_entry=entry,
            name=entry.title,
            update_interval=REREAD_INTERVAL,
        )
        self.client = VzxClient(
            entry.data[CONF_HOST],
            on_update=self._handle_push,
            on_disconnect=self._handle_disconnect,
        )
        self._cancel_push: CALLBACK_TYPE | None = None

    @override
    async def _async_update_data(self) -> MixerState:
        """Reread all values, connecting first if needed."""
        try:
            if self.client.connected:
                return await self.client.refresh()
            return await self.client.connect()
        except VzxError as err:
            raise UpdateFailed(
                translation_domain=DOMAIN,
                translation_key="cannot_connect",
                translation_placeholders={"error": str(err)},
            ) from err

    @override
    async def async_shutdown(self) -> None:
        """Stop updating and close the connection."""
        await super().async_shutdown()
        self._async_cancel_push()
        await self.client.close()

    @callback
    def async_publish(self) -> None:
        """Publish the current state of the client now."""
        self._async_cancel_push()
        if not self.client.connected:
            return
        # Not async_set_updated_data: it would postpone the next reread.
        self.data = self.client.state
        self.async_update_listeners()

    @callback
    def _async_cancel_push(self) -> None:
        if self._cancel_push:
            self._cancel_push()
            self._cancel_push = None

    @callback
    def _handle_push(self) -> None:
        """Publish pushed values together, shortly after the first one."""
        if self._cancel_push is None:
            self._cancel_push = async_call_later(
                self.hass, PUSH_DELAY, lambda _now: self.async_publish()
            )

    @callback
    def _handle_disconnect(self, err: VzxConnectionError) -> None:
        """Mark the mixer unavailable and reconnect."""
        self._async_cancel_push()
        self.async_set_update_error(err)
        self.config_entry.async_create_background_task(
            self.hass, self.async_request_refresh(), f"{DOMAIN} reconnect"
        )
