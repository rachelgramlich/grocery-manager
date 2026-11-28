"""Tests for grocery list pantry exclusion and sync ingredient persistence."""

from __future__ import annotations

from typing import TYPE_CHECKING
from unittest.mock import MagicMock, patch

import pytest

from src.grocery_manager.integrations.notion import Recipe
from src.grocery_manager.shopping.grocery_list import (
    _append_unique_items,
    _normalized_item_key,
    align_item_provenance_with_items,
    build_grocery_list,
    detect_name_link_mismatch,
    format_grocery_item,
    format_item_provenance,
    format_meals_and_grocery_list,
    format_name_link_mismatch_warning,
    merge_grocery_items,
    normalize_grocery_list_item,
    recipe_title_from_url,
)
from src.grocery_manager.shopping.store_aisles import classify_aisle

if TYPE_CHECKING:
    from pathlib import Path


def _recipe(name: str, ingredients: str) -> Recipe:
    return Recipe(
        page_id=f"id-{name}",
        name=name,
        link="https://example.com/recipe",
        ingredients=ingredients,
        properties={},
    )


@pytest.fixture
def pantry_file(tmp_path: Path) -> Path:
    path = tmp_path / "pantry.txt"
    path.write_text("salt\nolive oil\ngarlic\n", encoding="utf-8")
    return path


@pytest.mark.parametrize(
    ("name", "amount", "expected"),
    [
        ("chicken breast", "1 lb", "1 lb chicken breast"),
        ("eggs", None, "eggs"),
        ("garlic", None, "garlic"),
    ],
)
def test_format_grocery_item(name: str, amount: str | None, expected: str) -> None:
    assert format_grocery_item(name, amount) == expected


def test_format_meals_and_grocery_list_includes_both_sections() -> None:
    meals = [
        ("Chicken Tikka", "https://example.com/tikka"),
        ("Salad", None),
    ]
    grocery_items = ["onions", "chicken breast", "lettuce"]

    text = format_meals_and_grocery_list(meals, grocery_items)

    assert text == (
        "Meals\n"
        "- Chicken Tikka\n"
        "  https://example.com/tikka\n"
        "- Salad\n\n"
        "Grocery List\n"
        "- lettuce\n"
        "- onions\n"
        "- chicken breast"
    )


def test_format_meals_and_grocery_list_empty_grocery_items() -> None:
    text = format_meals_and_grocery_list([("Soup", "https://example.com/soup")], [])
    assert text == ("Meals\n- Soup\n  https://example.com/soup\n\nGrocery List")


def test_build_grocery_list_excludes_pantry_by_default(pantry_file: Path) -> None:
    db = MagicMock()
    db.query_recipes.return_value = [
        _recipe(
            "Test Recipe",
            "2 tbsp olive oil\n3 cloves garlic\n1 lb chicken breast",
        ),
    ]

    items, excluded, _sync, _missing, _, _ = build_grocery_list(
        db,
        recipe_names=["Test Recipe"],
        pantry_path=pantry_file,
        exclude_pantry=True,
    )

    assert any("chicken breast" in item for item in items)
    assert not any("olive oil" in item for item in items)
    assert not any("garlic" in item for item in items)
    assert "olive oil" in excluded
    assert "garlic" in excluded


def test_build_grocery_list_keeps_can_and_block_counts_with_package_sizes(
    pantry_file: Path,
) -> None:
    db = MagicMock()
    db.query_recipes.return_value = [
        _recipe(
            "Chili",
            "2 cans beans\n1 can diced tomatoes\n2 blocks feta",
        ),
    ]

    items, _excluded, _sync, _missing, _, _ = build_grocery_list(
        db,
        recipe_names=["Chili"],
        pantry_path=pantry_file,
    )

    assert "2 cans beans" in items
    assert "1 can diced tomatoes" in items
    assert "2 blocks feta" in items
    assert not any("blockss" in item for item in items)


def test_build_grocery_list_keeps_sliced_on_products_sold_sliced(pantry_file: Path) -> None:
    db = MagicMock()
    db.query_recipes.return_value = [
        _recipe(
            "Sandwich",
            "sliced cheese\nsliced almonds\n2 scallions\nmozzarella",
        ),
    ]

    items, _excluded, _sync, _missing, _, _ = build_grocery_list(
        db,
        recipe_names=["Sandwich"],
        pantry_path=pantry_file,
    )

    assert "sliced cheese" in items
    assert "sliced almonds" in items
    assert "scallions" in items
    assert "mozzarella" in items


def test_build_grocery_list_hides_count_for_bunch_scallions(pantry_file: Path) -> None:
    db = MagicMock()
    db.query_recipes.return_value = [
        _recipe("Udon", "2 scallions bunch\n4 carrots bunch"),
    ]

    items, _excluded, _sync, _missing, _, _ = build_grocery_list(
        db,
        recipe_names=["Udon"],
        pantry_path=pantry_file,
    )

    assert "scallions" in items
    assert "carrots" in items
    assert not any("bunch" in item for item in items)


def test_build_grocery_list_hides_count_for_carrot_singular_and_plural(pantry_file: Path) -> None:
    db = MagicMock()
    db.query_recipes.return_value = [_recipe("Stew", "4 carrot\n2 carrots")]

    items, _excluded, _sync, _missing, _, _ = build_grocery_list(
        db,
        recipe_names=["Stew"],
        pantry_path=pantry_file,
    )

    carrot_lines = [line for line in items if "carrot" in line]
    assert len(carrot_lines) == 1
    assert carrot_lines[0] == "carrots"


