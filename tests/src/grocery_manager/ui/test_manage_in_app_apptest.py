"""Headless checks for edits that used to need Notion: recipes, saved plans, pantry aisles."""

from __future__ import annotations

from datetime import date
from typing import TYPE_CHECKING

from ui_source import apptest_assert_no_exception, apptest_open_page, apptest_start_app

from src.grocery_manager.integrations.notion import ColumnInfo
from src.grocery_manager.integrations.notion_household import PantryEntry
from src.grocery_manager.planning.saved_weekly_plans import SavedWeeklyPlan
from src.grocery_manager.ui.views import PAGE_LABEL_MAINTENANCE, PAGE_LABEL_PANTRY

if TYPE_CHECKING:
    import pytest


def _fake_db():
    import src.grocery_manager.ui.views.recipe_maintenance as page

    db = page.get_db()
    cols = dict(db.schema.all_columns)
    cols["Name"] = ColumnInfo(name="Name", type="title")
    cols["Link"] = ColumnInfo(name="Link", type="url")
    cols["Ingredients"] = ColumnInfo(name="Ingredients", type="rich_text")
    db.schema.all_columns = cols
    db.schema.name_column = "Name"
    db.schema.link_column = "Link"
    db.schema.ingredients_column = "Ingredients"
    db.schema.instructions_column = None
    recipe = db.query_recipes.return_value[0]
    recipe.properties.update({"Name": recipe.name, "Ingredients": recipe.ingredients})
    return db


def test_edit_recipe_saves_only_changed_fields(monkeypatch: pytest.MonkeyPatch) -> None:
    db = _fake_db()
    monkeypatch.setattr(
        "src.grocery_manager.ui.views.recipe_edit.prepare_ingredients_for_notion",
        lambda text, *, source_url: text,
    )
    at = apptest_start_app()
    apptest_open_page(at, PAGE_LABEL_MAINTENANCE)
    at.selectbox(key="recipe_edit_pick").set_value("pytest-recipe-1").run()
    apptest_assert_no_exception(at, context="edit recipe form")

    prefix = "recipe_edit_pytest-recipe-1"
    at.text_input(key=f"{prefix}_Name").input("Test Soup Deluxe").run()
    at.button(key="recipe_edit_save_pytest-recipe-1").click().run()
    apptest_assert_no_exception(at, context="edit recipe save")
    db.update_recipe.assert_called_once_with("pytest-recipe-1", {"Name": "Test Soup Deluxe"})


def test_delete_recipe_needs_confirmation(monkeypatch: pytest.MonkeyPatch) -> None:
    db = _fake_db()
    at = apptest_start_app()
    apptest_open_page(at, PAGE_LABEL_MAINTENANCE)
    at.selectbox(key="recipe_edit_pick").set_value("pytest-recipe-1").run()
    assert at.button(key="recipe_edit_delete_pytest-recipe-1").disabled
    at.checkbox(key="recipe_edit_delete_confirm_pytest-recipe-1").check().run()
    at.button(key="recipe_edit_delete_pytest-recipe-1").click().run()
    apptest_assert_no_exception(at, context="delete recipe")
    db.trash_recipe.assert_called_once_with("pytest-recipe-1")


def test_saved_plan_can_be_deleted(monkeypatch: pytest.MonkeyPatch) -> None:
    plan = SavedWeeklyPlan(date(2026, 12, 6), "Week of Dec 6", ("Test Soup",), "plan-1")
    monkeypatch.setattr(
        "src.grocery_manager.ui.notion_cache._load_saved_plans_cached",
        lambda _ds, _gen, _db: [plan],
    )
    deleted: list[str] = []

    def fake_delete(page_id: str, *, recipes_db: object) -> None:
        del recipes_db
        deleted.append(page_id)

    monkeypatch.setattr("src.grocery_manager.ui.views.recipe_edit.delete_saved_plan", fake_delete)
    at = apptest_start_app()
    apptest_open_page(at, PAGE_LABEL_MAINTENANCE)
    at.button(key="saved_plan_delete_plan-1").click().run()
    apptest_assert_no_exception(at, context="delete saved plan")
    assert deleted == ["plan-1"]


def test_pantry_add_saves_the_name_only(monkeypatch: pytest.MonkeyPatch) -> None:
    """Pantry has no aisles: adding an item stores just its name."""
    monkeypatch.setattr(
        "src.grocery_manager.ui.notion_cache._load_pantry_cached",
        lambda _gen, _db_id: [PantryEntry(page_id="row-1", name="cumin")],
    )
    monkeypatch.setattr(
        "src.grocery_manager.ui.views.pantry_recurring.invalidate_household_cache", lambda: None
    )
    monkeypatch.setattr("src.grocery_manager.ui.aisle_fixes_ui.cached_aisle_fixes", list)
    added: list[str] = []
    monkeypatch.setattr(
        "src.grocery_manager.ui.views.pantry_recurring.append_pantry_item",
        lambda name: added.append(name) or True,
    )
    at = apptest_start_app()
    apptest_open_page(at, PAGE_LABEL_PANTRY)
    assert not [s for s in at.selectbox if "aisle" in str(s.label).lower()]
    next(t for t in at.text_input if t.label == "Add pantry item").set_value("garam masala")
    next(b for b in at.button if b.label == "Add to pantry").click().run()
    apptest_assert_no_exception(at, context="add pantry item")
    assert added == ["garam masala"]
