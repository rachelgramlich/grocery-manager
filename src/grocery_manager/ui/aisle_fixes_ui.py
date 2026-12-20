"""Fix an item's store aisle from the grocery list; the app remembers it for every list.

Fixes live in the Notion "Aisle fixes" database (see
``integrations/notion/aisle_fixes.py``) and win over every built-in rule.
"""

from __future__ import annotations

__all__ = [
    "apply_saved_aisle_fixes",
    "remove_aisle_override",
    "render_aisle_override_queue",
    "render_fix_aisle_form",
    "render_flag_for_aisle_fixes_button",
    "render_flagged_lists_batch",
    "save_aisle_override",
]

from typing import Any

import httpx
import streamlit as st

from src.grocery_manager.integrations.notion_io_errors import NOTION_BOUNDARY_ERRORS
from src.grocery_manager.shopping.aisle_name_reading import aisle_fix_key
from src.grocery_manager.shopping.store_aisles import (
    aisle_label,
    built_in_aisle,
    classify_aisle,
    ingredient_name,
    load_store_aisles,
    resolve_pantry_aisle_id,
    set_saved_aisle_fixes,
)
from src.grocery_manager.ui.components.loading import loading_indicator
from src.grocery_manager.ui.ids import (
    CONTROL_PANTRY_AISLE_FIXES_REMOVE,
    CONTROL_PANTRY_AISLE_OVERRIDES_CLEAR_PROMOTED,
    CONTROL_PANTRY_AISLE_OVERRIDES_USE_NOTION,
    CONTROL_PANTRY_FLAGGED_LISTS_SAVE,
    CONTROL_WEEKLY_GROCERY_RESULT_FIX_AISLE,
    CONTROL_WEEKLY_GROCERY_RESULT_FLAG_AISLE_FIXES,
    control_streamlit_key,
)
from src.grocery_manager.ui.notion_cache import (
    cached_aisle_fixes,
    cached_flagged_lists,
    invalidate_aisle_fixes_cache,
    invalidate_flagged_lists_cache,
)

_FIX_ERRORS: tuple[type[Exception], ...] = (*NOTION_BOUNDARY_ERRORS, httpx.HTTPError)
_LOAD_ERROR_KEY = "aisle_fixes_load_error"
_SAVED_NOTICE_KEY = "aisle_fixes_saved_notice"
_BATCH_NOTICE_KEY = "aisle_fixes_batch_notice"
_FLAGGED_RESULT_KEY = "aisle_fix_flagged_items"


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


def save_aisle_override(item: str, label: str) -> None:
    """Save an aisle override for *item* and refresh what ``classify_aisle`` sees."""
    _save_fix(item, label)
    invalidate_aisle_fixes_cache()
    apply_saved_aisle_fixes()


def remove_aisle_override(item: str) -> None:
    """Drop any override for *item* (no-op when there is none)."""
    from src.grocery_manager.integrations.notion.aisle_fixes import NotionAisleFixesDB

    if NotionAisleFixesDB().remove_fix_for_item(item):
        invalidate_aisle_fixes_cache()
        apply_saved_aisle_fixes()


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


_PROMOTE_HELP = (
    "To promote: run `just promote-aisle-overrides` on your computer, open a PR with the "
    "changes, and once it's live press **Clear overrides the list now covers**."
)


def _notion_column_drift(pantry_entries: list, cfg: Any) -> list[tuple[Any, str, str]]:
    """Pantry rows whose Notion Store Aisle (edited by hand) differs from the app's aisle."""
    drift: list[tuple[Any, str, str]] = []
    for entry in pantry_entries:
        stored = str(getattr(entry, "section", None) or "").strip()
        if not stored or not getattr(entry, "page_id", None):
            continue
        stored_id = resolve_pantry_aisle_id(stored, config=cfg)
        if stored_id is None or stored_id not in cfg.aisle_order or stored_id == "other":
            continue
        app_id = classify_aisle(entry.name, config=cfg)
        if stored_id != app_id:
            drift.append((entry, stored_id, app_id))
    return drift