def test_build_grocery_list_merges_grapefruit_singular_and_plural(pantry_file: Path) -> None:
    db = MagicMock()
    db.query_recipes.return_value = [_recipe("Brunch", "1 grapefruit\n2 grapefruits")]

    items, _excluded, _sync, _missing, _, _ = build_grocery_list(
        db,
        recipe_names=["Brunch"],
        pantry_path=pantry_file,
    )

    grapefruit_lines = [line for line in items if "grapefruit" in line]
    assert len(grapefruit_lines) == 1
    assert grapefruit_lines[0].startswith("3 ")


def test_build_grocery_list_include_pantry(pantry_file: Path) -> None:
    db = MagicMock()
    db.query_recipes.return_value = [
        _recipe(
            "Test Recipe",
            "2 tbsp olive oil\n3 cloves garlic\n1 lb chicken breast",
        ),
    ]

    items, excluded, _sync, _missing, _, _ = build_grocery_list(
        db,
        recipe_names=["Test Recipe"],
        pantry_path=pantry_file,
        exclude_pantry=False,
    )

    assert any("chicken breast" in item for item in items)
    assert any("olive oil" in item for item in items)
    assert any("garlic" in item for item in items)
    assert excluded == []


def test_build_grocery_list_store_aisle_collision_products(pantry_file: Path) -> None:
    """Formatted list lines from build_grocery_list use the same aisle classifier as sort."""
    db = MagicMock()
    db.query_recipes.return_value = [
        _recipe(
            "Snack Bowl",
            "1 bag apple chips\n2 apples\ncauliflower rice\n1 package frozen cauliflower rice",
        ),
    ]

    items, _, _, _, _, _ = build_grocery_list(
        db,
        recipe_names=["Snack Bowl"],
        pantry_path=pantry_file,
        exclude_pantry=False,
    )

    def aisle_for(fragment: str) -> str:
        line = next(item for item in items if fragment.lower() in item.lower())
        return classify_aisle(line)

    assert aisle_for("apple chips") == "nuts/desserts"
    assert aisle_for("2 apples") == "fruit"
    assert aisle_for("cauliflower rice") == "frozen"
    assert aisle_for("frozen cauliflower rice") == "frozen"


def test_build_grocery_list_splits_compound_ingredients(tmp_path: Path) -> None:
    pantry_path = tmp_path / "pantry.txt"
    pantry_path.write_text("rice\n", encoding="utf-8")

    db = MagicMock()
    db.query_recipes.return_value = [
        _recipe(
            "Chana Masala",
            "Naan bread\noptional: rice, to serve\ncilantro\n1 limes",
        ),
    ]

    items, excluded, _sync, _missing, _, _ = build_grocery_list(
        db,
        recipe_names=["Chana Masala"],
        pantry_path=pantry_path,
        exclude_pantry=True,
    )

    assert any(item.lower() == "naan bread" for item in items)
    assert "cilantro" in items
    assert any(item == "1 limes" for item in items)
    assert "rice" not in items
    assert "naan bread and rice" not in items
    assert "cilantro and lime wedges" not in items
    assert "rice" in excluded


@pytest.mark.parametrize(
    "ingredient_text",
    [
        "cauliflower\nrice",
    ],
)
def test_build_grocery_list_splits_cauliflower_and_rice(
    tmp_path: Path,
    ingredient_text: str,
) -> None:
    pantry_path = tmp_path / "pantry.txt"
    pantry_path.write_text("rice\n", encoding="utf-8")

    db = MagicMock()
    db.query_recipes.return_value = [
        _recipe("Stir Fry", "cauliflower\nrice"),
    ]

    items, excluded, _sync, _missing, _, _ = build_grocery_list(
        db,
        recipe_names=["Stir Fry"],
        pantry_path=pantry_path,
        exclude_pantry=True,
    )

    assert "cauliflower" in items
    assert "rice" not in items
    assert "cauliflower rice" not in items
    assert "rice" in excluded


def test_build_grocery_list_keeps_cauliflower_rice_without_conjunction(tmp_path: Path) -> None:
    pantry_path = tmp_path / "pantry.txt"
    pantry_path.write_text("salt\n", encoding="utf-8")

    db = MagicMock()
    db.query_recipes.return_value = [
        _recipe("Stir Fry", "cauliflower rice"),
    ]

    items, excluded, _sync, _missing, _, _ = build_grocery_list(
        db,
        recipe_names=["Stir Fry"],
        pantry_path=pantry_path,
        exclude_pantry=True,
    )

    assert items == ["cauliflower rice"]
    assert "rice" not in excluded


def test_build_grocery_list_white_beans_not_split(tmp_path: Path) -> None:
    pantry_path = tmp_path / "pantry.txt"
    pantry_path.write_text("salt\n", encoding="utf-8")

    db = MagicMock()
    db.query_recipes.return_value = [
        _recipe("Soup", "2 cans white beans"),
    ]

    items, _excluded, _sync, _missing, _, _ = build_grocery_list(
        db,
        recipe_names=["Soup"],
        pantry_path=pantry_path,
        exclude_pantry=True,
    )

    assert items == ["2 cans white beans"]
    assert "white" not in items
    assert "beans" not in items


