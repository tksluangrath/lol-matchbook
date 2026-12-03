"""Data Dragon variant filtering, plus a live regression check (173 champions on 16.15.1)."""

import pytest

from app.data_pipeline.data_dragon import (
    _filter_variants,
    fetch_champion_data,
    get_current_patch,
)


# Hand-built fixture.


def _entry(name: str, key: str) -> dict:
    return {"name": name, "id": key, "key": key}


FIXTURE_RAW = {
    "Ahri": _entry("Ahri", "Ahri"),
    "Jade_Ahri": _entry("Ahri", "Jade_Ahri"),
    "MonkeyKing": _entry("Wukong", "MonkeyKing"),
    "Jade_Wukong": _entry("Wukong", "Jade_Wukong"),
    "Garen": _entry("Garen", "Garen"),
}


def test_filter_variants_drops_underscore_prefixed_duplicates():
    result = _filter_variants(FIXTURE_RAW)
    # 5 entries, 2 collision groups (Ahri, and "Wukong" shared by MonkeyKing/Jade_Wukong) -> 3 kept.
    assert set(result.keys()) == {"Ahri", "MonkeyKing", "Garen"}
    assert len(result) == 3


def test_filter_variants_keeps_key_with_no_underscore_prefix():
    result = _filter_variants(FIXTURE_RAW)
    assert "Jade_Ahri" not in result
    assert "Jade_Wukong" not in result
    assert result["MonkeyKing"]["name"] == "Wukong"


def test_filter_variants_no_collision_passthrough():
    result = _filter_variants({"Garen": _entry("Garen", "Garen")})
    assert result == {"Garen": _entry("Garen", "Garen")}


def test_filter_variants_raises_on_ambiguous_group():
    # Two underscore-free keys share a name: must raise, not guess.
    ambiguous = {
        "FooA": _entry("Foo", "FooA"),
        "FooB": _entry("Foo", "FooB"),
    }
    with pytest.raises(ValueError):
        _filter_variants(ambiguous)


# Live network.


def test_live_champion_count_regression():
    live_patch = get_current_patch()
    data = fetch_champion_data(live_patch)

    # An ambiguous group would have raised already.
    assert len(data) > 0
    for key, entry in data.items():
        assert entry["name"]  # every kept entry has a name field

    if live_patch == "16.15.1":
        assert len(data) == 173
    else:
        # Patch moved on; report the count instead of asserting it.
        print(
            f"[informational] live patch advanced to {live_patch}; "
            f"filtered champion count = {len(data)} (not asserted == 173)"
        )
