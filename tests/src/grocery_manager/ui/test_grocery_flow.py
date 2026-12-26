"""Tests for shared grocery plan flow helpers."""

from __future__ import annotations

from typing import TYPE_CHECKING
from unittest.mock import MagicMock

from src.grocery_manager.integrations.notion import Recipe
from src.grocery_manager.ui.grocery_flow import (
    GroceryPreBuildOptions,
    collect_recipe_review_overrides,
    default_pre_build_grocery_options,
    fetch_recipe_review_text,
    persist_reviewed_ingredients_to_notion,
    persist_single_recipe_review_to_notion,
    recipe_review_has_unsaved_edits,
    recipe_review_widget_key,
    stash_grocery_result,
    stash_recipe_review,
    sync_recipe_review_overrides_to_session,
)

if TYPE_CHECKING:
    import pytest


def _recipe(name: str, *, ingredients: str = "1 cup flour") -> Recipe:
    return Recipe(
        page_id=name,
        name=name,
        link=None,
        ingredients=ingredients,
        properties={},
    )


def test_fetch_recipe_review_text_matches_notion_titles_with_trailing_space() -> None:
    stored = "2 cans white beans"
    recipes = [_recipe("Pizza beans ", ingredients=stored)]
    review = fetch_recipe_review_text(["Pizza beans"], recipes)
    assert "white beans" in review["Pizza beans"]


def test_fetch_recipe_review_text_formats_notion_storage() -> None:
    stored = "clove:5 garlic"
    recipes = [_recipe("Soup", ingredients=stored)]
    review = fetch_recipe_review_text(["Soup"], recipes)
    assert "5 cloves garlic" in review["Soup"]
    assert "clove:5" not in review["Soup"]


def test_recipe_review_widget_key_is_stable_per_recipe_name() -> None:
    assert recipe_review_widget_key("Pizza Beans") == recipe_review_widget_key("pizza beans")
    assert recipe_review_widget_key("A") != recipe_review_widget_key("B")


def test_collect_recipe_review_overrides_reads_widget_state() -> None:
    session = {
        "grocery_per_recipe_review": {"Soup": "fallback"},
        recipe_review_widget_key("Soup"): "2 carrots",
    }
    overrides = collect_recipe_review_overrides(session, ["Soup"])
    assert overrides == {"soup": "2 carrots"}


def test_sync_recipe_review_overrides_to_session_updates_review_dict() -> None:
    session = {
        "grocery_per_recipe_review": {"Soup": "original"},
        recipe_review_widget_key("Soup"): "3 carrots\n",
    }
    overrides = sync_recipe_review_overrides_to_session(session, ["Soup"])
    assert overrides == {"soup": "3 carrots\n"}
    assert session["grocery_per_recipe_review"]["Soup"] == "3 carrots\n"


def test_stash_recipe_review_uses_formatted_text(monkeypatch: pytest.MonkeyPatch) -> None:
    session: dict = {}
    recipes = [_recipe("Soup", ingredients="raw")]
    monkeypatch.setattr(
        "src.grocery_manager.shopping.weekly_grocery_build.format_ingredients_for_review",
        lambda raw: f"formatted:{raw}",
    )
    opts = GroceryPreBuildOptions(
        exclude_pantry=True,
        recurring_text="banana",
        default_recurring=["banana"],
        extra_items_text="",
    )
    stale_key = recipe_review_widget_key("Soup")
    session[stale_key] = "stale widget text"
    stash_recipe_review(session, ["Soup"], recipes, opts)
    assert session["grocery_per_recipe_review"]["Soup"] == "formatted:raw"
    assert session["grocery_review_baseline"]["Soup"] == "formatted:raw"
    assert session["grocery_review_recipes"] == recipes
    assert session[stale_key] == "formatted:raw"


def test_recipe_review_has_unsaved_edits_compares_widget_to_baseline() -> None:
    session = {recipe_review_widget_key("Soup"): "2 cups flour\n"}
    assert recipe_review_has_unsaved_edits(
        "Soup",
        session_state=session,
        baseline_review={"Soup": "1 cup flour\n"},
    )
    session[recipe_review_widget_key("Soup")] = "1 cup flour\n"
    assert not recipe_review_has_unsaved_edits(
        "Soup",
        session_state=session,
        baseline_review={"Soup": "1 cup flour\n"},
    )


