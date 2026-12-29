"""Client for the Open Interface of Dynacord VZX zone audio processors.

This module must not import Home Assistant or anything else from this
integration, so that it can become a standalone library (see ADR 0001).
"""

import asyncio
from collections import deque
from collections.abc import Callable
from dataclasses import dataclass
import logging

_LOGGER = logging.getLogger(__name__)

DEFAULT_PORT = 8989
ZONE_COUNT = 8
MIN_LEVEL = -100.0
MAX_LEVEL = 10.0

_TIMEOUT = 5.0

_READY = "device/ready"
_NAME = "device/name"

type _Value = str | float | bool


class VzxError(Exception):
    """Base error of the client."""


class VzxConnectionError(VzxError):
    """The mixer cannot be reached, or the connection was lost."""


class VzxResponseError(VzxError):
    """The mixer rejected a command or sent something unexpected."""


@dataclass(frozen=True, slots=True)
class ZoneState:
    """State of one zone."""

    name: str
    level: float
    mute: bool


@dataclass(frozen=True, slots=True)
class MixerState:
    """State of a mixer and its zones, keyed by zone number."""

    name: str
    ready: bool
    zones: dict[int, ZoneState]


@dataclass(slots=True)
class _Pending:
    """A command waiting for its response."""

    future: asyncio.Future[None]
    get_path: str | None


def _zone_path(zone: int, parameter: str) -> str:
    if not 1 <= zone <= ZONE_COUNT:
        raise ValueError(f"Zone must be between 1 and {ZONE_COUNT}, got {zone}")
    return f"device/zone/{zone}/{parameter}"


_PATHS: tuple[str, ...] = (
    _NAME,
    _READY,
    *(
        _zone_path(zone, parameter)
        for zone in range(1, ZONE_COUNT + 1)
        for parameter in ("name", "level", "mute")
    ),
)


def _parse_value(path: str, raw: str) -> _Value:
    """Parse a value, raising ValueError if it does not fit the parameter."""
    if path.endswith("/name"):
        if len(raw) < 2 or raw[0] != '"' or raw[-1] != '"':
            raise ValueError(f"Invalid string: {raw!r}")
        return raw[1:-1].replace('\\"', '"')
    if path.endswith("/level"):
        return float(raw)
    if raw not in ("true", "false"):
        raise ValueError(f"Invalid boolean: {raw!r}")
    return raw == "true"


