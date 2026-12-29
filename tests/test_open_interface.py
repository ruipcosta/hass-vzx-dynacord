"""Test the Open Interface client."""

import ast
import asyncio
from collections.abc import AsyncGenerator, Callable
from pathlib import Path

import pytest

from custom_components.dynacord_vzx import open_interface
from custom_components.dynacord_vzx.open_interface import (
    VzxClient,
    VzxConnectionError,
    VzxResponseError,
    fetch_state,
)

from .fake_mixer import FakeMixer


async def wait_for(condition: Callable[[], bool]) -> None:
    """Wait until a condition is met."""
    async with asyncio.timeout(2):
        while not condition():  # noqa: ASYNC110
            await asyncio.sleep(0.005)


class Events:
    """Record the callbacks of a client."""

    def __init__(self) -> None:
        """Initialize the records."""
        self.updates = 0
        self.errors: list[VzxConnectionError] = []

    def on_update(self) -> None:
        """Count an update."""
        self.updates += 1


@pytest.fixture
def events() -> Events:
    """Return the recorded callbacks."""
    return Events()


@pytest.fixture
async def client(mixer: FakeMixer, events: Events) -> AsyncGenerator[VzxClient]:
    """Return a connected client."""
    vzx = VzxClient(
        "mixer",
        on_update=events.on_update,
        on_disconnect=events.errors.append,
        timeout=0.3,
    )
    await vzx.connect()
    yield vzx
    await vzx.close()


def test_module_is_standalone() -> None:
    """Test that the client can be extracted into a library (ADR 0001)."""
    tree = ast.parse(Path(open_interface.__file__).read_text())
    for node in ast.walk(tree):
        if isinstance(node, ast.ImportFrom):
            assert node.level == 0
            assert not (node.module or "").startswith("homeassistant")
        elif isinstance(node, ast.Import):
            assert not any(a.name.startswith("homeassistant") for a in node.names)


async def test_fetch_state(mixer: FakeMixer) -> None:
    """Test reading the state once."""
    mixer.values["device/zone/2/name"] = 'The "big" room é'
    mixer.values["device/zone/2/level"] = -33.33
    mixer.values["device/zone/2/mute"] = True

    state = await fetch_state("mixer")

    assert state.name == "VZX-ABCDEF"
    assert state.ready
    assert list(state.zones) == list(range(1, 9))
    assert state.zones[2] == open_interface.ZoneState('The "big" room é', -33.33, True)


async def test_rejected_subscriptions(mixer: FakeMixer) -> None:
    """Test that values can still be read if subscribing is not possible."""
    mixer.reject = "subscribe"
    assert (await fetch_state("mixer")).ready


async def test_push(mixer: FakeMixer, client: VzxClient, events: Events) -> None:
    """Test that pushed values are applied and reported when they change."""
    mixer.change("device/zone/3/level", -12.5)
    await wait_for(lambda: events.updates == 1)
    assert client.state.zones[3].level == -12.5

    mixer.change("device/zone/3/level", -12.5)
    mixer.change("device/zone/3/mute", True)
    await wait_for(lambda: client.state.zones[3].mute)
    assert events.updates == 2


async def test_push_during_get(mixer: FakeMixer, client: VzxClient) -> None:
    """Test that pushes between responses do not mix up the values."""
    refresh = asyncio.create_task(client.refresh())
    await asyncio.sleep(0)
    for level in range(-60, -10):
        mixer.change("device/zone/1/level", float(level))
        mixer.change("device/zone/8/level", float(level))
    await refresh
    await client.refresh()
    assert client.state.zones[1].level == -11.0
    assert client.state.zones[8].level == -11.0
    assert client.state.zones[2].level == -30.0


async def test_set(mixer: FakeMixer, client: VzxClient) -> None:
    """Test that the value is read back, including when it was clamped."""
    await client.set_zone_level(1, -42.04)
    assert client.state.zones[1].level == -42.0
    await client.set_zone_level(1, 50)
    assert client.state.zones[1].level == 10.0
    await client.set_zone_mute(1, True)
    assert client.state.zones[1].mute
    await client.set_zone_mute(1, False)
    assert not client.state.zones[1].mute


