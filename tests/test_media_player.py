"""Test the zone media players."""

from datetime import timedelta
from typing import Any

import pytest
from pytest_homeassistant.common import MockConfigEntry, async_fire_time_changed

from custom_components.dynacord_vzx.const import CONF_MAX_LEVEL, CONF_MIN_LEVEL, DOMAIN
from homeassistant.components.media_player import (
    ATTR_MEDIA_VOLUME_LEVEL,
    ATTR_MEDIA_VOLUME_MUTED,
    DOMAIN as MP_DOMAIN,
)
from homeassistant.const import (
    ATTR_ENTITY_ID,
    ATTR_FRIENDLY_NAME,
    SERVICE_VOLUME_DOWN,
    SERVICE_VOLUME_MUTE,
    SERVICE_VOLUME_SET,
    SERVICE_VOLUME_UP,
    STATE_ON,
    STATE_UNAVAILABLE,
)
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers import device_registry as dr, entity_registry as er
from homeassistant.util import dt as dt_util

from .conftest import FIRMWARE, SERIAL
from .fake_mixer import FakeMixer
from .test_open_interface import wait_for

ZONE_1 = "media_player.vzx_abcdef_zone_1"


async def call(hass: HomeAssistant, service: str, **data: Any) -> None:
    """Call a media player action on zone 1."""
    await hass.services.async_call(
        MP_DOMAIN, service, {ATTR_ENTITY_ID: ZONE_1, **data}, blocking=True
    )


def volume(hass: HomeAssistant) -> float:
    """Return the volume of zone 1."""
    return hass.states.get(ZONE_1).attributes[ATTR_MEDIA_VOLUME_LEVEL]


async def test_entities(
    hass: HomeAssistant,
    setup: MockConfigEntry,
    entity_registry: er.EntityRegistry,
    device_registry: dr.DeviceRegistry,
) -> None:
    """Test the entities and device of a mixer."""
    entities = er.async_entries_for_config_entry(entity_registry, setup.entry_id)
    assert {e.unique_id for e in entities} == {
        f"{SERIAL}_zone_{zone}" for zone in range(1, 9)
    }
    device = device_registry.async_get(entities[0].device_id)
    assert device.identifiers == {(DOMAIN, SERIAL)}
    assert (device.name, device.manufacturer, device.model) == (
        "VZX-ABCDEF",
        "Dynacord",
        "VZX-8",
    )
    assert (device.serial_number, device.sw_version) == (SERIAL, FIRMWARE)

    state = hass.states.get(ZONE_1)
    assert state.state == STATE_ON
    assert state.attributes[ATTR_MEDIA_VOLUME_LEVEL] == 0.5
    assert state.attributes[ATTR_MEDIA_VOLUME_MUTED] is False


async def test_volume_and_mute(
    hass: HomeAssistant, mixer: FakeMixer, setup: MockConfigEntry
) -> None:
    """Test that the volume never changes the mute."""
    await call(hass, SERVICE_VOLUME_MUTE, is_volume_muted=True)
    assert hass.states.get(ZONE_1).attributes[ATTR_MEDIA_VOLUME_MUTED] is True

    await call(hass, SERVICE_VOLUME_SET, volume_level=0.75)
    assert mixer.values["device/zone/1/level"] == -15.0
    assert mixer.values["device/zone/1/mute"] is True
    assert volume(hass) == 0.75

    await call(hass, SERVICE_VOLUME_UP)
    assert mixer.values["device/zone/1/level"] == -13.0
    await call(hass, SERVICE_VOLUME_DOWN)
    await call(hass, SERVICE_VOLUME_DOWN)
    assert mixer.values["device/zone/1/level"] == -17.0

    await call(hass, SERVICE_VOLUME_SET, volume_level=0)
    assert mixer.values["device/zone/1/level"] == -100.0
    assert mixer.values["device/zone/2/level"] == -30.0

    await call(hass, SERVICE_VOLUME_MUTE, is_volume_muted=False)
    assert mixer.values["device/zone/1/mute"] is False


async def test_volume_range_option(
    hass: HomeAssistant, mixer: FakeMixer, entry: MockConfigEntry
) -> None:
    """Test a custom volume range."""
    hass.config_entries.async_update_entry(
        entry, options={CONF_MIN_LEVEL: -30, CONF_MAX_LEVEL: 10}
    )
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    assert volume(hass) == 0
    await call(hass, SERVICE_VOLUME_SET, volume_level=1)
    assert mixer.values["device/zone/1/level"] == 10.0