class VzxClient:
    """Persistent connection to one mixer.

    `on_update` is called when a value changes. `on_disconnect` is called when an
    established connection is lost, but not after `close`.
    """

    def __init__(
        self,
        host: str,
        port: int = DEFAULT_PORT,
        *,
        on_update: Callable[[], None] | None = None,
        on_disconnect: Callable[[VzxConnectionError], None] | None = None,
        timeout: float = _TIMEOUT,
    ) -> None:
        """Initialize the client without connecting."""
        self._host = host
        self._port = port
        self._on_update = on_update
        self._on_disconnect = on_disconnect
        self._timeout = timeout
        self._writer: asyncio.StreamWriter | None = None
        self._reader_task: asyncio.Task[None] | None = None
        self._pending: deque[_Pending] = deque()
        self._values: dict[str, _Value] = {}
        self._established = False

    @property
    def connected(self) -> bool:
        """Return whether the connection is established."""
        return self._established

    @property
    def state(self) -> MixerState:
        """Return the latest known state. Only valid after `connect`."""
        values = self._values
        return MixerState(
            name=str(values[_NAME]),
            ready=bool(values[_READY]),
            zones={
                zone: ZoneState(
                    name=str(values[_zone_path(zone, "name")]),
                    level=float(values[_zone_path(zone, "level")]),
                    mute=bool(values[_zone_path(zone, "mute")]),
                )
                for zone in range(1, ZONE_COUNT + 1)
            },
        )

    async def connect(self) -> MixerState:
        """Connect, subscribe to all parameters and read their values."""
        await self.close()
        try:
            async with asyncio.timeout(self._timeout):
                reader, writer = await asyncio.open_connection(self._host, self._port)
        except (OSError, TimeoutError) as err:
            raise VzxConnectionError(
                f"Cannot connect to {self._host}:{self._port}: {err or 'timed out'}"
            ) from err

        self._writer = writer
        self._reader_task = asyncio.create_task(self._read_loop(reader))
        try:
            # Subscribing does not send the current values, so read them after it.
            await asyncio.gather(*(self._subscribe(path) for path in _PATHS))
            state = await self.refresh()
        except BaseException:
            await self.close()
            raise
        self._established = True
        return state

    async def close(self) -> None:
        """Close the connection."""
        task = self._reader_task
        self._established = False
        self._teardown(VzxConnectionError("Connection closed"))
        if task is not None:
            await asyncio.wait({task})

    async def refresh(self) -> MixerState:
        """Read all values."""
        await asyncio.gather(*(self._get(path) for path in _PATHS))
        return self.state

    async def set_zone_level(self, zone: int, level: float) -> None:
        """Set the level of a zone in dB. The mixer clamps it to its limits."""
        await self._set(_zone_path(zone, "level"), f"{level:.1f}")

    async def set_zone_mute(self, zone: int, mute: bool) -> None:
        """Mute or unmute a zone."""
        await self._set(_zone_path(zone, "mute"), "true" if mute else "false")

    async def _subscribe(self, path: str) -> None:
        try:
            await self._send(f"subscribe {path}")
        except VzxResponseError as err:
            # Firmware 2.1.1893 rejects this for the device name, although it is
            # documented. The value is still updated by `refresh`.
            _LOGGER.debug("Cannot subscribe to %s: %s", path, err)

    async def _get(self, path: str) -> None:
        await self._send(f"get {path}", get_path=path)

    async def _set(self, path: str, value: str) -> None:
        # The mixer does not notify us of our own changes, and clamps values
        # without telling, so read the value back.
        await self._send(f"set {path} {value}")
        await self._get(path)

    async def _send(self, command: str, *, get_path: str | None = None) -> None:
        """Send a command and wait for its response."""
        if (writer := self._writer) is None:
            raise VzxConnectionError("Not connected")
        future: asyncio.Future[None] = asyncio.get_running_loop().create_future()
        self._pending.append(_Pending(future, get_path))
        writer.write(f"{command}\n".encode())
        try:
            async with asyncio.timeout(self._timeout):
                await future
        except TimeoutError as err:
            # Responses are matched by order, so the connection is unusable now.
            error = VzxConnectionError("The mixer stopped responding")
            self._connection_lost(error)
            raise error from err

    async def _read_loop(self, reader: asyncio.StreamReader) -> None:
        """Handle incoming lines until the connection ends."""
        error = VzxConnectionError("The mixer closed the connection")
        try:
            while line := await reader.readline():
                self._handle_line(line.decode(errors="replace").strip())
        except (OSError, ValueError) as err:
            error = VzxConnectionError(f"Connection lost: {err}")
        self._connection_lost(error)

    def _handle_line(self, line: str) -> None:
        """Handle a response or a pushed value."""
        if not line:
            return
        if line == "ok" or line.startswith("error"):
            self._handle_response(line)
            return

        path, _, raw = line.partition(" ")
        try:
            value = _parse_value(path, raw)
        except ValueError as err:
            _LOGGER.debug("Ignoring invalid line %r: %s", line, err)
            error: VzxResponseError | None = VzxResponseError(str(err))
        else:
            error = None
            changed = self._values.get(path) != value
            self._values[path] = value
            if changed and self._established and self._on_update:
                self._on_update()

        # A pushed value can arrive just before the response to a get of the same
        # path. Either line may complete it: the latest value always wins.
        if self._pending and self._pending[0].get_path == path:
            future = self._pending.popleft().future
            if future.done():
                return
            if error:
                future.set_exception(error)
            else:
                future.set_result(None)

    def _handle_response(self, line: str) -> None:
        """Complete the oldest waiting command with ok or an error."""
        if not self._pending:
            _LOGGER.debug("Unexpected response: %s", line)
            return
        pending = self._pending.popleft()
        if line == "ok" and pending.get_path is not None:
            # Reconnecting is the only way to match responses to commands again.
            self._pending.appendleft(pending)
            raise ValueError("responses are out of step")
        if pending.future.done():
            return
        if line == "ok":
            pending.future.set_result(None)
        else:
            pending.future.set_exception(VzxResponseError(line))

    def _connection_lost(self, error: VzxConnectionError) -> None:
        """Clean up after losing the connection and report it once."""
        was_established = self._established
        self._established = False
        self._teardown(error)
        if was_established and self._on_disconnect:
            self._on_disconnect(error)

    def _teardown(self, error: VzxConnectionError) -> None:
        """Release the connection and fail all waiting commands."""
        if self._writer is not None:
            self._writer.close()
            self._writer = None
        if self._reader_task is not None:
            if self._reader_task is not asyncio.current_task():
                self._reader_task.cancel()
            self._reader_task = None
        while self._pending:
            future = self._pending.popleft().future
            if not future.done():
                future.set_exception(error)


async def fetch_state(host: str, port: int = DEFAULT_PORT) -> MixerState:
    """Connect once and return the state of a mixer."""
    client = VzxClient(host, port)
    try:
        return await client.connect()
    finally:
        await client.close()
