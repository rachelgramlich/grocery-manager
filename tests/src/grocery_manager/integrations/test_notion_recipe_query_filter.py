"""Recipe list queries request only properties the app reads."""

from __future__ import annotations

from unittest.mock import MagicMock

from src.grocery_manager.config import Config
from src.grocery_manager.integrations.notion import (
    ColumnInfo,
    DatabaseSchema,
    NotionRecipesDB,
    Recipe,
)
from src.grocery_manager.recipes.recipe_edit import recipe_edit_changes, recipe_edit_fields


def _db(*, filter_columns: list[ColumnInfo] | None = None) -> NotionRecipesDB:
    filter_columns = filter_columns or [
        ColumnInfo(name="Meal", type="select", options=["Dinner"]),
        ColumnInfo(name="Meal plan status", type="status", options=["Active"]),
    ]
    schema = DatabaseSchema(
        name_column="Name",
        link_column="Link",
        ingredients_column="Ingredients",
        filter_columns=filter_columns,
        checkbox_columns=[ColumnInfo(name="Weeknight", type="checkbox")],
        all_columns={
            "Name": ColumnInfo(name="Name", type="title"),
            "Link": ColumnInfo(name="Link", type="url"),
            "Ingredients": ColumnInfo(name="Ingredients", type="rich_text"),
            "Meal": filter_columns[0],
            "Meal plan status": filter_columns[1],
            "Weeknight": ColumnInfo(name="Weeknight", type="checkbox"),
            "Selection count": ColumnInfo(name="Selection count", type="number"),
            "Image": ColumnInfo(name="Image", type="files"),
        },
        image_column="Image",
    )
    config = Config.model_construct(
        notion_api_key="secret",
        notion_recipe_database_id="db-id",
        notion_pantry_database_id="pantry-id",
        notion_recurring_weekly_database_id="recurring-id",
        notion_weekly_meal_plans_database_id="plans-id",
        recipe_image_column="Image",
    )
    db = NotionRecipesDB.__new__(NotionRecipesDB)
    db._client = MagicMock()
    db._database_id = "db-id"
    db._config = config
    db._data_source_id = "ds-id"
    db.schema = schema
    return db


def test_query_recipes_passes_filter_properties() -> None:
    db = _db()
    db._client.data_sources.query.return_value = {"results": [], "has_more": False}

    db.query_recipes()

    kwargs = db._client.data_sources.query.call_args.kwargs
    assert kwargs["data_source_id"] == "ds-id"
    assert kwargs["filter_properties"] == sorted(
        {
            "Name",
            "Link",
            "Ingredients",
            "Meal",
            "Meal plan status",
            "Weeknight",
            "Selection count",
            "Image",
        },
    )


def test_query_recipes_edited_since_passes_filter_and_properties() -> None:
    db = _db()
    db._client.data_sources.query.return_value = {"results": [], "has_more": False}

    from datetime import UTC, datetime

    db.query_recipes_edited_since(datetime(2026, 1, 1, tzinfo=UTC))

    kwargs = db._client.data_sources.query.call_args.kwargs
    assert "filter" in kwargs
    assert kwargs["filter"]["timestamp"] == "last_edited_time"
    assert kwargs["filter_properties"]


def _query_like_notion(stored: dict[str, dict]):
    """Notion returns only the properties a list query asks for."""

    def query(*, filter_properties: list[str], **_kwargs: object) -> dict[str, object]:
        properties = {name: stored[name] for name in filter_properties if name in stored}
        return {"results": [{"id": "page-1", "properties": properties}], "has_more": False}

    return query


def _text(value: str) -> dict[str, object]:
    return {"type": "rich_text", "rich_text": [{"plain_text": value}] if value else []}


def test_recipe_editor_shows_the_instructions_stored_in_notion() -> None:
    db = _db()
    db.schema.instructions_column = "Instructions"
    db.schema.all_columns["Instructions"] = ColumnInfo(name="Instructions", type="rich_text")
    title = {"type": "title", "title": [{"plain_text": "Frittata"}]}
    link = {"type": "url", "url": "https://example.com/frittata"}

    for stored in ("Baked at 325 for 25 min.\n\nOriginal recipe was for 8 eggs", ""):
        db._client.data_sources.query.side_effect = _query_like_notion(
            {"Name": title, "Link": link, "Instructions": _text(stored)}
        )
        before = recipe_edit_fields(db.schema, db.query_recipes()[0])
        assert before["Instructions"] == stored
        assert recipe_edit_changes(db.schema, before, dict(before)) == {}


def test_list_query_asks_for_every_column_the_recipe_editor_shows() -> None:
    db = _db()
    db.schema.instructions_column = "Instructions"
    db.schema.all_columns["Instructions"] = ColumnInfo(name="Instructions", type="rich_text")
    recipe = Recipe("page-1", "Frittata", None, None, {})
    assert set(recipe_edit_fields(db.schema, recipe)) <= set(db._recipe_query_filter_properties())
