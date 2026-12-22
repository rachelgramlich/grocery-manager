"""Pre-build grocery options and final grocery list display."""

from __future__ import annotations

import json
from pathlib import Path
from typing import TYPE_CHECKING

import streamlit as st

from src.grocery_manager.shopping.grocery_list import (
    NAME_LINK_STALE_VERIFY_MESSAGE,
    align_item_provenance_with_items,
    format_grocery_items_copy_text,
    format_item_provenance,
    format_meals_copy_html,
    format_meals_copy_text,
)
from src.grocery_manager.shopping.grocery_list_edits import (
    compute_grocery_drafts,
    parse_line_items_text,
    removal_matches_grocery_line,
)
from src.grocery_manager.shopping.meal_recipe_links import meal_entries_with_links
from src.grocery_manager.ui.aisle_fixes_ui import (
    apply_saved_aisle_fixes,
    render_fix_aisle_form,
    render_flag_for_aisle_fixes_button,
)
from src.grocery_manager.ui.components.loading import loading_indicator
from src.grocery_manager.ui.db_access import get_db
from src.grocery_manager.ui.grocery_flow import (
    GroceryPreBuildOptions,
    default_pre_build_grocery_options,
    stash_grocery_result,
    sync_list_debug_log_adjustments,
)
from src.grocery_manager.ui.grocery_helpers import render_copy_button
from src.grocery_manager.ui.ids import (
    BLOCK_WEEKLY_GROCERY_PRE_BUILD,
    BLOCK_WEEKLY_GROCERY_RECIPE_REVIEW,
    BLOCK_WEEKLY_GROCERY_RESULT,
    BLOCK_WEEKLY_GROCERY_RESULT_CUSTOMIZE,
    BLOCK_WEEKLY_GROCERY_RESULT_SUMMARY,
    CONTROL_WEEKLY_GROCERY_RESULT_DOWNLOAD_DEBUG_LOG,
    CONTROL_WEEKLY_GROCERY_RESULT_VIEW_DEBUG_LOG_NOTION,
    control_streamlit_key,
)
from src.grocery_manager.ui.notion_cache import cached_query_recipes
from src.grocery_manager.ui.views.weekly_plan.recipe_review import (
    _render_per_recipe_review,
    _start_recipe_review,
)
from src.grocery_manager.ui.views.weekly_plan.state import (
    _clear_grocery_result,
    _ensure_weekly_plan_saved_before_grocery,
    _grocery_pre_extra_items_widget_key,
    _render_pending_grocery_overwrite_prompt,
    _weekly_plan_mode,
)
from src.grocery_manager.ui.views.weekly_plan.step_ui import (
    WeeklyRailStep,
    clear_expanded_step_override,
    queue_weekly_scroll,
    render_weekly_sub_block_anchor,
    set_expanded_step,
)

if TYPE_CHECKING:
    from src.grocery_manager.integrations.notion import NotionRecipesDB, Recipe


def _build_result_added_items(result: dict) -> list[str]:
    recurring_items: list[str] = result.get("recurring_items") or []
    extra_items = parse_line_items_text(result.get("additional_text", ""))
    added_items: list[str] = []
    seen: set[str] = set()
    for item in [*recurring_items, *extra_items]:
        key = item.strip().lower()
        if not key or key in seen:
            continue
        seen.add(key)
        added_items.append(item)
    return added_items


def _buy_list_line_options(result: dict) -> list[str]:
    """Lines on the buy list before one-time removals (for adjust multiselects)."""
    readd: list[str] = result.get("readd") or []
    _, lines = compute_grocery_drafts(
        result["items"],
        readd,
        result.get("additional_text", ""),
        recurring_items=result.get("recurring_items"),
        run_removals=None,
    )
    return lines


def _run_removal_defaults(result: dict, buy_lines: list[str]) -> list[str]:
    removal_keys = {name.strip().lower() for name in (result.get("run_removals") or [])}
    if not removal_keys:
        return []
    return [
        line
        for line in buy_lines
        if any(removal_matches_grocery_line(line, key) for key in removal_keys)
    ]


