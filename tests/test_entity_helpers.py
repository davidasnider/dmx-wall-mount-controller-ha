"""Direct tests for the shared entity helpers in entity.py.

These pure functions decide which zones get entities and what unique IDs those
entities carry, so a regression here would silently drop or duplicate devices.
"""

import types
from typing import Any

from custom_components.dmx_diodeled.entity import configured_zones, zone_unique_id


def _entry(options: dict[str, Any]) -> Any:
    return types.SimpleNamespace(entry_id="test_entry_id", options=options)


# --- configured_zones -------------------------------------------------------


def test_configured_zones_defaults_to_zone_one() -> None:
    """An entry with no zones option only gets the legacy zone 1."""
    assert configured_zones(_entry({})) == [1]


def test_configured_zones_sorts_and_converts_to_int() -> None:
    """Zones come back ascending and coerced to int, whatever the options hold."""
    entry = _entry({"zones": [3, 1, 2]})
    assert configured_zones(entry) == [1, 2, 3]

    string_entry = _entry({"zones": ["3", "1"]})
    zones = configured_zones(string_entry)
    assert zones == [1, 3]
    assert all(isinstance(zone, int) for zone in zones)


def test_configured_zones_empty_list_yields_no_zones() -> None:
    """An explicitly empty zones option means no entities, not the default."""
    assert configured_zones(_entry({"zones": []})) == []


# --- zone_unique_id ---------------------------------------------------------


def test_zone_one_keeps_legacy_unique_id() -> None:
    """Zone 1 must keep the pre-zone ID so existing installs keep entity IDs."""
    assert zone_unique_id("abc123", 1) == "diodeled_dmx_abc123"
    assert zone_unique_id("abc123", 1, "speed") == "diodeled_dmx_abc123_speed"


def test_other_zones_get_zone_segment() -> None:
    """Zones 2 and up insert a _zone_N segment before the suffix."""
    assert zone_unique_id("abc123", 2) == "diodeled_dmx_abc123_zone_2"
    assert zone_unique_id("abc123", 3) == "diodeled_dmx_abc123_zone_3"
    assert zone_unique_id("abc123", 3, "speed") == "diodeled_dmx_abc123_zone_3_speed"


def test_suffix_appended_with_underscore() -> None:
    """A non-empty suffix is joined with a single underscore, never doubled."""
    base = zone_unique_id("abc123", 1)
    suffixed = zone_unique_id("abc123", 1, "speed")
    assert suffixed == f"{base}_speed"
