"""Pantry list: names only, alphabetical, searchable (Pantry has no aisles)."""

from __future__ import annotations

from src.grocery_manager.ui.views.pantry_recurring import _filter_pantry_names


def test_filter_pantry_names_matches_item_names() -> None:
    names = ["lettuce", "limes", "milk"]
    assert _filter_pantry_names(names, "") == names
    assert _filter_pantry_names(names, "lime") == ["limes"]
    assert _filter_pantry_names(names, "missing") == []
