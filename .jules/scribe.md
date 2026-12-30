# Scribe journal

## 2026-11-21 - README config-form default name was wrong
**Learning:** Config-flow defaults live in `const.py` (`DEFAULT_NAME`, `DEFAULT_PORT`) and are wired into the form schema in `config_flow.py`. When checking README install steps, compare them against those constants — the "Manual" section's Name default ("DiodeLED DMX") had drifted from `DEFAULT_NAME` ("DiodeLED DMX Controller"). Other README claims verified correct as of this run: TCP default port 8899, discovery UDP 48899 (discovery.py), `DMX_IP` env var in test_controller_cli.py, HA 2025.11 requirement (hacs.json), brand/ icons present.

## 2026-12-03 - Fixed async_set_rainbow docstring
**Learning:** README claims verified correct in this run: CLI flags (`--ip`/DMX_IP env, `--port`, `--zone` 1-3 + 0/4 broadcast), test_idle_timeout.py `--wait 305`, test_broadcast_command.py zone candidates 0x00-0x04 with brightness 0x05, THROTTLE_DELAY=0.1/CMD_CHUNK_SIZE=1, 254 RGB cap, brightness map 0-255→0x01-0x08, speed 1-10 (SPEED_MIN/MAX), configuration_url in entity.py (the "Visit" link). Remaining doc gaps if a future run wants candidates: no module docstrings in __init__.py, light.py, const.py, entity.py (number.py and dmx_controller.py have them) — but adding all of those is multiple fixes, not one.

## 2026-12-07 - Added missing module docstring to dmx_controller.py
**Learning:** The 2026-12-03 entry's claim that dmx_controller.py has a module docstring was wrong — it did not (discovery.py also lacks one). dmx_controller.py now has one; discovery.py remains the only module without a module docstring if a future run wants it. All README claims re-verified correct this run: speed slider 1-10 with restore (number.py), zones options flow multi_select (config_flow.py DiodLEDOptionsFlow), reconfigure step, discovery host-from-source-address + MAC dedupe/canonicalization (discovery.py/config_flow.py), brand icons present, CLI --ip/--port defaults 8899 with DMX_IP env in all four test scripts, brightness 0 maps to step 1.

## 2026-12-11 - Added module docstring to discovery.py
**Learning:** discovery.py now has a module docstring. Remaining modules without one: config_flow.py (new finding — the 2026-12-07 entry claimed discovery.py was the only one, but config_flow.py also lacks a module docstring). README discovery claims re-verified correct: UDP 48899, HF-LPB100 marker, `<IP>,<MAC>,<HARDWARE_ID>` payload order (parts[0]=IP, parts[1]=MAC), host-from-source-address behavior.

## 2026-12-15 - Added module docstring to config_flow.py
**Learning:** Every module in custom_components/dmx_diodeled now has a module docstring (config_flow.py was the last one). Future scribe runs should look beyond missing docstrings — README claims were re-verified in prior runs, so consider docstring-vs-body mismatches or undocumented public helpers instead.

## 2026-12-21 - Fixed README RGBW color-wheel claim
**Learning:** The light entity declares only `ColorMode.RGB` (`_attr_supported_color_modes = {ColorMode.RGB}` in light.py), so HA never offers an RGBW color wheel and drops `rgbw_color` requests; the ATTR_RGBW_COLOR mixing branch is defensive/unreachable from HA. README now says "Full RGB color wheel support" with the white-mixing explanation kept. All other README claims and every module docstring re-verified consistent this run (strings.json == translations/en.json, manifest version 0.5.0). Remaining minor gap if a future run wants it: `DMXDiscoveryProtocol.__init__` in discovery.py has no docstring (every other class __init__ does).

## 2026-12-25 - Added docstring to DMXDiscoveryProtocol.__init__
**Learning:** Closed the gap noted on 2026-12-21: discovery.py's `__init__` now has a docstring. Note the 2026-12-21 claim "every other class __init__ does" was slightly off — the private `_Request` and `_QueuedCommand` classes in dmx_controller.py also lack __init__ docstrings, but they rely on their class docstrings, so that pattern is fine. Every public class __init__ now has one; future runs should look at README claims vs code (e.g., the "documented up to version 0.4.61" footer note vs manifest 0.5.0) or docstring-vs-body mismatches instead.

## 2026-12-29 - Updated stale version footer in README
**Learning:** The README's closing note ("tested, verified, and documented up to version X") is maintained by hand and had been stuck at 0.4.61 while the manifest moved to 0.7.0 — the 0.7.0 release commit (#197) updated every other doc but missed it. Future runs: check this footer against manifest.json after any release; TODO.md's dated hardware findings (latest 2026-12-25: effects, speed, zones) are the evidence base for what "tested" means here. All module docstrings and README claims re-verified consistent this run; no other gaps found.
