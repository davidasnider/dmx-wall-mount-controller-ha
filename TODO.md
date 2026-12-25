# Project TODOs and Future Experiments

The following is a list of features and hardware limits that need to be tested and potentially implemented in future updates to improve the custom component.

## Feature 1: Full-Range Master Brightness Scaling (0x00 to 0xFF)
**Status:** ✅ TESTED — Hardware limit confirmed. 7-step range is real, not artificial.

**Image Analysis:** In Turn 67, your capture of the master brightness slider showed that the official app only transmits values from 02 to 08 across exactly 7 steps to command type 08 23. However, your captures for the individual Red, Green, and Blue channels in Turns 59, 63, and 65 showed that the DMX processor's transparent bridge accepts a full 0 to 255 (0x00 to 0xFF) scale for color intensity.

**Test Executed (2026-04-05):** Sent raw TCP packets to port 8899 with command type 08 23 and data bytes across the range 0x00–0x30, incrementally, using `test_brightness_range.py` with RGBW set to full white as a prerequisite.

**Result:**
- **0x00** = All zones OFF
- **0x01** = Dimmest brightness (the app missed this level — it starts at 0x02)
- **0x02–0x08** = Progressive brightness (the app's 7-step range)
- **After 0x08**, brightness wraps back to the 0x01-equivalent level and repeats

**Conclusion:** The hardware supports **9 values** (0x00–0x08): off + 8 brightness steps. The app's 0x02–0x08 mapping missed the dimmest level at 0x01. Full 0x00–0xFF linear scaling is **not supported** — the data byte wraps modulo 9. The driver has been updated to map HA brightness 0–255 → device 0x01–0x08 (8 steps), gaining one extra dim level the app never exposed.

## Feature 2: Native Home Assistant Auto-Discovery
**Image Analysis:** The screenshot from Turn 41 shows that while the control runs on TCP, the device is constantly shouting its presence on UDP port 48899. The data payload in the bottom-right pane lists the controller's active IP (e.g., `<DEVICE_IP>`), its MAC address (`<DEVICE_MAC>`), and its hardware module identifier (HF-LPB100).
**Test to Execute:** Build a background UDP listener in your Home Assistant component on port 48899 and see if you can parse that plaintext payload.
**Objective:** To enable zero-configuration setup in Home Assistant, allowing the platform to automatically detect the device's IP and create the light entity without the user having to type in any static lease information.

## Feature 3: Persistent Socket Connection & Idle Timeout
**Image Analysis:** The web interface screenshot from Turn 9 shows that the "TCP Time Out Setting" on the High-Flying Wi-Fi module is set to 300 seconds (5 minutes).
**Test to Execute:** Program Home Assistant to open a persistent connection to TCP port 8899. Wait for 305 seconds without sending any commands, and then try to fire a command.
**Objective:** To determine whether Home Assistant should connect and disconnect for every discrete command to avoid being unceremoniously dropped by the chip, or if it needs to send empty keep-alive pings to hold the socket open indefinitely.

## Feature 4: Full Color Wheel Spectrum Mapping
**Status:** ✅ TESTED — Hardware limit confirmed. 254-value cap.

**Image Analysis:** The screenshot from Turn 57 shows that when the color wheel was operated, it generated a payload of 55 99 7e bd 01 ff 01 01 4f 51 aa aa.

**Test Executed:** Send raw payloads that fix Byte 7 and 8 as 01 01, while incrementing Byte 9 from 0x00 up to 0xFF in steps of 0x10, and calculate the checksum accordingly.

**Result:**
- The hardware refuses to execute any color command where the value byte (Byte 9) is exactly `0xFF` (255).
- `0x00` through `0xFE` (254) work perfectly.

**Conclusion:** The maximum color intensity is 254, not 255. The driver has been updated to cap all color values at 254.

**Objective:** To check if the DMX processor perfectly wraps a standard continuous 360-degree Hue/Saturation color wheel across a standard 0 to 255 decimal scale on that command type, mapping colors predictably.

## Feature 5: Packet Throttle & Buffer Overflow Limit
**Status:** ✅ TESTED — Hardware requires chunking and delays.

**Image Analysis:** The screenshot from Turn 9 reveals the "Serial Port Parameters" set to a baud rate of 38400. This means that any heavy stream of Wi-Fi traffic targeting the device over the network has to funnel through a relatively slow physical serial bus on the board.

**Test Executed:** Create a loop to send non-impactful state requests or brightness queries in increasing frequency (e.g., 5 per second, then 10, then 20).

**Result:**
- The hardware requires exactly one TCP connection per 12-byte command payload. Sending multiple concatenated payloads in one stream fails.
- A delay of 0.1s is required between socket calls.

**Conclusion:** The driver has been updated to send commands in chunks of 1 with a 0.1s delay between payloads.

**Objective:** To find the breaking point of the device's light-stack memory buffer. Community accounts for Sunricher hardware suggest that sending packets too quickly can easily crash the device, requiring a full hard power-cycle to regain control. Finding this line determines the exact debouncer or rate-limiting milliseconds you must hardcode into your driver.

## Feature 6: Dedicated White Channel Functionality
**Status:** ✅ TESTED — Hardware limit confirmed. White channel is non-functional.

**Context:** The hardware defines a command type for the dedicated White channel (`08 4B`).
**Test Executed:** Sent varying intensities to the White channel while leaving RGB channels at zero.
**Result:** The hardware did not respond to the White channel commands.
**Conclusion:** The dedicated White channel is broken or unsupported on this controller. While the Home Assistant integration automatically compensates for this by converting requested White values into RGB mixing, the CLI script sends the raw White channel command directly to the hardware for testing purposes.

## Feature 7: Zone Command Identification
**Status:** ✅ TESTED (2026-12-25) — Byte 6 selects the zone. Zones 2 and 3 have not been seen lighting up.

**Test Executed:** With zone 1 lights solid blue, sent full red with different zone bytes and watched for magenta through a camera. The checksum covered Bytes 5-9 unless noted.

**Result:**

| Byte 5 | Byte 6 | Zone 1 lights |
|---|---|---|
| `01` | `FF` | respond |
| `01` | `01` | respond |
| `01` | `02`, `04`, `08` | ignore |
| `00`, `02`, `04` | `FF` | respond |
| `02`, `03` | `FF`, checksum over Bytes 7-9 only | ignore |

**Conclusion:** Byte 6 is a bitmask of the target zones (zone 1 = `01`, zone 2 = `02`, zone 3 = `04`, all = `FF`). Byte 5 does not select a zone. The checksum is the sum of Bytes 5-9; summing Bytes 7-9 only appeared to work because `01` + `FF` adds up to zero. Versions before 0.6.0 put the zone in Byte 5 with the short checksum, so zone 2 and 3 commands were ignored and zone 1 commands went to every zone.

**Still open:** Confirm on a controller with lights on zones 2 and 3.

## Feature 8: "All Zones" Command
**Status:** ✅ IMPLEMENTED — Byte 6 = `FF` addresses every zone (`--zone 0` in the CLI script).

`test_broadcast_command.py` sends a test sequence to all zones, then to each zone on its own:
```bash
uv run python test_broadcast_command.py --ip <CONTROLLER_IP>
```

## Feature 9: Remote ID Addressing for Multi-Zone Control
**Context:** In similar 2.4 GHz and Wi-Fi-to-RF lighting protocols (like Mi-Light or some Sunricher OEM remotes), multi-zone control is occasionally achieved by altering the paired device/remote identifier slightly instead of using a specific zone byte. In your captures, Bytes 2, 3, and 4 are consistently fixed as 99 7e bd.
**Test to Execute:** Keeping the rest of the payload intact, test incrementing or decrementing the last byte of the remote identifier (e.g., changing bd to be or bc), and send a standard Power ON command to see if a different receiver zone reacts.
**Objective:** To determine if zones are mapped via separate remote ID definitions or if they reside within a single ID's address space.

## Feature 10: Zone Pairing Frame Identification
**Context:** Sunricher hardware typically requires a "pairing" or "learning" sequence to bind a physical zone on the remote to an actuator or receiver. This pairing is initiated in the app by selecting a zone slot and pressing a button.
**Test to Execute:** Put a Wi-Fi DMX receiver into learning mode, open your mobile app, and execute the pairing process for a new zone while listening via your UniFi switch port mirror.
**Objective:** To capture any custom initialization or pairing packets that the app issues to link a zone, which could allow the Home Assistant plugin to natively pair new receivers to the hub on its own without needing the mobile app.

## Feature 11: Python Type Hints
**Status:** ✅ TESTED — Complete codebase annotation.

**Context:** Fully annotate the codebase with Python type hints to improve developer experience, tooling support, and maintainability.
**Test Executed:** Added typing hints throughout the custom component files and local testing scripts. Ran pre-commit checks and tests to verify validity.
**Result:** All modules have complete annotations, and type checkers pass without issues.
**Conclusion:** The codebase is fully annotated, ensuring better long-term reliability and clearer interfaces for developers. This includes type hints added to `test_controller_cli.py` and the `test_brightness_range.py` script.

*Note: Scheduled maintenance run complete for version 0.4.61.*

## Hardware Finding: Command Ordering and Repeated Power-On
**Status:** ✅ TESTED (2026-10-31)

**Test Executed:** With the output ON and blue, sent Power OFF, then a Red color command with no power-on, then Power ON, then Green, then Power ON twice more.

**Result:**
- A color command sent while the output is OFF is **ignored** — the lights stay off.
- It is also **not stored**: the following Power ON restored the color from *before* power-off (blue), not the red sent while off.
- A Power ON sent while the output is already ON has **no visible effect** (no flicker, color unchanged).

**Conclusion:** The integration sends Power ON first on every turn-on, followed by any color, brightness or effect commands.

## Hardware Finding: Built-in Effects, Stop Command and Speed
**Status:** ✅ TESTED (2026-12-25), measured from a camera stream

**Effects (`02 4E`):** Values `15`-`1E` are ten distinct patterns (see `EFFECTS` in `const.py`). `1F`-`27` look the same as `15`. `00`, `01`, `08`, `10`-`14`, `28`, `30`, `40` and `80` do nothing. Other values were not tried.

**Stop (`02 4F 15`):** Freezes the running effect on its current color, with the light still on. Ignored while the output is off.

**Power and color:** A running effect resumes after Power OFF and ON, so powering off does not end it. A color command does end it.

**Speed (`08 22`):** Seconds per color on RGB Jump (`1C`):

| Speed | 1 | 2 | 3 | 4 | 5 | 6 | 7 | 8 | 9 | 10 |
|---|---|---|---|---|---|---|---|---|---|---|
| Seconds | over 22 | 12.5 | 7.5 | 5 | 2.5 | 1.25 | 0.6 | 0.3 | 0.15 | 0.1 |

The command bytes were first found in [sunricher-wifi-mqtt](https://github.com/magcode/sunricher-wifi-mqtt), which drives a related controller.
