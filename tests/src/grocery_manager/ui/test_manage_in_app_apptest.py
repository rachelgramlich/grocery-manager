"""Headless checks for edits that used to need Notion: recipes, saved plans, pantry aisles."""

from __future__ import annotations

from datetime import date
from typing import TYPE_CHECKING

from streamlit.testing.v1 import AppTest
from ui_source import apptest_assert_no_exception, apptest_open_page, apptest_start_app

from src.grocery_manager.integrations.notion import ColumnInfo
from src.grocery_manager.integrations.notion_household import PantryEntry
from src.grocery_manager.planning.saved_weekly_plans import SavedWeeklyPlan
from src.grocery_manager.recipes.scraper import ScrapeError
from src.grocery_manager.ui.ids import (
    CONTROL_BROWSE_CARD_EDIT,
    CONTROL_BROWSE_CARD_OPEN,
    control_streamlit_key,
)
from src.grocery_manager.ui.views import (
    PAGE_LABEL_BROWSE,
    PAGE_LABEL_MAINTENANCE,
    PAGE_LABEL_PANTRY,
)

if TYPE_CHECKING:
    import pytest


RECIPE_ID = "pytest-recipe-1"
STATUS = "Meal plan status"


def _fake_db():
    import src.grocery_manager.ui.views.recipe_maintenance as page

    db = page.get_db()
    cols = dict(db.schema.all_columns)
    cols["Name"] = ColumnInfo(name="Name", type="title")
    cols["Link"] = ColumnInfo(name="Link", type="url")
    cols["Ingredients"] = ColumnInfo(name="Ingredients", type="rich_text")
    cols[STATUS] = ColumnInfo(
        name=STATUS, type="select", options=["Active", "Favorite", "Paused", "Deprecated"]
    )
    db.schema.all_columns = cols
    db.schema.name_column = "Name"
    db.schema.link_column = "Link"
    db.schema.ingredients_column = "Ingredients"
    db.schema.instructions_column = None
    db.schema.review_columns = [*db.schema.filter_columns, *db.schema.checkbox_columns]
    db.schema.image_column = None
    db._config.meal_plan_status_column = None
    db.get_select_options.side_effect = lambda name: cols[name].options
    recipe = db.query_recipes.return_value[0]
    recipe.properties.update({"Name": recipe.name, "Ingredients": recipe.ingredients})
    return db


def _open_editor():
    """Browse, tap the test recipe's card, then View / Edit."""
    at = apptest_start_app(timeout=120)
    apptest_open_page(at, PAGE_LABEL_BROWSE, timeout=120)
    for control in (CONTROL_BROWSE_CARD_OPEN, CONTROL_BROWSE_CARD_EDIT):
        _by_key(at.button, start=control_streamlit_key(control)).click().run(timeout=120)
        apptest_assert_no_exception(at, context=control)
    return at


def _form_script() -> None:
    """The pop-up's form alone: AppTest reruns the whole app, which would close a dialog."""
    from src.grocery_manager.ui.notion_cache import cached_query_recipes
    from src.grocery_manager.ui.views import recipe_edit, recipe_maintenance

    db = recipe_maintenance.get_db()
    for recipe in cached_query_recipes(db):
        recipe_edit._render_recipe_form(db, recipe, key_prefix="recipe_edit_1", on_saved=None)


def _open_form():
    at = AppTest.from_function(_form_script, default_timeout=120).run()
    apptest_assert_no_exception(at, context="recipe form")
    return at


def _by_key(elements, *, start: str = "recipe_edit_", end: str = ""):
    return next(e for e in elements if str(e.key).startswith(start) and str(e.key).endswith(end))


def test_view_edit_shows_every_field() -> None:
    _fake_db()
    at = _open_editor()
    labels = {
        e.label
        for group in (at.text_input, at.text_area, at.selectbox, at.checkbox)
        for e in group
        if str(e.key).startswith("recipe_edit_")
    }
    assert labels == {
        "Name",
        "Link",
        "Ingredients",
        "Meal",
        STATUS,
        "Dinner: Weeknight Friendly",
    }
    assert _by_key(at.text_area, end="_Ingredients").value == "1 cup flour"
    assert _by_key(at.selectbox, end="_status").value == "Active"


