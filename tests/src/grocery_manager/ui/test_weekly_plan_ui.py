"""Regression tests for issue #29 weekly plan swap UI in app.py."""

from __future__ import annotations

import pytest
from ui_source import (
    apptest_continue_to_meal_builder,
    apptest_from_app,
    meal_plan_filters_source,
    ui_source,
    weekly_plan_source,
)

from src.grocery_manager.ui.theme import APP_THEME_STATIC_CSS
from tests.notion_test_env import live_notion_smoke_enabled


def test_weekly_plan_has_per_meal_swap_buttons() -> None:
    source = ui_source()
    assert '"Quick swap"' in source
    assert 'key=f"swap_meal_{index}"' in source
    assert "meal_slot_row_" in source
    assert "gw-meal-slot-row-anchor" in source
    assert "meal_slot_action_row_" in source
    assert "gw-meal-slot-label" in source
    assert "meal_col, actions_col = st.columns([1, 1]" in source
    assert "flex-wrap: wrap" in APP_THEME_STATIC_CSS.read_text(encoding="utf-8")
    assert (
        'width="content"'
        in source.split("def _render_slot_manual_popover", 1)[1].split(
            "def _render_dev_jump_tools",
            1,
        )[0]
    )
    assert "gw-meal-slot-recipe" in source
    assert "f'<span class=\"gw-meal-slot-title\">{index}.</span> '" in source
    assert "gw-meal-slot-list" in source
    assert 'key=f"meal_slot_action_row_{index}"' in source
    assert "_apply_plan_swap" in source
    assert "replace_meals_in_plan(" in source
    assert "_render_slot_manual_popover" in source
    assert 'st.popover(\n        "Choose manually"' in source


def test_weekly_plan_regenerate_preserves_rejected_names() -> None:
    source = ui_source()
    assert 'st.button("Re-generate all meals"' in source
    assert "plan_rejected_names" in source
    assert "st.session_state.plan_rejected_names = []" in source


def test_weekly_plan_has_no_bulk_edit_manually_expander() -> None:
    source = ui_source()
    assert 'st.expander("Edit manually"' not in source
    assert 'key="plan_meals_text"' not in source
    assert "_write_plan_names" in source


def test_scratch_plan_slot_first_manual_picker() -> None:
    source = ui_source()
    assert "Choose manually" in source
    assert "_render_slot_manual_popover" in source
    assert "plan_prebuild_filter" in source
    assert (
        "week_level_plan_filter_columns"
        not in source.split("def _render_generate_plan_controls", 1)[1].split(
            "def _render_built_plan_meals",
            1,
        )[0]
    )
    assert "Keep these recipes" not in source
    assert 'st.expander("More options"' not in source
    assert "Fill remaining slots" in source


def test_manual_picker_recipe_first_then_or_filter() -> None:
    """Issue #220: direct recipe pick before optional per-slot filters."""
    source = ui_source()
    manual = source.split("def _slot_manual_picker_fragment", 1)[1].split(
        "def _render_slot_manual_popover",
        1,
    )[0]
    assert "plan_slot_direct_pick_" in manual
    assert 'st.markdown("**Or filter**")' in manual
    assert "_render_filtered_recipe_picker" in manual
    assert "st.divider()" in manual
    assert manual.index("_render_direct_recipe_pick") < manual.index('st.markdown("**Or filter**")')
    assert manual.index("_render_filtered_recipe_picker") > manual.index(
        'st.markdown("**Or filter**")',
    )


def test_meal_plan_ingredient_filter_before_checkboxes() -> None:
    """Ingredients multiselect matches other filters and sits above checkbox toggles."""
    filters_source = meal_plan_filters_source()
    filters_source = filters_source.split("def render_meal_plan_filters", 1)[1]
    assert "ingredients in your recipes - search to narrow the list" in filters_source
    assert "_ingredient_search" not in filters_source
    assert "Start typing above" not in filters_source
    assert filters_source.index("names_key = f") < filters_source.index(
        "for column in checkbox_columns",
    )


