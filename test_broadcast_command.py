"""Feature 8 Test: "All Zones" Broadcast Command.

Byte 6 of every packet is a bitmask of the zones it targets. This script sends a
sequence to all zones at once (0xFF) and then to zones 1, 2 and 3 on their own,
so you can see which lights respond.

Test sequence for each zone:
  1. Power ON command
  2. Set RGBW to full white
  3. Set Brightness (0x05)
  4. Power OFF command

Uses macOS `say` command for voice announcements so you can watch the
lights across decoders/universes.

Usage:
    uv run python test_broadcast_command.py --ip <CONTROLLER_IP> [--pause 3.0]
"""

import argparse
import asyncio
import logging
import os
import shutil
import subprocess
import sys

# Allow running from a checkout, without Home Assistant installed.
sys.path.insert(0, os.path.abspath(os.path.dirname(__file__)))
if "homeassistant" not in sys.modules:
    # Reuse the unit tests' Home Assistant stubs. Under pytest they are already
    # installed, and importing them again would replace them.
    import tests.conftest  # noqa: F401

from custom_components.dmx_diodeled.dmx_controller import DiodLEDController

logger = logging.getLogger("broadcast_test")

ZONE_TEST_CASES = [
    (0, "All zones."),
    (1, "Zone 1."),
    (2, "Zone 2."),
    (3, "Zone 3."),
]


def speak(text: str) -> None:
    """Announce text using macOS text-to-speech if available."""
    if shutil.which("say"):
        subprocess.Popen(["say", text])
    else:
        logger.info("TTS [say] NOT AVAILABLE: %s", text)


async def run_test(ip: str, port: int, pause: float) -> None:
    """Run the broadcast command test sequence across zones."""
    controller = DiodLEDController(ip, port)

    logger.info("=" * 60)
    logger.info("FEATURE 8: ALL ZONES BROADCAST COMMAND TEST")
    logger.info("=" * 60)
    speak("Starting broadcast command test sequence across zones.")
    await asyncio.sleep(2.0)

    for zone, description in ZONE_TEST_CASES:
        speak(f"Testing {description}")
        logger.info("-" * 50)
        logger.info("Testing zone %d (%s)", zone, description)
        logger.info("-" * 50)

        # Step 1: Power ON
        logger.info("  Sending Power ON for zone %d", zone)
        await controller.async_set_power(True, zone=zone)
        await asyncio.sleep(pause)

        # Step 2: Set RGBW color
        logger.info("  Sending RGBW (254, 254, 254, 0) for zone %d", zone)
        await controller.async_set_rgbw(254, 254, 254, 0, zone=zone)
        await asyncio.sleep(pause)

        # Step 3: Set Brightness
        logger.info("  Sending Brightness HA 128 (0x05) for zone %d", zone)
        await controller.async_set_brightness(128, zone=zone)
        await asyncio.sleep(pause)

        # Step 4: Power OFF
        logger.info("  Sending Power OFF for zone %d", zone)
        await controller.async_set_power(False, zone=zone)
        await asyncio.sleep(pause)

    speak("Broadcast test sequence complete.")
    logger.info("=" * 60)
    logger.info("BROADCAST TEST COMPLETE")
    logger.info("=" * 60)


async def main() -> None:
    parser = argparse.ArgumentParser(
        description="Test all-zones and single-zone commands"
    )
    parser.add_argument(
        "--ip",
        default=os.getenv("DMX_IP"),
        help="Controller IP Address (default: DMX_IP env var)",
    )
    parser.add_argument(
        "--port", type=int, default=8899, help="Controller TCP Port (default: 8899)"
    )
    parser.add_argument(
        "--pause",
        type=float,
        default=3.0,
        help="Seconds to pause between test steps (default: 3.0)",
    )

    args = parser.parse_args()

    if not args.ip:
        speak("Error. No controller IP specified.")
        logger.error("No controller IP specified. Use --ip <IP> or set DMX_IP env var.")
        sys.exit(1)

    try:
        await run_test(args.ip, args.port, args.pause)
    except Exception as e:  # noqa: BLE001 - top-level CLI boundary; report any failure and exit
        speak("Connection failed.")
        logger.error("Connection failed: %s", e)
        sys.exit(1)


if __name__ == "__main__":
    logging.basicConfig(
        level=logging.DEBUG,
        format="%(asctime)s.%(msecs)03d %(levelname)s (%(threadName)s) [%(name)s] %(message)s",
        datefmt="%Y-%m-%d %H:%M:%S",
    )

    asyncio.run(main())