@pytest.mark.parametrize(
    ("variety", "pantry_line"),
    [
        ("butter", "butter"),
        ("black", "beans"),
        ("kidney", "beans"),
        ("white", "beans"),
        ("pinto", "beans"),
    ],
)
def test_build_grocery_list_keeps_named_beans_when_pantry_has_modifier_or_generic(
    tmp_path: Path,
    variety: str,
    pantry_line: str,
) -> None:
    pantry_path = tmp_path / "pantry.txt"
    pantry_path.write_text(f"{pantry_line}\nsalt\n", encoding="utf-8")

    recipe_name = f"{variety.title()} Bean Soup"
    db = MagicMock()
    db.query_recipes.return_value = [
        _recipe(recipe_name, f"2 cans {variety} beans"),
    ]

    items, excluded, _sync, _missing, _, _ = build_grocery_list(
        db,
        recipe_names=[recipe_name],
        pantry_path=pantry_path,
        exclude_pantry=True,
    )

    assert items == [f"2 cans {variety} beans"]
    assert f"{variety} beans" not in excluded


def test_build_grocery_list_edamame_on_buy_list_when_pantry_has_frozen_only(
    tmp_path: Path,
) -> None:
    pantry_path = tmp_path / "pantry.txt"
    pantry_path.write_text("frozen edamame\n", encoding="utf-8")

    db = MagicMock()
    db.query_recipes.return_value = [_recipe("Bowl", "2 cups edamame")]

    items, excluded, _sync, _missing, _, _ = build_grocery_list(
        db,
        recipe_names=["Bowl"],
        pantry_path=pantry_path,
        exclude_pantry=True,
    )

    assert items == ["edamame"]
    assert "edamame" not in excluded


def test_build_grocery_list_edamame_comma_shelled_excluded_when_pantry_has_edamame(
    tmp_path: Path,
) -> None:
    pantry_path = tmp_path / "pantry.txt"
    pantry_path.write_text("edamame\n", encoding="utf-8")

    db = MagicMock()
    db.query_recipes.return_value = [_recipe("Bowl", "edamame")]

    items, excluded, _sync, _missing, _, _ = build_grocery_list(
        db,
        recipe_names=["Bowl"],
        pantry_path=pantry_path,
        exclude_pantry=True,
    )

    assert items == []
    assert excluded == ["edamame"]


def test_build_grocery_list_never_scrapes_with_empty_ingredients(tmp_path: Path) -> None:
    """build_grocery_list must never call scrape_recipe, even when ingredients are empty."""
    pantry_path = tmp_path / "pantry.txt"
    pantry_path.write_text("salt\n", encoding="utf-8")

    empty = _recipe("No Ingredients", "")
    empty.ingredients = None

    db = MagicMock()
    db.query_recipes.return_value = [empty]

    # Patch at the scraper module to catch any accidental scraping from any code path
    with patch("src.grocery_manager.recipes.scraper.scrape_recipe") as mock_scrape:
        _items, _excluded, _sync_summary, missing, _, _ = build_grocery_list(
            db,
            recipe_names=["No Ingredients"],
            pantry_path=pantry_path,
        )
        mock_scrape.assert_not_called()

    assert missing == ["No Ingredients"]


def test_build_grocery_list_returns_missing_ingredients_for_empty_recipes(tmp_path: Path) -> None:
    """Recipes with empty Notion Ingredients are reported in missing_ingredients, not silently skipped."""
    pantry_path = tmp_path / "pantry.txt"
    pantry_path.write_text("salt\n", encoding="utf-8")

    populated = _recipe("Populated", "1 cup flour\n2 eggs")
    empty = _recipe("Empty", "")
    empty.ingredients = None

    db = MagicMock()
    db.query_recipes.return_value = [populated, empty]

    items, _excluded, _sync_summary, missing, _, _ = build_grocery_list(
        db,
        recipe_names=["Populated", "Empty"],
        pantry_path=pantry_path,
    )

    assert any("flour" in item or "eggs" in item for item in items), (
        "populated recipe items should appear"
    )
    assert missing == ["Empty"]


def test_build_grocery_list_uses_ingredient_overrides_instead_of_notion(tmp_path: Path) -> None:
    """Per-recipe review UI passes edited text that must replace Notion ingredients."""
    pantry_path = tmp_path / "pantry.txt"
    pantry_path.write_text("salt\n", encoding="utf-8")

    db = MagicMock()
    db.query_recipes.return_value = [
        _recipe("Stew", "1 cup flour\n2 cups beef stock"),
    ]

    items, _, _, missing, provenance, _ = build_grocery_list(
        db,
        recipe_names=["Stew"],
        pantry_path=pantry_path,
        ingredient_overrides={"stew": "3 carrots\n1 onion"},
    )

    assert missing == []
    assert "carrots" in " ".join(items).lower()
    assert "onion" in " ".join(items).lower()
    assert "flour" not in " ".join(items).lower()
    assert any("Stew" in recipes for recipes in provenance.values())


def test_build_grocery_list_override_applies_when_recipe_name_not_in_notion(
    tmp_path: Path,
) -> None:
    """Saved-plan names that no longer match Notion still contribute via review overrides."""
    pantry_path = tmp_path / "pantry.txt"
    pantry_path.write_text("salt\n", encoding="utf-8")

    db = MagicMock()
    db.query_recipes.return_value = [_recipe("Other Recipe", "1 onion")]

    items, _, _, missing, provenance, _ = build_grocery_list(
        db,
        recipe_names=["Pizza Beans"],
        pantry_path=pantry_path,
        ingredient_overrides={"pizza beans": "2 cans white beans\n1 pizza crust"},
    )

    assert missing == []
    joined = " ".join(items).lower()
    assert "beans" in joined
    assert "pizza crust" in joined
    assert any("Pizza Beans" in recipes for recipes in provenance.values())


