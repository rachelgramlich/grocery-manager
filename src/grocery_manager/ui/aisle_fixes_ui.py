"""Fix an item's store aisle from the grocery list; the app remembers it for every list.

Fixes live in the Notion "Aisle fixes" database (see
``integrations/notion/aisle_fixes.py``) and win over every built-in rule.
"""

from __future__ import annotations

__all__ = [
    "apply_saved_aisle_fixes",
    "render_fix_aisle_form",
    "render_saved_aisle_fixes",
]

import httpx
import streamlit as st

from src.grocery_manager.integrations.notion_io_errors import NOTION_BOUNDARY_ERRORS
from src.grocery_manager.shopping.store_aisles import (
    aisle_label,
    classify_aisle,
    ingredient_name,
    load_store_aisles,
    set_saved_aisle_fixes,
)
from src.grocery_manager.ui.components.loading import loading_indicator
from src.grocery_manager.ui.ids import (
    CONTROL_PANTRY_AISLE_FIXES_REMOVE,
    CONTROL_WEEKLY_GROCERY_RESULT_FIX_AISLE,
    control_streamlit_key,
)
from src.grocery_manager.ui.notion_cache import cached_aisle_fixes, invalidate_aisle_fixes_cache

_FIX_ERRORS: tuple[type[Exception], ...] = (*NOTION_BOUNDARY_ERRORS, httpx.HTTPError)
_LOAD_ERROR_KEY = "aisle_fixes_load_error"
_SAVED_NOTICE_KEY = "aisle_fixes_saved_notice"


def apply_saved_aisle_fixes() -> list:
    """Load saved fixes from Notion and hand them to ``classify_aisle``.

    A Notion problem never blocks the list: it falls back to the built-in rules and
    the fix form shows why.
    """
    try:
        fixes = cached_aisle_fixes()
    except _FIX_ERRORS as exc:
        st.session_state[_LOAD_ERROR_KEY] = str(exc)
        return []
    st.session_state.pop(_LOAD_ERROR_KEY, None)
    set_saved_aisle_fixes({fix.item: fix.aisle_id for fix in fixes})
    return fixes


def _save_fix(item: str, label: str) -> None:
    from src.grocery_manager.integrations.notion.aisle_fixes import NotionAisleFixesDB

    NotionAisleFixesDB().save_fix(item, label)


def _remove_fix(page_id: str) -> None:
    from src.grocery_manager.integrations.notion.aisle_fixes import NotionAisleFixesDB

    NotionAisleFixesDB().remove_fix(page_id)


def render_fix_aisle_form(items: list[str]) -> None:
    """Grocery list control: pick an item and the aisle it is really in."""
    lines = [line.strip() for line in items if line.strip()]
    if not lines:
        return
    cfg = load_store_aisles()
    current = {line: classify_aisle(line, config=cfg) for line in lines}
    with st.expander("Fix an item's aisle", expanded=_SAVED_NOTICE_KEY in st.session_state):
        st.caption(
            "Pick an item and the aisle it's really in at your store. The app remembers it "
            "for every future list (saved in Notion under **Aisle fixes**; change or remove "
            "fixes on the Pantry & recurring page).",
        )
        if st.session_state.get(_LOAD_ERROR_KEY):
            st.caption(f"Saved fixes couldn't load: {st.session_state[_LOAD_ERROR_KEY]}")
        notice = st.session_state.pop(_SAVED_NOTICE_KEY, None)
        if notice:
            st.success(notice)
        with st.form(
            control_streamlit_key(CONTROL_WEEKLY_GROCERY_RESULT_FIX_AISLE),
            clear_on_submit=True,
        ):
            line = st.selectbox(
                "Item",
                options=lines,
                index=None,
                placeholder="Pick an item…",
                format_func=lambda value: f"{value}  ·  {aisle_label(current[value], config=cfg)}",
                key="grocery_fix_aisle_item",
            )
            new_aisle = st.selectbox(
                "Aisle it belongs in",
                options=list(cfg.aisle_order),
                index=None,
                placeholder="Pick an aisle…",
                format_func=lambda aisle_id: aisle_label(aisle_id, config=cfg),
                key="grocery_fix_aisle_target",
            )
            if not st.form_submit_button("Save aisle"):
                return
        if line is None or new_aisle is None:
            st.warning("Pick an item and an aisle first.")
            return
        label = aisle_label(new_aisle, config=cfg)
        item = ingredient_name(line) or line
        try:
            with loading_indicator("Saving aisle fix…"):
                _save_fix(item, label)
        except _FIX_ERRORS as exc:
            st.error(f"Couldn't save the aisle fix: {exc}")
            return
        invalidate_aisle_fixes_cache()
        apply_saved_aisle_fixes()
        st.session_state[_SAVED_NOTICE_KEY] = f"“{item}” will always go in {label}."
        st.rerun()


def render_saved_aisle_fixes() -> None:
    """Pantry page block: every saved fix, with a way to undo it."""
    st.markdown("### Aisle fixes")
    st.caption(
        "Items you moved to another aisle from the grocery list. These win over the "
        "built-in aisle rules. Add more from **Fix an item's aisle** under a built list.",
    )
    fixes = apply_saved_aisle_fixes()
    if st.session_state.get(_LOAD_ERROR_KEY):
        st.caption(f"Couldn't load aisle fixes: {st.session_state[_LOAD_ERROR_KEY]}")
        return
    if not fixes:
        st.caption("No aisle fixes yet.")
        return
    cfg = load_store_aisles()
    for fix in sorted(fixes, key=lambda f: (cfg.aisle_order.index(f.aisle_id), f.item.lower())):
        col_item, col_button = st.columns([5, 1])
        col_item.markdown(f"{fix.item} → **{aisle_label(fix.aisle_id, config=cfg)}**")
        if col_button.button(
            "Remove",
            key=f"{control_streamlit_key(CONTROL_PANTRY_AISLE_FIXES_REMOVE)}_{fix.page_id}",
            help="Go back to the built-in aisle for this item",
        ):
            try:
                with loading_indicator("Removing aisle fix…"):
                    _remove_fix(fix.page_id)
            except _FIX_ERRORS as exc:
                st.error(f"Couldn't remove it: {exc}")
                return
            invalidate_aisle_fixes_cache()
            apply_saved_aisle_fixes()
            st.rerun()
