"""Test the config, reconfigure and options flows."""

from dataclasses import replace
from ipaddress import ip_address
from unittest.mock import AsyncMock

import pytest
from pytest_homeassistant.common import MockConfigEntry

from custom_components.dynacord_vzx.const import (
    CONF_FIRMWARE,
    CONF_MAX_LEVEL,
    CONF_MIN_LEVEL,
    DOMAIN,
)
from homeassistant.config_entries import SOURCE_USER, SOURCE_ZEROCONF
from homeassistant.const import CONF_HOST
from homeassistant.core import HomeAssistant
from homeassistant.data_entry_flow import FlowResultType
from homeassistant.helpers.service_info.zeroconf import ZeroconfServiceInfo

from .conftest import FIRMWARE, HOST, IDENTITY, SERIAL
from .fake_mixer import FakeMixer

DATA = {CONF_HOST: HOST, CONF_FIRMWARE: FIRMWARE}


def discovery(
    name: str = "VZX-ABCDEF", serial: str = f"{SERIAL}\0"
) -> ZeroconfServiceInfo:
    """Return the announcement of a mixer."""
    return ZeroconfServiceInfo(
        ip_address=ip_address(HOST),
        ip_addresses=[ip_address(HOST)],
        port=443,
        hostname="VZX-ABCDEF.local.",
        type="_roadielink._tcp.local.",
        name=f"{name}._roadielink._tcp.local.",
        properties={"fwVersion": FIRMWARE, "serialNumber": serial},
    )


async def start(hass: HomeAssistant, source: str, data=None):
    """Start a flow."""
    return await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": source}, data=data
    )


async def submit(hass: HomeAssistant, result, data):
    """Submit a step of a flow."""
    return await hass.config_entries.flow.async_configure(result["flow_id"], data)


async def test_user(hass: HomeAssistant, mixer: FakeMixer) -> None:
    """Test adding a mixer by host, after correcting errors."""
    result = await start(hass, SOURCE_USER)
    assert result["type"] is FlowResultType.FORM

    mixer.reject = "get"
    result = await submit(hass, result, {CONF_HOST: HOST})
    assert result["errors"] == {"base": "not_supported"}

    mixer.reject = None
    await mixer.stop()
    result = await submit(hass, result, {CONF_HOST: HOST})
    assert result["errors"] == {"base": "cannot_connect"}

    await mixer.start()
    result = await submit(hass, result, {CONF_HOST: f" {HOST} "})
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert result["title"] == "VZX-ABCDEF"
    assert result["data"] == DATA
    assert result["result"].unique_id == SERIAL


async def test_user_without_serial(
    hass: HomeAssistant, mixer: FakeMixer, find_identity: AsyncMock
) -> None:
    """Test adding a mixer whose serial number cannot be found."""
    find_identity.return_value = None
    result = await start(hass, SOURCE_USER)
    result = await submit(hass, result, {CONF_HOST: HOST})
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert result["data"] == {CONF_HOST: HOST}
    assert result["result"].unique_id is None

    result = await start(hass, SOURCE_USER)
    result = await submit(hass, result, {CONF_HOST: HOST})
    assert result["reason"] == "already_configured"


async def test_user_already_configured(
    hass: HomeAssistant, mixer: FakeMixer, entry: MockConfigEntry
) -> None:
    """Test that adding a known mixer updates its host."""
    result = await start(hass, SOURCE_USER)
    result = await submit(hass, result, {CONF_HOST: "vzx-abcdef.local"})
    assert result["reason"] == "already_configured"
    assert entry.data[CONF_HOST] == "vzx-abcdef.local"


async def test_zeroconf(hass: HomeAssistant, mixer: FakeMixer) -> None:
    """Test adding a discovered mixer."""
    result = await start(hass, SOURCE_ZEROCONF, discovery())
    assert result["step_id"] == "zeroconf_confirm"
    result = await submit(hass, result, {})
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert result["data"] == DATA
    assert result["result"].unique_id == SERIAL


async def test_zeroconf_open_interface_disabled(
    hass: HomeAssistant, mixer: FakeMixer
) -> None:
    """Test a discovered mixer whose Open Interface is not enabled yet."""
    await mixer.stop()
    result = await start(hass, SOURCE_ZEROCONF, discovery())
    result = await submit(hass, result, {})
    assert result["errors"] == {"base": "cannot_connect"}
    await mixer.start()
    result = await submit(hass, result, {})
    assert result["type"] is FlowResultType.CREATE_ENTRY


