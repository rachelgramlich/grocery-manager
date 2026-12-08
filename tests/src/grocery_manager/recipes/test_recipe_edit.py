"""Editing recipes already in Notion: field read-back, change detection, Notion writes."""

from __future__ import annotations

from unittest.mock import MagicMock

from src.grocery_manager.integrations.notion import ColumnInfo, NotionRecipesDB, Recipe
from src.grocery_manager.integrations.notion.recipes import NOTION_CLEAR_SELECT, DatabaseSchema
from src.grocery_manager.integrations.notion_household import NotionPantryDB, NotionWeeklyPlansDB
from src.grocery_manager.recipes.recipe_edit import recipe_edit_changes, recipe_edit_fields


def _schema() -> DatabaseSchema:
    cols = {
        "Name": ColumnInfo("Name", "title"),
        "Link": ColumnInfo("Link", "url"),
        "Ingredients": ColumnInfo("Ingredients", "rich_text"),
        "Instructions": ColumnInfo("Instructions", "rich_text"),
        "Meal": ColumnInfo("Meal", "multi_select", ["Dinner", "Lunch"]),
        "Meal plan status": ColumnInfo("Meal plan status", "select", ["Active", "Paused"]),
        "Cuisine": ColumnInfo("Cuisine", "select", ["Italian", "Indian"]),
        "Showstopper": ColumnInfo("Showstopper", "checkbox"),
    }
    return DatabaseSchema(
        name_column="Name",
        link_column="Link",
        ingredients_column="Ingredients",
        instructions_column="Instructions",
        filter_columns=[cols["Meal"], cols["Meal plan status"], cols["Cuisine"]],
        checkbox_columns=[cols["Showstopper"]],
        all_columns=cols,
    )


def _recipe() -> Recipe:
    return Recipe(
        page_id="p1",
        name="Easy Dal",
        link=None,
        ingredients="1 cup lentils",
        properties={
            "Name": "Easy Dal",
            "Link": None,
            "Ingredients": "1 cup lentils",
            "Instructions": None,
            "Meal": ["Dinner"],
            "Cuisine": "Indian",
            "Showstopper": None,
            "Meal plan status": "Active",
        },
    )


def test_recipe_edit_fields_reads_every_editable_column() -> None:
    fields = recipe_edit_fields(_schema(), _recipe())
    assert fields == {
        "Name": "Easy Dal",
        "Link": "",
        "Ingredients": "1 cup lentils",
        "Instructions": "",
        "Meal": ["Dinner"],
        "Cuisine": "Indian",
        "Showstopper": False,
    }
    # Meal plan status has its own editor on the page; the generic form leaves it alone.
    assert "Meal plan status" not in fields


def test_recipe_edit_changes_only_returns_what_changed() -> None:
    schema = _schema()
    before = recipe_edit_fields(schema, _recipe())
    after = {
        **before,
        "Name": "Easy Dal ",
        "Instructions": "Simmer 20 minutes",
        "Meal": ["Dinner", "Lunch"],
        "Cuisine": "",
        "Showstopper": True,
    }
    assert recipe_edit_changes(schema, before, after) == {
        "Instructions": "Simmer 20 minutes",
        "Meal": ["Dinner", "Lunch"],
        "Cuisine": NOTION_CLEAR_SELECT,
        "Showstopper": True,
    }
    assert recipe_edit_changes(schema, before, dict(before)) == {}


def _db() -> tuple[NotionRecipesDB, MagicMock]:
    db = NotionRecipesDB.__new__(NotionRecipesDB)
    db.schema = _schema()
    client = MagicMock()
    db._client = client
    return db, client


def test_empty_link_is_sent_as_null_so_notion_clears_it() -> None:
    db, _ = _db()
    assert db._to_notion_property("Link", "") == {"url": None}
    assert db._to_notion_property("Link", "https://x.test/r") == {"url": "https://x.test/r"}


def test_trash_recipe_moves_page_to_trash() -> None:
    db, client = _db()
    db.trash_recipe("p1")
    client.pages.update.assert_called_once_with(page_id="p1", in_trash=True)


def test_pantry_set_item_section_updates_store_aisle() -> None:
    pantry = NotionPantryDB.__new__(NotionPantryDB)
    pantry._db = MagicMock()
    pantry._db.property_payload.side_effect = lambda col, val: {col: {"select": {"name": val}}}
    pantry._aisle_column = "Store Aisle"
    pantry.set_item_section("row-1", "Frozen")
    pantry._db.update_page.assert_called_once_with(
        "row-1", {"Store Aisle": {"select": {"name": "Frozen"}}}
    )


def test_delete_saved_plan_archives_the_page() -> None:
    plans = NotionWeeklyPlansDB.__new__(NotionWeeklyPlansDB)
    plans._db = MagicMock()
    plans.delete_plan("plan-1")
    plans._db.archive_page.assert_called_once_with("plan-1")
