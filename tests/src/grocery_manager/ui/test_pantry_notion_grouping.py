"""Pantry list: grouped by the in-app aisles at display time (Pantry stores no aisle)."""

from __future__ import annotations

from src.grocery_manager.shopping.store_aisles import (
    aisle_label,
    load_store_aisles,
    set_saved_aisle_fixes,
)
from src.grocery_manager.ui.views.pantry_recurring import (
    _filter_pantry_names,
    _group_pantry_names_by_aisle,
)


def test_filter_pantry_names_matches_item_names() -> None:
    names = ["lettuce", "limes", "milk"]
    assert _filter_pantry_names(names, "") == names
    assert _filter_pantry_names(names, "lime") == ["limes"]
    assert _filter_pantry_names(names, "missing") == []


def test_pantry_groups_by_in_app_aisles_in_walk_order() -> None:
    config = load_store_aisles()
    grouped = _group_pantry_names_by_aisle(["soy sauce", "cumin", "olive oil"], config=config)
    walk = [aisle_label(a, config=config) for a in config.aisle_order]
    labels = [label for label, _ in grouped]
    assert labels == sorted(labels, key=walk.index)
    assert dict(grouped)["Spices & seasonings"] == ["cumin"]
    assert dict(grouped)["Sauces & condiments"] == ["soy sauce"]


def test_pantry_grouping_follows_aisle_overrides() -> None:
    config = load_store_aisles()
    set_saved_aisle_fixes({"bananas": "baking"})
    try:
        grouped = _group_pantry_names_by_aisle(["bananas"], config=config)
    finally:
        set_saved_aisle_fixes({})
    assert grouped == [("Baking", ["bananas"])]
