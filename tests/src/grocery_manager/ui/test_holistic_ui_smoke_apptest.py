"""Holistic headless smoke: app load and every primary page (CI-safe, mocked Notion).

Run the full suite with ``just smoke-ui``. Optional live Notion cases are marked separately.
"""

from __future__ import annotations

import importlib.util
from datetime import date

import pytest
from ui_source import (
    APP_PATH,
    apptest_assert_no_exception,
    apptest_enter_dev_mode,
    apptest_from_app,
    apptest_open_page,
    apptest_page_picker,
    apptest_start_app,
)

from src.grocery_manager.planning.saved_weekly_plans import SavedWeeklyPlan
from src.grocery_manager.ui import notion_cache
from src.grocery_manager.ui.views import (
    PAGE_LABEL_ADD,
    PAGE_LABEL_BROWSE,
    PAGE_LABEL_MAINTENANCE,
    PAGE_LABEL_PANTRY,
    PAGE_LABEL_WEEKLY,
)
from tests.notion_get_db_patch_targets import patch_ui_get_db
from tests.notion_test_env import live_notion_smoke_enabled

pytestmark = pytest.mark.holistic_ui_smoke

_LOAD_SAVED_PLANS_UNCACHED = notion_cache._load_saved_plans_cached.__wrapped__


def test_app_py_imports_without_module_level_error() -> None:
    """Streamlit Cloud loads ``app.py`` as the main module — no ImportError at import time."""
    spec = importlib.util.spec_from_file_location("gw_app_smoke_import", APP_PATH)
    assert spec is not None
    assert spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    assert callable(module.main)


def test_holistic_first_run_renders_global_shell() -> None:
    """Equivalent to cold open: title row, refresh, feedback, weekly plan entry gate."""
    at = apptest_start_app(timeout=120)

    labels = {button.label for button in at.button}
    assert "Refresh from Notion" in labels
    assert "Submit feedback" in labels
    assert apptest_page_picker(at).value == PAGE_LABEL_WEEKLY

    continue_buttons = [b for b in at.button if b.label == "Continue"]
    assert continue_buttons, "Weekly plan entry Continue button missing"
    radios = [r for r in at.radio if r.label == "Weekly plan session"]
    assert radios, "Weekly plan session radio missing"


@pytest.mark.parametrize(
    ("page_label", "body_needle"),
    [
        (PAGE_LABEL_PANTRY, "### Pantry"),
        (PAGE_LABEL_BROWSE, "Name, ingredient or tag"),
        (PAGE_LABEL_ADD, "Recipe URL"),
        (PAGE_LABEL_MAINTENANCE, "### Meal plan status"),
    ],
)
def test_holistic_primary_page_opens(page_label: str, body_needle: str) -> None:
    at = apptest_start_app(timeout=120)
    apptest_open_page(at, page_label, timeout=120)
    apptest_assert_no_exception(at, context=f"page {page_label!r}")

    markdown_blob = " ".join(m.value or "" for m in at.markdown)
    markdown_blob += " ".join(t.placeholder or "" for t in at.text_input)
    markdown_blob += " ".join(sb.placeholder or "" for sb in at.selectbox)
    assert body_needle in markdown_blob


def test_holistic_weekly_entry_loads_saved_plans_list(monkeypatch: pytest.MonkeyPatch) -> None:
    """Regression (#417): ``cached_saved_plans`` / ``list_saved_plans`` on first weekly render."""

    class _FakePlansDB:
        def __init__(self, *, recipes_db=None) -> None:
            self._recipes_db = recipes_db

        def list_plans(self, *, recipe_names_by_page_id=None) -> list[SavedWeeklyPlan]:
            assert recipe_names_by_page_id is not None
            return [
                SavedWeeklyPlan(
                    week_start=date(2026, 10, 11),
                    name="2026-10-11_plan",
                    recipes=("Soup",),
                    page_id="plan-1",
                ),
            ]

    monkeypatch.setattr(
        "src.grocery_manager.integrations.notion_household.NotionWeeklyPlansDB",
        _FakePlansDB,
    )
    monkeypatch.setattr(notion_cache, "_load_saved_plans_cached", _LOAD_SAVED_PLANS_UNCACHED)

    at = apptest_start_app(timeout=120)
    radios = [r for r in at.radio if r.label == "Weekly plan session"]
    assert radios, "Weekly plan session radio missing"


