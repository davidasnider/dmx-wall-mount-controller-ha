# Scribe journal

## 2026-11-21 - README config-form default name was wrong
**Learning:** Config-flow defaults live in `const.py` (`DEFAULT_NAME`, `DEFAULT_PORT`) and are wired into the form schema in `config_flow.py`. When checking README install steps, compare them against those constants — the "Manual" section's Name default ("DiodeLED DMX") had drifted from `DEFAULT_NAME` ("DiodeLED DMX Controller"). Other README claims verified correct as of this run: TCP default port 8899, discovery UDP 48899 (discovery.py), `DMX_IP` env var in test_controller_cli.py, HA 2025.11 requirement (hacs.json), brand/ icons present.

## 2026-12-03 - Fixed async_set_rainbow docstring
**Learning:** README claims verified correct in this run: CLI flags (`--ip`/DMX_IP env, `--port`, `--zone` 1-3 + 0/4 broadcast), test_idle_timeout.py `--wait 305`, test_broadcast_command.py zone candidates 0x00-0x04 with brightness 0x05, THROTTLE_DELAY=0.1/CMD_CHUNK_SIZE=1, 254 RGB cap, brightness map 0-255→0x01-0x08, speed 1-10 (SPEED_MIN/MAX), configuration_url in entity.py (the "Visit" link). Remaining doc gaps if a future run wants candidates: no module docstrings in __init__.py, light.py, const.py, entity.py (number.py and dmx_controller.py have them) — but adding all of those is multiple fixes, not one.
