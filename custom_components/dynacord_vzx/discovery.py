"""Find the identity of a mixer through mDNS.

The Open Interface does not expose a serial number, but the mixer announces it.
"""

import asyncio
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
import socket
from typing import Any

from zeroconf import ServiceStateChange, Zeroconf
from zeroconf.asyncio import AsyncServiceBrowser, AsyncServiceInfo

from homeassistant.components import zeroconf
from homeassistant.core import HomeAssistant

SERVICE_TYPE = "_roadielink._tcp.local."

_LOOKUP_TIMEOUT = 3.0


def normalize_host(host: str) -> str:
    """Return a host in a form that can be compared."""
    return host.strip().rstrip(".").lower()


@dataclass(frozen=True, slots=True)
class MixerIdentity:
    """What a mixer announces about itself."""

    serial: str
    firmware: str | None
    hosts: frozenset[str]

    @classmethod
    def from_announcement(
        cls, properties: Mapping[str, Any], hosts: Iterable[str]
    ) -> MixerIdentity | None:
        """Create an identity, or return None if there is no serial number."""

        def clean(key: str) -> str | None:
            # The serial number is announced with a trailing NUL character.
            return str(properties.get(key) or "").strip("\0 ") or None

        if (serial := clean("serialNumber")) is None:
            return None
        return cls(
            serial,
            clean("fwVersion"),
            frozenset(normalize_host(host) for host in hosts),
        )


async def async_host_matches(
    hass: HomeAssistant, host: str, identity: MixerIdentity
) -> bool:
    """Return whether a configured host points to the identified mixer."""
    if normalize_host(host) in identity.hosts:
        return True
    try:
        results = await hass.loop.getaddrinfo(host, None, type=socket.SOCK_STREAM)
    except OSError:
        return False
    return any(result[4][0] in identity.hosts for result in results)


async def async_find_identity(hass: HomeAssistant, host: str) -> MixerIdentity | None:
    """Look up the identity of the mixer at a host, or None if not announced."""
    aiozc = await zeroconf.async_get_async_instance(hass)
    names: asyncio.Queue[str] = asyncio.Queue()

    def on_change(
        zeroconf: Zeroconf,
        service_type: str,
        name: str,
        state_change: ServiceStateChange,
    ) -> None:
        if state_change is not ServiceStateChange.Removed:
            hass.loop.call_soon_threadsafe(names.put_nowait, name)

    browser = AsyncServiceBrowser(aiozc.zeroconf, SERVICE_TYPE, handlers=[on_change])
    try:
        async with asyncio.timeout(_LOOKUP_TIMEOUT):
            while True:
                info = AsyncServiceInfo(SERVICE_TYPE, await names.get())
                if not await info.async_request(aiozc.zeroconf, 1000):
                    continue
                identity = MixerIdentity.from_announcement(
                    info.decoded_properties,
                    [*info.parsed_addresses(), info.server or ""],
                )
                if identity and await async_host_matches(hass, host, identity):
                    return identity
    except TimeoutError:
        return None
    finally:
        await browser.async_cancel()
