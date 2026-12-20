"""Pantry page: recurring items and staples blocks."""

from __future__ import annotations

import hashlib
import html
from typing import TYPE_CHECKING

import streamlit as st

from src.grocery_manager.config import load_config
from src.grocery_manager.integrations.notion_io_errors import NOTION_BOUNDARY_ERRORS
from src.grocery_manager.shopping.pantry import (
    _matches_pantry_search,
    append_pantry_item,
    remove_pantry_item_by_name,
)
from src.grocery_manager.shopping.recurring_weekly_items import (
    append_recurring_weekly_item,
    remove_recurring_weekly_item,
)
from src.grocery_manager.shopping.store_aisles import (
    StoreAisleConfig,
    aisle_label,
    classify_aisle,
    load_store_aisles,
)
from src.grocery_manager.ui.aisle_fixes_ui import (
    apply_saved_aisle_fixes,
    render_aisle_override_queue,
    render_flagged_lists_batch,
)
from src.grocery_manager.ui.components.loading import loading_indicator
from src.grocery_manager.ui.notion_cache import (
    cached_pantry_entries,
    cached_recurring_items,
    invalidate_household_cache,
)

if TYPE_CHECKING:
    from collections.abc import Callable

_PANTRY_CAPTION = (
    "Items you always have, grouped by the same aisles the grocery list uses "
    "(built-in list plus any aisle overrides below). Pantry stores no aisle."
)


def _load_pantry_entries_from_notion() -> list:
    config = load_config()
    return cached_pantry_entries(pantry_database_id=config.notion_pantry_database_id)


def _pantry_already_has(name: str, entries: list) -> bool:
    cleaned = name.strip()
    if not cleaned:
        return False
    return any(
        _matches_pantry_search(cleaned, str(getattr(entry, "name", ""))) for entry in entries
    )


def _append_pantry_item_idempotent(name: str) -> bool:
    """Return True when the item is in the pantry after this call (added or already present)."""
    if append_pantry_item(name):
        invalidate_household_cache()
        return True
    if _pantry_already_has(name, _load_pantry_entries_from_notion()):
        invalidate_household_cache()
        return True
    return False


def _append_recurring_item_idempotent(name: str) -> bool:
    """Return True when the item is on the recurring list after this call."""
    if append_recurring_weekly_item(name):
        invalidate_household_cache()
        return True
    return any(existing.casefold() == name.casefold() for existing in cached_recurring_items())


def _remove_recurring_item_and_invalidate(name: str) -> bool:
    if remove_recurring_weekly_item(name):
        invalidate_household_cache()
        return True
    return False


def _remove_pantry_item_and_invalidate(name: str) -> bool:
    if remove_pantry_item_by_name(name):
        invalidate_household_cache()
        return True
    return False


def _group_pantry_names_by_aisle(
    names: list[str],
    *,
    config: StoreAisleConfig,
) -> list[tuple[str, list[str]]]:
    """Group names under the aisle the grocery list would use, in store walk order.

    Computed at display time from the built-in list plus aisle overrides; Pantry
    itself stores no aisle.
    """
    by_aisle: dict[str, list[str]] = {}
    for name in names:
        by_aisle.setdefault(classify_aisle(name, config=config), []).append(name)
    return [
        (aisle_label(aisle_id, config=config), sorted(by_aisle[aisle_id], key=str.lower))
        for aisle_id in config.aisle_order
        if aisle_id in by_aisle
    ]


def _filter_pantry_names(names: list[str], query: str) -> list[str]:
    needle = query.strip().casefold()
    if not needle:
        return names
    return [name for name in names if needle in name.casefold()]


def _pantry_remove_button_key(*, aisle: str, name: str) -> str:
    digest = hashlib.sha256(f"{aisle}|{name}".encode()).hexdigest()[:16]
    return f"pantry_rm_{digest}"


def _render_pantry_items_with_inline_remove(
    items: list[str],
    *,
    aisle: str,
    on_remove: Callable[[str], bool],
) -> None:
    for name in items:
        label_col, btn_col = st.columns([11, 1], gap="small")
        with label_col:
            st.markdown(
                f'<p class="gw-pantry-item">{html.escape(name)}</p>',
                unsafe_allow_html=True,
            )
        with btn_col:
            if st.button(
                "x",
                key=_pantry_remove_button_key(aisle=aisle, name=name),
                help=f"Remove “{name}” from pantry",
                type="secondary",
            ):
                with loading_indicator("Updating pantry…"):
                    removed = on_remove(name)
                if removed:
                    st.rerun()
                else:
                    st.warning(f"Could not remove “{name}”.")