def test_holistic_continue_saved_plan_reaches_meals_step(monkeypatch: pytest.MonkeyPatch) -> None:
    """Saved-plan mode → Continue loads recipes into session (no Notion writes)."""

    plan = SavedWeeklyPlan(
        week_start=date(2026, 10, 11),
        name="2026-10-11_plan",
        recipes=("Soup", "Salad"),
        page_id="plan-1",
    )

    class _FakePlansDB:
        def __init__(self, *, recipes_db=None) -> None:
            del recipes_db

        def list_plans(self, *, recipe_names_by_page_id=None) -> list[SavedWeeklyPlan]:
            assert recipe_names_by_page_id is not None
            return [plan]

    monkeypatch.setattr(
        "src.grocery_manager.integrations.notion_household.NotionWeeklyPlansDB",
        _FakePlansDB,
    )
    monkeypatch.setattr(notion_cache, "_load_saved_plans_cached", _LOAD_SAVED_PLANS_UNCACHED)

    at = apptest_from_app(timeout=120)
    at.run(timeout=120)

    session_radio = [r for r in at.radio if r.label == "Weekly plan session"]
    assert session_radio
    saved_opt = next(o for o in session_radio[0].options if "Continue a saved weekly plan" in o)
    session_radio[0].set_value(saved_opt).run(timeout=120)

    continue_buttons = [b for b in at.button if b.label == "Continue"]
    continue_buttons[0].click().run(timeout=120)
    apptest_assert_no_exception(at, context="continue saved plan")

    assert at.session_state["weekly_plan_mode"] == "saved"
    assert "Soup" in at.session_state["plan_meals_text"]
    assert at.session_state["plan_meal_count"] == 2


@pytest.mark.skipif(
    not live_notion_smoke_enabled(),
    reason="Optional live Notion: set real NOTION_API_KEY (not pytest placeholder)",
)
def test_holistic_live_saved_plan_list_read_only(monkeypatch: pytest.MonkeyPatch) -> None:
    """Live Notion: weekly entry still renders after real saved-plan fetch (read-only)."""

    monkeypatch.setattr(notion_cache, "_load_saved_plans_cached", _LOAD_SAVED_PLANS_UNCACHED)

    at = apptest_start_app(timeout=180)
    radios = [r for r in at.radio if r.label == "Weekly plan session"]
    assert radios


@pytest.mark.skipif(
    not live_notion_smoke_enabled(),
    reason="Optional live Notion: continue saved plan through meal-count gate (read-only)",
)
def test_holistic_live_continue_saved_plan_meals_step_read_only(
    monkeypatch: pytest.MonkeyPatch,
) -> None:

    monkeypatch.setattr(notion_cache, "_load_saved_plans_cached", _LOAD_SAVED_PLANS_UNCACHED)

    at = apptest_from_app(timeout=180)
    at.run(timeout=180)
    session_radio = [r for r in at.radio if r.label == "Weekly plan session"]
    if not session_radio:
        pytest.skip("Weekly plan session radio missing")
    saved_opt = next(
        (o for o in session_radio[0].options if "Continue a saved weekly plan" in o),
        None,
    )
    if saved_opt is None:
        pytest.skip("Saved plan mode unavailable")
    session_radio[0].set_value(saved_opt).run(timeout=180)
    if any(s.value and "No saved weekly plans" in s.value for s in at.warning):
        pytest.skip("No saved weekly plans in Notion workspace")
    continue_buttons = [b for b in at.button if b.label == "Continue"]
    assert continue_buttons, "Continue missing on saved plan entry"
    continue_buttons[0].click().run(timeout=180)
    apptest_assert_no_exception(at, context="live continue saved plan")
    if at.session_state["weekly_plan_mode"] == "saved":
        meal_continue = [b for b in at.button if b.label == "Continue"]
        if meal_continue:
            meal_continue[0].click().run(timeout=180)
            apptest_assert_no_exception(at, context="live meals step")
        if not at.session_state["plan_meals_text"].strip():
            pytest.skip("Selected saved plan had no recipes in Notion")