@pytest.mark.skipif(
    not live_notion_smoke_enabled(),
    reason="Live Notion credentials required for AppTest smoke",
)
def test_weekly_plan_build_shows_per_meal_swap() -> None:
    """AppTest smoke test: Build my plan renders per-meal ↺ buttons."""

    at = apptest_from_app(timeout=120)
    at.run(timeout=120)

    continue_buttons = [b for b in at.button if b.label == "Continue"]
    assert continue_buttons, "Weekly plan entry Continue button missing"
    continue_buttons[0].click().run(timeout=120)
    meal_count_inputs = [n for n in at.number_input if n.label == "How many meals this week?"]
    if meal_count_inputs:
        meal_count_inputs[0].set_value(1).run(timeout=120)
    apptest_continue_to_meal_builder(at, timeout=120)

    build_buttons = [b for b in at.button if b.label == "Build my plan"]
    assert build_buttons, "Build my plan button missing"
    build_buttons[0].click().run(timeout=120)

    swap_buttons = [b for b in at.button if b.label == "Quick swap"]
    assert len(swap_buttons) >= 1, "Expected at least one per-meal Quick swap button"

    regen = [b for b in at.button if b.label == "Re-generate all meals"]
    assert regen, "Re-generate all meals button missing"

    expander_labels = [e.label for e in at.expander]
    assert "Edit manually" not in expander_labels
    assert "Swap or edit meals" not in expander_labels

    multiselect_labels = [m.label for m in at.multiselect]
    assert "Meals to replace" not in multiselect_labels

    swap_selected = [b for b in at.button if b.label == "Swap selected"]
    assert not swap_selected


def test_dev_mode_exposes_collapsed_dev_tools_expander() -> None:
    source = ui_source()
    assert "_render_dev_jump_tools(db, all_recipes)" in source
    assert 'st.expander("Dev: tools", expanded=False)' in source
    assert '_weekly_plan_mode() != "dev"' in source
    assert "commit_dev_jump" in source
    assert "resolve_dev_jump_meal_names" in source
    assert "sync_dev_manual_multiselect" in source
    assert "DEV_JUMP_BUTTON_LABEL_MEALS_FILLED_AUTO" in source
    assert "DEV_JUMP_BUTTON_LABEL_MEALS_FILLED_MANUAL" in source
    assert "DEV_MANUAL_RECIPES_KEY" in source
    assert 'st.markdown("#### Meals filled")' not in source
    assert '"Choose recipes manually"' in source
    assert "DEV_JUMP_BUTTON_LABEL_FINAL_LIST" in source
    dev_section = source.split('st.expander("Dev: tools"', 1)[1].split(
        "def _render_weekly_plan_entry",
        1,
    )[0]
    assert "DEV_JUMP_FLOW_ORDER" in dev_section
    assert "for step in DEV_JUMP_FLOW_ORDER:\n            _dev_jump_bullet(step)" in dev_section
    bullets_end = dev_section.index("all_names = sorted")
    assert dev_section.index("for step in DEV_JUMP_FLOW_ORDER") < bullets_end
    assert dev_section.index("DEV_JUMP_BUTTON_LABEL_MEALS_FILLED_AUTO") < dev_section.index(
        "DEV_JUMP_BUTTON_LABEL_PRE_BUILD_GROCERY",
    )
    assert dev_section.index("DEV_JUMP_BUTTON_LABEL_PRE_BUILD_GROCERY") < dev_section.index(
        "DEV_JUMP_BUTTON_LABEL_PER_RECIPE_REVIEW",
    )
    assert dev_section.index("DEV_JUMP_BUTTON_LABEL_PER_RECIPE_REVIEW") < dev_section.index(
        "DEV_JUMP_BUTTON_LABEL_FINAL_LIST",
    )


def test_post_build_collapses_generate_controls() -> None:
    source = ui_source()
    meals_fn = source.split("def render_meals_section", 1)[1].split("\ndef ", 1)[0]
    assert 'st.expander("1a. Build your meal list"' not in meals_fn
    assert "PLAN_BUILDER_POPOVER_KEY" in meals_fn
    popover_fn = source.split("def _render_plan_builder_popover", 1)[1].split(
        "def _render_slot_manual_popover",
        1,
    )[0]
    assert 'st.popover(\n        "Build meals"' in popover_fn
    assert "Change filters & rebuild" not in source
    assert 'key="plan_week_action_row"' in source
    assert "PLAN_FORCE_OPEN_1A_KEY" in source
    assert "plan_last_week_filters" in source


def test_weekly_tab_step_rail() -> None:
    source = ui_source()
    assert "**Steps:** 1. Meals → 2. Grocery list" not in source
    assert 'st.markdown("### 1. Meals")' not in source
    assert 'st.markdown("#### 1b. Your meals")' not in source
    assert 'st.markdown("#### 1c. Save your plan")' not in source
    assert "render_weekly_step_rail" in source
    assert "Get started" in source
    assert "Plan meals" in source
    assert "Grocery list" in source
    assert "gw-weekly-block-anchor" in source