def test_edit_recipe_saves_only_changed_fields() -> None:
    db = _fake_db()
    at = _open_form()
    _by_key(at.text_input, end="_Name").input("Test Soup Deluxe").run()
    _by_key(at.button, end="_save").click().run()
    apptest_assert_no_exception(at, context="edit recipe save")
    db.update_recipe.assert_called_once_with(RECIPE_ID, {"Name": "Test Soup Deluxe"})


def test_edit_recipe_saves_meal_plan_status() -> None:
    db = _fake_db()
    at = _open_form()
    _by_key(at.selectbox, end="_status").set_value("Favorite").run()
    _by_key(at.button, end="_save").click().run()
    apptest_assert_no_exception(at, context="edit status save")
    db.update_recipe.assert_called_once_with(RECIPE_ID, {STATUS: "Favorite"})


def test_saving_without_changes_writes_nothing() -> None:
    db = _fake_db()
    at = _open_form()
    _by_key(at.button, end="_save").click().run()
    apptest_assert_no_exception(at, context="no-op save")
    db.update_recipe.assert_not_called()
    assert [i.value for i in at.info] == ["Nothing changed."]


def test_tag_missing_from_loaded_options_is_kept() -> None:
    """A tag added in Notion after the options were loaded must not be wiped by a save."""
    db = _fake_db()
    db.query_recipes.return_value[0].properties["Meal"] = "Brunch"
    at = _open_form()
    assert _by_key(at.selectbox, end="_Meal").value == "Brunch"
    _by_key(at.button, end="_save").click().run()
    db.update_recipe.assert_not_called()
    assert [i.value for i in at.info] == ["Nothing changed."]


def _with_instructions(db, saved: str, link: str = "https://example.com/soup") -> None:
    db.schema.all_columns["Instructions"] = ColumnInfo(name="Instructions", type="rich_text")
    db.schema.instructions_column = "Instructions"
    recipe = db.query_recipes.return_value[0]
    recipe.link = link
    recipe.properties.update({"Instructions": saved, "Link": link})


def _fake_steps(monkeypatch: pytest.MonkeyPatch, steps: str | None) -> list[str]:
    asked: list[str] = []

    def fetch(url: str) -> str:
        asked.append(url)
        if steps is None:
            raise ScrapeError("blocked")
        return steps

    monkeypatch.setattr("src.grocery_manager.ui.views.recipe_edit._cached_instructions", fetch)
    return asked


def test_missing_instructions_fill_in_from_the_link(monkeypatch: pytest.MonkeyPatch) -> None:
    db = _fake_db()
    _with_instructions(db, "")
    asked = _fake_steps(monkeypatch, "Heat.\nServe.")
    at = _open_form()
    assert _by_key(at.text_area, end="_Instructions").value == "Heat.\nServe."
    _by_key(at.button, end="_save").click().run()
    apptest_assert_no_exception(at, context="save steps")
    db.update_recipe.assert_called_once_with(RECIPE_ID, {"Instructions": "Heat.\nServe."})
    assert asked == ["https://example.com/soup"]


def test_saved_instructions_are_shown_as_they_are(monkeypatch: pytest.MonkeyPatch) -> None:
    db = _fake_db()
    _with_instructions(db, "Ask Merrie & Rob")
    asked = _fake_steps(monkeypatch, "Heat.")
    at = _open_form()
    assert _by_key(at.text_area, end="_Instructions").value == "Ask Merrie & Rob"
    assert asked == []


def test_unreadable_link_leaves_instructions_empty(monkeypatch: pytest.MonkeyPatch) -> None:
    db = _fake_db()
    _with_instructions(db, "")
    asked = _fake_steps(monkeypatch, None)
    at = _open_form()
    assert _by_key(at.text_area, end="_Instructions").value == ""
    assert any("couldn't be read" in c.value for c in at.caption)
    _by_key(at.button, end="_save").click().run()
    db.update_recipe.assert_not_called()
    assert len(asked) == 1


def test_deleted_recipe_disappears_right_away() -> None:
    db = _fake_db()
    at = _open_form()
    _by_key(at.button, end="_delete").click().run(timeout=120)
    apptest_assert_no_exception(at, context="delete recipe")
    db.trash_recipe.assert_called_once_with(RECIPE_ID)
    assert not [b for b in at.button if str(b.key).startswith("recipe_edit_")]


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