def render_aisle_override_queue(pantry_entries: list | None = None) -> None:
    """Pantry page block: aisle overrides waiting to be promoted into the built-in list.

    The goal is an empty table. Each row shows the override next to what the built-in
    list says; once a promotion ships, the list agrees and the override can be cleared.
    """
    st.markdown("### Aisle overrides to promote")
    st.caption(
        "Aisles you changed by hand, from the grocery list or this page. They win over "
        "the built-in list until they're promoted into it. Goal: keep this empty.",
    )
    fixes = apply_saved_aisle_fixes()
    if st.session_state.get(_LOAD_ERROR_KEY):
        st.caption(f"Couldn't load aisle overrides: {st.session_state[_LOAD_ERROR_KEY]}")
        return
    cfg = load_store_aisles()
    _render_notion_column_drift(pantry_entries or [], cfg)
    if not fixes:
        st.caption("No overrides. The built-in list covers everything ✓")
        return
    covered = [f for f in fixes if built_in_aisle(f.item, config=cfg) == f.aisle_id]
    waiting = [f for f in fixes if f not in covered]
    st.caption(
        f"{len(waiting)} to promote, {len(covered)} already covered by the built-in list. "
        + _PROMOTE_HELP,
    )
    for fix in sorted(fixes, key=lambda f: (cfg.aisle_order.index(f.aisle_id), f.item.lower())):
        col_item, col_button = st.columns([5, 1])
        built_in = aisle_label(built_in_aisle(fix.item, config=cfg), config=cfg)
        status = "covered, can clear" if fix in covered else f"list says {built_in}"
        col_item.markdown(
            f"{fix.item} → **{aisle_label(fix.aisle_id, config=cfg)}** ({status})",
        )
        if col_button.button(
            "Remove",
            key=f"{control_streamlit_key(CONTROL_PANTRY_AISLE_FIXES_REMOVE)}_{fix.page_id}",
            help="Go back to the built-in aisle for this item",
        ):
            _remove_and_rerun([fix.page_id], "Removing aisle override…")
    if covered and st.button(
        f"Clear overrides the list now covers ({len(covered)})",
        key=control_streamlit_key(CONTROL_PANTRY_AISLE_OVERRIDES_CLEAR_PROMOTED),
        help="Removes only overrides the built-in list already agrees with; nothing changes aisle.",
    ):
        _remove_and_rerun([f.page_id for f in covered], "Clearing promoted overrides…")


def _remove_and_rerun(page_ids: list[str], message: str) -> None:
    try:
        with loading_indicator(message):
            for page_id in page_ids:
                _remove_fix(page_id)
    except _FIX_ERRORS as exc:
        st.error(f"Couldn't remove it: {exc}")
        return
    invalidate_aisle_fixes_cache()
    apply_saved_aisle_fixes()
    st.rerun()


def _render_notion_column_drift(pantry_entries: list, cfg: Any) -> None:
    """Hand edits to the Pantry Store Aisle column in Notion aren't read by the app.

    Show them so they can become overrides (then promoted) instead of silently drifting.
    """
    drift = _notion_column_drift(pantry_entries, cfg)
    if not drift:
        return
    st.warning(
        f"{len(drift)} Pantry item(s) have a different Store Aisle in Notion than the app "
        "uses. The app no longer reads that column; turn them into overrides to keep them.",
    )
    for entry, stored_id, app_id in drift:
        st.caption(
            f"{entry.name}: Notion says **{aisle_label(stored_id, config=cfg)}**, "
            f"app uses **{aisle_label(app_id, config=cfg)}**",
        )
    if st.button(
        "Use the Notion aisles (save as overrides)",
        key=control_streamlit_key(CONTROL_PANTRY_AISLE_OVERRIDES_USE_NOTION),
    ):
        try:
            with loading_indicator("Saving aisle overrides…"):
                for entry, stored_id, _app_id in drift:
                    _save_fix(entry.name, aisle_label(stored_id, config=cfg))
        except _FIX_ERRORS as exc:
            st.error(f"Couldn't save everything: {exc}")
            return
        invalidate_aisle_fixes_cache()
        apply_saved_aisle_fixes()
        st.rerun()


# --- flag a whole list now, fix it later in one batch ----------------------------------


def _flag_list(items: list[str], *, page_id: str | None, log: dict[str, Any] | None) -> str:
    from src.grocery_manager.integrations.notion.list_logs import NotionListDebugLogsDB

    return NotionListDebugLogsDB().flag_for_aisle_fixes(items, page_id=page_id, log=log)


