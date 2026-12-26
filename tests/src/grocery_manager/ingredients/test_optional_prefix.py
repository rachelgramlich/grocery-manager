"""Lines starting with "(Optional)" crashed Browse: nothing was left to parse."""

from __future__ import annotations

import pytest

from src.grocery_manager.ingredients.normalize import (
    filter_ingredient_keys,
    normalize_ingredient,
    parse_notion_ingredient_for_grocery,
)
from src.grocery_manager.ingredients.parsed import format_ingredient_for_storage
from src.grocery_manager.ingredients.sync import prepare_ingredients_for_notion


@pytest.mark.parametrize("prefix", ["(Optional) ", "(optional), ", "Optional: ", "( optional ) "])
def test_optional_prefix_keeps_the_ingredient(prefix: str) -> None:
    plain = "1/2 bag frozen shredded hash browns"
    line = f"{prefix}{plain}"
    assert format_ingredient_for_storage(line) == format_ingredient_for_storage(plain)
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
