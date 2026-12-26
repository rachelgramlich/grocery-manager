"""Browse recipe search forgives how people type."""

from __future__ import annotations

import pytest

from src.grocery_manager.integrations.notion import Recipe
from src.grocery_manager.ui.recipe_search import search_recipes


def _recipe(name: str, ingredients: str = "", **properties: object) -> Recipe:
    return Recipe(name, name, None, ingredients, {"Name": name, **properties})


FRITTATA = _recipe(
    "Laura's Goat Cheese Frittata",
    "12 eggs\n1 bag spinach",
    Instructions="Baked at 325 for 25 min.",
    Protein=["Egg"],
)
LIBRARY = [
    _recipe("Veggie Burgers", "1 egg"),
    FRITTATA,
    _recipe("Egg Salad", "6 eggs"),
    _recipe("Katharine Hepburn\u2019s Brownies", "2 eggs", Instructions="Bake 40 minutes"),
    _recipe("Orecchiette With Corn, Jalapeño, Feta and Basil"),
    _recipe("Lemon Chicken Soup", "1 lemon"),
    _recipe("Chicken Tacos", "tortillas"),
]


def _names(query: str) -> list[str]:
    return [recipe.name for recipe in search_recipes(LIBRARY, query).recipes]


@pytest.mark.parametrize(
    "query",
    [
        "laura",
        "lauras",
        "Laura's",
        "Laura\u2019s",
        "LAURA\u2019S  goat ",
        "frittata laura",
        "goat chees",
        "Laura's fritata",
        "Laura\u2019s egg bake",
    ],
)
def test_finds_lauras_frittata_however_it_is_typed(query: str) -> None:
    assert _names(query) == [FRITTATA.name]


def test_curly_name_and_accents_match_plain_typing() -> None:
    assert _names("hepburn's brownies") == ["Katharine Hepburn\u2019s Brownies"]
    assert _names("jalapeno & corn") == ["Orecchiette With Corn, Jalapeño, Feta and Basil"]


def test_name_matches_win_and_whole_words_come_first() -> None:
    # "egg" is in several ingredient lists; only names count while a name matches.
    assert _names("egg") == ["Egg Salad", "Veggie Burgers"]
    assert _names("chicken") == ["Lemon Chicken Soup", "Chicken Tacos"]


def test_ingredients_are_searched_when_no_name_matches() -> None:
    assert _names("spinach") == [FRITTATA.name]


def test_closest_names_when_no_recipe_has_every_word() -> None:
    result = search_recipes(LIBRARY, "Laura's chicken pie")
    assert result.closest_only
    assert result.recipes[0] is FRITTATA


def test_blank_shows_all_and_nonsense_shows_none() -> None:
    assert search_recipes(LIBRARY, "  ").recipes == LIBRARY
    assert _names("xyzzyq") == []
    assert _names("!!") == []
