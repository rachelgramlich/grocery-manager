"""Edit an existing recipe row: read its current values and compute what changed."""

from __future__ import annotations

from typing import TYPE_CHECKING

from src.grocery_manager.integrations.notion.recipes import NOTION_CLEAR_SELECT
from src.grocery_manager.recipes.add_recipe import ordered_recipe_field_names

if TYPE_CHECKING:
    from src.grocery_manager.integrations.notion import Recipe
    from src.grocery_manager.integrations.notion.recipes import DatabaseSchema, NotionFieldValues


def recipe_edit_fields(schema: DatabaseSchema, recipe: Recipe) -> NotionFieldValues:
    """Current values of every column the recipe editor shows, keyed by column name."""
    fields: NotionFieldValues = {}
    for name in ordered_recipe_field_names(schema):
        column = schema.all_columns.get(name)
        value = recipe.properties.get(name)
        if column is not None and column.type == "multi_select":
            fields[name] = list(value or [])
        elif column is not None and column.type == "checkbox":
            fields[name] = bool(value)
        else:
            fields[name] = "" if value is None else str(value)
    return fields


def recipe_edit_changes(
    schema: DatabaseSchema,
    before: NotionFieldValues,
    after: NotionFieldValues,
) -> NotionFieldValues:
    """Only the columns the user changed, ready for ``NotionRecipesDB.update_recipe``.

    A select emptied in the form is sent as a clear, so it really empties in Notion.
    """
    changes: NotionFieldValues = {}
    for name, raw in after.items():
        value = raw.strip() if isinstance(raw, str) else raw
        old = before.get(name)
        if isinstance(value, str) and (old is None or isinstance(old, str)):
            old = (old or "").strip()
        if value == old:
            continue
        column = schema.all_columns.get(name)
        if column is not None and column.type in ("select", "status") and value == "":
            changes[name] = NOTION_CLEAR_SELECT  # type: ignore[assignment]
        else:
            changes[name] = value
    return changes
