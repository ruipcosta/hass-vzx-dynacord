"""Config flow for the Dynacord VZX integration."""

import logging
from typing import Any, override

import probatio

from homeassistant.config_entries import (
    ConfigEntry,
    ConfigFlow,
    ConfigFlowResult,
    OptionsFlowWithReload,
)
from homeassistant.const import CONF_HOST
from homeassistant.core import callback
from homeassistant.helpers.selector import (
    NumberSelector,
    NumberSelectorConfig,
    NumberSelectorMode,
    TextSelector,
)
from homeassistant.helpers.service_info.zeroconf import ZeroconfServiceInfo

from .const import (
    CONF_FIRMWARE,
    CONF_MAX_LEVEL,
    CONF_MIN_LEVEL,
    DEFAULT_MAX_LEVEL,
    DEFAULT_MIN_LEVEL,
    DOMAIN,
    MIN_RANGE_DB,
    MODEL,
)
from .discovery import MixerIdentity, async_find_identity, async_host_matches
from .open_interface import (
    MAX_LEVEL,
    MIN_LEVEL,
    MixerState,
    VzxConnectionError,
    VzxError,
    fetch_state,
)

_LOGGER = logging.getLogger(__name__)

HOST_SCHEMA = probatio.Schema({probatio.Required(CONF_HOST): TextSelector()})

_LEVEL_SELECTOR = NumberSelector(
    NumberSelectorConfig(
        min=MIN_LEVEL,
        max=MAX_LEVEL,
        step=1,
        unit_of_measurement="dB",
        mode=NumberSelectorMode.BOX,
    )
)
OPTIONS_SCHEMA = probatio.Schema(
    {
        probatio.Required(CONF_MIN_LEVEL, default=DEFAULT_MIN_LEVEL): _LEVEL_SELECTOR,
        probatio.Required(CONF_MAX_LEVEL, default=DEFAULT_MAX_LEVEL): _LEVEL_SELECTOR,
    }
)