@pytest.mark.parametrize("info", [discovery(serial="\0"), discovery(name="IPX10")])
async def test_zeroconf_other_device(
    hass: HomeAssistant, mixer: FakeMixer, info: ZeroconfServiceInfo
) -> None:
    """Test that other devices with the same service are not offered."""
    await mixer.stop()
    result = await start(hass, SOURCE_ZEROCONF, info)
    assert result["reason"] == "not_supported"


async def test_zeroconf_updates_host(hass: HomeAssistant, mixer: FakeMixer) -> None:
    """Test that discovery updates the address of a known mixer."""
    entry = MockConfigEntry(
        domain=DOMAIN, unique_id=SERIAL, data={CONF_HOST: "192.0.2.1"}
    )
    entry.add_to_hass(hass)
    result = await start(hass, SOURCE_ZEROCONF, discovery())
    assert result["reason"] == "already_configured"
    assert entry.data == DATA


@pytest.mark.parametrize("source", [SOURCE_USER, SOURCE_ZEROCONF])
async def test_serial_found_later(
    hass: HomeAssistant, mixer: FakeMixer, source: str
) -> None:
    """Test that an entry without a serial number is upgraded, not duplicated."""
    entry = MockConfigEntry(domain=DOMAIN, data={CONF_HOST: "VZX-ABCDEF.local"})
    entry.add_to_hass(hass)
    if source == SOURCE_USER:
        result = await start(hass, source)
        result = await submit(hass, result, {CONF_HOST: HOST})
    else:
        result = await start(hass, source, discovery())
    assert result["reason"] == "already_configured"
    assert entry.unique_id == SERIAL
    assert len(hass.config_entries.async_entries(DOMAIN)) == 1
    await hass.async_block_till_done()


async def test_reconfigure(
    hass: HomeAssistant,
    mixer: FakeMixer,
    entry: MockConfigEntry,
    find_identity: AsyncMock,
) -> None:
    """Test changing the host."""
    result = await entry.start_reconfigure_flow(hass)
    await mixer.stop()
    result = await submit(hass, result, {CONF_HOST: "new.local"})
    assert result["errors"] == {"base": "cannot_connect"}

    await mixer.start()
    result = await submit(hass, result, {CONF_HOST: "new.local"})
    assert result["reason"] == "reconfigure_successful"
    assert entry.data[CONF_HOST] == "new.local"

    find_identity.return_value = None
    result = await entry.start_reconfigure_flow(hass)
    result = await submit(hass, result, {CONF_HOST: "other.local"})
    assert result["reason"] == "reconfigure_successful"
    assert entry.unique_id == SERIAL
    await hass.async_block_till_done()


async def test_reconfigure_wrong_device(
    hass: HomeAssistant,
    mixer: FakeMixer,
    entry: MockConfigEntry,
    find_identity: AsyncMock,
) -> None:
    """Test that a host of another mixer is refused."""
    find_identity.return_value = replace(IDENTITY, serial="other")
    result = await entry.start_reconfigure_flow(hass)
    result = await submit(hass, result, {CONF_HOST: "new.local"})
    assert result["reason"] == "wrong_device"
    assert entry.data[CONF_HOST] == HOST


async def test_reconfigure_finds_serial(hass: HomeAssistant, mixer: FakeMixer) -> None:
    """Test that reconfiguring adds a missing serial number."""
    entry = MockConfigEntry(domain=DOMAIN, data={CONF_HOST: HOST})
    entry.add_to_hass(hass)
    result = await entry.start_reconfigure_flow(hass)
    result = await submit(hass, result, {CONF_HOST: HOST})
    assert result["reason"] == "reconfigure_successful"
    assert entry.unique_id == SERIAL
    await hass.async_block_till_done()


async def test_options(hass: HomeAssistant, setup: MockConfigEntry) -> None:
    """Test changing the volume range."""
    result = await hass.config_entries.options.async_init(setup.entry_id)
    result = await hass.config_entries.options.async_configure(
        result["flow_id"], {CONF_MIN_LEVEL: -20, CONF_MAX_LEVEL: -11}
    )
    assert result["errors"] == {"base": "range_too_small"}
    result = await hass.config_entries.options.async_configure(
        result["flow_id"], {CONF_MIN_LEVEL: -40, CONF_MAX_LEVEL: -20}
    )
    assert result["type"] is FlowResultType.CREATE_ENTRY
    await hass.async_block_till_done()
    state = hass.states.get("media_player.vzx_abcdef_zone_1")
    assert state.attributes["volume_level"] == 0.5