async def test_rejected_command(mixer: FakeMixer, client: VzxClient) -> None:
    """Test that an error response fails only that command."""
    mixer.reject = "set"
    with pytest.raises(VzxResponseError, match="processing command"):
        await client.set_zone_level(1, -10)
    assert client.connected
    await client.refresh()


async def test_invalid_zone(client: VzxClient) -> None:
    """Test that a zone that does not exist is refused."""
    with pytest.raises(ValueError, match="between 1 and 8"):
        await client.set_zone_mute(9, True)


@pytest.mark.parametrize(
    ("path", "value"),
    [
        ("device/name", 5.0),
        ("device/ready", "yes"),
        ("device/zone/1/level", "loud"),
    ],
)
async def test_invalid_value(
    mixer: FakeMixer, client: VzxClient, path: str, value: str | float
) -> None:
    """Test that a value of the wrong type fails the read."""
    mixer.values[path] = value
    with pytest.raises(VzxResponseError):
        await client.refresh()


async def test_unexpected_lines(
    mixer: FakeMixer, client: VzxClient, events: Events
) -> None:
    """Test that unexpected lines are ignored."""
    mixer.send_raw(b"\r\nok\nerror: what\nhello\ndevice/zone/1/level x\n")
    mixer.change("device/zone/2/level", -5.0)
    await wait_for(lambda: events.updates == 1)
    await client.refresh()
    assert client.connected


async def test_responses_out_of_step(
    mixer: FakeMixer, client: VzxClient, events: Events
) -> None:
    """Test that the connection is dropped if responses cannot be matched."""
    refresh = asyncio.create_task(client.refresh())
    await asyncio.sleep(0)
    mixer.send_raw(b"ok\n")
    with pytest.raises(VzxConnectionError, match="out of step"):
        await refresh
    assert not client.connected
    assert len(events.errors) == 1


async def test_connection_closed(
    mixer: FakeMixer, client: VzxClient, events: Events
) -> None:
    """Test that a lost connection is reported once, and can be restored."""
    mixer.drop_connections()
    await wait_for(lambda: bool(events.errors))
    assert not client.connected
    with pytest.raises(VzxConnectionError, match="Not connected"):
        await client.refresh()
    assert len(events.errors) == 1

    await client.connect()
    assert client.connected


async def test_line_too_long(
    mixer: FakeMixer, client: VzxClient, events: Events
) -> None:
    """Test that endless data ends the connection."""
    mixer.send_raw(b"x" * 200_000)
    await wait_for(lambda: bool(events.errors))
    assert not client.connected


async def test_no_response(mixer: FakeMixer, client: VzxClient, events: Events) -> None:
    """Test that a mixer that stops responding is disconnected."""
    mixer.silent = True
    with pytest.raises(VzxConnectionError):
        await client.refresh()
    assert not client.connected
    assert len(events.errors) == 1


async def test_cancelled_command(mixer: FakeMixer, client: VzxClient) -> None:
    """Test that a cancelled command does not shift later responses."""
    for command in (client.set_zone_level(1, -20), client.refresh()):
        task = asyncio.create_task(command)
        await asyncio.sleep(0)
        await asyncio.sleep(0)
        task.cancel()
        with pytest.raises(asyncio.CancelledError):
            await task
    mixer.values["device/zone/5/level"] = -7.0
    assert (await client.refresh()).zones[5].level == -7.0


async def test_close_does_not_report(client: VzxClient, events: Events) -> None:
    """Test that closing is not reported as a lost connection."""
    await client.close()
    await client.close()
    assert not events.errors


async def test_connect_failures(mixer: FakeMixer) -> None:
    """Test the errors when connecting."""
    mixer.reject = "get"
    with pytest.raises(VzxResponseError):
        await fetch_state("mixer")
    await mixer.stop()
    with pytest.raises(VzxConnectionError, match="Cannot connect"):
        await fetch_state("mixer")