def _render_build_result_summary(result: dict) -> None:
    added_items = _build_result_added_items(result)
    excluded: list[str] = list(result.get("excluded") or [])

    render_weekly_sub_block_anchor(BLOCK_WEEKLY_GROCERY_RESULT_SUMMARY)
    with st.expander("Summary", expanded=False):
        col_added, col_removed = st.columns(2)
        with col_added:
            st.markdown("**Added**")
            if added_items:
                for item in added_items:
                    st.write(f"- {item}")
            else:
                st.write("_None_")
        with col_removed:
            st.markdown("**Removed (pantry)**")
            if excluded:
                for item in excluded:
                    st.write(f"- {item}")
            else:
                st.write("_None_")


def _render_adjust_this_week_list(result: dict) -> None:
    excluded: list[str] = list(result.get("excluded") or [])
    buy_lines = _buy_list_line_options(result)

    with st.expander("Adjust this week's list", expanded=False):
        if excluded:
            readd = st.multiselect(
                "Add to grocery list from pantry (1x)",
                options=excluded,
                default=result.get("readd", []),
                key="grocery_readd",
                help="Add pantry-removed items back for this trip only.",
            )
            result["readd"] = readd
        else:
            st.caption("No pantry-removed items to add back.")
            result["readd"] = []

        if buy_lines:
            remove_once = st.multiselect(
                "Remove from grocery list (1x)",
                options=buy_lines,
                default=_run_removal_defaults(result, buy_lines),
                key="grocery_remove_once",
                help="Skip these lines on this trip only; they are not added to the pantry.",
            )
            result["run_removals"] = sorted(
                {line.strip().lower() for line in remove_once if line.strip()},
            )
        else:
            st.caption("No buy-list lines to remove for this run.")


def _render_debug_log_download(result: dict) -> None:
    path_value = result.get("debug_log_path")
    log = result.get("debug_log")
    if path_value:
        path = Path(path_value)
        if path.is_file():
            payload = path.read_text(encoding="utf-8")
            file_name = path.name
        elif log:
            payload = json.dumps(log, indent=2, ensure_ascii=False)
            file_name = "grocery-list-debug.json"
        else:
            return
    elif log:
        payload = json.dumps(log, indent=2, ensure_ascii=False)
        file_name = "grocery-list-debug.json"
    else:
        return
    st.download_button(
        "Download JSON copy",
        data=payload,
        file_name=file_name,
        mime="application/json",
        key=control_streamlit_key(CONTROL_WEEKLY_GROCERY_RESULT_DOWNLOAD_DEBUG_LOG),
        help="Optional offline copy of this build trace.",
    )


def _render_debug_log_controls(result: dict) -> None:
    url = result.get("debug_log_notion_url")
    log = result.get("debug_log")
    if not url and not log:
        return
    if url:
        st.link_button(
            "View debug log in Notion",
            url=url,
            type="secondary",
            help="Opens the saved build trace in your Notion workspace (same from any browser).",
            use_container_width=False,
            key=control_streamlit_key(CONTROL_WEEKLY_GROCERY_RESULT_VIEW_DEBUG_LOG_NOTION),
        )
        st.caption(
            "Each weekly list build is saved to your Notion **`[GW DEV] Debug logs`** database "
            "(weekly grocery list traces only for now).",
        )
    with st.expander("Advanced: download JSON", expanded=False):
        _render_debug_log_download(result)


def _render_added_and_removed_summary(result: dict) -> None:
    """Post-build summary plus week-only list adjustments."""
    _render_build_result_summary(result)
    _render_adjust_this_week_list(result)