def _render_markdown_item_list(items: list[str], *, item_class: str) -> None:
    if not items:
        return
    lines = [f'<li class="{item_class}">{html.escape(name)}</li>' for name in items]
    st.markdown(
        f'<ul class="gw-item-list">{"".join(lines)}</ul>',
        unsafe_allow_html=True,
    )


def _render_remove_picker(
    *,
    items: list[str],
    key: str,
    label: str,
    on_remove: Callable[[str], bool],
) -> None:
    if not items:
        return
    with st.form(f"{key}_remove_form", clear_on_submit=False):
        pick = st.selectbox(
            label,
            options=["", *items],
            format_func=lambda name: name or "Choose an item…",
            key=key,
            label_visibility="visible",
        )
        if st.form_submit_button("Remove selected", type="secondary"):
            if not pick:
                st.warning("Choose an item to remove.")
            elif on_remove(pick):
                st.rerun()
            else:
                st.warning(f"Could not remove “{pick}”.")


def _render_recurring_block() -> None:
    st.markdown("### Recurring weekly items")
    template = cached_recurring_items()
    if template:
        _render_markdown_item_list(template, item_class="gw-recurring-item")
        _render_remove_picker(
            items=template,
            key="pantry_recurring_remove_pick",
            label="Remove a recurring item",
            on_remove=_remove_recurring_item_and_invalidate,
        )
    else:
        st.caption("_No recurring items yet._")

    with st.form("recurring_add_form", clear_on_submit=True):
        new_recurring = st.text_input("Add recurring item", placeholder="e.g. berries")
        if st.form_submit_button("Add recurring item"):
            name = new_recurring.strip()
            if not name:
                st.warning("Enter an item name.")
            elif _append_recurring_item_idempotent(name):
                st.success(f"Added “{name}” to recurring items.")
                st.rerun()
            else:
                st.warning("Could not add — empty name or already on the list.")


def _render_pantry_table(
    pantry_entries: list,
    *,
    search_query: str,
    on_remove: Callable[[str], bool],
) -> None:
    """Pantry items grouped by aisle (computed, not stored), with search and remove."""
    names = sorted({str(getattr(e, "name", "")) for e in pantry_entries} - {""}, key=str.lower)
    if not names:
        st.caption("No pantry items yet.")
        return
    visible = _filter_pantry_names(names, search_query)
    if not visible:
        st.caption(f"No pantry items match “{search_query.strip()}”.")
        return
    searching = bool(search_query.strip())
    if searching:
        st.caption(f"{len(visible)} of {len(names)} item(s)")
    for heading, items in _group_pantry_names_by_aisle(visible, config=load_store_aisles()):
        with st.expander(f"{heading} ({len(items)})", expanded=searching):
            _render_pantry_items_with_inline_remove(items, aisle=heading, on_remove=on_remove)


def _render_pantry_add_form() -> None:
    with st.form("pantry_add_form", clear_on_submit=True):
        new_pantry_name = st.text_input("Add pantry item", placeholder="e.g. soy sauce")
        if st.form_submit_button("Add to pantry", type="primary"):
            name = new_pantry_name.strip()
            if not name:
                st.warning("Enter an item name.")
                return
            try:
                with loading_indicator("Adding to pantry…"):
                    added = _append_pantry_item_idempotent(name)
            except NOTION_BOUNDARY_ERRORS as exc:
                st.error(f"Couldn't add it: {exc}")
                return
            if added:
                st.success(f"Added “{name}” to pantry.")
                st.rerun()
            else:
                st.warning("Could not add — empty name or already in pantry.")


def _render_staples_block() -> None:
    st.markdown("### Pantry")
    st.caption(_PANTRY_CAPTION)
    apply_saved_aisle_fixes()
    try:
        with loading_indicator("Loading pantry from Notion…"):
            pantry_entries = _load_pantry_entries_from_notion()
    except ValueError as exc:
        st.error(str(exc))
        pantry_entries = []

    search_query = st.text_input(
        "Search pantry",
        placeholder="Filter by item name…",
        key="pantry_staples_search",
    )
    _render_pantry_table(
        pantry_entries,
        search_query=search_query,
        on_remove=_remove_pantry_item_and_invalidate,
    )
    _render_pantry_add_form()


def render_pantry_and_recurring() -> None:
    st.caption(
        "Recurring items are added to every new weekly list. "
        "Pantry items are assumed on hand when building grocery lists.",
    )

    _render_recurring_block()
    st.divider()
    _render_staples_block()
    st.divider()
    render_flagged_lists_batch()
    render_aisle_override_queue()
