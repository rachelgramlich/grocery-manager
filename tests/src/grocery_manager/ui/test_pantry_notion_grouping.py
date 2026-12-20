"""Pantry UI grouping: same aisles as the grocery list (Notion Store Aisle is not read)."""

from __future__ import annotations

from dataclasses import dataclass

from src.grocery_manager.shopping.store_aisles import load_store_aisles, set_saved_aisle_fixes
from src.grocery_manager.ui.views.pantry_recurring import (
    _filter_grouped_pantry_aisles,
    _group_pantry_items_by_store_aisle,
    _pantry_display_aisle_label,
)


@dataclass
class _Entry:
    name: str
    section: str | None


def test_pantry_display_ignores_notion_store_aisle_column() -> None:
    config = load_store_aisles()
    entry = _Entry(name="bananas", section="Baking")
    assert _pantry_display_aisle_label(entry, config=config) == "Fruit"


def test_pantry_groups_follow_saved_aisle_override() -> None:
    config = load_store_aisles()
    set_saved_aisle_fixes({"bananas": "baking"})
    try:
        grouped = _group_pantry_items_by_store_aisle(
            [_Entry(name="bananas", section=None)],
            config=config,
        )
    finally:
        set_saved_aisle_fixes({})
    assert grouped == [("Baking", ["bananas"])]


def test_filter_grouped_pantry_aisles_matches_item_names() -> None:
    grouped = [("Produce", ["limes", "lettuce"]), ("Dairy", ["milk"])]
    assert _filter_grouped_pantry_aisles(grouped, "") == grouped
    filtered = _filter_grouped_pantry_aisles(grouped, "lime")
    assert filtered == [("Produce", ["limes"])]
    assert _filter_grouped_pantry_aisles(grouped, "missing") == []