def render_grocery_list_section(
    db: NotionRecipesDB,
    *,
    all_recipes: list[Recipe],
    current_plan: list[str],
) -> None:
    """Render grocery list sub-stages (pre-build, review, result) within rail step 3."""
    if st.session_state.get("grocery_result"):
        _render_grocery_result()
        return

    if st.session_state.get("grocery_per_recipe_review") is not None:
        _render_per_recipe_review(db, current_plan)
        return

    if not current_plan:
        st.caption("Build a meal plan above to continue.")
        return
    apply_saved_aisle_fixes()

    render_weekly_sub_block_anchor(BLOCK_WEEKLY_GROCERY_PRE_BUILD)

    pre_build_defaults = default_pre_build_grocery_options(st.session_state)
    default_recurring = pre_build_defaults.default_recurring
    exclude_pantry = pre_build_defaults.exclude_pantry
    recurring_text = pre_build_defaults.recurring_text

    with st.expander("Pantry & Recurring Items", expanded=False):
        exclude_pantry = st.checkbox("Exclude pantry items", value=True)
        st.caption(
            "Edit saved pantry staples and recurring defaults in the **Pantry & recurring** tab.",
        )
        recurring_text = st.text_area(
            "Recurring items for this week (one per line)",
            value="\n".join(default_recurring),
            height=100,
            help="Edits here apply to this run only; change saved defaults in Pantry & recurring.",
        )

    with st.expander("Add extra items", expanded=False):
        st.caption(
            "One-off items for this grocery run (not saved as recurring). "
            "Enter one item per line — checklist lines like `- [ ] Flowers` are OK.",
        )
        extra_items_text = st.text_area(
            "Extra items (one per line)",
            placeholder="Start typing — one item per line",
            height=80,
            key=_grocery_pre_extra_items_widget_key(),
            label_visibility="collapsed",
        )

    _render_pending_grocery_overwrite_prompt(current_plan, cached_recipes=all_recipes)
    if st.button("Create grocery list", type="primary", key="create_grocery"):
        if not _ensure_weekly_plan_saved_before_grocery(current_plan, cached_recipes=all_recipes):
            return
        clear_expanded_step_override()
        with loading_indicator("Preparing ingredient review…"):
            _clear_grocery_result(clear_pre_extra_items=False)
            _start_recipe_review(
                current_plan,
                all_recipes,
                exclude_pantry=exclude_pantry,
                recurring_text=recurring_text,
                default_recurring=default_recurring,
                extra_items_text=extra_items_text,
            )
        set_expanded_step(WeeklyRailStep.GROCERY_LIST)
        queue_weekly_scroll(BLOCK_WEEKLY_GROCERY_RECIPE_REVIEW)
        st.rerun()


def render_quick_list_section(db: NotionRecipesDB) -> None:
    """Ad hoc pasted list: the extra-items path with no meals, pantry, or saved plan."""
    if st.session_state.get("grocery_result"):
        _render_grocery_result()
        return
    apply_saved_aisle_fixes()
    render_weekly_sub_block_anchor(BLOCK_WEEKLY_GROCERY_PRE_BUILD)

    items_text = st.text_area(
        "Your list (one item per line)",
        placeholder="Paste or type your list, one item per line",
        height=220,
        key=_grocery_pre_extra_items_widget_key(),
    )
    default_recurring = default_pre_build_grocery_options(st.session_state).default_recurring
    with st.expander("Recurring Items", expanded=False):
        include_recurring = st.checkbox("Add recurring items", value=False)
        recurring_text = st.text_area(
            "Recurring items for this list (one per line)",
            value="\n".join(default_recurring),
            height=100,
            disabled=not include_recurring,
            help="Edits here apply to this run only; change saved defaults in Pantry & recurring.",
        )
    if not include_recurring:
        recurring_text = ""

    if st.button("Create grocery list", type="primary", key="create_quick_list"):
        if not parse_line_items_text(f"{items_text}\n{recurring_text}"):
            st.warning("Add at least one item first.")
            return
        with loading_indicator("Building grocery list…"):
            stash_grocery_result(
                st.session_state,
                db,
                [],
                GroceryPreBuildOptions(
                    exclude_pantry=False,
                    recurring_text=recurring_text,
                    default_recurring=default_recurring,
                    extra_items_text=items_text,
                ),
                recipes=[],
            )
        queue_weekly_scroll(BLOCK_WEEKLY_GROCERY_RESULT)
        st.rerun()