class VzxConfigFlow(ConfigFlow, domain=DOMAIN):
    """Handle adding and changing a mixer."""

    VERSION = 1

    _host: str
    _identity: MixerIdentity

    @staticmethod
    @callback
    @override
    def async_get_options_flow(config_entry: ConfigEntry) -> VzxOptionsFlow:
        """Return the options flow."""
        return VzxOptionsFlow()

    async def async_step_user(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Add a mixer by host."""
        errors: dict[str, str] = {}
        if user_input is not None:
            host = user_input[CONF_HOST].strip()
            self._async_abort_entries_match({CONF_HOST: host})
            if state := await self._async_try_connect(host, errors):
                identity = await async_find_identity(self.hass, host)
                if identity:
                    await self.async_set_unique_id(
                        identity.serial, raise_on_progress=False
                    )
                    self._abort_if_unique_id_configured(updates={CONF_HOST: host})
                    if result := await self._async_adopt_entry(identity):
                        return result
                return self._async_create_mixer(host, state, identity)

        return self.async_show_form(
            step_id="user",
            data_schema=self.add_suggested_values_to_schema(HOST_SCHEMA, user_input),
            errors=errors,
        )

    @override
    async def async_step_zeroconf(
        self, discovery_info: ZeroconfServiceInfo
    ) -> ConfigFlowResult:
        """Handle a mixer found on the network."""
        identity = MixerIdentity.from_announcement(
            discovery_info.properties,
            [*discovery_info.addresses, discovery_info.host, discovery_info.hostname],
        )
        if identity is None:
            return self.async_abort(reason="not_supported")

        await self.async_set_unique_id(identity.serial)
        self._abort_if_unique_id_configured(
            updates={
                CONF_HOST: discovery_info.host,
                CONF_FIRMWARE: identity.firmware,
            }
        )
        if result := await self._async_adopt_entry(identity):
            return result

        name = discovery_info.name.partition(".")[0]
        try:
            await fetch_state(discovery_info.host)
        except VzxError:
            # Other products use the same service. A mixer whose Open Interface is
            # disabled cannot be told apart from them, except by its default name.
            if not name.lower().startswith("vzx"):
                return self.async_abort(reason="not_supported")

        self._host = discovery_info.host
        self._identity = identity
        self.context["title_placeholders"] = {"name": name}
        return await self.async_step_zeroconf_confirm()

    async def async_step_zeroconf_confirm(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Ask to add the discovered mixer."""
        errors: dict[str, str] = {}
        if user_input is not None and (
            state := await self._async_try_connect(self._host, errors)
        ):
            return self._async_create_mixer(self._host, state, self._identity)

        return self.async_show_form(
            step_id="zeroconf_confirm",
            description_placeholders=self.context["title_placeholders"],
            errors=errors,
        )

    async def async_step_reconfigure(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Change the host of a mixer."""
        entry = self._get_reconfigure_entry()
        errors: dict[str, str] = {}
        if user_input is not None:
            host = user_input[CONF_HOST].strip()
            if host != entry.data[CONF_HOST]:
                self._async_abort_entries_match({CONF_HOST: host})
            if await self._async_try_connect(host, errors):
                updates: dict[str, Any] = {CONF_HOST: host}
                unique_id = entry.unique_id
                if identity := await async_find_identity(self.hass, host):
                    await self.async_set_unique_id(
                        identity.serial, raise_on_progress=False
                    )
                    if unique_id is None:
                        self._abort_if_unique_id_configured()
                    else:
                        self._abort_if_unique_id_mismatch(reason="wrong_device")
                    unique_id = identity.serial
                    updates[CONF_FIRMWARE] = identity.firmware
                return self.async_update_reload_and_abort(
                    entry, unique_id=unique_id, data_updates=updates
                )

        return self.async_show_form(
            step_id="reconfigure",
            data_schema=self.add_suggested_values_to_schema(
                HOST_SCHEMA, user_input or entry.data
            ),
            errors=errors,
        )

    async def _async_try_connect(
        self, host: str, errors: dict[str, str]
    ) -> MixerState | None:
        """Return the state of a mixer, or set an error."""
        try:
            return await fetch_state(host)
        except VzxConnectionError as err:
            _LOGGER.debug("Cannot connect to %s: %s", host, err)
            errors["base"] = "cannot_connect"
        except VzxError as err:
            _LOGGER.debug("Unexpected response from %s: %s", host, err)
            errors["base"] = "not_supported"
        return None

    async def _async_adopt_entry(
        self, identity: MixerIdentity
    ) -> ConfigFlowResult | None:
        """Give an entry added without a serial number its serial number."""
        for entry in self._async_current_entries(include_ignore=False):
            if entry.unique_id is None and await async_host_matches(
                self.hass, entry.data[CONF_HOST], identity
            ):
                return self.async_update_reload_and_abort(
                    entry,
                    unique_id=identity.serial,
                    data_updates={CONF_FIRMWARE: identity.firmware},
                    reason="already_configured",
                )
        return None

    @callback
    def _async_create_mixer(
        self, host: str, state: MixerState, identity: MixerIdentity | None
    ) -> ConfigFlowResult:
        data = {CONF_HOST: host}
        if identity and identity.firmware:
            data[CONF_FIRMWARE] = identity.firmware
        return self.async_create_entry(title=state.name or MODEL, data=data)


class VzxOptionsFlow(OptionsFlowWithReload):
    """Handle the volume range."""

    async def async_step_init(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Set the volume range."""
        errors: dict[str, str] = {}
        if user_input is not None:
            if user_input[CONF_MAX_LEVEL] - user_input[CONF_MIN_LEVEL] >= MIN_RANGE_DB:
                return self.async_create_entry(data=user_input)
            errors["base"] = "range_too_small"

        return self.async_show_form(
            step_id="init",
            data_schema=self.add_suggested_values_to_schema(
                OPTIONS_SCHEMA, user_input or self.config_entry.options
            ),
            errors=errors,
            description_placeholders={"minimum_range": f"{MIN_RANGE_DB:.0f}"},
        )
