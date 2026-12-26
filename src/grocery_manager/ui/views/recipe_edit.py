"""View, edit or delete a recipe in Notion (Browse pop-up), and manage saved weekly plans."""

from __future__ import annotations

from typing import TYPE_CHECKING

import streamlit as st

from src.grocery_manager.config import load_config
from src.grocery_manager.ingredients.sync import ingredients_as_typed
from src.grocery_manager.integrations.notion_io_errors import NOTION_BOUNDARY_ERRORS
from src.grocery_manager.planning.saved_weekly_plans import delete_saved_plan
from src.grocery_manager.recipes.recipe_edit import recipe_edit_changes, recipe_edit_fields
from src.grocery_manager.recipes.recipe_instructions import fetch_instructions
from src.grocery_manager.recipes.recipe_meal_plan_stats import meal_plan_status
from src.grocery_manager.recipes.scraper import ScrapeError
from src.grocery_manager.ui.browse_logic import render_browse_tile_media_html
from src.grocery_manager.ui.components.loading import loading_indicator
from src.grocery_manager.ui.grocery_helpers import render_copy_button
from src.grocery_manager.ui.meal_plan_status_ui import meal_plan_status_editor_context
from src.grocery_manager.ui.notion_cache import (
    cached_saved_plans,
    forget_deleted_recipe,
    invalidate_recipes_after_write,
    invalidate_saved_plans_cache,
)
from src.grocery_manager.ui.views.add_recipe import render_recipe_field_editor

if TYPE_CHECKING:
    from collections.abc import Callable

    from src.grocery_manager.integrations.notion import NotionRecipesDB, Recipe
    from src.grocery_manager.integrations.notion.recipes import NotionFieldValues
    from src.grocery_manager.ui.meal_plan_status_ui import MealPlanStatusEditorContext

_OPEN_COUNT_KEY = "recipe_edit_open_count"
_LONG_TEXT_HEIGHT = 300


def open_recipe_dialog(
    db: NotionRecipesDB,
    recipe: Recipe,
    *,
    on_saved: Callable[[str], None] | None = None,
) -> None:
    """Pop-up with every box on a recipe: read it, change it, copy ingredients, or delete it.

    ``on_saved`` receives the recipe's name after a save, before the page reruns.
    """
    # New widget keys each time it opens, so closing without saving drops the unsaved text.
    opened = int(st.session_state.get(_OPEN_COUNT_KEY, 0)) + 1
    st.session_state[_OPEN_COUNT_KEY] = opened
    key_prefix = f"recipe_edit_{opened}_{recipe.page_id}"

    def _body() -> None:
        _render_recipe_form(db, recipe, key_prefix=key_prefix, on_saved=on_saved)

    st.dialog(recipe.name or "Untitled", width="medium")(_body)()


def _render_recipe_form(
    db: NotionRecipesDB,
    recipe: Recipe,
    *,
    key_prefix: str,
    on_saved: Callable[[str], None] | None,
) -> None:
    schema = db.schema
    before = recipe_edit_fields(schema, recipe)
    status = meal_plan_status_editor_context(db)
    if status is not None:
        # An empty status counts as Active, so it only saves when a different one is picked.
        before[status.column_name] = meal_plan_status(recipe, status_column=status.column_name)
    edited = _render_boxes(db, recipe, before, status=status, key_prefix=key_prefix)

    save_col, delete_col = st.columns([3, 2])
    if save_col.button("Save changes", type="primary", key=f"{key_prefix}_save", width="stretch"):
        _save(db, recipe, before, edited, on_saved=on_saved)
    with delete_col.popover("Delete", icon=":material/delete:", width="stretch"):
        st.caption("Moves the recipe to Notion's trash, where it can be restored for 30 days.")
        if st.button("Yes, delete this recipe", key=f"{key_prefix}_delete", width="stretch"):
            _delete(db, recipe)


def _render_boxes(
    db: NotionRecipesDB,
    recipe: Recipe,
    before: NotionFieldValues,
    *,
    status: MealPlanStatusEditorContext | None,
    key_prefix: str,
) -> NotionFieldValues:
    """Photo, name and status on top; long text side by side; tags and checkboxes below."""
    schema = db.schema
    edited: NotionFieldValues = {}

    def box(name: str, value: str | None = None) -> None:
        shown = before[name] if value is None else value
        edited[name] = render_recipe_field_editor(
            schema, name, shown, key_prefix=key_prefix, text_height=_LONG_TEXT_HEIGHT
        )

    with st.container(key="recipe_edit_top"):
        photo_col, title_col = st.columns([1, 3])
        photo_col.markdown(
            f'<div class="gw-recipe-edit-photo">'
            f"{render_browse_tile_media_html(recipe, schema=schema)}</div>",
            unsafe_allow_html=True,
        )
        with title_col:
            box(schema.name_column)
            if status is not None:
                current = str(before[status.column_name])
                options = list(dict.fromkeys([*status.options, current]))
                edited[status.column_name] = st.selectbox(
                    "Meal plan status",
                    options,
                    index=options.index(current),
                    key=f"{key_prefix}_status",
                )
    box(schema.link_column)

    long_text = [c for c in (schema.ingredients_column, schema.instructions_column) if c]
    for name, column in zip(long_text, st.columns(max(len(long_text), 1)), strict=False):
        with column:
            if name == schema.instructions_column and not str(before[name]).strip():
                steps, note = _steps_from_link(recipe, key_prefix=key_prefix)
                box(name, steps)
                if note:
                    st.caption(note)
                continue
            box(name)
            if name == schema.ingredients_column:
                render_copy_button(
                    str(edited[name]),
                    label="Copy ingredients",
                    key=f"recipe_edit_copy_{recipe.page_id}",
                    caption="Copies one ingredient per line.",
                )

    remaining = [name for name in before if name not in edited]
    checkboxes = [n for n in remaining if schema.all_columns[n].type == "checkbox"]
    for group in ([n for n in remaining if n not in checkboxes], checkboxes):
        for start in range(0, len(group), 2):
            for name, column in zip(group[start : start + 2], st.columns(2), strict=False):
                with column:
                    box(name)
    return edited


