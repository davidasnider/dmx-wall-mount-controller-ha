## 2026-12-05 - Rainbow command coverage + detect-secrets pragma gotcha
**Learning:** `pytest --cov` is not installed (can't add deps), so gap-hunt by grepping
function names against `tests/`. Note `testpaths = ["tests"]` — the root-level
`test_*.py` files are hardware scripts, not part of the suite. Gotcha for any test that
embeds long hex literals: detect-secrets' `# pragma: allowlist secret` is only honored on
the SAME line as the literal, and ruff-format (line-length 88) will wrap a long assert and
split the comment from the literal, re-triggering the hook. Safe pattern:
`expected = bytes.fromhex("...")  # pragma: allowlist secret` on one short line, then
assert against the variable. (tests/test_rainbow.py uses exactly this pattern: every pragma
line is under 88 chars, so ruff-format keeps the comment attached and detect-secrets passes.)

## 2026-12-07 - Entity helper coverage gap
**Learning:** entity.py's `configured_zones`/`zone_unique_id` had no direct tests despite
deciding entity IDs and zone fan-out. They are pure functions taking a SimpleNamespace-style
entry (only `.options` / `.entry_id` needed), so they test without any HA stubs beyond conftest.
Most other gaps (MAC canonicalization, migration, discovery security) are already covered by
test_config_flow.py and test_init.py.

## 2026-12-10 - Command value math gap
**Learning:** get_brightness_command/get_speed_command are always mocked in
test_light.py/test_number.py, so their real scaling/clamping math was untested;
covered in tests/test_command_values.py. Discovery, framing and light state
machinery are already well covered — future runs should look elsewhere (e.g.
config_flow validation branches) rather than re-auditing those files.

## 2026-12-12 - RGBW clamp coverage
**Learning:** light.py's async_turn_on clamps twice on the RGBW path: min(255, r+w)
in the mix and then min(..., 254) in the RGB branch. The first clamp is
behaviorally redundant (the second is stricter), so tests can only pin the
observable contract: channel 255 never reaches get_rgb_commands and stored state
matches. Covered in tests/test_light_rgbw_clamping.py. Remaining untested spots
are tiny (number restore with last_state=None, config_flow options no_zones edge);
the repo is now well covered — future runs may legitimately find nothing.

## 2026-12-15 - Last flagged gap closed (number restore None guard)
**Learning:** The `last_state=None` early-return in DiodLEDSpeed.async_added_to_hass was
the last gap named in previous entries; now covered by
tests/test_number.py::test_restore_without_previous_state_keeps_value_untouched (sentinel
value proves the guard returns without touching state; removing the guard fails the test).
The repo is essentially fully covered — future runs should expect no_change unless a new
source file or feature lands.

## 2026-12-17 - MAC helper direct coverage
**Learning:** The 2026-12-07 entry claimed MAC canonicalization was covered by
test_config_flow.py, but that was only indirect happy-path coverage — the pure
helpers `_mac_is_well_formed` / `_mac_canonical_id` (config_flow.py) had no direct
tests for their rejection branches (mixed separators, wrong group counts, uppercase).
Now pinned in tests/test_mac_helpers.py. These helpers gate unique-ID dedup in
__init__.py, entity.py and the discovery flow, so grammar changes matter.

## 2026-12-19 - Post-connect failure path in async_send_commands
**Learning:** The one remaining gap after the earlier coverage sweeps was the
error branch in dmx_controller.async_send_commands where open_connection SUCCEEDS
but drain()/write fails: writer cleanup, no _last_send_time update on failure, and
cleanup errors must not mask the original error. Covered in
tests/test_send_failure_cleanup.py. Mocking note: unittest.mock.patch turns the
async open_connection into an AsyncMock, so `mock.return_value = (reader, writer)`
works with the real asyncio.wait_for. The repo is now essentially exhaustively
covered — future runs should expect no_change unless new source lands.

## 2026-12-26 - async_run_to_completion cancellation branch
**Learning:** entity.async_run_to_completion had no direct tests; the light/number
tests only covered it indirectly via mocked sends. The cancellation branch's done
callback (consuming a late failure so asyncio never logs "Task exception was
never retrieved") is observable only at task finalization: the cancelled outer
task pins the inner one via its _fut_waiter, so you must `del task`, clear every
list holding the inner task, spin the loop with sleep(0), then `del late` +
gc.collect() to trigger __del__ inside the test. Install a custom loop exception
handler and check caplog for "never retrieved". Verified: removing the callback
fails the test; cancelling the inner task fails two tests. Covered in
tests/test_run_to_completion.py (4 tests). The repo remains essentially fully
covered — this was the last named gap.

## 2026-12-28 - async_check_connection cleanup-failure branch
**Learning:** The last untested error path was the `except (TimeoutError, OSError): pass`
around `writer.wait_closed()` in dmx_controller.async_check_connection's finally block: a
probe connection that cannot be closed cleanly must still count as reachable (the connect
succeeded — that is the only reachability signal). Covered in
tests/test_check_connection_cleanup.py (3 tests, including a lock-release check bounded by
asyncio.wait_for so a leaked lock fails instead of hanging). Mutation-verified: removing the
swallow guard fails both parameterized cases. The repo is now exhaustively covered — future
runs should expect no_change unless new source lands.
