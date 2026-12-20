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
    set_pantry_item_aisle,
)
from src.grocery_manager.shopping.recurring_weekly_items import (
    append_recurring_weekly_item,
    remove_recurring_weekly_item,
)
from src.grocery_manager.shopping.store_aisles import (
    StoreAisleConfig,
    aisle_label,
    built_in_aisle,
    classify_aisle,
    load_store_aisles,
)
from src.grocery_manager.ui.aisle_fixes_ui import (
    apply_saved_aisle_fixes,
    remove_aisle_override,
    render_aisle_override_queue,
    render_flagged_lists_batch,
    save_aisle_override,
)
from src.grocery_manager.ui.components.loading import loading_indicator
from src.grocery_manager.ui.notion_cache import (
    cached_pantry_entries,
    cached_recurring_items,
    invalidate_household_cache,
)

if TYPE_CHECKING:
    from collections.abc import Callable

_PANTRY_AISLE_CAPTION = (
    "Grouped by store walk order, with the same aisles your grocery list uses "
    "(built-in list plus any aisle overrides)."
)
_BUILT_IN_CHOICE = "__built_in__"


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


def _append_pantry_item_idempotent(name: str, *, aisle_label: str) -> bool:
    """Return True when the item is in the pantry after this call (added or already present)."""
    if append_pantry_item(name, section=aisle_label):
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


def _pantry_display_aisle_label(entry: object, *, config: StoreAisleConfig) -> str:
    """Same aisle the grocery list would use; the Notion Store Aisle column isn't read."""
    aisle_id = classify_aisle(str(getattr(entry, "name", "")), config=config)
    return aisle_label(aisle_id, config=config)


def _group_pantry_items_by_store_aisle(
    entries: list,
    *,
    config: StoreAisleConfig,
) -> list[tuple[str, list[str]]]:
    by_label: dict[str, list[str]] = {}
    for entry in entries:
        label = _pantry_display_aisle_label(entry, config=config)
        by_label.setdefault(label, []).append(str(getattr(entry, "name", "")))

    walk_order = [aisle_label(aisle_id, config=config) for aisle_id in config.aisle_order]
    rank = {label.lower(): index for index, label in enumerate(walk_order)}

    grouped: list[tuple[str, list[str]]] = []

    def _aisle_sort_key(text: str) -> tuple[int, str]:
        return rank.get(text.lower(), 999), text.lower()

    for label in sorted(by_label.keys(), key=_aisle_sort_key):
        names = sorted(set(by_label[label]), key=str.lower)
        grouped.append((label, names))
    return grouped


def _filter_grouped_pantry_aisles(
    grouped: list[tuple[str, list[str]]],
    query: str,
) -> list[tuple[str, list[str]]]:
    needle = query.strip().casefold()
    if not needle:
        return grouped
    filtered: list[tuple[str, list[str]]] = []
    for aisle_label_text, items in grouped:
        matched = [name for name in items if needle in name.casefold()]
        if matched:
            filtered.append((aisle_label_text, matched))
    return filtered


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
    aisle_config: StoreAisleConfig,
    search_query: str,
    on_remove: Callable[[str], bool],
) -> None:
    """Grouped pantry list by store aisle with search and collapsible aisle groups."""
    grouped_aisles = _group_pantry_items_by_store_aisle(pantry_entries, config=aisle_config)
    visible_aisles = _filter_grouped_pantry_aisles(grouped_aisles, search_query)
    searching = bool(search_query.strip())

    if not grouped_aisles:
        if pantry_entries:
            st.caption("No pantry items matched a store aisle.")
        else:
            st.caption("No pantry items yet.")
        return

    if searching and not visible_aisles:
        st.caption(f"No pantry items match “{search_query.strip()}”.")
        return

    for aisle_heading, items in visible_aisles:
        title = f"{aisle_heading} ({len(items)})"
        with st.expander(title, expanded=searching):
            _render_pantry_items_with_inline_remove(
                items,
                aisle=aisle_heading,
                on_remove=on_remove,
            )


def _set_item_aisle(name: str, aisle_id: str, *, config: StoreAisleConfig) -> str:
    """Make *name* land in *aisle_id*: an override only when the built-in list differs.

    Returns the aisle label. Picking the built-in aisle removes any override instead,
    so the overrides table only ever holds real disagreements.
    """
    if built_in_aisle(name, config=config) == aisle_id:
        remove_aisle_override(name)
    else:
        save_aisle_override(name, aisle_label(aisle_id, config=config))
    return aisle_label(aisle_id, config=config)


