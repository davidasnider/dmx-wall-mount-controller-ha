# DiodeLED DMX Controller for Home Assistant

![GitHub tag (latest by date)](https://img.shields.io/github/v/tag/davidasnider/dmx-wall-mount-controller-ha?label=version)
![HA Integration](https://img.shields.io/badge/Home%20Assistant-Integration-28B9EA.svg)
![Local API](https://img.shields.io/badge/architecture-Local%20Push-success.svg)

A native Home Assistant custom component for local, cloud-free control of **DiodeLED DI-DMX-WIFI-WMUS-3Z-WH** (and compatible OEM Sunricher) wall-mounted DMX controllers over raw TCP.

This integration connects directly via the local area network on port 8899 without relying on any cloud dependencies or the official TouchDial mobile applications.

## Installation via HACS (Recommended)

> **Note**: This is a Home Assistant **custom integration**, not an add-on. You must install it through [HACS](https://hacs.xyz/) — do **not** add this URL in the Add-on Store, or you will get a "not a valid add-on repository" error.

1. Install [HACS](https://hacs.xyz/) if you haven't already.
2. Open **HACS** from the Home Assistant sidebar.
3. Navigate to **Integrations**.
4. Click the three dots (⋮) in the top right corner and select **Custom repositories**.
5. Paste the URL of this repository (`https://github.com/davidasnider/dmx-wall-mount-controller-ha`).
6. Select Category: **Integration** and click **Add**.
7. Search for "DiodeLED DMX" in HACS, install it, and restart Home Assistant.

## Manual Installation

If you prefer not to use HACS, you can install the integration manually:

1. Copy the `custom_components/dmx_diodeled` directory from this repository into your Home Assistant's `custom_components` directory.
2. Restart Home Assistant.

## Automatic Device Discovery

The integration can find controllers on the same local network, so no manual IP lookup is required:

- **DHCP discovery:** Home Assistant watches for a device with the network name `HF-LPB100` (the Wi-Fi module in the controller). This can find your **first** controller without any configuration. It needs Home Assistant's `dhcp` integration, which is part of `default_config`. If your router shows a different name for the controller, this method does not find it.
- **UDP discovery:** The integration listens on UDP port `48899` for the periodic broadcast of compatible (HF-LPB100-based) controllers (`<IP>,<MAC>,<HARDWARE_ID>`). Home Assistant starts this listener only when it loads the integration: when at least one controller is configured, or when `configuration.yaml` has this line (restart Home Assistant after you add it):

  ```yaml
  dmx_diodeled:
  ```
- Other products use the same Wi-Fi module, so Home Assistant can offer a device that is not a DiodeLED controller. Select **Ignore** for such a device.
- When a controller is detected, Home Assistant automatically shows a notification suggesting to add it. The host is taken from the address the broadcast arrived from, and the port defaults to `8899`.
- Accepting the prompt immediately creates the integration entry and exposes the light entity (e.g., `light.diodeled_dmx`) — no need to look up the IP in your router.
- Declining the prompt is safe: the controller is simply not added, and you can add it manually later (see below) or revisit pending discoveries from **Settings** > **Devices & Services**.

> **Note:** Discovery only *offers* to add a controller — it never removes an entry. A controller that has already been added is skipped (matched by its MAC address, or by its host for controllers added manually), so repeated broadcasts will not create duplicate entries. If a discovered controller's MAC address matches an entry but its IP address changed (for example, a new DHCP lease), discovery updates that entry's host and reloads it. A repeated broadcast is handled at most once a minute, so an update, or a new offer after you delete an entry, can take about a minute.

## Adding the Device to Home Assistant (Manual)

If your controller was not offered automatically (or you prefer to configure it yourself), follow these steps to add your DMX controller:

1. **Find the IP Address:** Discover the IP address of your wall controller. You can find this in your router's DHCP lease table (look for Espressif or HF-LPB100 devices) or within the official TouchDial mobile app if previously configured. **It is highly recommended to assign a static IP address** to the controller in your router to prevent connection issues if the IP changes.
2. Open Home Assistant and navigate to **Settings** > **Devices & Services**.
3. Click the **+ Add Integration** button in the bottom right corner.
4. Search for **"DiodeLED DMX Controller"** and select it. *If it doesn't appear, try clearing your browser cache or doing a hard refresh.*
5. In the configuration dialog, enter the following details:
   - **Host:** The IP address of your DMX controller on your local network (e.g., `192.168.1.50`).
   - **Port:** `8899` (This is the default port for these devices and rarely needs changing).
   - **Name:** A friendly name for your controller (default is "DiodeLED DMX Controller").
6. Click **Submit**. Home Assistant checks that the controller accepts a connection (if it cannot, you get a "Could not connect" error and can correct the details), then adds a **device** for the controller with a light entity (e.g., `light.diodeled_dmx`) and an effect speed slider.

**Requires Home Assistant 2025.11 or newer.**

### Changing the IP Address

If the controller's IP address changes, open **Settings** > **Devices & Services**, select the DiodeLED DMX Controller, open the entry's menu (⋮) and choose **Reconfigure**. Enter the new host or port; the entities, history and automations are kept. (Discovered controllers also update their IP automatically when they broadcast from a new address.)

### Zones

The DI-DMX-WIFI-WMUS-3Z-WH has three zones. By default only zone 1 gets entities. To add zones 2 or 3, select the entry and choose **Configure**, then tick the zones that have lights connected. Each extra zone gets its own light (e.g., "Kitchen Zone 2") and effect speed slider; unticking a zone removes its entities.

> **Note:** Only zone 1 has been verified with lights connected. Zones 2 and 3 use the same zone bitmask (Byte 6), and zone 1 lights were confirmed to ignore them, but nobody has yet seen lights on those zones respond.
>
> **Upgrading to 0.6.0:** earlier versions sent every zone 1 command to *all* zones by mistake. If you have lights on zones 2 or 3 that followed the main light, enable those zones here to keep controlling them.

**Supported Entity Features:**
- **Power:** On/Off control. Every turn-on (including a color, brightness or effect change) sends the power-on command first: the hardware ignores color and brightness commands while it is off, and a repeated power-on is harmless (both verified on hardware).
- **Brightness:** 0-255 scaling (automatically mapped to the hardware's 8 native steps).
- **Color:** Full RGB color wheel support (the light exposes the RGB color mode only, since the hardware's dedicated white channel is non-functional; White intensities are mixed into the RGB spectrum rather than sent as a separate channel).
- **Effects:** Ten built-in effects, selectable from the dashboard: RGB Fade, Pastel Fade, Rainbow, Rainbow Steps, Soft White Fade, Color Build, Color Washout, RGB Jump, Color Wheel and Pastel Wheel. The hardware does not name its patterns, so these names are descriptive. Selecting "Off" or picking a color stops the effect and leaves the light on.
- **Effect Speed:** A slider (1 = slowest, 10 = fastest) sets the playback speed of the effects. The steps are uneven: on RGB Jump, each color lasts over 20 seconds at 1, 2.5 seconds at 5 and 0.1 seconds at 10. **Speeds 9 and 10 flash rapidly on some effects**, so avoid them around anyone sensitive to flashing lights. Like the light, the slider shows the last value sent and is restored after a restart.
- **Device:** All entities are grouped under one device showing the manufacturer, model, the MAC address (for discovered controllers) and a **Visit** link to the controller's built-in web settings page.
- **State:** The controller cannot report its state, so Home Assistant shows the last state it sent (an *assumed* state, with separate on/off buttons to resync the light). This state is restored after a Home Assistant restart. If a command cannot reach the controller, Home Assistant shows an error and keeps the previous state.

**Integration Icon:** The integration ships its own icon (light and dark variants) in `custom_components/dmx_diodeled/brand/`. Home Assistant 2026.3 or newer displays it automatically; older versions show the generic placeholder.

## Local Testing & Development

We have included command-line interface test scripts (`test_controller_cli.py`, `test_brightness_range.py`, `test_idle_timeout.py`, and `test_broadcast_command.py`) which allow you to send packet frames directly to the local hardware outside of the Home Assistant environment. These scripts will translate commands instantly to the required 12-byte hex stream format.

Requires `uv` installed for dependency abstraction.

*Note: The CLI script and the integration enforce hardware-specific constraints (e.g., maximum RGB color intensities of 254 and a 0.1s socket throttle delay) as verified in hardware testing.*

*Note: The codebase has been fully annotated with Python type hints to improve developer experience, tooling support, and maintainability.*

### 1. Power State Testing

Turn the controller ON:
```bash
uv run python test_controller_cli.py power on
```
Turn the controller OFF:
```bash
uv run python test_controller_cli.py power off
```

### 2. Multi-Channel RGBW Testing

The script accepts arguments across a continuous 0-255 bounds check for Red, Green, Blue, and White channels respectively. Please note that while the script accepts `0-255`, the driver enforces a maximum intensity cap of `254` due to hardware limitations on the color channels.

Additionally, the hardware's dedicated White channel (`CMD_TYPE_WHITE = [0x08, 0x4B]`) is non-functional. While the Home Assistant integration automatically compensates for this by converting requested White values into RGB mixing, the CLI script sends the raw White channel command directly to the hardware for testing purposes.

Full Red:
```bash
uv run python test_controller_cli.py rgbw 255 0 0 0
```
Cyan (Full Green + Full Blue):
```bash
uv run python test_controller_cli.py rgbw 0 255 255 0
```
Raw White Channel Test (will likely have no effect due to hardware limitations):
```bash
uv run python test_controller_cli.py rgbw 0 0 0 255
```

### 3. Master Brightness Mapping

Home Assistant maps brightness on a `0-255` scale, but the DMX controller hardware uses a `0x01` to `0x08` range (8 steps). The driver maps between them automatically:

```bash
# Minimum valid brightness step
uv run python test_controller_cli.py brightness 0 

# Midpoint brightness curve translation 
uv run python test_controller_cli.py brightness 128

# Maximum ceiling output boundary
uv run python test_controller_cli.py brightness 255
```

We also include a dedicated script to test the hardware's full-range master brightness scaling (0x00 to 0x30) limit while RGBW is active, using the `test_brightness_range.py` script:
```bash
uv run python test_brightness_range.py --ip <YOUR_CONTROLLER_IP>
```

### 4. Persistent Connection & Idle Timeout Testing

To test persistent TCP socket connection behavior and 305-second idle timeout handling against hardware:
```bash
uv run python test_idle_timeout.py --ip <YOUR_CONTROLLER_IP> [--wait 305]
```

### 5. Broadcast ("All Zones") Command Testing

To see which lights each zone controls, use `test_broadcast_command.py`. It sends a Power ON → full-white RGBW → brightness (0x05) → Power OFF sequence to all zones at once, then to zones 1, 2 and 3 individually:
```bash
uv run python test_broadcast_command.py --ip <YOUR_CONTROLLER_IP> [--pause 3.0]
```

You can also target one zone (1-3) or all zones (0) through the CLI script:
```bash
uv run python test_controller_cli.py --ip <YOUR_CONTROLLER_IP> --zone 0 power on
uv run python test_controller_cli.py --ip <YOUR_CONTROLLER_IP> --zone 2 power on
```

### 6. Dynamic Programs

Test built-in controller animations natively.

Start an effect (run `effect --help` for all names):
```bash
uv run python test_controller_cli.py effect rainbow
```

Stop the effect, leaving the light on:
```bash
uv run python test_controller_cli.py effect stop
```

Change the effect speed (Range is 1 to 10):
```bash
# Slowest speed
uv run python test_controller_cli.py speed 1

# Max speed
uv run python test_controller_cli.py speed 10
```

> **Note**: If your controller is at a different IP address or uses a port other than `8899`, pass `--ip` and/or `--port` *before* the command.
> 
> To avoid re-typing the IP each time, you can set the `DMX_IP` environment variable: `export DMX_IP=<YOUR_CONTROLLER_IP>`
> 
> Example (Custom IP): `uv run python test_controller_cli.py --ip 192.168.1.150 power on`
> Example (Custom IP and Port): `uv run python test_controller_cli.py --ip 192.168.1.150 --port 8900 effect rainbow`

### 7. Running the Test Suite

This project includes a comprehensive suite of unit tests built with `pytest`. The test suite is fully annotated with Python type hints for clarity and maintainability. To run the tests locally and ensure all functionality is working as expected:

```bash
uv run pytest tests/
```

## Troubleshooting & Debugging

If the integration doesn't seem to be working, here are the steps to isolate the problem:

### 1. Using the TouchDial Mobile App at the Same Time
You can control the lights from the official TouchDial mobile app and from Home Assistant at the same time (tested on one controller). Home Assistant cannot see changes made in the app, so it keeps showing the last state it sent. If Home Assistant cannot connect, close the app and try again, in case the app is using the connection.

Additionally, the hardware requires commands to be sent individually (one TCP connection for each command) with a 0.1s delay between payloads (`THROTTLE_DELAY` in `const.py`). The integration does this automatically with a command queue:

- When commands arrive faster than the controller accepts them (for example, while you drag a color or brightness slider), a newer value replaces an older value that is not sent yet.
- Turning a zone off goes before all other queued commands, and cancels the zone's queued commands. A color, brightness, speed or effect stop that was not sent yet is sent with the zone's next power-on.
- Zones take turns, so many changes in one zone do not block the other zones.

### 2. Verify Basic Connectivity with the CLI
Use the included `test_controller_cli.py` script to bypass Home Assistant entirely and test the direct network connection from your computer:
```bash
uv run python test_controller_cli.py --ip <YOUR_CONTROLLER_IP> power on
```
If this fails, the problem is at the network level:
- Ensure the IP address is correct (ping it!).
- Ensure your Home Assistant / computer is on the same network subnet/VLAN as the controller.
- Check if your router or firewall is blocking TCP port `8899`.

### 3. Running Local Tests
If you make modifications to the codebase, verify that your changes have not introduced any regressions by running the test suite locally:
```bash
uv run pytest tests/
```

### 4. Enable Home Assistant Debug Logging
If the CLI works but the Home Assistant integration does not, you can enable verbose logging to see exactly what hex payloads HA is trying to send.

Add the following to your Home Assistant `configuration.yaml`:

```yaml
logger:
  default: info
  logs:
    custom_components.dmx_diodeled: debug
```

Restart Home Assistant, attempt to turn the light on/off from the dashboard, and then check `Settings` > `System` > `Logs` (or view the `home-assistant.log` file directly). You will see the exact connection attempts and byte arrays being sent.


*Note: As thoroughly tested, the hardware limits are verified; full-range color intensity mapping (0x00 to 0xFF) was tested and found unsupported, strictly wrapping modulo 9 or capping at 254 depending on the command type.*

*Note: All features and hardware limits have been successfully tested, verified, and documented up to version 0.4.61.*