def test_holistic_dev_jump_builds_golden_grocery_list(monkeypatch: pytest.MonkeyPatch) -> None:
    """CI-safe: dev jump → final list runs real build/merge/sort (mock Notion golden week)."""
    from unittest.mock import MagicMock

    from src.grocery_manager.shopping.grocery_invariants import assert_grocery_list_invariants
    from src.grocery_manager.shopping.grocery_list import format_grocery_items_copy_text
    from src.grocery_manager.shopping.grocery_list_edits import compute_grocery_drafts
    from src.grocery_manager.ui.dev_jumps import DEV_JUMP_BUTTON_LABEL_FINAL_LIST
    from tests.src.grocery_manager.shopping.golden_week_harness import (
        GOLDEN_WEEKS_DIR,
        export_grocery_lines_for_week,
        golden_week_recipes_for_apptest,
        load_golden_week,
    )

    week_path = GOLDEN_WEEKS_DIR / "parser_regression_bundle.json"
    week = load_golden_week(week_path)
    golden_recipes = golden_week_recipes_for_apptest(week)
    # Dev jump skips the pre-build extras text area; full export (with extras) is `just golden-grocery`.
    expected = export_grocery_lines_for_week({**week, "extra_items": ""})

    fake_db = MagicMock()
    fake_db.schema.all_columns = {}
    fake_db.query_recipes.return_value = golden_recipes

    patch_ui_get_db(monkeypatch, lambda _db=fake_db: _db)

    pantry_names = {
        str(item).strip().lower() for item in week.get("pantry", []) if str(item).strip()
    }
    recurring = list(week.get("recurring") or [])
    monkeypatch.setattr(
        "src.grocery_manager.ui.grocery_flow.cached_pantry_names",
        lambda **_kwargs: pantry_names,
    )
    monkeypatch.setattr(
        "src.grocery_manager.ui.grocery_flow.cached_recurring_items",
        lambda: recurring,
    )

    monkeypatch.setenv("DEV_UI", "1")

    at = apptest_from_app(timeout=180)
    at.run(timeout=180)
    apptest_enter_dev_mode(at, timeout=180)

    dev_tools = [e for e in at.expander if e.label == "Dev: tools"]
    assert dev_tools, "Dev: tools expander missing"
    dev_panel = dev_tools[0]

    manual_names = [recipe.name for recipe in golden_recipes]
    multiselect = [m for m in dev_panel.multiselect if m.label == "Choose recipes manually"]
    assert multiselect, "Dev manual recipe multiselect missing"
    multiselect[0].set_value(manual_names).run(timeout=180)

    at.session_state["grocery_pre_extra_items_epoch"] = 0
    at.session_state["grocery_pre_extra_items_0"] = str(week.get("extra_items") or "")
    at.run(timeout=180)

    final_jump = [b for b in dev_panel.button if b.label == DEV_JUMP_BUTTON_LABEL_FINAL_LIST]
    if not final_jump:
        final_jump = [b for b in at.button if b.label == DEV_JUMP_BUTTON_LABEL_FINAL_LIST]
    assert final_jump, "Dev jump Final list button missing"
    final_jump[0].click().run(timeout=180)
    apptest_assert_no_exception(at, context="dev jump final grocery list")

    assert "grocery_result" in at.session_state
    result = at.session_state["grocery_result"]

    _, final_items = compute_grocery_drafts(
        result["items"],
        result.get("readd") or [],
        result.get("additional_text") or "",
        recurring_items=result.get("recurring_items"),
    )
    copy_text = format_grocery_items_copy_text(final_items)
    actual = [line[2:].strip() for line in copy_text.splitlines() if line.strip()]
    assert actual == expected
    assert_grocery_list_invariants(actual)
