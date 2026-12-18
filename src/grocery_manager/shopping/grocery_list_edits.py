"""Merge, parse, and edit grocery list lines (no Streamlit)."""

from __future__ import annotations

from src.grocery_manager.shopping.grocery_list import _normalized_item_key, merge_grocery_items
from src.grocery_manager.shopping.line_items import parse_line_items
from src.grocery_manager.shopping.store_aisles import sort_grocery_items


def parse_line_items_text(text: str) -> list[str]:
    return parse_line_items(text)


def compute_grocery_drafts(
    items: list[str],
    readd: list[str],
    additional_text: str,
    *,
    recurring_items: list[str] | None = None,
    run_removals: set[str] | None = None,
) -> tuple[list[str], list[str]]:
    extras = parse_line_items_text(additional_text)
    recurring = list(recurring_items or [])
    draft_items = merge_grocery_items(items, readd)
    final_items = merge_grocery_items(items, readd, recurring, sort=False)
    final_items = sort_grocery_items(append_manual_items(final_items, extras))
    if run_removals:
        final_items = apply_run_removals(final_items, run_removals)
    return draft_items, final_items


def append_manual_items(items: list[str], manual_items: list[str]) -> list[str]:
    """Add the user's manual "for this week" lines exactly as typed.

    Manual items are never normalized: no prep words, adjectives, or amounts are
    dropped and the casing is kept. Only an exact (case-insensitive) repeat of a
    line already on the list is skipped.
    """
    merged = list(items)
    seen = {line.strip().lower() for line in merged}
    for raw in manual_items:
        line = raw.strip()
        if not line or line.lower() in seen:
            continue
        seen.add(line.lower())
        merged.append(line)
    return merged


def removal_matches_grocery_line(line: str, removal: str) -> bool:
    """True when *removal* targets this buy-list *line* (exact or same normalized item)."""
    stripped_line = line.strip()
    stripped_removal = removal.strip()
    if not stripped_line or not stripped_removal:
        return False
    if stripped_line.lower() == stripped_removal.lower():
        return True
    return _normalized_item_key(stripped_line) == _normalized_item_key(stripped_removal)


def apply_run_removals(items: list[str], removals: set[str]) -> list[str]:
    if not removals:
        return items
    removal_list = [name for name in removals if name.strip()]
    filtered: list[str] = []
    for line in items:
        if any(removal_matches_grocery_line(line, removal) for removal in removal_list):
            continue
        filtered.append(line)
    return filtered


def grocery_line_matches_name(line: str, name: str) -> bool:
    return removal_matches_grocery_line(line, name)