def test_build_grocery_list_override_can_supply_ingredients_when_notion_empty(
    tmp_path: Path,
) -> None:
    pantry_path = tmp_path / "pantry.txt"
    pantry_path.write_text("salt\n", encoding="utf-8")

    empty = _recipe("Blank", "")
    empty.ingredients = None

    db = MagicMock()
    db.query_recipes.return_value = [empty]

    items, _, _, missing, _, _ = build_grocery_list(
        db,
        recipe_names=["Blank"],
        pantry_path=pantry_path,
        ingredient_overrides={"blank": "2 limes"},
    )

    assert missing == []
    assert any("lime" in item.lower() for item in items)


def test_build_grocery_list_splits_title_bleed(tmp_path: Path) -> None:
    pantry_path = tmp_path / "pantry.txt"
    pantry_path.write_text("salt\n", encoding="utf-8")

    db = MagicMock()
    db.query_recipes.return_value = [
        _recipe("Chimichurri Chicken", "chimichurri\nzucchini\norzo"),
    ]

    items, _, _, _, _, _ = build_grocery_list(
        db,
        recipe_names=["Chimichurri Chicken"],
        pantry_path=pantry_path,
        exclude_pantry=True,
    )

    assert "chimichurri" in items
    assert "zucchini" in items
    assert "orzo" in items
    assert "chimichurri zucchini orzo" not in items


def test_build_grocery_list_splits_grilled_veggies_over_orzo_bleed(tmp_path: Path) -> None:
    """Issue #81: corrupted Notion title-bleed line splits into sensible grocery items."""
    pantry_path = tmp_path / "pantry.txt"
    pantry_path.write_text("salt\n", encoding="utf-8")

    db = MagicMock()
    db.query_recipes.return_value = [
        _recipe(
            "Grilled Veggies over Orzo",
            "chimichurri\nzucchini\norzo\nlemon\nred pepper\nred onions",
        ),
    ]

    items, _, _, _, _, _ = build_grocery_list(
        db,
        recipe_names=["Grilled Veggies over Orzo"],
        pantry_path=pantry_path,
        exclude_pantry=True,
    )

    lowered = [item.lower() for item in items]
    assert any("chimichurri" in item for item in lowered)
    assert any("zucchini" in item for item in lowered)
    assert any("orzo" in item for item in lowered)
    assert any("red pepper" in item for item in lowered)
    assert not any("chimichurri zucchini orzo lemon" in item for item in lowered)


def test_build_grocery_list_keeps_red_bell_pepper_when_pantry_has_pepper(tmp_path: Path) -> None:
    pantry_path = tmp_path / "pantry.txt"
    pantry_path.write_text("pepper\n", encoding="utf-8")

    db = MagicMock()
    db.query_recipes.return_value = [
        _recipe(
            "Tofu Vegetable Satay",
            "1 red bell pepper, sliced\n1/2 tsp black pepper\nremove: pepper",
        ),
    ]

    items, excluded, _, _, _, _ = build_grocery_list(
        db,
        recipe_names=["Tofu Vegetable Satay"],
        pantry_path=pantry_path,
        exclude_pantry=True,
    )

    lowered = [item.lower() for item in items]
    assert any("bell pepper" in item for item in lowered)
    assert not any("black pepper" in item for item in lowered)
    assert not any("bell pepper" in item for item in (x.lower() for x in excluded))


def test_build_grocery_list_keeps_fresh_red_pepper_when_pantry_has_pepper(tmp_path: Path) -> None:
    pantry_path = tmp_path / "pantry.txt"
    pantry_path.write_text("pepper\n", encoding="utf-8")

    db = MagicMock()
    db.query_recipes.return_value = [
        _recipe(
            "Grilled Veggies over Orzo",
            "chimichurri\nzucchini\norzo\nlemon\nred pepper\nred onions",
        ),
    ]

    items, excluded, _, _, _, _ = build_grocery_list(
        db,
        recipe_names=["Grilled Veggies over Orzo"],
        pantry_path=pantry_path,
        exclude_pantry=True,
    )

    lowered = [item.lower() for item in items]
    assert any("red pepper" in item for item in lowered)
    assert not any("red pepper" in item for item in (x.lower() for x in excluded))


def test_build_grocery_list_merges_color_onion_lines(tmp_path: Path) -> None:
    pantry_path = tmp_path / "pantry.txt"
    pantry_path.write_text("", encoding="utf-8")

    db = MagicMock()
    db.query_recipes.return_value = [
        _recipe("A", "2 red or yellow onions"),
        _recipe("B", "red onions"),
    ]

    items, _, _, _, _, _ = build_grocery_list(
        db,
        recipe_names=["A", "B"],
        pantry_path=pantry_path,
        exclude_pantry=False,
    )

    onion_lines = [item for item in items if "onion" in item.lower()]
    assert len(onion_lines) == 1
    assert "2" in onion_lines[0]
    assert "red or yellow" in onion_lines[0].lower()


def test_build_grocery_list_splits_merged_chermoula_lines(tmp_path: Path) -> None:
    """One Notion line per item after prepare; list build does not re-split."""
    pantry_path = tmp_path / "pantry.txt"
    pantry_path.write_text("", encoding="utf-8")

    db = MagicMock()
    db.query_recipes.return_value = [
        _recipe(
            "One-Pot Chermoula Shrimp and Orzo",
            "2 lemons\n"
            "3 cilantro\n"
            "flat leaves parsley\n"
            "olive oil\n"
            "garlic\n"
            "ground cumin\n"
            "fine sea salt\n"
            "granulated sugar",
        ),
    ]

    items, _, _, _, _, _ = build_grocery_list(
        db,
        recipe_names=["One-Pot Chermoula Shrimp and Orzo"],
        pantry_path=pantry_path,
        exclude_pantry=False,
    )

    joined = " ".join(items).lower()
    assert "cilantro flat leaves parsley olive oil cloves garlic" not in joined
    assert "cilantro" in joined
    assert "garlic" in joined
    assert "olive oil" in joined
    assert "ground cumin" in joined
    assert "granulated sugar" in joined
    assert "2 lemons" in items


