"""Edit or delete a recipe that is already in Notion, and manage saved weekly meal plans."""

from __future__ import annotations

from typing import TYPE_CHECKING

import streamlit as st

from src.grocery_manager.config import load_config
from src.grocery_manager.ingredients.sync import prepare_ingredients_for_notion
from src.grocery_manager.integrations.notion_io_errors import NOTION_BOUNDARY_ERRORS
from src.grocery_manager.planning.saved_weekly_plans import delete_saved_plan
from src.grocery_manager.recipes.recipe_edit import recipe_edit_changes, recipe_edit_fields
from src.grocery_manager.ui.components.loading import loading_indicator
from src.grocery_manager.ui.notion_cache import (
    cached_saved_plans,
    invalidate_recipes_after_write,
    invalidate_saved_plans_cache,
)
from src.grocery_manager.ui.views.add_recipe import render_recipe_field_editors

if TYPE_CHECKING:
    from src.grocery_manager.integrations.notion import NotionRecipesDB, Recipe

EDIT_RECIPE_PICK_KEY = "recipe_edit_pick"
EDIT_RECIPE_DELETE_CONFIRM_KEY = "recipe_edit_delete_confirm"


def render_edit_recipe_section(db: NotionRecipesDB, recipes: list[Recipe]) -> None:
    """Pick any recipe and change every field shown on Add Recipe, or move it to the trash."""
    st.markdown("### Edit a recipe")
    st.caption(
        "Change a recipe's name, link, ingredients, instructions, or tags. "
        "Delete moves it to Notion's trash, where it can be restored for 30 days.",
    )
    with st.container(border=True, key="gw_card_recipe_edit"):
        if not recipes:
            st.info("No recipes in Notion yet.")
            return
        by_id = {recipe.page_id: recipe for recipe in recipes}
        ordered = sorted(by_id, key=lambda pid: by_id[pid].name.casefold())
        picked = st.selectbox(
            "Recipe",
            options=ordered,
            index=None,
            placeholder="Pick a recipe to edit…",
            format_func=lambda pid: by_id[pid].name or "(untitled)",
            key=EDIT_RECIPE_PICK_KEY,
        )
        recipe = by_id.get(picked) if picked else None
        if recipe is None:
            return
        _render_recipe_form(db, recipe)


def _render_recipe_form(db: NotionRecipesDB, recipe: Recipe) -> None:
    schema = db.schema
    before = recipe_edit_fields(schema, recipe)
    edited = render_recipe_field_editors(schema, before, key_prefix=f"recipe_edit_{recipe.page_id}")
    save_col, delete_col = st.columns(2)
    if save_col.button("Save changes", type="primary", key=f"recipe_edit_save_{recipe.page_id}"):
        _save(db, recipe, before, edited)
    confirm = delete_col.checkbox(
        "Yes, delete this recipe", key=f"{EDIT_RECIPE_DELETE_CONFIRM_KEY}_{recipe.page_id}"
    )
    if delete_col.button(
        "Delete recipe", key=f"recipe_edit_delete_{recipe.page_id}", disabled=not confirm
    ):
        try:
            with loading_indicator("Moving recipe to Notion trash…"):
                db.trash_recipe(recipe.page_id)
        except NOTION_BOUNDARY_ERRORS as exc:
            st.error(f"Couldn't delete: {exc}")
            return
        invalidate_recipes_after_write()
        st.session_state.pop(EDIT_RECIPE_PICK_KEY, None)
        st.toast(f"Deleted “{recipe.name}”.")
        st.rerun()


def _save(db: NotionRecipesDB, recipe: Recipe, before: dict, edited: dict) -> None:
    schema = db.schema
    changes = recipe_edit_changes(schema, before, edited)
    if schema.name_column in changes and not str(changes[schema.name_column]).strip():
        st.warning("A recipe needs a name.")
        return
    ingredients_col = schema.ingredients_column
    if ingredients_col and ingredients_col in changes:
        link = edited.get(schema.link_column) or recipe.link
        changes[ingredients_col] = prepare_ingredients_for_notion(
            str(changes[ingredients_col]), source_url=link or None
        )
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