def _render_pantry_add_form(*, aisle_config: StoreAisleConfig) -> None:
    with st.form("pantry_add_form", clear_on_submit=True):
        new_pantry_name = st.text_input("Add pantry item", placeholder="e.g. soy sauce")
        new_pantry_aisle = st.selectbox(
            "Store aisle (optional)",
            options=[_BUILT_IN_CHOICE, *aisle_config.aisle_order],
            format_func=lambda aisle_id: (
                "Same as the grocery list"
                if aisle_id == _BUILT_IN_CHOICE
                else aisle_label(aisle_id, config=aisle_config)
            ),
            help="Leave it to file the item where the built-in list puts it. Pick an aisle "
            "only if that's wrong; it's saved as an aisle override.",
        )
        if st.form_submit_button("Add to pantry", type="primary"):
            name = new_pantry_name.strip()
            if not name:
                st.warning("Enter an item name.")
                return
            try:
                with loading_indicator("Adding to pantry…"):
                    if new_pantry_aisle != _BUILT_IN_CHOICE:
                        _set_item_aisle(name, new_pantry_aisle, config=aisle_config)
                    aisle_name = aisle_label(
                        classify_aisle(name, config=aisle_config),
                        config=aisle_config,
                    )
                    added = _append_pantry_item_idempotent(name, aisle_label=aisle_name)
            except NOTION_BOUNDARY_ERRORS as exc:
                st.error(f"Couldn't add it: {exc}")
                return
            if added:
                st.success(f"Added “{name}” to pantry ({aisle_name}).")
                st.rerun()
            else:
                st.warning("Could not add — empty name or already in pantry.")


def _pantry_move_option_label(entry: object, aisle_config: StoreAisleConfig) -> str:
    aisle = _pantry_display_aisle_label(entry, config=aisle_config)
    return f"{getattr(entry, 'name', '')} ({aisle})"


def _render_pantry_move_form(pantry_entries: list, *, aisle_config: StoreAisleConfig) -> None:
    """Move a pantry item to another aisle: saved as an aisle override (Pantry page and lists)."""
    entries = [e for e in pantry_entries if getattr(e, "page_id", None)]
    if not entries:
        return
    by_id = {e.page_id: e for e in entries}
    aisle_ids = list(aisle_config.aisle_order)
    with st.form("pantry_move_form", clear_on_submit=True):
        st.markdown("**Change an item's store aisle**")
        page_id = st.selectbox(
            "Pantry item",
            options=sorted(by_id, key=lambda pid: by_id[pid].name.casefold()),
            index=None,
            placeholder="Pick an item…",
            format_func=lambda pid: _pantry_move_option_label(by_id[pid], aisle_config),
            key="pantry_move_item",
        )
        new_aisle = st.selectbox(
            "New store aisle",
            options=aisle_ids,
            format_func=lambda aisle_id: aisle_label(aisle_id, config=aisle_config),
            key="pantry_move_aisle",
        )
        if st.form_submit_button("Move item"):
            if page_id is None:
                st.warning("Pick a pantry item.")
                return
            name = by_id[page_id].name
            try:
                with loading_indicator("Updating store aisle…"):
                    label = _set_item_aisle(name, new_aisle, config=aisle_config)
                    # Keep the Notion column readable; the app itself doesn't read it.
                    set_pantry_item_aisle(page_id, label)
            except NOTION_BOUNDARY_ERRORS as exc:
                st.error(f"Couldn't move it: {exc}")
                return
            invalidate_household_cache()
            st.success(f"Moved “{name}” to {label}.")
            st.rerun()


def _render_staples_block() -> None:
    st.markdown("### Pantry")
    st.caption(_PANTRY_AISLE_CAPTION)
    aisle_config = load_store_aisles()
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
        aisle_config=aisle_config,
        search_query=search_query,
        on_remove=_remove_pantry_item_and_invalidate,
    )
    _render_pantry_add_form(aisle_config=aisle_config)
    _render_pantry_move_form(pantry_entries, aisle_config=aisle_config)


def _safe_pantry_entries() -> list:
    try:
        return _load_pantry_entries_from_notion()
    except ValueError:
        return []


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
    render_aisle_override_queue(_safe_pantry_entries())