def _render_grocery_result() -> None:
    render_weekly_sub_block_anchor(BLOCK_WEEKLY_GROCERY_RESULT)
    result = st.session_state.grocery_result
    items: list[str] = result["items"]
    excluded: list[str] = result["excluded"]
    missing_ingredients: list[str] = result.get("missing_ingredients", [])
    name_link_mismatches = result.get("name_link_mismatches", [])
    meal_names = list(result.get("week_plan") or result.get("source_recipes") or [])

    if name_link_mismatches:
        for mismatch in name_link_mismatches:
            st.warning(
                f"Name/link mismatch for **{mismatch.recipe_name}**: "
                f"Link points to **{mismatch.link_title}**. "
                f"{NAME_LINK_STALE_VERIFY_MESSAGE}",
            )

    if missing_ingredients:
        st.warning(
            f"Skipped {len(missing_ingredients)} recipe(s) with no ingredients in Notion: "
            f"{', '.join(missing_ingredients)}. "
            "Add ingredient lines in Notion or edit them in the review step above.",
        )

    _render_added_and_removed_summary(result)
    items = result["items"]
    excluded = result["excluded"]

    readd: list[str] = list(result.get("readd") or [])
    additional_text = result.get("additional_text", "")

    run_removals = set(result.get("run_removals") or [])
    apply_saved_aisle_fixes()
    _, final_items = compute_grocery_drafts(
        items,
        readd,
        additional_text,
        recurring_items=result.get("recurring_items"),
        run_removals=run_removals,
    )
    sync_list_debug_log_adjustments(
        result,
        final_items=final_items,
        readd=readd,
        removed_once=sorted(run_removals),
    )

    aligned_provenance = align_item_provenance_with_items(
        result.get("item_provenance", {}),
        final_items,
    )
    if aligned_provenance:
        sources_label = "Dev: item sources" if _weekly_plan_mode() == "dev" else "Item sources"
        with st.expander(sources_label, expanded=False):
            st.text(format_item_provenance(aligned_provenance))

    if final_items or meal_names:
        render_weekly_sub_block_anchor(BLOCK_WEEKLY_GROCERY_RESULT_CUSTOMIZE)
        _render_debug_log_controls(result)
        grocery_copy_text = format_grocery_items_copy_text(final_items)

        st.markdown("### Copy list")
        if meal_names:
            db = get_db()
            meals = meal_entries_with_links(meal_names, cached_query_recipes(db))
            meals_copy_text = format_meals_copy_text(meals)
            st.caption(
                "Edit below if needed. Use **Copy meals** for Apple Notes (tappable recipe links). "
                "Use **Copy list** for groceries."
            )
            st.markdown("**Meals**")
            meals_fingerprint = tuple(meals)
            if st.session_state.get("meals_final_list_fingerprint") != meals_fingerprint:
                st.session_state["meals_final_list_fingerprint"] = meals_fingerprint
                st.session_state["meals_final_list"] = meals_copy_text
            st.text_area(
                "Meals",
                height=120,
                label_visibility="collapsed",
                key="meals_final_list",
            )
            meals_for_copy = st.session_state.get("meals_final_list", meals_copy_text)
            render_copy_button(
                meals_for_copy,
                label="Copy meals",
                key="meals_copy",
                html_clipboard=format_meals_copy_html(meals),
                caption=(
                    "**Copy meals** puts plain text plus rich links on the clipboard "
                    "(best for Notes). Select-all in the box above copies plain text only."
                ),
            )

        st.markdown("**Grocery list**")
        render_fix_aisle_form(final_items)
        grocery_fingerprint = (tuple(final_items),)
        if st.session_state.get("grocery_final_list_fingerprint") != grocery_fingerprint:
            st.session_state["grocery_final_list_fingerprint"] = grocery_fingerprint
            st.session_state["grocery_final_list"] = grocery_copy_text
        st.text_area(
            "Grocery list",
            height=320,
            label_visibility="collapsed",
            key="grocery_final_list",
            help="Edit this consolidated list directly before copy.",
        )
        grocery_for_copy = st.session_state.get("grocery_final_list", grocery_copy_text)
        col_copy, col_flag = st.columns(2)
        with col_copy:
            render_copy_button(
                grocery_for_copy,
                label="Copy list",
                key="grocery_copy",
            )
        with col_flag:
            render_flag_for_aisle_fixes_button(result, final_items)
    elif not excluded and not meal_names:
        st.warning("No grocery items found.")
