"""Tests for built-in validated Hush pipeline presets."""

from __future__ import annotations

import pytest

from core.pipeline import validate_pipeline
from core.pipeline_presets import get_preset, list_presets

EXPECTED_PRESET_IDS = ("full-research", "quick-prototype", "test-driven", "docs-first")


def test_list_presets_returns_all_expected_metadata() -> None:
    presets = list_presets()
    assert len(presets) == 4
    by_id = {p["id"]: p for p in presets}
    assert tuple(by_id.keys()) == EXPECTED_PRESET_IDS

    for preset in presets:
        assert set(preset.keys()) == {
            "id",
            "name",
            "description",
            "max_build_rounds",
            "enabled_stages",
        }
        assert isinstance(preset["name"], str) and preset["name"].strip()
        assert isinstance(preset["description"], str) and preset["description"].strip()
        assert isinstance(preset["max_build_rounds"], int)
        assert isinstance(preset["enabled_stages"], list) and len(preset["enabled_stages"]) >= 1

    assert by_id["full-research"]["max_build_rounds"] == 3
    assert "deep_research" in by_id["full-research"]["enabled_stages"]

    assert by_id["quick-prototype"]["max_build_rounds"] == 1
    assert "deep_research" not in by_id["quick-prototype"]["enabled_stages"]

    assert by_id["test-driven"]["max_build_rounds"] == 2
    assert "build" in by_id["test-driven"]["enabled_stages"]

    assert by_id["docs-first"]["max_build_rounds"] == 1
    assert "build" in by_id["docs-first"]["enabled_stages"]


@pytest.mark.parametrize("preset_id", EXPECTED_PRESET_IDS)
def test_get_preset_passes_validate_pipeline(preset_id: str) -> None:
    preset = get_preset(preset_id)
    assert set(preset.keys()) == {"id", "name", "description", "pipeline"}
    assert preset["id"] == preset_id

    validated = validate_pipeline(preset["pipeline"])
    assert validated == preset["pipeline"]


def test_get_preset_returns_independent_deep_copies() -> None:
    first = get_preset("full-research")
    original_rounds = first["pipeline"]["max_build_rounds"]
    original_title = first["pipeline"]["stages"][0]["title"]

    first["name"] = "Mutated Name"
    first["pipeline"]["max_build_rounds"] = 99
    first["pipeline"]["stages"][0]["title"] = "Mutated Title"

    second = get_preset("full-research")
    assert second["name"] != "Mutated Name"
    assert second["pipeline"]["max_build_rounds"] == original_rounds
    assert second["pipeline"]["stages"][0]["title"] == original_title


def test_get_preset_unknown_id_raises_key_error() -> None:
    with pytest.raises(KeyError):
        get_preset("does-not-exist")
