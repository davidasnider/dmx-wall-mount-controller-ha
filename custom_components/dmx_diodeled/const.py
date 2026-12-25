"""Constants for the DiodeLED DMX Controller integration."""

import logging

LOGGER = logging.getLogger(__package__)

DOMAIN: str = "dmx_diodeled"

DEFAULT_PORT: int = 8899
DEFAULT_NAME: str = "DiodeLED DMX Controller"

MANUFACTURER: str = "DiodeLED"
MODEL: str = "DI-DMX-WIFI-WMUS-3Z-WH"

# Zones. Byte 6 of every packet is a bitmask of the target zones (zone 1 = 0x01,
# zone 2 = 0x02, zone 3 = 0x04, all = 0xFF). Zone 1 is verified on hardware;
# zones 2 and 3 are opt-in via the options flow because no lights were available
# to see them respond.
CONF_ZONES: str = "zones"
ZONES: list[int] = [1, 2, 3]
# Pseudo zone number that addresses every zone at once.
ZONE_ALL: int = 0
ZONE_ALL_MASK: int = 0xFF
DEFAULT_ZONES: list[int] = [1]

# Seconds to wait for the controller when checking the connection in the config flow
CONNECT_TIMEOUT: float = 5.0

# Command Frame Components
HEADER: int = 0x55
IDENTIFIER: list[int] = [0x99, 0x7E, 0xBD]
# Byte 5: always 0x01. The hardware does not select a zone with it.
CONSTANT: int = 0x01
FOOTER: list[int] = [0xAA, 0xAA]

# Command Types (Byte 7 and 8)
CMD_TYPE_POWER: list[int] = [0x02, 0x12]
CMD_TYPE_BRIGHTNESS: list[int] = [0x08, 0x23]
CMD_TYPE_RED: list[int] = [0x08, 0x48]
CMD_TYPE_GREEN: list[int] = [0x08, 0x49]
CMD_TYPE_BLUE: list[int] = [0x08, 0x4A]
CMD_TYPE_WHITE: list[int] = [0x08, 0x4B]
CMD_TYPE_EFFECT: list[int] = [0x02, 0x4E]
CMD_TYPE_EFFECT_STOP: list[int] = [0x02, 0x4F]
CMD_TYPE_SPEED: list[int] = [0x08, 0x22]

# Values
VAL_POWER_ON: int = 0xAB
VAL_POWER_OFF: int = 0xA9
VAL_EFFECT_STOP: int = 0x15

# Built-in patterns (Byte 9 of CMD_TYPE_EFFECT). The hardware does not name them;
# the names describe what each one was seen to do. 0x1F-0x27 repeat 0x15.
EFFECTS: dict[str, int] = {
    "RGB Fade": 0x15,
    "Pastel Fade": 0x16,
    "Rainbow": 0x17,
    "Rainbow Steps": 0x18,
    "Soft White Fade": 0x19,
    "Color Build": 0x1A,
    "Color Washout": 0x1B,
    "RGB Jump": 0x1C,
    "Color Wheel": 0x1D,
    "Pastel Wheel": 0x1E,
}

# Limits
BRIGHTNESS_MIN: int = 0x01
BRIGHTNESS_MAX: int = 0x08
SPEED_MIN: int = 0x01
SPEED_MAX: int = 0x0A

# Rate Limiting (seconds between network payloads)
THROTTLE_DELAY: float = (
    0.1  # Hardware handles burst commands, but we delay between socket calls
)
