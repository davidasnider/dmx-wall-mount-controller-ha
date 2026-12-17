"""Direct tests for the MAC validation/normalisation helpers in config_flow.

These two pure functions decide entity unique IDs and discovery dedup across
__init__.py, entity.py and the config flow itself. Only a couple of happy
paths were covered indirectly via the discovery flow; these tests pin every
accepted and rejected spelling so a change to the grammar cannot silently
split one device into two unique IDs (or merge two devices).
"""

import pytest

from custom_components.dmx_diodeled.config_flow import (
    _mac_canonical_id,
    _mac_is_well_formed,
)


@pytest.mark.parametrize(
    "mac",
    [
        # bare hex, twelve digits
        "aabbccddeeff",
        "0123456789ab",
        # colon separated, six two-digit groups
        "aa:bb:cc:dd:ee:ff",
        "00:11:22:33:44:55",
        # dash separated, six two-digit groups
        "aa-bb-cc-dd-ee-ff",
        "00-11-22-33-44-55",
    ],
)
def test_well_formed_accepts_single_consistent_spelling(mac: str) -> None:
    assert _mac_is_well_formed(mac) is True


@pytest.mark.parametrize(
    "mac",
    [
        # too short / too long (bare or grouped)
        "",
        "aabbccddeef",
        "aabbccddeeff00",
        "aa:bb:cc:dd:ee",  # only five groups
        "aa:bb:cc:dd:ee:ff:00",  # seven groups
        "aa-bb-cc-dd-ee",
        # mixed or misplaced separators
        "aa:bb-cc:dd:ee:ff",
        "aabbcc-dd-eeff",  # separator not between every group
        ":aa:bb:cc:dd:ee:",  # leading/trailing separators
        "aa::bb:cc:dd:ee:ff",  # empty group from doubled separator
        # non-hex characters
        "aabbccddeegg",
        "aa:bb:cc:dd:ee:gg",
        "AA-BB-CC-DD-EE-FF",  # uppercase is not accepted (callers lowercase)
        "aa bb cc dd ee ff",  # space is not a separator
    ],
)
def test_well_formed_rejects_malformed_or_mixed_spellings(mac: str) -> None:
    assert _mac_is_well_formed(mac) is False


@pytest.mark.parametrize(
    "mac",
    [
        "aabbccddeeff",
        "aa:bb:cc:dd:ee:ff",
        "aa-bb-cc-dd-ee-ff",
    ],
)
def test_canonical_id_maps_every_spelling_to_colon_form(mac: str) -> None:
    assert _mac_canonical_id(mac) == "aa:bb:cc:dd:ee:ff"


def test_canonical_id_normalises_all_digit_spellings() -> None:
    assert _mac_canonical_id("0123456789ab") == "01:23:45:67:89:ab"
    assert _mac_canonical_id("00-11-22-33-44-55") == "00:11:22:33:44:55"


def test_canonical_id_is_stable_under_reapplication() -> None:
    once = _mac_canonical_id("aabbccddeeff")
    assert _mac_canonical_id(once) == once


def test_every_accepted_spelling_of_one_mac_shares_a_canonical_id() -> None:
    spellings = ["aabbccddeeff", "aa:bb:cc:dd:ee:ff", "aa-bb-cc-dd-ee-ff"]
    ids = {_mac_canonical_id(mac) for mac in spellings}
    assert len(ids) == 1, f"spellings split into multiple unique IDs: {ids}"