def render_flag_for_aisle_fixes_button(result: dict[str, Any], items: list[str]) -> None:
    """Next to Copy list: mark this list in Notion Debug Logs as needing aisle fixes."""
    lines = [line.strip() for line in items if line.strip()]
    if not lines:
        return
    if result.get(_FLAGGED_RESULT_KEY) == tuple(lines):
        st.caption("Flagged for aisle fixes ✓ — fix it with the others on the Pantry page.")
        return
    if not st.button(
        "Flag for aisle fixes",
        key=control_streamlit_key(CONTROL_WEEKLY_GROCERY_RESULT_FLAG_AISLE_FIXES),
        help="Save this list to Notion Debug Logs, flagged to fix its aisles later "
        "together with other flagged lists (Pantry page).",
        width="stretch",
    ):
        return
    try:
        with loading_indicator("Flagging list…"):
            page_id = _flag_list(
                lines,
                page_id=result.get("debug_log_notion_page_id"),
                log=result.get("debug_log"),
            )
    except _FIX_ERRORS as exc:
        st.error(f"Couldn't flag the list: {exc}")
        return
    result["debug_log_notion_page_id"] = page_id
    result[_FLAGGED_RESULT_KEY] = tuple(lines)
    invalidate_flagged_lists_cache()
    st.rerun()


def _clear_flags(page_ids: list[str]) -> None:
    from src.grocery_manager.integrations.notion.list_logs import NotionListDebugLogsDB

    db = NotionListDebugLogsDB()
    for page_id in page_ids:
        db.clear_aisle_fix_flag(page_id)


def _batch_rows(flagged: list[Any]) -> list[dict[str, str]]:
    cfg = load_store_aisles()
    rows: list[dict[str, str]] = []
    seen: set[str] = set()
    for flagged_list in flagged:
        for line in flagged_list.items:
            key = aisle_fix_key(line)
            if not key or key in seen:
                continue
            seen.add(key)
            current = aisle_label(classify_aisle(line, config=cfg), config=cfg)
            rows.append({"Item": line, "Aisle now": current, "Move to": current})
    order = {aisle_label(a, config=cfg): i for i, a in enumerate(cfg.aisle_order)}
    rows.sort(key=lambda row: (order.get(row["Aisle now"], 99), row["Item"].lower()))
    return rows


def render_flagged_lists_batch() -> None:
    """Pantry page block: every item from lists flagged for aisle fixes, fixed in one go."""
    st.markdown("### Lists flagged for aisle fixes")
    notice = st.session_state.pop(_BATCH_NOTICE_KEY, None)
    if notice:
        st.success(notice)
    apply_saved_aisle_fixes()
    try:
        flagged = cached_flagged_lists()
    except _FIX_ERRORS as exc:
        st.caption(f"Couldn't load flagged lists: {exc}")
        return
    if not flagged:
        st.caption(
            "No flagged lists. Use **Flag for aisle fixes** next to **Copy list** at the "
            "end of the weekly plan to collect lists here.",
        )
        return
    titles = ", ".join(f.title or "untitled list" for f in flagged)
    st.caption(
        f"{len(flagged)} flagged list(s): {titles}. Change **Move to** for anything in the "
        "wrong aisle, then save. Unchanged rows are left alone.",
    )
    cfg = load_store_aisles()
    rows = _batch_rows(flagged)
    edited = st.data_editor(
        rows,
        key="aisle_fix_batch_editor",
        hide_index=True,
        width="stretch",
        disabled=["Item", "Aisle now"],
        column_config={
            "Move to": st.column_config.SelectboxColumn(
                "Move to",
                options=[aisle_label(a, config=cfg) for a in cfg.aisle_order],
                required=True,
            ),
        },
    )
    if not st.button(
        "Save aisle changes and clear flags",
        key=control_streamlit_key(CONTROL_PANTRY_FLAGGED_LISTS_SAVE),
        type="primary",
    ):
        return
    changes = [
        (row["Item"], row["Move to"])
        for row in edited
        if row.get("Move to") and row["Move to"] != row["Aisle now"]
    ]
    try:
        with loading_indicator("Saving aisle fixes…"):
            for line, label in changes:
                _save_fix(ingredient_name(line) or line, label)
            _clear_flags([f.page_id for f in flagged])
    except _FIX_ERRORS as exc:
        st.error(f"Couldn't save everything: {exc}")
        return
    invalidate_aisle_fixes_cache()
    invalidate_flagged_lists_cache()
    apply_saved_aisle_fixes()
    st.session_state[_BATCH_NOTICE_KEY] = (
        f"Saved {len(changes)} aisle fix(es) and cleared {len(flagged)} flag(s)."
    )
    st.rerun()
