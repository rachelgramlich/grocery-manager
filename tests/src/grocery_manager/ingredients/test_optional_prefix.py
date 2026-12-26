"""Lines starting with "(Optional)" crashed Browse, and lost their wording on the way."""

from __future__ import annotations

from unittest.mock import MagicMock

import pytest

from src.grocery_manager.ingredients.normalize import (
    filter_ingredient_keys,
    normalize_ingredient,
    parse_notion_ingredient_for_grocery,
)
from src.grocery_manager.ingredients.parsed import format_ingredient_for_storage
from src.grocery_manager.ingredients.sync import (
    format_ingredients_for_review,
    ingredients_as_typed,
    prepare_ingredients_for_notion,
)
from src.grocery_manager.integrations.notion import Recipe
from src.grocery_manager.shopping.grocery_list import build_grocery_list
from src.grocery_manager.shopping.grocery_list_edits import compute_grocery_drafts
from src.grocery_manager.shopping.store_aisles import classify_aisle

HASH_BROWNS = "(Optional) 1/2 bag frozen shredded hash browns"


def _final_list(*ingredients: str) -> list[str]:
    recipes = [Recipe(str(i), f"Recipe {i}", None, text, {}) for i, text in enumerate(ingredients)]
    items = build_grocery_list(
        MagicMock(),
        recipe_names=[recipe.name for recipe in recipes],
        recipes=recipes,
        pantry_names=set(),
    )[0]
    return compute_grocery_drafts(items, [], "")[1]


@pytest.mark.parametrize("prefix", ["(Optional) ", "(optional), ", "Optional: ", "( optional ) "])
def test_optional_prefix_keeps_the_ingredient(prefix: str) -> None:
    plain = "1/2 bag frozen shredded hash browns"
    line = f"{prefix}{plain}"
    assert format_ingredient_for_storage(line).endswith(plain)
    assert normalize_ingredient(line) == normalize_ingredient(plain)
    assert filter_ingredient_keys(line) == filter_ingredient_keys(plain)
    assert filter_ingredient_keys(line)
    assert parse_notion_ingredient_for_grocery(line) == parse_notion_ingredient_for_grocery(plain)


@pytest.mark.parametrize(
    "line",
    [
        "",
        "   ",
        "()",
        "( )",
        "(Optional)",
        "Optional:",
        "(optional) (see note)",
        "(",
        "2 inch",
        ",",
    ],
)
def test_lines_with_nothing_to_parse_do_not_raise(line: str) -> None:
    format_ingredient_for_storage(line)
    normalize_ingredient(line)
    filter_ingredient_keys(line)
    parse_notion_ingredient_for_grocery(line)
    prepare_ingredients_for_notion(line, source_url=None)


def test_optional_line_keeps_its_wording_from_recipe_to_grocery_list() -> None:
    assert prepare_ingredients_for_notion(HASH_BROWNS) == HASH_BROWNS
    assert format_ingredients_for_review(HASH_BROWNS) == HASH_BROWNS
    assert _final_list(HASH_BROWNS) == [HASH_BROWNS]
    assert classify_aisle(HASH_BROWNS) == "frozen"


def test_optional_mark_goes_once_another_recipe_needs_the_item() -> None:
    assert _final_list("(Optional) 2 lemons", "1 lemon") == ["3 lemons"]
    assert _final_list("1 lemon", "(Optional) 2 lemons") == ["3 lemons"]
    assert _final_list("(Optional) 2 lemons", "(Optional) 1 lemon") == ["(Optional) 3 lemons"]


@pytest.mark.parametrize(
    "line",
    ["1 bag frozen peas and carrots", "1 can canned whole black beans"],
)
def test_packaged_product_names_are_not_cut_short(line: str) -> None:
    assert _final_list(line) == [line]


def test_edited_ingredients_are_saved_as_typed() -> None:
    text = "(Optional) 2 medium leeks, thinly sliced\n\n# sauce\n3 tbsp Olive Oil, divided"
    assert ingredients_as_typed(f"{text}  \n") == text