async def test_pushes_are_combined(
    hass: HomeAssistant, mixer: FakeMixer, setup: MockConfigEntry
) -> None:
    """Test that dragging a fader does not flood the state machine."""
    changes = []
    hass.bus.async_listen(
        "state_changed",
        lambda event: changes.append(event.data["new_state"]),
    )
    for level in range(-29, 0):
        mixer.change("device/zone/1/level", float(level))
    client = setup.runtime_data.client
    await wait_for(lambda: client.state.zones[1].level == -1.0)
    async_fire_time_changed(hass, fire_all=True)
    await hass.async_block_till_done()
    assert volume(hass) == pytest.approx(59 / 60)
    assert len(changes) == 1


async def test_name_follows_mixer(
    hass: HomeAssistant,
    mixer: FakeMixer,
    setup: MockConfigEntry,
    entity_registry: er.EntityRegistry,
) -> None:
    """Test that renaming a zone keeps the entity ID and names set by the user."""
    entity_registry.async_update_entity(
        "media_player.vzx_abcdef_zone_2", name="My zone"
    )
    mixer.change("device/zone/1/name", "Bar")
    mixer.change("device/zone/2/name", "Lounge")
    mixer.change("device/zone/3/name", "")
    client = setup.runtime_data.client
    await wait_for(lambda: client.state.zones[3].name == "")
    async_fire_time_changed(hass, fire_all=True)
    await hass.async_block_till_done()

    assert hass.states.get(ZONE_1).attributes[ATTR_FRIENDLY_NAME].endswith("Bar")
    assert entity_registry.async_get(ZONE_1).original_name == "Bar"
    zone_2 = hass.states.get("media_player.vzx_abcdef_zone_2")
    assert zone_2.attributes[ATTR_FRIENDLY_NAME].endswith("My zone")
    zone_3 = hass.states.get("media_player.vzx_abcdef_zone_3")
    assert zone_3.attributes[ATTR_FRIENDLY_NAME].endswith("Zone 3")


async def test_reread_finds_unpushed_change(
    hass: HomeAssistant,
    mixer: FakeMixer,
    setup: MockConfigEntry,
) -> None:
    """Test that the periodic reread catches changes that were not pushed."""
    mixer.change("device/zone/1/level", -60.0, push=False)
    async_fire_time_changed(hass, dt_util.utcnow() + timedelta(seconds=31))
    client = setup.runtime_data.client
    await wait_for(lambda: client.state.zones[1].level == -60.0)
    await hass.async_block_till_done()
    assert volume(hass) == 0


async def test_not_ready(
    hass: HomeAssistant, mixer: FakeMixer, setup: MockConfigEntry
) -> None:
    """Test that zones are unavailable while the mixer is not ready."""
    client = setup.runtime_data.client
    for ready, expected in ((False, STATE_UNAVAILABLE), (True, STATE_ON)):
        mixer.change("device/ready", ready)
        await wait_for(lambda ready=ready: client.state.ready is ready)
        async_fire_time_changed(hass, fire_all=True)
        await hass.async_block_till_done()
        assert hass.states.get(ZONE_1).state == expected


async def test_reconnect(
    hass: HomeAssistant,
    mixer: FakeMixer,
    setup: MockConfigEntry,
    caplog: pytest.LogCaptureFixture,
) -> None:
    """Test losing the mixer and getting it back."""
    client = setup.runtime_data.client
    await mixer.stop()
    await wait_for(lambda: not client.connected)
    await hass.async_block_till_done(wait_background_tasks=True)
    assert hass.states.get(ZONE_1).state == STATE_UNAVAILABLE

    async_fire_time_changed(hass, dt_util.utcnow() + timedelta(seconds=31))
    await hass.async_block_till_done(wait_background_tasks=True)
    assert hass.states.get(ZONE_1).state == STATE_UNAVAILABLE
    errors = [r for r in caplog.records if r.levelname == "ERROR"]
    assert len(errors) == 1

    mixer.values["device/zone/1/level"] = 0.0
    await mixer.start()
    async_fire_time_changed(hass, dt_util.utcnow() + timedelta(seconds=31))
    await wait_for(lambda: client.connected)
    await hass.async_block_till_done(wait_background_tasks=True)
    assert hass.states.get(ZONE_1).state == STATE_ON
    assert volume(hass) == 1


async def test_reconnects_at_once(
    hass: HomeAssistant, mixer: FakeMixer, setup: MockConfigEntry
) -> None:
    """Test that a dropped connection is restored without waiting."""
    client = setup.runtime_data.client
    mixer.drop_connections()
    await wait_for(lambda: mixer.connections == 2 and client.connected)
    await hass.async_block_till_done(wait_background_tasks=True)
    assert hass.states.get(ZONE_1).state == STATE_ON


async def test_command_fails(
    hass: HomeAssistant, mixer: FakeMixer, setup: MockConfigEntry
) -> None:
    """Test the error of an action when the mixer rejects it."""
    mixer.reject = "set"
    with pytest.raises(HomeAssistantError) as err:
        await call(hass, SERVICE_VOLUME_SET, volume_level=0.5)
    assert err.value.translation_key == "command_failed"