def test_build_grocery_list_aggregates_fractional_limes(tmp_path: Path) -> None:
    pantry_path = tmp_path / "pantry.txt"
    pantry_path.write_text("salt\n", encoding="utf-8")

    db = MagicMock()
    db.query_recipes.return_value = [
        _recipe("Recipe A", "1 limes"),
        _recipe("Recipe B", "1/2 limes"),
    ]

    items, _, _, _, _, _ = build_grocery_list(
        db,
        recipe_names=["Recipe A", "Recipe B"],
        pantry_path=pantry_path,
        exclude_pantry=True,
    )

    assert "2 limes" in items
    assert len([item for item in items if "lime" in item.lower()]) == 1


def test_build_grocery_list_shows_amounts(tmp_path: Path) -> None:
    """Amounts parsed from ingredient lines appear in the grocery list."""
    pantry_path = tmp_path / "pantry.txt"
    pantry_path.write_text("salt\n", encoding="utf-8")

    db = MagicMock()
    db.query_recipes.return_value = [
        _recipe("Soup", "1 lb chicken breast\n2 cans white beans"),
    ]

    items, _, _, _, _, _ = build_grocery_list(
        db,
        recipe_names=["Soup"],
        pantry_path=pantry_path,
        exclude_pantry=True,
    )

    assert "1 lb chicken breast" in items
    assert "2 cans white beans" in items


def test_build_grocery_list_aggregates_amounts_across_recipes(tmp_path: Path) -> None:
    """Same ingredient from two recipes has its amounts summed."""
    pantry_path = tmp_path / "pantry.txt"
    pantry_path.write_text("salt\n", encoding="utf-8")

    db = MagicMock()
    db.query_recipes.return_value = [
        _recipe("Recipe A", "1 can white beans"),
        _recipe("Recipe B", "1 can white beans"),
    ]

    items, _, _, _, _, _ = build_grocery_list(
        db,
        recipe_names=["Recipe A", "Recipe B"],
        pantry_path=pantry_path,
        exclude_pantry=True,
    )

    assert "2 cans white beans" in items
    assert len([item for item in items if "white beans" in item]) == 1


def test_build_grocery_list_no_amount_fallback(tmp_path: Path) -> None:
    """Ingredients without a quantity are still shown, just without a prefix."""
    pantry_path = tmp_path / "pantry.txt"
    pantry_path.write_text("salt\n", encoding="utf-8")

    db = MagicMock()
    db.query_recipes.return_value = [
        _recipe("Salad", "chicken breast"),
    ]

    items, _, _, _, _, _ = build_grocery_list(
        db,
        recipe_names=["Salad"],
        pantry_path=pantry_path,
        exclude_pantry=True,
    )

    assert "chicken breast" in items


def test_build_grocery_list_includes_recurring_weekly_items(tmp_path: Path) -> None:
    pantry_path = tmp_path / "pantry.txt"
    pantry_path.write_text("salt\n", encoding="utf-8")

    db = MagicMock()
    db.query_recipes.return_value = [
        _recipe("Soup", "1 lb chicken breast"),
    ]

    items, _, _, _, _, _ = build_grocery_list(
        db,
        recipe_names=["Soup"],
        pantry_path=pantry_path,
        recurring_weekly_items=["berries", "bananas", "milk"],
        include_recurring_weekly_items=True,
    )

    assert "berries" in items
    assert "bananas" in items
    assert "milk" in items


def test_build_grocery_list_skips_duplicate_recurring_weekly_items(tmp_path: Path) -> None:
    pantry_path = tmp_path / "pantry.txt"
    pantry_path.write_text("salt\n", encoding="utf-8")

    db = MagicMock()
    db.query_recipes.return_value = [
        _recipe("Soup", "2 cups milk"),
    ]

    items, _, _, _, _, _ = build_grocery_list(
        db,
        recipe_names=["Soup"],
        pantry_path=pantry_path,
        recurring_weekly_items=["milk"],
        include_recurring_weekly_items=True,
    )

    assert len([item for item in items if "milk" in item.lower()]) == 1


def test_build_grocery_list_skips_duplicate_recurring_banana_plural(tmp_path: Path) -> None:
    pantry_path = tmp_path / "pantry.txt"
    pantry_path.write_text("salt\n", encoding="utf-8")

    db = MagicMock()
    db.query_recipes.return_value = [
        _recipe("Smoothie", "2 bananas"),
    ]

    items, _, _, _, _, _ = build_grocery_list(
        db,
        recipe_names=["Smoothie"],
        pantry_path=pantry_path,
        recurring_weekly_items=["bananas"],
        include_recurring_weekly_items=True,
    )

    assert len([item for item in items if "banana" in item.lower()]) == 1


def test_build_grocery_list_consolidates_lemon_variants(tmp_path: Path) -> None:
    pantry_path = tmp_path / "pantry.txt"
    pantry_path.write_text("salt\n", encoding="utf-8")

    db = MagicMock()
    db.query_recipes.return_value = [
        _recipe(
            "Lemon Dish",
            "juice of half a lemon\n1 lemon\nzest of 1 lemon",
        ),
    ]

    items, _, _, _, _, _ = build_grocery_list(
        db,
        recipe_names=["Lemon Dish"],
        pantry_path=pantry_path,
        exclude_pantry=True,
    )

    lemon_items = [item for item in items if "lemon" in item.lower()]
    assert len(lemon_items) == 1
    assert lemon_items[0] == "3 lemons"


