"""Fixtures for the Dynacord VZX tests."""

from collections.abc import AsyncGenerator, Generator
from unittest.mock import AsyncMock, patch

import pytest
from pytest_homeassistant.common import MockConfigEntry

from custom_components.dynacord_vzx.const import CONF_FIRMWARE, DOMAIN
from custom_components.dynacord_vzx.discovery import MixerIdentity
from homeassistant.const import CONF_HOST
from homeassistant.core import HomeAssistant

from .fake_mixer import FakeMixer

HOST = "127.0.0.1"
SERIAL = "000068100060157000"
FIRMWARE = "2.1.1893"
IDENTITY = MixerIdentity(SERIAL, FIRMWARE, frozenset({HOST, "vzx-abcdef.local"}))


@pytest.fixture
async def mixer(socket_enabled: None) -> AsyncGenerator[FakeMixer]:
    """Run a simulated mixer that the client connects to by default."""
    fake = FakeMixer()
    await fake.start()
    with patch(
        "custom_components.dynacord_vzx.open_interface.asyncio.open_connection",
        side_effect=_redirect(fake),
    ):
        yield fake
    await fake.stop()


def _redirect(fake: FakeMixer):
    import asyncio  # noqa: PLC0415

    real = asyncio.open_connection

    async def open_connection(host: str, port: int):
        return await real(HOST, fake.port)

    return open_connection


@pytest.fixture(autouse=True)
def find_identity() -> Generator[AsyncMock]:
    """Replace the mDNS lookup of the config flow."""
    with patch(
        "custom_components.dynacord_vzx.config_flow.async_find_identity",
        return_value=IDENTITY,
    ) as mock:
        yield mock


@pytest.fixture
def entry(hass: HomeAssistant) -> MockConfigEntry:
    """Return a config entry of a mixer with a known serial number."""
    config_entry = MockConfigEntry(
        domain=DOMAIN,
        title="VZX-ABCDEF",
        unique_id=SERIAL,
        data={CONF_HOST: HOST, CONF_FIRMWARE: FIRMWARE},
    )
    config_entry.add_to_hass(hass)
    return config_entry


@pytest.fixture
async def setup(
    hass: HomeAssistant, mixer: FakeMixer, entry: MockConfigEntry
) -> MockConfigEntry:
    """Set up the integration."""
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    return entry
