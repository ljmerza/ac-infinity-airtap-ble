"""strings.json, translations/en.json and icons.json have to stay in step.

Home Assistant only reads translations/en.json for a custom integration, so it holds the
same keys as strings.json with every [%key:...%] reference written out.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

COMPONENT = Path(__file__).parent.parent / "custom_components" / "ac_infinity_airtap_ble"


def _load(name: str) -> dict[str, Any]:
    data: dict[str, Any] = json.loads((COMPONENT / name).read_text())
    return data


def _flatten(node: Any, prefix: str = "") -> dict[str, str]:
    if isinstance(node, dict):
        flat: dict[str, str] = {}
        for key, value in node.items():
            flat.update(_flatten(value, f"{prefix}{key}."))
        return flat
    return {prefix.rstrip("."): node}


def test_en_json_matches_strings_json() -> None:
    strings = _flatten(_load("strings.json"))
    english = _flatten(_load("translations/en.json"))
    assert strings.keys() == english.keys()
    for key, value in strings.items():
        assert "[%key:" not in english[key], key
        if "[%key:" not in value:
            assert english[key] == value, key


def test_icons_have_translated_entities() -> None:
    names = _load("strings.json")["entity"]
    for platform, entities in _load("icons.json")["entity"].items():
        assert set(entities) <= set(names[platform]), platform