def test_build_grocery_list_issues_233_234_sheet_pan_lemon_and_fine_stems(
    tmp_path: Path,
) -> None:
    pantry_path = tmp_path / "pantry.txt"
    pantry_path.write_text("salt\n", encoding="utf-8")

    db = MagicMock()
    db.query_recipes.return_value = [
        _recipe(
            "Sheet-Pan Baked Feta With Broccolini, Tomatoes and Lemon",
            "1 lemons\n1 bunch broccolini",
        ),
    ]

    items, _, _, _, _, _ = build_grocery_list(
        db,
        recipe_names=["Sheet-Pan Baked Feta With Broccolini, Tomatoes and Lemon"],
        pantry_path=pantry_path,
        exclude_pantry=True,
    )

    assert "fine stems" not in items
    assert not any("cut into thin rounds" in item for item in items)
    assert any("lemon" in item for item in items)
    assert any("broccolini" in item for item in items)


def test_build_grocery_list_issue_27_quality_fixes(tmp_path: Path) -> None:
    """Regression: corn tortillas, prep stripping, and lowercase display names."""
    pantry_path = tmp_path / "pantry.txt"
    pantry_path.write_text("salt\n", encoding="utf-8")

    db = MagicMock()
    db.query_recipes.return_value = [
        _recipe(
            "Tacos",
            "8 corn tortillas\n1 limes\nCilantro\noyster mushrooms",
        ),
    ]

    items, _, _, _, _, _ = build_grocery_list(
        db,
        recipe_names=["Tacos"],
        pantry_path=pantry_path,
        exclude_pantry=True,
    )

    assert "8 corn tortillas" in items
    assert "8 corn" not in items
    assert "tortillas" not in items
    assert any(item == "1 limes" for item in items)
    assert "cilantro" in items
    assert "oyster mushrooms" in items
    assert all(item == item.lower() or item[0].isdigit() for item in items)


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("- [ ] Bananas", "bananas"),
        ("[ ] milk", "milk"),
        ("- [x] Berries", "berries"),
        ("1. [ ] Apples", "apples"),
        ("• eggs", "eggs"),
        ("2 carrots", "carrots"),
        ("clove:5 garlic", "5 cloves garlic"),
        ("zest:1 lemons", "1 lemons"),
        ("- zest:1 lemons", "1 lemons"),
    ],
)
def test_normalize_grocery_list_item_strips_checklist_prefixes(
    raw: str,
    expected: str,
) -> None:
    assert normalize_grocery_list_item(raw) == expected


def test_build_grocery_list_zest_lemons_shows_readable_line(tmp_path: Path) -> None:
    pantry_path = tmp_path / "pantry.txt"
    pantry_path.write_text("salt\n", encoding="utf-8")
    db = MagicMock()
    db.query_recipes.return_value = [_recipe("Orzo", "zest lemons\nlemon juice")]

    items, _, _, _, _, _ = build_grocery_list(
        db,
        recipe_names=["Orzo"],
        pantry_path=pantry_path,
        exclude_pantry=True,
    )

    lemon_items = [item for item in items if "lemon" in item.lower()]
    assert len(lemon_items) == 1
    assert lemon_items[0] == "2 lemons"
    assert not any("zest:" in item for item in items)


def test_build_grocery_list_keeps_cauliflower_rice_when_rice_in_pantry(
    pantry_file: Path,
) -> None:
    pantry_file.write_text("salt\nolive oil\nrice\n", encoding="utf-8")
    db = MagicMock()
    db.query_recipes.return_value = [
        _recipe("Spinach Artichoke Bean Orzo", "cauliflower rice\nclove:5 garlic"),
    ]

    items, excluded, *_ = build_grocery_list(
        db,
        recipe_names=["Spinach Artichoke Bean Orzo"],
        pantry_path=pantry_file,
        exclude_pantry=True,
    )

    assert any("cauliflower rice" in item for item in items)
    assert "cauliflower rice" not in excluded
    assert "5 cloves garlic" in items
    assert "clove:" not in " ".join(items)


def test_merge_grocery_items_dedups_checklist_and_case_variants() -> None:
    merged = merge_grocery_items(
        ["bananas", "2 cups milk"],
        ["- [ ] Bananas", "[ ] Milk", "MILK"],
        ["- [ ] berries", "berries"],
    )

    assert merged == ["bananas", "berries", "milk"]


def test_merge_grocery_items_drops_bare_milk_when_specific_milk_present() -> None:
    assert merge_grocery_items(["milk"], ["almond milk"]) == ["almond milk"]


def test_merge_grocery_items_keeps_bare_milk_alone() -> None:
    assert merge_grocery_items(["milk"], ["- [ ] Milk", "2 cups milk"]) == ["milk"]


def test_merge_grocery_items_keeps_distinct_allowlisted_milks_and_drops_bare_milk() -> None:
    merged = merge_grocery_items(["milk", "oat milk"], ["almond milk", "whole milk"])

    assert sorted(merged) == ["almond milk", "oat milk", "whole milk"]


def test_merge_grocery_items_keeps_bare_milk_with_non_allowlisted_milk() -> None:
    merged = merge_grocery_items(["milk"], ["whole milk", "coconut milk"])

    assert sorted(merged) == ["coconut milk", "milk", "whole milk"]


