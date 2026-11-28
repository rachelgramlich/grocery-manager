"""Regression tests for Notion cache invalidation (issue #320)."""

from __future__ import annotations

from datetime import UTC, date, datetime, timedelta
from typing import TYPE_CHECKING
from unittest.mock import MagicMock

from ui_source import (
    notion_cache_source,
    pantry_page_source,
    weekly_plan_source,
)

from src.grocery_manager.integrations.notion import Recipe
from src.grocery_manager.planning.saved_weekly_plans import SavedWeeklyPlan
from src.grocery_manager.ui import notion_cache
from src.grocery_manager.ui.notion_cache import (
    cached_query_recipes,
    invalidate_notion_cache,
    invalidate_recipes_after_write,
    saved_plan_for_week,
    saved_plan_recipe_names,
)

if TYPE_CHECKING:
    import pytest

_LOAD_SAVED_PLANS_UNCACHED = notion_cache._load_saved_plans_cached.__wrapped__


def test_load_saved_plans_cached_forwards_recipe_names_by_page_id(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Regression (#417): plan entry calls this on first paint; kwarg must match list_saved_plans."""
    captured: dict[str, object] = {}

    def _spy_list_saved_plans(
        *,
        recipes_db=None,
        recipe_names_by_page_id=None,
    ) -> list[SavedWeeklyPlan]:
        captured["recipes_db"] = recipes_db
        captured["recipe_names_by_page_id"] = recipe_names_by_page_id
        return []

    monkeypatch.setattr(notion_cache, "list_saved_plans", _spy_list_saved_plans)
    monkeypatch.setattr(notion_cache, "_load_saved_plans_cached", _LOAD_SAVED_PLANS_UNCACHED)
    monkeypatch.setattr(
        notion_cache,
        "_recipes_from_store",
        lambda _db: [_recipe("p1", "Soup"), _recipe("p2", "Pie")],
    )

    db = MagicMock()
    db._database_id = "recipes-db-id"

    _LOAD_SAVED_PLANS_UNCACHED("weekly-plans-db", 0, db)

    assert captured["recipes_db"] is db
    assert captured["recipe_names_by_page_id"] == {"p1": "Soup", "p2": "Pie"}


def test_list_saved_plans_for_ui_falls_back_on_kwarg_typeerror(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Regression: partial Streamlit Cloud deploy (#417) — retry without recipe_names_by_page_id."""
    db = MagicMock()

    def _legacy_list_saved_plans(*, recipes_db=None, recipe_names_by_page_id=None) -> list:
        if recipe_names_by_page_id is not None:
            raise TypeError("unexpected keyword argument 'recipe_names_by_page_id'")
        assert recipes_db is db
        return []

    monkeypatch.setattr(notion_cache, "list_saved_plans", _legacy_list_saved_plans)

    assert notion_cache._list_saved_plans_for_ui(db, {"p1": "Soup"}) == []


def test_invalidate_notion_cache_clears_cached_db_resource() -> None:
    source = notion_cache_source()
    invalidate_block = source.split("def invalidate_notion_cache()", 1)[1].split("\ndef ", 1)[0]
    assert "get_db.clear()" in invalidate_block
    assert "clear_ingredient_index_warm()" in invalidate_block


def _plan(week: date, name: str, *recipes: str) -> SavedWeeklyPlan:
    return SavedWeeklyPlan(week_start=week, name=name, recipes=tuple(recipes))


def test_saved_plan_for_week_reads_from_cached_list() -> None:
    plans = [_plan(date(2026, 10, 18), "A", "Soup"), _plan(date(2026, 10, 11), "B", "Pie")]
    assert saved_plan_for_week(plans, date(2026, 10, 11)) == plans[1]
    assert saved_plan_for_week(plans, date(2026, 10, 25)) is None


def test_saved_plan_recipe_names_returns_none_when_plan_missing() -> None:
    plans = [_plan(date(2026, 10, 18), "A", "Soup", "Pie")]
    assert saved_plan_recipe_names(plans, "A") == ["Soup", "Pie"]
    assert saved_plan_recipe_names(plans, "missing") is None


def test_meals_step_render_path_does_not_query_notion_directly() -> None:
    """Perf guard (#407): the save-replace check and plan load use the cached plan list."""
    state_source = weekly_plan_source("state.py")
    would_replace = state_source.split("def _weekly_plan_save_would_replace", 1)[1].split(
        "\ndef ",
        1,
    )[0]
    assert "find_plan_for_week" not in would_replace
    assert "cached_saved_plans" in would_replace


def test_manual_pick_popovers_only_render_body_when_open() -> None:
    """Perf guard (#408): closed popovers must not build 300-option selectboxes."""
    source = weekly_plan_source("plan_entry.py")
    for fn in ("_render_slot_manual_popover", "_render_plan_builder_popover"):
        body = source.split(f"def {fn}", 1)[1].split("\ndef ", 1)[0]
        assert 'on_change="rerun"' in body
        assert ".open" in body


def test_pantry_write_helpers_do_not_clear_recipe_caches() -> None:
    """Perf guard (#409): pantry and recurring writes only invalidate household reads."""
    source = pantry_page_source()
    assert "invalidate_notion_cache" not in source
    assert "invalidate_household_cache()" in source
    cache_source = notion_cache_source()
    block = cache_source.split("def invalidate_household_cache()", 1)[1].split("\n\n\n", 1)[0]
    assert "get_db.clear()" not in block
    assert "st.cache_data.clear()" not in block


def _recipe(page_id: str, name: str, ingredients: str = "1 cup flour") -> Recipe:
    return Recipe(page_id=page_id, name=name, link=None, ingredients=ingredients, properties={})


def _stub_db(*recipes: Recipe) -> MagicMock:
    db = MagicMock()
    db._database_id = "db-1"
    db.query_recipes.return_value = list(recipes)
    db.query_recipes_edited_since.return_value = []
    return db


def test_recipe_reads_are_cached_until_a_write() -> None:
    db = _stub_db(_recipe("a", "Soup"), _recipe("b", "Pie"))
    assert [r.name for r in cached_query_recipes(db)] == ["Soup", "Pie"]
    cached_query_recipes(db)
    assert db.query_recipes.call_count == 1
    db.query_recipes_edited_since.assert_not_called()


def test_recipe_write_merges_only_edited_pages() -> None:
    db = _stub_db(_recipe("a", "Soup"), _recipe("b", "Pie"))
    cached_query_recipes(db)
    db.query_recipes_edited_since.return_value = [
        _recipe("b", "Pie", ingredients="2 cups sugar"),
        _recipe("c", "Stew"),
    ]
    invalidate_recipes_after_write()
    merged = cached_query_recipes(db)
    assert [r.name for r in merged] == ["Soup", "Pie", "Stew"]
    assert merged[1].ingredients == "2 cups sugar"
    assert db.query_recipes.call_count == 1
    assert db.query_recipes_edited_since.call_count == 1
    cached_query_recipes(db)
    assert db.query_recipes_edited_since.call_count == 1


def test_recipe_delta_failure_falls_back_to_full_reload() -> None:
    db = _stub_db(_recipe("a", "Soup"))
    cached_query_recipes(db)
    db.query_recipes_edited_since.side_effect = RuntimeError("notion down")
    db.query_recipes.return_value = [_recipe("a", "Soup"), _recipe("d", "Curry")]
    invalidate_recipes_after_write()
    assert [r.name for r in cached_query_recipes(db)] == ["Soup", "Curry"]
    assert db.query_recipes.call_count == 2


def test_refresh_reloads_recipes_in_full() -> None:
    db = _stub_db(_recipe("a", "Soup"))
    cached_query_recipes(db)
    invalidate_notion_cache()
    cached_query_recipes(db)
    assert db.query_recipes.call_count == 2


def test_hosted_recipe_image_urls_need_refresh_before_expiry(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    store = notion_cache._RecipeStore()
    store.database_id = "db-1"
    stale = _recipe("a", "Soup")
    stale.image_file_url = "https://example.com/old.jpg"
    stale.image_file_url_expires_at = datetime.now(UTC) + timedelta(minutes=2)
    store.recipes = {"a": stale}
    store.synced_at = datetime.now(UTC) - timedelta(minutes=10)
    monkeypatch.setattr(notion_cache, "_recipe_store", lambda: store)

    db = _stub_db(_recipe("a", "Soup", ingredients="fresh"))
    db.query_recipes.return_value[0].image_file_url = "https://example.com/new.jpg"

    merged = cached_query_recipes(db)
    assert db.query_recipes.call_count == 1
    assert merged[0].image_file_url == "https://example.com/new.jpg"


def test_recipe_write_keeps_schema_unless_it_may_change() -> None:
    source = notion_cache_source()
    block = source.split("def invalidate_recipes_after_write", 1)[1].split("\n\n\n", 1)[0]
    assert "st.cache_data.clear()" not in block
    assert "if schema_may_change:" in block