def test_dev_mode_auto_continues_without_continue_button() -> None:
    source = ui_source()
    entry = source.split("def _render_weekly_plan_entry", 1)[1].split(
        "def _ensure_plan_session_defaults",
        1,
    )[0]
    assert 'if choice == "dev":' in entry
    assert "plan_meal_count = 1" in entry
    assert entry.index('if choice == "dev":') < entry.index("weekly_plan_mode_continue")


def test_weekly_plan_mode_choices_always_includes_dev() -> None:
    source = weekly_plan_source("state.py")
    choices_fn = source.split("def _weekly_plan_mode_choices", 1)[1].split(
        "def _weekly_plan_mode",
        1,
    )[0]
    assert "return _WEEKLY_PLAN_MODES" in choices_fn
    assert "dev_ui_enabled" not in choices_fn


def test_dev_mode_default_meal_count() -> None:
    source = ui_source()
    assert '_weekly_plan_mode() == "dev"' in source
    assert "PLAN_MEAL_COUNT_WIDGET_KEY" in source


def test_plan_meal_count_widget_uses_session_state_only() -> None:
    """Issue #258: do not pass value= when key is bound to session state."""
    source = ui_source()
    meal_count_fn = source.split("def _render_meal_count_input", 1)[1].split("\ndef ", 1)[0]
    assert "key=PLAN_MEAL_COUNT_WIDGET_KEY" in meal_count_fn
    assert "value=int(" not in meal_count_fn
    assert "st.session_state.plan_meal_count = meal_count" in meal_count_fn
    defaults_fn = source.split("def _ensure_plan_session_defaults", 1)[1].split("\ndef ", 1)[0]
    assert '"plan_meal_count" not in st.session_state' in defaults_fn


def test_plan_meal_count_persists_separate_from_widget_key() -> None:
    """Issue #262: plan_meal_count survives tab navigation; widget key is re-seeded."""
    source = ui_source()
    sync_fn = source.split("def _sync_plan_meal_count_widget_from_persisted", 1)[1].split(
        "\ndef ",
        1,
    )[0]
    assert "PLAN_MEAL_COUNT_WIDGET_KEY not in st.session_state" in sync_fn
    assert "st.session_state.plan_meal_count" in sync_fn
    state_source = weekly_plan_source("state.py")
    assert 'PLAN_MEAL_COUNT_WIDGET_KEY = "plan_meal_count_input"' in state_source


def test_meal_count_widget_outside_meals_fragment() -> None:
    """Issue #284/#400: meal count in flow.py; meals render in main run, not a meals fragment."""
    flow_source = weekly_plan_source("flow.py")
    assert "_render_meal_count_input()" in flow_source
    assert "_sync_plan_length_to_meal_count(meal_count)" in flow_source
    assert "_render_plan_meal_count_continue" in flow_source
    assert '@st.fragment(key="weekly_plan_meals")' not in flow_source
    assert "render_meals_section" in flow_source
    plan_entry_source = weekly_plan_source("plan_entry.py")
    meals_fn = plan_entry_source.split("def render_meals_section", 1)[1].split("\ndef ", 1)[0]
    assert "_render_meal_count_input" not in meals_fn


def test_meal_count_continue_gates_meals_fragment() -> None:
    """Meal builder waits for explicit Continue after meal count (not Enter on number input)."""
    flow_source = weekly_plan_source("flow.py")
    plan_block = flow_source.split("WeeklyRailStep.PLAN_MEALS", 1)[1].split(
        "WeeklyRailStep.GROCERY_LIST",
        1,
    )[0]
    assert "_render_plan_meal_count_continue(meal_count=meal_count)" in plan_block
    assert plan_block.index("_render_plan_meal_count_continue") < plan_block.index(
        "render_meals_section",
    )
    state_source = weekly_plan_source("state.py")
    assert "PLAN_MEAL_COUNT_CONFIRMED_KEY" in state_source
    assert "def _plan_meals_builder_unlocked" in state_source
    continue_fn = (
        ui_source().split("def _render_plan_meal_count_continue", 1)[1].split("\ndef ", 1)[0]
    )
    assert 'key="weekly_plan_meal_count_continue"' in continue_fn
    meal_count_fn = ui_source().split("def _render_meal_count_input", 1)[1].split("\ndef ", 1)[0]
    assert "on_change=_on_plan_meal_count_widget_change" in meal_count_fn
    assert "_discard_stale_partial_plan" in ui_source()