def test_persist_single_recipe_review_delegates_to_batch_helper() -> None:
    db = MagicMock()
    db.schema.ingredients_column = "Ingredients"
    recipe = _recipe("Soup", ingredients="1 cup flour")
    assert persist_single_recipe_review_to_notion(
        db,
        name="Soup",
        overrides={"soup": "2 cups flour\n"},
        recipes=[recipe],
        baseline_review={"Soup": "1 cup flour\n"},
    )
    db.update_recipe.assert_called_once()


def test_persist_reviewed_ingredients_to_notion_updates_changed_recipes() -> None:
    db = MagicMock()
    db.schema.ingredients_column = "Ingredients"
    recipe = _recipe("Soup", ingredients="1 cup flour")

    updated = persist_reviewed_ingredients_to_notion(
        db,
        selected=["Soup"],
        overrides={"soup": "(Optional) 2 medium leeks, thinly sliced\n"},
        recipes=[recipe],
        baseline_review={"Soup": "1 cup flour\n"},
    )

    assert updated == 1
    db.update_recipe.assert_called_once_with(
        recipe.page_id,
        {"Ingredients": "(Optional) 2 medium leeks, thinly sliced"},
    )


def test_persist_reviewed_ingredients_skips_unchanged() -> None:
    db = MagicMock()
    db.schema.ingredients_column = "Ingredients"
    recipe = _recipe("Soup")
    text = "1 cup flour\n"
    persist_reviewed_ingredients_to_notion(
        db,
        selected=["Soup"],
        overrides={"soup": text},
        recipes=[recipe],
        baseline_review={"Soup": text},
    )
    db.update_recipe.assert_not_called()


def test_stash_grocery_result_passes_review_overrides(monkeypatch: pytest.MonkeyPatch) -> None:
    session: dict = {}
    db = MagicMock()
    db.query_recipes.return_value = [_recipe("Soup")]
    build_mock = MagicMock(return_value=(["flour"], [], None, [], {}, []))
    monkeypatch.setattr(
        "src.grocery_manager.shopping.weekly_grocery_build.build_grocery_list",
        build_mock,
    )
    opts = GroceryPreBuildOptions(
        exclude_pantry=True,
        recurring_text="",
        default_recurring=[],
        extra_items_text="flowers",
    )
    recipes = [_recipe("Soup")]
    review = {"Soup": "1 cup flour\n"}
    stash_grocery_result(session, db, ["Soup"], opts, recipes=recipes, review=review)
    build_mock.assert_called_once()
    _args, kwargs = build_mock.call_args
    assert kwargs["ingredient_overrides"] == {"soup": "1 cup flour\n"}
    assert kwargs["recipes"] == recipes
    assert session["grocery_result"]["additional_text"] == "flowers"


def test_default_pre_build_respects_session_recurring() -> None:
    session = {
        "grocery_session_recurring_additions": ["flowers"],
        "grocery_pre_extra_items_epoch": 0,
        "grocery_pre_extra_items_0": "extra line",
    }
    opts = default_pre_build_grocery_options(session)
    assert "flowers" in opts.default_recurring
    assert opts.extra_items_text == "extra line"


def test_build_grocery_result_payload_reads_pantry_fresh_from_notion(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Pantry rows added in Notion after the cache was filled must still be skipped."""
    from src.grocery_manager.ui import grocery_flow, notion_cache

    calls: list[str] = []

    class _FakePantryLoader:
        def __init__(self) -> None:
            self.rows: list = []

        def __call__(self, _generation: int, _household_db_id: str) -> list:
            calls.append("read")
            return self.rows

        def clear(self) -> None:
            calls.append("clear")
            self.stale = False

    loader = _FakePantryLoader()
    monkeypatch.setattr(notion_cache, "_load_pantry_cached", loader)
    monkeypatch.setattr(
        grocery_flow,
        "load_config",
        lambda: MagicMock(notion_pantry_database_id="x"),
    )

    recipes = [_recipe("Tacos", ingredients="2 tbsp avocado oil\n1 avocado")]
    grocery_flow.build_grocery_result_payload(
        MagicMock(),
        ["Tacos"],
        exclude_pantry=True,
        recurring_text="",
        extra_items_text="",
        pantry_extra=set(),
        ingredient_overrides=None,
        recipes=recipes,
    )

    assert calls[0] == "clear"
    assert "read" in calls
