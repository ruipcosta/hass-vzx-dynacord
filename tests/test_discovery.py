"""Test the mDNS lookup."""

from collections.abc import Generator
import socket
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from zeroconf import ServiceStateChange

from custom_components.dynacord_vzx import discovery
from custom_components.dynacord_vzx.discovery import (
    async_find_identity,
    async_host_matches,
)
from homeassistant.core import HomeAssistant

from .conftest import IDENTITY

IP = "192.0.2.10"


@pytest.fixture
def info() -> Generator[MagicMock]:
    """Announce one mixer."""
    service = MagicMock()
    service.async_request = AsyncMock(return_value=True)
    service.decoded_properties = {"serialNumber": "123\0", "fwVersion": "2.0"}
    service.parsed_addresses.return_value = [IP]
    service.server = "VZX-1.local."

    def browser(zc, service_type, handlers):
        for change in (ServiceStateChange.Removed, ServiceStateChange.Added):
            handlers[0](
                zeroconf=zc,
                service_type=service_type,
                name="VZX-1",
                state_change=change,
            )
        return AsyncMock()

    with (
        patch.object(discovery, "AsyncServiceBrowser", side_effect=browser),
        patch.object(discovery, "AsyncServiceInfo", return_value=service),
        patch.object(discovery.zeroconf, "async_get_async_instance"),
        patch.object(discovery, "_LOOKUP_TIMEOUT", 0.05),
    ):
        yield service


@pytest.mark.parametrize("host", [IP, "vzx-1.local", "VZX-1.LOCAL."])
async def test_find(hass: HomeAssistant, info: MagicMock, host: str) -> None:
    """Test finding a mixer by address or name."""
    identity = await async_find_identity(hass, host)
    assert identity
    assert (identity.serial, identity.firmware) == ("123", "2.0")


async def test_not_found(hass: HomeAssistant, info: MagicMock) -> None:
    """Test a host that is not announced, and a mixer that does not answer."""
    assert await async_find_identity(hass, "192.0.2.99") is None
    info.async_request.return_value = False
    assert await async_find_identity(hass, IP) is None


async def test_host_matches_by_resolving(hass: HomeAssistant) -> None:
    """Test comparing a DNS name with the addresses of a mixer."""
    found = [(socket.AF_INET, socket.SOCK_STREAM, 6, "", ("127.0.0.1", 0))]
    with patch.object(hass.loop, "getaddrinfo", AsyncMock(return_value=found)):
        assert await async_host_matches(hass, "mixer.example", IDENTITY)
    with patch.object(hass.loop, "getaddrinfo", AsyncMock(side_effect=OSError)):
        assert not await async_host_matches(hass, "mixer.example", IDENTITY)
