"""Handle communication with the DiodeLED DMX Controller over raw TCP."""

import asyncio
import logging
import time

from .const import (
    BRIGHTNESS_MAX,
    BRIGHTNESS_MIN,
    CMD_CHUNK_SIZE,
    CMD_TYPE_BLUE,
    CMD_TYPE_BRIGHTNESS,
    CMD_TYPE_GREEN,
    CMD_TYPE_POWER,
    CMD_TYPE_RAINBOW,
    CMD_TYPE_RED,
    CMD_TYPE_SPEED,
    CMD_TYPE_WHITE,
    CONNECT_TIMEOUT,
    CONSTANTS,
    FOOTER,
    HEADER,
    IDENTIFIER,
    LOGGER,
    SPEED_MAX,
    SPEED_MIN,
    THROTTLE_DELAY,
    VAL_POWER_OFF,
    VAL_POWER_ON,
    VAL_RAINBOW_ON,
)

_PACKET_SUFFIX = bytes(FOOTER)
_PACKET_HEADER_IDENTIFIER = bytes([HEADER, *IDENTIFIER])
_PACKET_CONSTANTS_TAIL = bytes(CONSTANTS[1:])
_PACKET_PREFIXES = tuple(
    _PACKET_HEADER_IDENTIFIER + bytes((z,)) + _PACKET_CONSTANTS_TAIL for z in range(256)
)


class DiodLEDController:
    """Handle communication with the DiodeLED DMX Controller."""

    def __init__(self, ip: str, port: int) -> None:
        """Initialize the controller."""
        self.ip = ip
        self.port = port
        self._last_send_time = 0
        self._lock = asyncio.Lock()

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

        # Byte 7, 8, 9 are the command components
        # Checksum = (Byte 7 + Byte 8 + Byte 9) mod 256
        # Performance optimization: using & 0xFF is slightly faster than % 256
        checksum = (cmd_type[0] + cmd_type[1] + val) & 0xFF

        # SECURITY: Reject out-of-range zones instead of clamping them, because silently mapping
        # an invalid value to 0x00 would turn the packet into a broadcast affecting all zones.
        # (A raw ValueError from bytes() here would also escape async_send_commands error handling.)
        # Performance optimization: Using array lookup pre-calculated prefixes avoids the
        # overhead of if/elif branching and dynamic string concatenation.
        try:
            # We explicitly check bounds to ensure negative values don't
            # successfully index from the end of the tuple.
            if not 0 <= zone <= 0xFF:
                raise IndexError()
            prefix = _PACKET_PREFIXES[zone]
        except (IndexError, TypeError):
            raise ValueError(f"zone must be a byte (0-255), got {zone!r}") from None

        return (
            prefix + bytes((cmd_type[0], cmd_type[1], val, checksum)) + _PACKET_SUFFIX
        )

    async def async_send_commands(
        self,
        commands: list[tuple[list[int], int] | tuple[list[int], int, int]],
    ) -> None:
        """Send a batch of commands to the controller, max CMD_CHUNK_SIZE per network call."""
        chunk_size = CMD_CHUNK_SIZE

        async with self._lock:
            # SECURITY: Escape all control/non-printable chars to prevent Log Injection.
            # Computed once here (the host cannot change mid-call) rather than on every
            # chunk. ascii() escapes every non-printable and non-ASCII character, not
            # just \n/\r, so e.g. NUL, ESC and U+2028 can never reach the logs raw.
            sanitized_ip = ascii(str(self.ip))[1:-1]

            for i in range(0, len(commands), chunk_size):
                chunk = commands[i : i + chunk_size]

                # Throttling
                now = time.monotonic()
                elapsed = now - self._last_send_time
                if elapsed < THROTTLE_DELAY:
                    await asyncio.sleep(THROTTLE_DELAY - elapsed)

                # CMD_CHUNK_SIZE is 1 (one TCP connection per command), so the chunk
                # holds a single packet: build it directly instead of allocating a
                # one-element list and copying the whole payload through b"".join().
                # The join is kept as a fallback for any larger future chunk size.
                if len(chunk) == 1:
                    payload = self._build_packet(*chunk[0])
                else:
                    # List comprehension with tuple unpacking inside b"".join() is
                    # faster than a for-loop with conditional length checks.
                    payload = b"".join([self._build_packet(*item) for item in chunk])

                if LOGGER.isEnabledFor(logging.DEBUG):
                    LOGGER.debug(
                        "Sending batched command payload to %s:%s - %s",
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
                        sanitized_ip,
                        self.port,
                        ascii(err),
                    )
                    # ValueError can happen if self.ip contains a null byte. Re-raise as OSError
                    # so that upper layers (like LightEntity) handle it gracefully.
                    if isinstance(err, ValueError):
                        raise OSError(f"Invalid IP address: {err}") from err
                    raise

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

    def get_rainbow_command(
        self, on: bool, zone: int = 0x01
    ) -> tuple[list[int], int, int] | None:
        """Get the rainbow effect command tuple."""
        if on:
            return (CMD_TYPE_RAINBOW, VAL_RAINBOW_ON, zone)
        return None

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

    async def async_set_rainbow(self, on: bool, zone: int = 0x01) -> None:
        """Activate or deactivate the rainbow effect.

        Deactivation powers the controller off, since there is no dedicated
        'rainbow off' command on the hardware.
        """
        cmd = self.get_rainbow_command(on, zone=zone)
        if cmd:
            await self.async_send_commands([cmd])
        else:
            # Turn off power as a safe default when disabling rainbow effect
            await self.async_set_power(False, zone=zone)

    async def async_set_speed(self, speed: int, zone: int = 0x01) -> None:
        """Set pattern speed (1-10)."""
        await self.async_send_commands([self.get_speed_command(speed, zone=zone)])
