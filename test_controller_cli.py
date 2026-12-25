import argparse
import asyncio
import logging
import os
import sys

# Allow running from a checkout, without Home Assistant installed.
sys.path.insert(0, os.path.abspath(os.path.dirname(__file__)))
if "homeassistant" not in sys.modules:
    # Reuse the unit tests' Home Assistant stubs. Under pytest they are already
    # installed, and importing them again would replace them.
    import tests.conftest  # noqa: F401

from custom_components.dmx_diodeled.const import EFFECTS
from custom_components.dmx_diodeled.dmx_controller import DiodLEDController

# Command-line spelling of each effect, e.g. "rgb-fade" for "RGB Fade"
EFFECT_NAMES = {name.lower().replace(" ", "-"): name for name in EFFECTS}


async def main() -> None:
    parser = argparse.ArgumentParser(description="DiodeLED DMX CLI Tester")
    parser.add_argument(
        "--ip",
        default=os.getenv("DMX_IP"),
        help="Controller IP Address (default: DMX_IP env var)",
    )
    parser.add_argument(
        "--port", type=int, default=8899, help="Controller TCP Port (default: 8899)"
    )
    parser.add_argument(
        "--zone",
        type=int,
        default=1,
        help="Target zone byte (1-3 for zones, 0 for all zones; default: 1)",
    )

    subparsers = parser.add_subparsers(dest="command", help="Available commands")

    # Power
    cmd_power = subparsers.add_parser("power", help="Turn device ON or OFF")
    cmd_power.add_argument("state", choices=["on", "off"], help="State to set")

    # RGBW
    cmd_rgbw = subparsers.add_parser(
        "rgbw",
        help="Set RGBW colors (0-255). Values are capped at 254 by the driver. "
        "Note: The hardware white channel is non-functional. Unlike the HA integration which "
        "mixes white into RGB, this CLI script sends the raw white channel command for testing.",
    )
    cmd_rgbw.add_argument("r", type=int, help="Red channel")
    cmd_rgbw.add_argument("g", type=int, help="Green channel")
    cmd_rgbw.add_argument("b", type=int, help="Blue channel")
    cmd_rgbw.add_argument("w", type=int, help="White channel")

    # Brightness
    cmd_bright = subparsers.add_parser(
        "brightness", help="Set Master Brightness (0-255)"
    )
    cmd_bright.add_argument(
        "val",
        type=int,
        help="Brightness value in HA range (0-255). Will be mapped to 1-8.",
    )

    # Effect
    cmd_effect = subparsers.add_parser("effect", help="Trigger built-in routines")
    cmd_effect.add_argument("name", choices=["stop", *EFFECT_NAMES], help="Effect name")

    # Speed
    cmd_speed = subparsers.add_parser("speed", help="Set pattern playback speed (1-10)")
    cmd_speed.add_argument("val", type=int, help="Speed step (1=Slowest, 10=Fastest)")

    args = parser.parse_args()

    if not args.command:
        parser.print_help()
        return

    # In our CLI script, we will use a logger instead of prints for consistency
    cli_logger = logging.getLogger("dmx_cli_tester")

    if not args.ip:
        cli_logger.error(
            "No controller IP specified. Use --ip <IP> or set the DMX_IP environment variable."
        )
        sys.exit(1)

    controller = DiodLEDController(args.ip, args.port)
    cli_logger.info("Connecting to DMX controller at %s:%s...", args.ip, args.port)

    try:
        if args.command == "power":
            is_on = args.state == "on"
            await controller.async_set_power(is_on, zone=args.zone)
            cli_logger.info(
                "Sent Power %s frame (Zone 0x%02X).",
                "ON" if is_on else "OFF",
                args.zone,
            )

        elif args.command == "rgbw":
            await controller.async_set_rgbw(
                args.r, args.g, args.b, args.w, zone=args.zone
            )
            cli_logger.info(
                "Sent RGBW updates for (%s, %s, %s, %s) (Zone 0x%02X).",
                args.r,
                args.g,
                args.b,
                args.w,
                args.zone,
            )

        elif args.command == "brightness":
            await controller.async_set_brightness(args.val, zone=args.zone)
            cli_logger.info(
                "Sent brightness level mapping for %s (Zone 0x%02X).",
                args.val,
                args.zone,
            )

        elif args.command == "effect":
            if args.name == "stop":
                await controller.async_stop_effect(zone=args.zone)
                cli_logger.info("Stopped the effect (Zone 0x%02X).", args.zone)
            else:
                effect = EFFECT_NAMES[args.name]
                await controller.async_set_effect(effect, zone=args.zone)
                cli_logger.info("Started %s (Zone 0x%02X).", effect, args.zone)

        elif args.command == "speed":
            await controller.async_set_speed(args.val, zone=args.zone)
            cli_logger.info(
                "Sent speed interval update for step %s (Zone 0x%02X).",
                args.val,
                args.zone,
            )

    except Exception as e:  # noqa: BLE001 - top-level CLI boundary; report any failure and exit
        cli_logger.error("Connection Failed: %s", e)


if __name__ == "__main__":
    # Configure logging to match Home Assistant standard
    logging.basicConfig(
        level=logging.DEBUG,
        format="%(asctime)s.%(msecs)03d %(levelname)s (%(threadName)s) [%(name)s] %(message)s",
        datefmt="%Y-%m-%d %H:%M:%S",
    )

    asyncio.run(main())
