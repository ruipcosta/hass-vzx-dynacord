"""A simulated mixer that behaves like a VZX-8 with firmware 2.1.1893."""

import asyncio
import json


class FakeMixer:
    """Serve the Open Interface on a local port."""

    def __init__(self) -> None:
        """Initialize the values of the mixer."""
        self.values: dict[str, str | float | bool] = {
            "device/name": "VZX-ABCDEF",
            "device/ready": True,
        }
        for zone in range(1, 9):
            self.values[f"device/zone/{zone}/name"] = f"Zone {zone}"
            self.values[f"device/zone/{zone}/level"] = -30.0
            self.values[f"device/zone/{zone}/mute"] = False
        self.commands: list[str] = []
        self.connections = 0
        self.silent = False
        self.reject: str | None = None
        self.port = 0
        self._clients: dict[asyncio.StreamWriter, set[str]] = {}
        self._server: asyncio.Server | None = None

    async def start(self) -> None:
        """Start listening, on the same port as before if restarted."""
        self._server = await asyncio.start_server(
            self._serve, "127.0.0.1", self.port, reuse_address=True
        )
        self.port = self._server.sockets[0].getsockname()[1]

    async def stop(self) -> None:
        """Stop listening and drop all connections."""
        if self._server:
            self._server.close()
            self._server = None
        self.drop_connections()
        await asyncio.sleep(0)

    def drop_connections(self) -> None:
        """Close all connections."""
        for writer in self._clients:
            writer.close()

    def change(self, path: str, value: str | float | bool, push: bool = True) -> None:
        """Change a value as if done in the web interface."""
        self.values[path] = value
        if push:
            for writer, paths in self._clients.items():
                if path in paths:
                    writer.write(self._line(path))

    def send_raw(self, data: bytes) -> None:
        """Send bytes to all clients."""
        for writer in self._clients:
            writer.write(data)

    def _line(self, path: str) -> bytes:
        value = self.values[path]
        raw = (
            '"' + value.replace('"', '\\"') + '"'
            if isinstance(value, str)
            else json.dumps(value)
        )
        return f"{path} {raw}\n".encode()

    async def _serve(
        self, reader: asyncio.StreamReader, writer: asyncio.StreamWriter
    ) -> None:
        self.connections += 1
        self._clients[writer] = set()
        try:
            while line := await reader.readline():
                command = line.decode().strip()
                self.commands.append(command)
                if not self.silent:
                    writer.write(self._respond(command, self._clients[writer]))
        except ConnectionError:
            pass
        finally:
            del self._clients[writer]
            writer.close()

    def _respond(self, command: str, subscribed: set[str]) -> bytes:
        verb, _, rest = command.partition(" ")
        path, _, raw = rest.partition(" ")
        if verb == self.reject or path not in self.values:
            return b"error: processing command\n"
        if verb == "get":
            return self._line(path)
        if verb == "subscribe":
            if path in subscribed or path == "device/name":
                return b"error: bad subscribe command\n"
            subscribed.add(path)
            return b"ok\n"
        # Clamped without an error, and not pushed to anyone.
        value = json.loads(raw)
        if path.endswith("/level"):
            value = max(-100.0, min(10.0, float(value)))
        self.values[path] = value
        return b"ok\n"
