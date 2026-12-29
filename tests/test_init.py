"""Test setup, unloading, identity upgrades and diagnostics."""

import json

from pytest_homeassistant.common import MockConfigEntry

from custom_components.dynacord_vzx.const import DOMAIN
from custom_components.dynacord_vzx.diagnostics import (
    async_get_config_entry_diagnostics,
)
from homeassistant.config_entries import ConfigEntryState
from homeassistant.const import CONF_HOST
from homeassistant.core import HomeAssistant
from homeassistant.helpers import device_registry as dr, entity_registry as er

from .conftest import HOST, SERIAL
from .fake_mixer import FakeMixer


async def test_unload(
    hass: HomeAssistant, mixer: FakeMixer, setup: MockConfigEntry
) -> None:
    """Test that unloading closes the connection."""
    client = setup.runtime_data.client
    assert await hass.config_entries.async_unload(setup.entry_id)
    assert setup.state is ConfigEntryState.NOT_LOADED
    assert not client.connected
    assert mixer.connections == 1


async def test_retry(
    hass: HomeAssistant, mixer: FakeMixer, entry: MockConfigEntry
) -> None:
    """Test that setup is retried when the mixer is not reachable."""
    await mixer.stop()
    assert not await hass.config_entries.async_setup(entry.entry_id)
    assert entry.state is ConfigEntryState.SETUP_RETRY


async def test_adopt_serial(
    hass: HomeAssistant,
    mixer: FakeMixer,
    entity_registry: er.EntityRegistry,
    device_registry: dr.DeviceRegistry,
) -> None:
    """Test that entities and device are kept when the serial becomes known."""
    entry = MockConfigEntry(domain=DOMAIN, title="Mixer", data={CONF_HOST: HOST})
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()

    def ids() -> dict[str, str]:
        entities = er.async_entries_for_config_entry(entity_registry, entry.entry_id)
        return {e.id: e.unique_id for e in entities}

    before = ids()
    assert set(before.values()) == {f"{entry.entry_id}_zone_{z}" for z in range(1, 9)}
    device = dr.async_entries_for_config_entry(device_registry, entry.entry_id)[0]

    hass.config_entries.async_update_entry(entry, unique_id=SERIAL)
    assert await hass.config_entries.async_reload(entry.entry_id)
    await hass.async_block_till_done()

    after = ids()
    assert after.keys() == before.keys()
    assert set(after.values()) == {f"{SERIAL}_zone_{z}" for z in range(1, 9)}
    devices = dr.async_entries_for_config_entry(device_registry, entry.entry_id)
    assert [d.id for d in devices] == [device.id]
    assert devices[0].identifiers == {(DOMAIN, SERIAL)}


async def test_diagnostics(hass: HomeAssistant, setup: MockConfigEntry) -> None:
    """Test that diagnostics contain the state but nothing sensitive."""
    result = await async_get_config_entry_diagnostics(hass, setup)
    assert result["connected"] is True
    assert result["state"]["zones"][1]["level"] == -30.0
    text = json.dumps(result)
    assert HOST not in text
    assert SERIAL not in text
    assert "VZX-ABCDEF" not in text