def test_plan_length_syncs_when_meal_count_drops() -> None:
    """Issue #284: lowering meal count trims built meals and clamps pre-build pins."""
    source = ui_source()
    sync_fn = source.split("def _sync_plan_length_to_meal_count", 1)[1].split("\ndef ", 1)[0]
    assert "_clamp_prebuild_pinned_recipes" in sync_fn
    assert "_weekly_plan_mode()" not in sync_fn
    assert "names[: int(meal_count)]" in sync_fn


def test_prebuild_recipe_picker_before_build_my_plan() -> None:
    """Issue #223: single pre-build manual expander; no pin multiselect or week filter row."""
    source = ui_source()
    generate = source.split("def _render_generate_plan_controls", 1)[1].split(
        "def _render_built_plan_meals",
        1,
    )[0]
    prebuild = source.split("def _render_prebuild_recipe_picker", 1)[1].split(
        "def _set_plan_slot_recipe",
        1,
    )[0]
    assert "_render_prebuild_recipe_picker" in generate
    assert "_clamp_prebuild_pinned_recipes" in source
    assert "_render_filtered_recipe_picker" in source
    assert "Pin this recipe" in source
    assert "**Pinned meals**" in source
    assert "plan_prebuild_filter" in prebuild
    assert "Pin recipes before building" not in generate
    assert "plan_week_filter" not in generate
    build_idx = generate.index('key="build_plan"')
    picker_idx = generate.index("_render_prebuild_recipe_picker(")
    assert picker_idx < build_idx
    assert 'st.popover(\n        "Choose meals manually"' in prebuild
    assert "PLAN_PREBUILD_MANUAL_POPOVER_KEY" in prebuild
    assert "manual_popover.open" in prebuild
    assert "_render_direct_recipe_pick" in prebuild
    assert "plan_prebuild_direct_pick" in prebuild
    assert prebuild.index("_render_direct_recipe_pick") < prebuild.index(
        "_render_filtered_recipe_picker",
    )
    assert (
        "plan_prebuild_pinned_recipes" in source.split("def _locked_recipes_for_plan_build", 1)[1]
    )


def test_post_build_slot_manual_picker_caption() -> None:
    source = ui_source()
    slot = source.split("def _render_slot_manual_popover", 1)[1].split(
        "def _render_dev_jump_tools",
        1,
    )[0]
    assert "Filters apply to this meal slot only." in slot


def test_grocery_list_extra_items_before_create_button() -> None:
    """Issue #121 / #131: Extra items in their own expander before Create grocery list."""
    source = ui_source()
    section = source.split("def render_grocery_list_section", 1)[1].split(
        "def _render_grocery_result",
        1,
    )[0]

    create_idx = section.index('if st.button("Create grocery list"')
    assert 'with st.expander("Pantry & Recurring Items"' in section
    assert 'with st.expander("Add extra items"' in section
    extras_block = section.split('with st.expander("Add extra items"', 1)[1].split(
        'if st.button("Create grocery list"',
        1,
    )[0]
    assert "_grocery_pre_extra_items_widget_key()" in extras_block
    assert section.index('with st.expander("Add extra items"') < create_idx
    pantry_block = section.split('with st.expander("Pantry & Recurring Items"', 1)[1].split(
        'with st.expander("Add extra items"',
        1,
    )[0]
    assert "_grocery_pre_extra_items_widget_key()" not in pantry_block


def test_grocery_stage_uses_sub_block_anchors_and_scroll() -> None:
    """Issue #330: grocery sub-stages share rail step 3 with scroll hooks."""
    grocery_source = weekly_plan_source("grocery_list_ui.py")
    review_source = weekly_plan_source("recipe_review.py")
    assert "### 2. Grocery list" not in grocery_source
    assert "render_weekly_sub_block_anchor(BLOCK_WEEKLY_GROCERY_PRE_BUILD)" in grocery_source
    assert "queue_weekly_scroll(BLOCK_WEEKLY_GROCERY_RECIPE_REVIEW)" in grocery_source
    assert "render_weekly_sub_block_anchor(BLOCK_WEEKLY_GROCERY_RECIPE_REVIEW)" in review_source
    assert "queue_weekly_scroll(BLOCK_WEEKLY_GROCERY_RESULT)" in review_source
    assert 'st.expander("Summary", expanded=False)' in grocery_source


def test_cached_plan_ingredient_index_rebuilds_when_value_missing() -> None:
    """Avoid KeyError when cache key exists but _ingredient_index was cleared."""
    source = ui_source()
    fn = source.split("def _cached_plan_ingredient_index", 1)[1].split("\ndef ", 1)[0]
    assert 'st.session_state.get("_ingredient_index")' in fn
    assert "cached_index is not None" in fn
    assert "warmed_ingredient_index_if_ready" in fn