@st.cache_data(show_spinner=False, ttl=24 * 60 * 60, max_entries=500)
def _cached_instructions(url: str) -> str:
    return fetch_instructions(url)


def _steps_from_link(recipe: Recipe, *, key_prefix: str) -> tuple[str, str]:
    """Steps for a recipe with none saved, plus a note on where they came from.

    Kept for as long as the pop-up is open, so a page that can't be read is tried once.
    """
    url = (recipe.link or "").strip()
    if not url.startswith(("http://", "https://")):
        return "", ""
    key = f"{key_prefix}_steps"
    if key not in st.session_state:
        try:
            with st.spinner("Getting the steps from the recipe's link…"):
                st.session_state[key] = _cached_instructions(url)
        except ScrapeError:
            st.session_state[key] = ""
    steps = st.session_state[key]
    if steps:
        return steps, "From the recipe's link. Save changes to keep them in Notion."
    return "", f"No steps saved, and they couldn't be read from [the recipe's link]({url})."


def _delete(db: NotionRecipesDB, recipe: Recipe) -> None:
    try:
        with loading_indicator("Moving recipe to Notion trash…"):
            db.trash_recipe(recipe.page_id)
    except NOTION_BOUNDARY_ERRORS as exc:
        st.error(f"Couldn't delete: {exc}")
        return
    forget_deleted_recipe(recipe.page_id)
    st.toast(f"Deleted “{recipe.name}”.")
    st.rerun()


def _save(
    db: NotionRecipesDB,
    recipe: Recipe,
    before: NotionFieldValues,
    edited: NotionFieldValues,
    *,
    on_saved: Callable[[str], None] | None,
) -> None:
    schema = db.schema
    changes = recipe_edit_changes(schema, before, edited)
    if schema.name_column in changes and not str(changes[schema.name_column]).strip():
        st.warning("A recipe needs a name.")
        return
    ingredients_col = schema.ingredients_column
    if ingredients_col and ingredients_col in changes:
        changes[ingredients_col] = ingredients_as_typed(str(changes[ingredients_col]))
    if not changes:
        st.info("Nothing changed.")
        return
    try:
        with loading_indicator("Saving recipe to Notion…"):
            db.update_recipe(recipe.page_id, changes)
    except NOTION_BOUNDARY_ERRORS as exc:
        st.error(f"Couldn't save: {exc}")
        return
    invalidate_recipes_after_write()
    if on_saved is not None:
        on_saved(str(changes.get(schema.name_column) or recipe.name))
    st.toast("Recipe saved.")
    st.rerun()


def render_saved_plans_section(db: NotionRecipesDB) -> None:
    """List saved weekly meal plans; each one can be deleted."""
    st.markdown("### Saved meal plans")
    st.caption(
        "Plans saved from **Create weekly plan**. Delete one you don't want to reuse "
        "(it goes to Notion's trash).",
    )
    with st.container(border=True, key="gw_card_saved_plans"):
        try:
            plans = cached_saved_plans(
                db,
                weekly_plans_database_id=load_config().notion_weekly_meal_plans_database_id,
            )
        except NOTION_BOUNDARY_ERRORS as exc:
            st.error(f"Couldn't load saved plans: {exc}")
            return
        if not plans:
            st.caption("No saved plans yet.")
            return
        for plan in plans:
            label = f"{plan.name} ({len(plan.recipes)} recipes)"
            with st.expander(label):
                for name in plan.recipes:
                    st.markdown(f"- {name}")
                if plan.page_id and st.button(
                    "Delete plan", key=f"saved_plan_delete_{plan.page_id}"
                ):
                    try:
                        delete_saved_plan(plan.page_id, recipes_db=db)
                    except NOTION_BOUNDARY_ERRORS as exc:
                        st.error(f"Couldn't delete: {exc}")
                        return
                    invalidate_saved_plans_cache()
                    st.toast(f"Deleted “{plan.name}”.")
                    st.rerun()
