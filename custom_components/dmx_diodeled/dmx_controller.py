"""Handle communication with the DiodeLED DMX Controller over raw TCP."""

import asyncio
import logging
import time
from collections import deque

from .const import (
    BRIGHTNESS_MAX,
    BRIGHTNESS_MIN,
    CMD_TYPE_BLUE,
    CMD_TYPE_BRIGHTNESS,
    CMD_TYPE_EFFECT,
    CMD_TYPE_EFFECT_STOP,
    CMD_TYPE_GREEN,
    CMD_TYPE_POWER,
    CMD_TYPE_RED,
    CMD_TYPE_SPEED,
    CMD_TYPE_WHITE,
    CONNECT_TIMEOUT,
    CONSTANT,
    EFFECTS,
    FOOTER,
    HEADER,
    IDENTIFIER,
    LOGGER,
    SPEED_MAX,
    SPEED_MIN,
    THROTTLE_DELAY,
    VAL_EFFECT_STOP,
    VAL_POWER_OFF,
    VAL_POWER_ON,
    ZONE_ALL,
    ZONE_ALL_MASK,
    ZONES,
)

_PACKET_SUFFIX = bytes(FOOTER)
_PACKET_HEADER_IDENTIFIER = bytes([HEADER, *IDENTIFIER])
# Byte 6 selects the target zones as a bitmask.
_ZONE_MASKS = {ZONE_ALL: ZONE_ALL_MASK, **{zone: 1 << (zone - 1) for zone in ZONES}}


Command = tuple[list[int], int] | tuple[list[int], int, int]
CommandType = tuple[int, ...]

_POWER: CommandType = tuple(CMD_TYPE_POWER)
_EFFECT: CommandType = tuple(CMD_TYPE_EFFECT)
_EFFECT_STOP: CommandType = tuple(CMD_TYPE_EFFECT_STOP)


class _Request:
    """One async_send_commands call that waits for its commands."""

    def __init__(self, future: asyncio.Future[frozenset[CommandType]]) -> None:
        self.future = future
        self.outstanding = 0
        self.superseded: set[CommandType] = set()

    def settle_one(self) -> None:
        """Count one command as finished; the last one completes the call."""
        self.outstanding -= 1
        if self.outstanding == 0 and not self.future.done():
            self.future.set_result(frozenset(self.superseded))

    def fail(self, err: Exception) -> None:
        """Report a failed send to the caller."""
        if not self.future.done():
            self.future.set_exception(err)


class _QueuedCommand:
    """A command that is not sent yet, and the requests that wait for it.

    A command without owners was kept back by a power-off (see _drop).
    """

    def __init__(self, cmd_type: list[int], val: int, zone: int, packet: bytes) -> None:
        # Starting and stopping an effect are two values of one setting, so the
        # newer one replaces the other. Both use the start command's type here.
        self.is_effect_stop = tuple(cmd_type) == _EFFECT_STOP
        self.cmd_type: CommandType = _EFFECT if self.is_effect_stop else tuple(cmd_type)
        self.val = val
        self.zone = zone
        self.packet = packet
        self.owners: list[_Request] = []

    def add_owner(self, request: _Request) -> None:
        """Make a request wait for this command."""
        self.owners.append(request)
        request.outstanding += 1

    def settle(self, superseded: bool = False) -> None:
        """Tell the owners that this command is finished."""
        for request in self.owners:
            if superseded:
                request.superseded.add(self.cmd_type)
            request.settle_one()
        self.owners = []