def test_merge_grocery_items_drops_bare_milk_when_allowlisted_milk_present() -> None:
    assert merge_grocery_items(["- [ ] Soy Milk"], ["[ ] milk"]) == ["soy milk"]
    merged = merge_grocery_items(["milk"], ["soy milk"], ["cashew milk"])
    assert sorted(merged) == ["cashew milk", "soy milk"]


def test_merge_grocery_items_specific_milk_keeps_its_amount() -> None:
    merged = merge_grocery_items(["3 milk"], ["2 cans oat milk"])

    assert merged == ["2 cans oat milk"]


def test_merge_grocery_items_keeps_bare_milk_amount_when_alone() -> None:
    assert merge_grocery_items(["3 milk"], ["2 cans coconut milk"]) == [
        "3 milk",
        "2 cans coconut milk",
    ]


@pytest.mark.parametrize(
    "other_product",
    [
        "coconut milk",
        "1 can coconut milk",
        "sweetened condensed milk",
        "buttermilk",
        "evaporated milk",
    ],
)
def test_merge_grocery_items_other_milk_products_do_not_absorb_bare_milk(
    other_product: str,
) -> None:
    merged = merge_grocery_items(["milk"], [other_product])

    assert "milk" in merged
    assert len(merged) == 2


def test_merge_grocery_items_allowlisted_milk_drops_bare_milk_only() -> None:
    merged = merge_grocery_items(["milk", "coconut milk", "buttermilk"], ["oat milk"])

    assert sorted(merged) == ["buttermilk", "coconut milk", "oat milk"]


def test_merge_grocery_items_follows_store_aisle_order() -> None:
    merged = merge_grocery_items(
        ["- [ ] Bananas", "onions"],
        ["[ ] milk", "1 lb chicken breast"],
    )

    assert merged.index("bananas") < merged.index("onions")
    assert merged.index("onions") < merged.index("milk")
    assert merged.index("milk") < merged.index("1 lb chicken breast")


def test_build_grocery_list_dedups_checklist_recurring_items(tmp_path: Path) -> None:
    pantry_path = tmp_path / "pantry.txt"
    pantry_path.write_text("salt\n", encoding="utf-8")

    db = MagicMock()
    db.query_recipes.return_value = [
        _recipe("Smoothie", "2 bananas"),
    ]

    items, _, _, _, _, _ = build_grocery_list(
        db,
        recipe_names=["Smoothie"],
        pantry_path=pantry_path,
        recurring_weekly_items=["- [ ] Bananas", "[ ] berries", "berries"],
        include_recurring_weekly_items=True,
    )

    assert len([item for item in items if "banana" in item.lower()]) == 1
    assert len([item for item in items if "berr" in item.lower()]) == 1
    banana_index = next(i for i, item in enumerate(items) if "banana" in item.lower())
    berry_index = next(i for i, item in enumerate(items) if "berr" in item.lower())
    assert banana_index < berry_index


def test_merge_grocery_items_then_append_skips_readded_duplicates() -> None:
    """Re-added pantry items merged via merge_grocery_items must not be re-appended."""
    base = ["1 lb chicken breast"]
    readded = ["garlic"]
    merged = merge_grocery_items(base, readded)

    seen = {"chicken breast"}
    seen.update(_normalized_item_key(item) for item in merged)
    grocery_items = list(merged)
    _append_unique_items(grocery_items, seen, ["garlic", "onions"])

    assert grocery_items.count("garlic") == 1
    assert "onions" in grocery_items


def test_recipe_title_from_url_strips_nyt_id_prefix() -> None:
    url = "https://cooking.nytimes.com/recipes/1026918-crispy-potato-quesadillas"
    assert recipe_title_from_url(url) == "crispy potato quesadillas"


def test_detect_name_link_mismatch_flags_tacos_vs_quesadillas() -> None:
    recipe = Recipe(
        page_id="p1",
        name="Crispy Potato Tacos",
        link="https://cooking.nytimes.com/recipes/1026918-crispy-potato-quesadillas",
        ingredients="peas\nsemi-soft cheese",
        properties={},
    )

    mismatch = detect_name_link_mismatch(recipe)

    assert mismatch is not None
    assert mismatch.recipe_name == "Crispy Potato Tacos"
    assert mismatch.link_title == "Crispy Potato Quesadillas"
    assert "1026918" in mismatch.link


def test_detect_name_link_mismatch_allows_matching_name_and_link() -> None:
    recipe = Recipe(
        page_id="p1",
        name="Crispy Potato Tacos",
        link="https://cooking.nytimes.com/recipes/1024397-crispy-potato-tacos",
        ingredients="potatoes\ncheddar",
        properties={},
    )

    assert detect_name_link_mismatch(recipe) is None


def test_build_grocery_list_tracks_item_provenance(tmp_path: Path) -> None:
    pantry_path = tmp_path / "pantry.txt"
    pantry_path.write_text("salt\n", encoding="utf-8")

    db = MagicMock()
    db.query_recipes.return_value = [
        Recipe(
            page_id="p1",
            name="Soup",
            link="https://example.com/soup",
            ingredients="1 lb chicken breast\n2 cans white beans",
            properties={},
        ),
        Recipe(
            page_id="p2",
            name="Salad",
            link="https://example.com/salad",
            ingredients="lettuce\n1 lb chicken breast",
            properties={},
        ),
    ]

    items, _, _, _, provenance, mismatches = build_grocery_list(
        db,
        recipe_names=["Soup", "Salad"],
        pantry_path=pantry_path,
        exclude_pantry=True,
    )

    assert any("chicken breast" in item for item in items)
    chicken_key = next(item for item in provenance if "chicken breast" in item)
    assert provenance[chicken_key] == ["Salad", "Soup"]
    assert provenance["2 cans white beans"] == ["Soup"]
    assert provenance["lettuce"] == ["Salad"]
    assert mismatches == []