class DiodLEDController:
    """Handle communication with the DiodeLED DMX Controller.

    The hardware needs one TCP connection per command and a delay between
    commands, so commands can arrive faster than they can be sent. They are
    queued per zone and one worker task sends them:

    * A newer value replaces a queued value of the same type in the same zone.
    * Each zone's queue is sent as one batch. Commands that arrive meanwhile go
      into the next batch, so a constant stream cannot stop a batch from
      finishing.
    * Power-off is sent before everything else and drops the zone's other
      queued commands, because the hardware ignores commands while it is off.
    """

    def __init__(self, ip: str, port: int) -> None:
        """Initialize the controller."""
        self.ip = ip
        self.port = port
        self._last_send_time = 0
        self._lock = asyncio.Lock()
        self._worker: asyncio.Task[None] | None = None
        self._closed = False
        # Everything below is keyed by zone.
        self._power_off: dict[int, _QueuedCommand] = {}
        self._pending: dict[int, list[_QueuedCommand]] = {}
        # Values a power-off dropped, sent again with the zone's next power-on.
        self._deferred: dict[int, dict[CommandType, _QueuedCommand]] = {}
        # The batch being sent now (all commands are for one zone).
        self._batch: deque[_QueuedCommand] = deque()

    def _build_packet(self, cmd_type: list[int], val: int, zone: int = 0x01) -> bytes:
        """Construct the 12-byte hex packet."""
        # Cap the channel value byte (Byte 9 / `val`) at 254 because `0xFF`
        # is forbidden for that field on this hardware, even though `0xFF`
        # may still appear in other fixed packet bytes.
        # SECURITY: Prevent negative value crash (DoS risk) by clamping to 0-254
        # Performance optimization: if/elif is significantly faster than min()/max() calls
        if val < 0:
            val = 0
        elif val > 254:
            val = 254

        # SECURITY: Reject unknown zones instead of clamping them, because silently
        # mapping an invalid value could turn the packet into an all-zones command.
        if zone not in _ZONE_MASKS:
            raise ValueError(f"zone must be one of {list(_ZONE_MASKS)}, got {zone!r}")

        # The checksum covers Bytes 5-9: constant, zone mask and command components.
        # The hardware ignores packets whose checksum is wrong.
        body = bytes((CONSTANT, _ZONE_MASKS[zone], cmd_type[0], cmd_type[1], val))
        return (
            _PACKET_HEADER_IDENTIFIER
            + body
            + bytes((sum(body) & 0xFF,))
            + _PACKET_SUFFIX
        )

    async def async_send_commands(
        self, commands: list[Command]
    ) -> frozenset[CommandType]:
        """Queue commands and wait until each one is sent or superseded.

        The commands describe a target state, so a power-off also drops the
        commands queued before it, including those in the same call.

        Returns the command types that did not take effect because a newer
        call replaced them. Values kept back for the next power-on are not in
        this set: they are still the values the light will show.

        Raises OSError if one of the commands cannot be sent.
        """
        if self._closed:
            raise OSError("The connection to the DMX controller is closed")

        # Build all packets first, so an invalid command queues nothing.
        queued = []
        for cmd_type, val, *rest in commands:
            zone = rest[0] if rest else 0x01
            packet = self._build_packet(cmd_type, val, zone)
            queued.append(_QueuedCommand(cmd_type, val, zone, packet))
        if not queued:
            return frozenset()

        request = _Request(asyncio.get_running_loop().create_future())
        # Hold the request open until all of its commands are queued.
        request.outstanding = 1
        for command in queued:
            if command.cmd_type == _POWER and command.val == VAL_POWER_OFF:
                self._queue_power_off(command, request)
            else:
                self._queue_command(command, request)
        request.settle_one()

        if self._worker is None or self._worker.done():
            self._worker = asyncio.create_task(self._async_send_queue())
        return await request.future

    def _queue_power_off(self, command: _QueuedCommand, request: _Request) -> None:
        """Queue a power-off and drop what it makes obsolete."""
        zone = command.zone
        self._drop(zone, self._pending.pop(zone, []))
        if self._batch and self._batch[0].zone == zone:
            batch, self._batch = self._batch, deque()
            # A pending value is newer than the batch's value: do not replace it.
            self._drop(zone, batch, keep_newer=True)
        self._power_off.setdefault(zone, command).add_owner(request)

    def _drop(
        self,
        zone: int,
        commands: list[_QueuedCommand] | deque[_QueuedCommand],
        keep_newer: bool = False,
    ) -> None:
        """Remove commands that a power-off made obsolete.

        Color, brightness and speed are kept for the next power-on: the
        hardware does not store them while it is off, and would otherwise come
        back with older values than Home Assistant shows. An effect stop is
        kept too: a running effect resumes at power-on, and the hardware ignores
        a stop while it is off. A dropped effect start is not kept, so that a
        light that was turned off does not come back with a new effect.
        """
        deferred = self._deferred.setdefault(zone, {})
        for command in commands:
            if command.cmd_type == _POWER or (
                command.cmd_type == _EFFECT and not command.is_effect_stop
            ):
                command.settle(superseded=True)
                continue
            if not (keep_newer and command.cmd_type in deferred):
                deferred[command.cmd_type] = command
            command.settle()

    def _queue_command(self, command: _QueuedCommand, request: _Request) -> None:
        """Queue a command, replacing an older one of the same type."""
        pending = self._pending.setdefault(command.zone, [])
        deferred = self._deferred.get(command.zone, {})

        if command.cmd_type == _POWER:
            # Power-on goes first: the hardware ignores commands while it is off.
            if pending and pending[0].cmd_type == _POWER:
                pending[0].add_owner(request)
                return
            queued_types = {other.cmd_type for other in pending}
            restored = [
                other
                for cmd_type, other in deferred.items()
                if cmd_type not in queued_types
            ]
            # Stop first: it would freeze the effect's color over a restored one.
            restored.sort(key=lambda other: not other.is_effect_stop)
            deferred.clear()
            pending[:0] = [command, *restored]
        else:
            deferred.pop(command.cmd_type, None)
            for other in list(pending):
                if other.cmd_type == command.cmd_type and request not in other.owners:
                    pending.remove(other)
                    other.settle(superseded=True)
            pending.append(command)
        command.add_owner(request)

    def _next_command(self) -> _QueuedCommand | None:
        """Take the next command to send from the queue."""
        if self._power_off:
            return self._power_off.pop(next(iter(self._power_off)))
        if not self._batch and self._pending:
            # A zone that queues again moves to the end, so zones take turns.
            self._batch.extend(self._pending.pop(next(iter(self._pending))))
        return self._batch.popleft() if self._batch else None

    async def _async_send_queue(self) -> None:
        """Send queued commands until the queue is empty."""
        while (command := self._next_command()) is not None:
            try:
                await self._async_send_packet(command.packet)
            except Exception as err:  # noqa: BLE001 - every error goes to the callers
                self._fail(command, err)
            else:
                command.settle()

    def _fail(self, command: _QueuedCommand, err: Exception) -> None:
        """Report a failed command, and give up on the rest of its batch."""
        failed = [command]
        if self._batch and self._batch[0].zone == command.zone:
            failed.extend(self._batch)
            self._batch.clear()
        newer = {other.cmd_type for other in self._pending.get(command.zone, [])}
        for other in failed:
            if not other.owners and other.cmd_type not in newer:
                # Nobody waits for a kept-back value, so keep it for the next try.
                deferred = self._deferred.setdefault(command.zone, {})
                deferred.setdefault(other.cmd_type, other)
            for request in other.owners:
                request.fail(err)

    async def _async_send_packet(self, payload: bytes) -> None:
        """Send one packet over its own TCP connection."""
        async with self._lock:
            # Throttling
            elapsed = time.monotonic() - self._last_send_time
            if elapsed < THROTTLE_DELAY:
                await asyncio.sleep(THROTTLE_DELAY - elapsed)

            if LOGGER.isEnabledFor(logging.DEBUG):
                # SECURITY: Escape all control/non-printable chars to prevent Log
                # Injection. ascii() escapes every non-printable and non-ASCII
                # character, not just \n/\r, so e.g. NUL, ESC and U+2028 can never
                # reach the logs raw. Sanitize only when a log will use it, so
                # sends do not pay for escaping when DEBUG is off.
                sanitized_ip = ascii(str(self.ip))[1:-1]
                LOGGER.debug(
                    "Sending command payload to %s:%s - %s",
                    sanitized_ip,
                    self.port,
                    payload.hex(),
                )

            writer = None
            try:
                _, writer = await asyncio.wait_for(
                    asyncio.open_connection(self.ip, self.port), timeout=2.0
                )
                writer.write(payload)
                await asyncio.wait_for(writer.drain(), timeout=2.0)
                writer.close()
                await asyncio.wait_for(writer.wait_closed(), timeout=2.0)
                self._last_send_time = time.monotonic()
            except (
                TimeoutError,
                ConnectionRefusedError,
                OSError,
                ValueError,
            ) as err:
                if writer is not None:
                    writer.close()
                    try:
                        await asyncio.wait_for(writer.wait_closed(), timeout=2.0)
                    except (TimeoutError, ConnectionRefusedError, OSError):
                        pass
                # SECURITY: Escape the error text as well; OSError/gaierror/UnicodeError
                # messages can echo attacker-influenced host text. ascii() of an
                # exception is its repr, e.g. TimeoutError(), with control and
                # non-ASCII characters in the message escaped. That repr has no
                # surrounding quotes, so it must not be sliced like a string's.
                LOGGER.error(
                    "Failed to communicate with DMX controller at %s:%s. Error: %s",
                    # Same escaping as the debug line above (see SECURITY note).
                    ascii(str(self.ip))[1:-1],
                    self.port,
                    ascii(err),
                )
                # ValueError can happen if self.ip contains a null byte. Re-raise as OSError
                # so that upper layers (like LightEntity) handle it gracefully.
                if isinstance(err, ValueError):
                    raise OSError(f"Invalid IP address: {err}") from err
                raise

    async def async_close(self) -> None:
        """Drop all queued commands and wait for the one being sent.

        Used when the entry unloads, so an old controller object cannot keep
        sending next to its replacement: the hardware takes one connection.
        """
        self._closed = True
        err = OSError("The connection to the DMX controller is closed")
        queued = [*self._power_off.values(), *self._batch]
        for commands in self._pending.values():
            queued.extend(commands)
        self._power_off.clear()
        self._batch.clear()
        self._pending.clear()
        for command in queued:
            for request in command.owners:
                request.fail(err)
        if self._worker is not None:
            await self._worker

    async def async_check_connection(self) -> None:
        """Open and close a TCP connection, raising OSError if it fails.

        Nothing is sent: the controller never answers, so a successful connect
        is the only reachability signal available. The send lock is held
        because the hardware accepts only one TCP connection at a time.
        """
        async with self._lock:
            writer = None
            try:
                _, writer = await asyncio.wait_for(
                    asyncio.open_connection(self.ip, self.port),
                    timeout=CONNECT_TIMEOUT,
                )
            except ValueError as err:
                # Same null-byte guard as async_send_commands: surface it as OSError.
                raise OSError(f"Invalid IP address: {err}") from err
            finally:
                if writer is not None:
                    writer.close()
                    try:
                        await asyncio.wait_for(writer.wait_closed(), timeout=2.0)
                    except (TimeoutError, OSError):
                        pass

    async def async_send_command(
        self, cmd_type: list[int], val: int, zone: int = 0x01
    ) -> None:
        """Send a single command to the controller with rate limiting."""
        await self.async_send_commands([(cmd_type, val, zone)])

    def get_power_command(
        self, on: bool, zone: int = 0x01
    ) -> tuple[list[int], int, int]:
        """Get the power command tuple."""
        val = VAL_POWER_ON if on else VAL_POWER_OFF
        return (CMD_TYPE_POWER, val, zone)

    def get_brightness_command(
        self, ha_brightness: int, zone: int = 0x01
    ) -> tuple[list[int], int, int]:
        """Get the brightness command tuple."""
        val = BRIGHTNESS_MIN + round(
            (ha_brightness / 255.0) * (BRIGHTNESS_MAX - BRIGHTNESS_MIN)
        )
        return (CMD_TYPE_BRIGHTNESS, val, zone)

    def get_rgb_commands(
        self, r: int, g: int, b: int, zone: int = 0x01
    ) -> list[tuple[list[int], int, int]]:
        """Get a list of RGB command tuples (no white channel command)."""
        return [
            (CMD_TYPE_RED, r, zone),
            (CMD_TYPE_GREEN, g, zone),
            (CMD_TYPE_BLUE, b, zone),
        ]

    def get_rgbw_commands(
        self, r: int, g: int, b: int, w: int, zone: int = 0x01
    ) -> list[tuple[list[int], int, int]]:
        """Get a list of RGBW command tuples."""
        return [*self.get_rgb_commands(r, g, b, zone=zone), (CMD_TYPE_WHITE, w, zone)]

    def get_effect_command(
        self, effect: str, zone: int = 0x01
    ) -> tuple[list[int], int, int]:
        """Get the command tuple that starts a built-in effect (a key of EFFECTS)."""
        return (CMD_TYPE_EFFECT, EFFECTS[effect], zone)

    def get_effect_stop_command(self, zone: int = 0x01) -> tuple[list[int], int, int]:
        """Get the command tuple that stops the running effect.

        The light stays on, frozen on the color the effect had reached.
        """
        return (CMD_TYPE_EFFECT_STOP, VAL_EFFECT_STOP, zone)

    def get_speed_command(
        self, speed: int, zone: int = 0x01
    ) -> tuple[list[int], int, int]:
        """Get the speed command tuple."""
        val = max(SPEED_MIN, min(SPEED_MAX, speed))
        return (CMD_TYPE_SPEED, val, zone)

    async def async_set_power(self, on: bool, zone: int = 0x01) -> None:
        """Turn the light on or off."""
        await self.async_send_commands([self.get_power_command(on, zone=zone)])

    async def async_set_brightness(self, ha_brightness: int, zone: int = 0x01) -> None:
        """Set master brightness (map 0-255 to 0x01-0x08)."""
        await self.async_send_commands(
            [self.get_brightness_command(ha_brightness, zone=zone)]
        )

    async def async_set_rgbw(
        self, r: int, g: int, b: int, w: int, zone: int = 0x01
    ) -> None:
        """Set RGBW values."""
        await self.async_send_commands(self.get_rgbw_commands(r, g, b, w, zone=zone))

    async def async_set_effect(self, effect: str, zone: int = 0x01) -> None:
        """Start a built-in effect (a key of EFFECTS)."""
        await self.async_send_commands([self.get_effect_command(effect, zone=zone)])

    async def async_stop_effect(self, zone: int = 0x01) -> None:
        """Stop the running effect, leaving the light on."""
        await self.async_send_commands([self.get_effect_stop_command(zone=zone)])

    async def async_set_speed(self, speed: int, zone: int = 0x01) -> None:
        """Set pattern speed (1-10)."""
        await self.async_send_commands([self.get_speed_command(speed, zone=zone)])