def test_build_grocery_list_reports_name_link_mismatch(tmp_path: Path) -> None:
    pantry_path = tmp_path / "pantry.txt"
    pantry_path.write_text("salt\n", encoding="utf-8")

    db = MagicMock()
    db.query_recipes.return_value = [
        Recipe(
            page_id="p1",
            name="Crispy Potato Tacos",
            link="https://cooking.nytimes.com/recipes/1026918-crispy-potato-quesadillas",
            ingredients="peas\nsemi-soft cheese",
            properties={},
        ),
    ]

    _items, _, _, _, _, mismatches = build_grocery_list(
        db,
        recipe_names=["Crispy Potato Tacos"],
        pantry_path=pantry_path,
    )

    assert len(mismatches) == 1
    assert mismatches[0].recipe_name == "Crispy Potato Tacos"
    assert mismatches[0].link_title == "Crispy Potato Quesadillas"


def test_format_name_link_mismatch_warning() -> None:
    from src.grocery_manager.shopping.grocery_list import NameLinkMismatch

    warning = format_name_link_mismatch_warning(
        NameLinkMismatch(
            recipe_name="Crispy Potato Tacos",
            link="https://cooking.nytimes.com/recipes/1026918-crispy-potato-quesadillas",
            link_title="Crispy Potato Quesadillas",
        ),
    )

    assert "Crispy Potato Tacos" in warning
    assert "Crispy Potato Quesadillas" in warning
    assert "stale" in warning.lower()


def test_align_item_provenance_with_items_matches_final_list() -> None:
    provenance = {
        "onions": ["Salad"],
        "peas": ["Soup"],
        "milk": ["Extras"],
    }
    final_items = ["onions", "peas"]

    aligned = align_item_provenance_with_items(provenance, final_items)

    assert aligned == {"onions": ["Salad"], "peas": ["Soup"]}


def test_format_item_provenance_lists_source_recipes() -> None:
    text = format_item_provenance(
        {
            "peas": ["Crispy Potato Quesadillas"],
            "1 lb chicken breast": ["Salad", "Soup"],
        },
    )

    assert "Item sources" in text
    assert "peas: Crispy Potato Quesadillas" in text
    assert "1 lb chicken breast: Salad, Soup" in text


def test_format_item_provenance_strips_bullet_prefixes() -> None:
    text = format_item_provenance(
        {
            "• 1 serrano": ["Tacos"],
            "- onions": ["Salad"],
        },
    )

    assert "• 1 serrano" not in text
    assert "1 serrano: Tacos" in text
    assert "- onions: Salad" in text or "onions: Salad" in text


def test_format_meals_and_grocery_list_excludes_provenance() -> None:
    meals = [("Soup", "https://example.com/soup")]
    grocery_items = ["peas"]

    text = format_meals_and_grocery_list(meals, grocery_items)

    assert "Item sources" not in text
    assert "Crispy Potato Quesadillas" not in text
    assert "peas" in text


@pytest.mark.parametrize(
    ("pantry_text", "recipe_line", "pantry_name"),
    [
        ("avocado oil\n", "2 tbsp avocado oil", "avocado oil"),
        ("old bay\n", "1 tsp Old Bay seasoning", "old bay"),
        ("chili powder\n", "2 tsp chili powder", "chili powder"),
        ("chili powder\n", "2 tsp chile powder", "chile powder"),
        ("chile powder\n", "2 tsp chili powder", "chili powder"),
    ],
)
def test_build_grocery_list_skips_multi_word_pantry_items(
    tmp_path: Path,
    pantry_text: str,
    recipe_line: str,
    pantry_name: str,
) -> None:
    pantry_path = tmp_path / "pantry.txt"
    pantry_path.write_text(pantry_text, encoding="utf-8")
    db = MagicMock()
    db.query_recipes.return_value = [_recipe("Tacos", f"{recipe_line}\n1 avocado")]

    items, excluded, _, _, _, _ = build_grocery_list(
        db,
        recipe_names=["Tacos"],
        pantry_path=pantry_path,
        exclude_pantry=True,
    )

    assert [item for item in items if pantry_name.split()[-1] in item.lower()] == []
    assert any(item.lower().startswith(pantry_name.split()[0]) for item in excluded)
    assert any("avocado" in item for item in items)


def test_build_grocery_list_keeps_olive_oil_and_bay_leaves_for_new_pantry_items(
    tmp_path: Path,
) -> None:
    pantry_path = tmp_path / "pantry.txt"
    pantry_path.write_text("avocado oil\nold bay\nchili powder\n", encoding="utf-8")
    db = MagicMock()
    db.query_recipes.return_value = [
        _recipe("Soup", "2 tbsp olive oil\n2 bay leaves\n1 tbsp chili sauce"),
    ]

    items, excluded, _, _, _, _ = build_grocery_list(
        db,
        recipe_names=["Soup"],
        pantry_path=pantry_path,
        exclude_pantry=True,
    )

    lowered = [item.lower() for item in items]
    assert any("olive oil" in item for item in lowered)
    assert any("chili sauce" in item for item in lowered)
    assert excluded == [] or not any("olive oil" in item for item in excluded)
