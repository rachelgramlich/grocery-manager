import pytest

from src.grocery_manager.ingredients.normalize import (
    aggregate_amounts,
    clean_ingredient_line_for_storage,
    expand_ingredient_line,
    expand_ingredient_line_if_needed,
    filter_ingredient_key,
    filter_ingredient_keys,
    is_instruction_line,
    is_junk_ingredient,
    is_metadata_line,
    normalize_ingredient,
    parse_amount,
    parse_notion_ingredient_for_grocery,
    should_show_amount,
    split_compound_ingredients,
    split_merged_ingredient_line,
    split_recipe_title_bleed,
)
from src.grocery_manager.ingredients.sync import prepare_ingredients_for_notion
from src.grocery_manager.shopping.grocery_list import normalize_grocery_list_item


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("1 large egg, beaten", "eggs"),
        ("2 tablespoons olive oil, plus more for drizzling", "olive oil"),
        ("kosher salt", "kosher salt"),
        ("1/2 cup all-purpose flour", "flour"),
        ("3 cloves garlic, minced", "garlic"),
        ("1 medium onion, diced", "onions"),
        ("Salt and pepper to taste", "salt and pepper"),
        ("2 (15-ounce) cans diced tomatoes", "diced tomatoes"),
        ("Freshly ground black pepper", "black pepper"),
        ("Chopped fresh cilantro", "cilantro"),
        ("1 can chickpeas, rinsed and drained", "chickpeas"),
        ("lime wedges", "limes"),
        ("1 lime, cut into wedges (optional)", "limes"),
        ("3 packed cups coarsely chopped tuscan or curly kale", "tuscan or curly kale"),
        ("4 teaspoons gochujang", "gochujang"),
        ("1 red onion, sliced into half-moons", "red onions"),
    ],
)
def test_normalize_ingredient(raw: str, expected: str) -> None:
    assert normalize_ingredient(raw) == expected


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("2 small yellow onions, sliced 1/4 inch thick lengthwise", "2 small yellow onions"),
        ("1 onion, diced", "1 onion"),
        ("3 cloves garlic, minced", "3 cloves garlic"),
        (
            "1 chicken bouillon cube (or substitute 2 cups chicken broth for the water bouillon)",
            "1 chicken bouillon cube (or substitute 2 cups chicken broth for the water bouillon)",
        ),
    ],
)
def test_clean_ingredient_line_for_storage(raw: str, expected: str) -> None:
    assert clean_ingredient_line_for_storage(raw) == expected


@pytest.mark.parametrize(
    "raw",
    [
        "rinsed",
        "drained",
        "rinsed and drained",
        "Rinsed and drained",
        "for garnish",
        "to serve",
        "optional",
        "sliced into half-moons",
        "sliced into half moons",
        "cut into wedges",
    ],
)
def test_normalize_ingredient_junk_lines(raw: str) -> None:
    assert normalize_ingredient(raw) == ""
    assert is_junk_ingredient(raw)


def test_normalize_ingredient_keeps_chicken_with_prep_segments() -> None:
    line = "10 boneless, skinless chicken thighs (2½ to 3 pounds)"
    assert not is_junk_ingredient(line)
    assert "chicken" in normalize_ingredient(line)


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("Optional: 1 lb ground chicken, turkey, or beef", "ground chicken, turkey, or beef"),
        ("3 garlic cloves, minced or grated", "garlic"),
        ("Crushed red pepper", "crushed red pepper"),
        ("1 cup/110 grams almond flour (ground almonds)", "almond flour"),
        ("2 (15-ounce) cans diced tomatoes", "diced tomatoes"),
        ("1 lb ground turkey", "ground turkey"),
        ("10 oz frozen spinach", "frozen spinach"),
    ],
)
def test_normalize_ingredient_notion_edge_cases(raw: str, expected: str) -> None:
    assert normalize_ingredient(raw) == expected


def test_should_show_amount() -> None:
    assert should_show_amount("4 teaspoons", "4 teaspoons gochujang") is False
    assert should_show_amount("6 ounces", "6 ounces oyster mushrooms") is False
    assert should_show_amount("3", "3 packed cups kale") is False
    assert should_show_amount("2", "2 sweet potatoes") is True
    assert should_show_amount("1 lb", "1 lb chicken breast") is True


def test_should_show_amount_ignores_package_size_in_parentheses() -> None:
    assert should_show_amount("2 cans", "2 (15-ounce) cans beans") is True
    assert should_show_amount("1 can", "1 (15-ounce) can diced tomatoes") is True
    assert should_show_amount("2 blocks", "2 (6- to 8-ounce) blocks feta") is True
    assert should_show_amount("8 ounces", "8 ounces feta") is False
    assert should_show_amount(None, "1 cup (4 ounces) feta") is False


def test_normalize_ingredient_empty() -> None:
    assert normalize_ingredient("") == ""
    assert normalize_ingredient("   ") == ""


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        (
            "Naan bread and rice, to serve (optional)",
            ["Naan bread", "rice, to serve (optional)"],
        ),
        (
            "Chopped fresh cilantro and lime wedges, for garnish (optional)",
            ["Chopped fresh cilantro", "lime wedges, for garnish (optional)"],
        ),
        (
            "Chopped fresh cilantro lime wedges, for garnish (optional)",
            ["Chopped fresh cilantro", "lime wedges, for garnish (optional)"],
        ),
        ("Salt and pepper to taste", ["Salt and pepper to taste"]),
        ("1 onion, diced, and 2 cloves garlic", ["1 onion, diced", "2 cloves garlic"]),
        ("cauliflower rice", ["cauliflower rice"]),
        ("cauliflower and rice", ["cauliflower", "rice"]),
        ("cauliflower & rice", ["cauliflower", "rice"]),
        ("brown rice", ["brown rice"]),
    ],
)
def test_expand_ingredient_line(raw: str, expected: list[str]) -> None:
    assert expand_ingredient_line(raw) == expected


def test_expand_ingredient_line_if_needed_leaves_one_line_per_ingredient() -> None:
    assert expand_ingredient_line_if_needed("chimichurri chicken frozen") == [
        "chimichurri chicken frozen",
    ]
    assert expand_ingredient_line_if_needed("2 leeks") == ["2 leeks"]
    assert len(expand_ingredient_line_if_needed("chimichurri zucchini orzo")) >= 2


def test_expand_ingredient_line_does_not_split_color_variants() -> None:
    assert expand_ingredient_line("red and green bell peppers") == ["red and green bell peppers"]


def test_expand_ingredient_line_does_not_split_qty_color_and_yellow_peppers() -> None:
    assert expand_ingredient_line("2 red and yellow bell peppers") == [
        "2 red and yellow bell peppers",
    ]


def test_parse_amount_red_or_yellow_onions() -> None:
    name, amount = parse_amount("2 medium red or yellow onions")
    assert name == "red or yellow onions"
    assert amount == "2"


def test_expand_ingredient_line_does_not_split_white_beans() -> None:
    assert expand_ingredient_line("2 cans white beans") == ["2 cans white beans"]
    assert expand_ingredient_line("–2 cans white beans") == ["-2 cans white beans"]  # noqa: RUF001


@pytest.mark.parametrize(
    "variety",
    [
        "white",
        "black",
        "pinto",
        "kidney",
        "butter",
        "cannellini",
        "navy",
        "great northern",
    ],
)
def test_expand_ingredient_line_does_not_split_named_bean_varieties(variety: str) -> None:
    line = f"2 cans {variety} beans"
    assert expand_ingredient_line(line) == [line]


def test_normalize_ingredient_white_beans() -> None:
    assert normalize_ingredient("2 cans white beans") == "white beans"
    assert normalize_ingredient("– 2 cans white beans") == "white beans"  # noqa: RUF001
    assert normalize_ingredient("–2 cans white beans") == "white beans"  # noqa: RUF001


def test_split_compound_ingredients_multiline() -> None:
    text = (
        "Naan bread and rice, to serve (optional)\n"
        "Salt and pepper to taste\n"
        "1 onion, diced, and 2 cloves garlic"
    )
    assert split_compound_ingredients(text) == [
        "Naan bread",
        "rice, to serve (optional)",
        "Salt and pepper to taste",
        "1 onion, diced",
        "2 cloves garlic",
    ]


def test_split_compound_ingredients_empty() -> None:
    assert split_compound_ingredients("") == []
    assert split_compound_ingredients("   \n") == []


def test_is_metadata_line() -> None:
    assert is_metadata_line("Recipe serves 2")
    assert is_metadata_line("Serves 4")
    assert not is_metadata_line("1 small onion")


def test_is_instruction_line() -> None:
    assert is_instruction_line("1.\tHeat the olive oil")
    assert is_instruction_line("stir to combine.")
    assert not is_instruction_line("2 tablespoons olive oil")


def test_split_merged_ingredient_line() -> None:
    text = "2 pounds Idaho Burbank Russets2 Tablespoons scallions, finely mincedSalt"
    assert split_merged_ingredient_line(text) == [
        "2 pounds Idaho Burbank Russets",
        "2 Tablespoons scallions, finely minced",
        "Salt",
    ]
    assert split_merged_ingredient_line("Salt fresh black pepper") == [
        "Salt",
        "fresh black pepper",
    ]


# ---------------------------------------------------------------------------
# parse_amount
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("raw", "expected_name", "expected_amount"),
    [
        # Recognised unit → amount includes qty + unit
        ("1 lb chicken breast", "chicken breast", "1 lb"),
        ("2 cans white beans", "white beans", "2 cans"),
        ("2 pkgs gnocchi", "gnocchi", "2 pkgs"),
        ("3 cloves garlic, minced", "garlic", "3 cloves"),
        ("8 oz tortellini", "tortellini", "8 oz"),
        ("1/2 cup all-purpose flour", "flour", None),
        ("2 tbsp olive oil, plus more for drizzling", "olive oil", None),
        # Inline descriptor stripped, unit still detected
        ("2 (15-ounce) cans diced tomatoes", "diced tomatoes", "2 cans"),
        ("2 (6- to 8-ounce) blocks feta", "feta", "2 blocks"),
        ("2 blocks feta", "feta", "2 blocks"),
        ("sliced cheese", "sliced cheese", None),
        ("1 cup crumbled feta", "crumbled feta", None),
        ("8 ounces crumbled feta", "crumbled feta", "8 ounces"),
        ("4 ounces feta cheese, crumbled", "crumbled feta cheese", None),
        ("12 ounces fontina or Gruyère", "fontina or Gruyère", "12 ounces"),
        ("3/4 cup sliced almonds", "sliced almonds", None),
        ("sliced almonds", "sliced almonds", None),
        ("3/4 cup thinly sliced red onion", "red onions", None),
        ("1/2 cup thinly sliced scallions", "scallions", None),
        ("3/4 cup sliced mushrooms", "mushrooms", None),
        ("sliced swiss cheese", "sliced swiss cheese", None),
        ("sliced cheddar", "sliced cheddar", None),
        ("8 ounces sliced sharp cheddar", "sliced sharp cheddar", "8 ounces"),
        ("sliced provolone", "sliced provolone", None),
        ("1 package sliced cheese", "sliced cheese", "1 package"),
        ("8 ounces fresh mozzarella, thinly sliced", "mozzarella", None),
        # Bare count (no recognised unit) → bare number returned
        ("2 eggs", "eggs", "2"),
        ("4 large carrots, peeled", "carrots", "4"),
        ("1 large egg, beaten", "eggs", "1"),
        ("1 medium onion, diced", "onions", "1"),
        # No leading quantity → no amount
        ("kosher salt", "kosher salt", None),
        ("fresh cilantro", "cilantro", None),
    ],
)
def test_parse_amount(raw: str, expected_name: str, expected_amount: str | None) -> None:
    name, amount = parse_amount(raw)
    assert name == expected_name
    assert amount == expected_amount


def test_parse_amount_junk_line_returns_empty_name() -> None:
    name, amount = parse_amount("rinsed and drained")
    assert name == ""
    assert amount is None


# ---------------------------------------------------------------------------
# aggregate_amounts
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("amounts", "expected"),
    [
        # Same canonical unit → sum
        (["1 can", "1 can"], "2 cans"),
        (["2 cans", "1 can"], "3 cans"),
        (["1 lb", "1 lb"], "2 lb"),
        (["3 cloves", "2 cloves"], "5 cloves"),
        (["1/2 cup", "1/2 cup"], "1 cup"),
        # Mixed units → first wins
        (["1 lb", "500g"], "1 lb"),
        # Single element passes through unchanged
        (["1 can"], "1 can"),
        (["2 tbsp"], "2 tbsp"),
        # None values are skipped
        ([None, None], None),
        ([None, "2 cans"], "2 cans"),
        (["2 cans", None], "2 cans"),
        # Bare counts (no unit) → sum and round up for shopping
        (["2", "3"], "5"),
        (["1", "1/2"], "2"),
        (["1/2", "1/2"], "1"),
    ],
)
def test_aggregate_amounts(amounts: list, expected: str | None) -> None:
    assert aggregate_amounts(amounts) == expected


def test_split_recipe_title_bleed() -> None:
    assert split_recipe_title_bleed("chimichurri zucchini orzo") == [
        "chimichurri",
        "zucchini",
        "orzo",
    ]
    assert split_recipe_title_bleed("chimichurri zucchini orzo lemon red pepper red onions") == [
        "chimichurri",
        "zucchini",
        "orzo",
        "lemon",
        "red pepper",
        "red onions",
    ]
    assert split_recipe_title_bleed("gnocchi sauce veggie for gnocchi") == [
        "gnocchi",
        "veggie for gnocchi",
    ]
    assert split_recipe_title_bleed("cilantro and lime wedges") == ["cilantro and lime wedges"]


def test_split_recipe_title_bleed_merged_nyt_artifacts() -> None:
    """Regression: One-Pot Chermoula Shrimp and Orzo stored junk from bad reformat."""
    assert split_recipe_title_bleed("3 cilantro flat leaves parsley olive oil cloves garlic") == [
        "3 cilantro",
        "flat leaves parsley",
        "olive oil",
        "cloves garlic",
    ]
    assert split_recipe_title_bleed(
        "1 teaspoon fine sea salt, plus more to taste granulated sugar",
    ) == [
        "1 teaspoon fine sea salt, plus more to taste",
        "granulated sugar",
    ]
    assert split_recipe_title_bleed("Kosher salt black pepper white rice") == [
        "Kosher salt",
        "black pepper",
        "white rice",
    ]
    assert split_recipe_title_bleed("Sesame oil gochujang kimchi") == [
        "Sesame oil",
        "gochujang",
        "kimchi",
    ]


def test_expand_ingredient_line_splits_merged_stored_lines() -> None:
    expanded = expand_ingredient_line("3 cilantro flat leaves parsley olive oil cloves garlic")
    joined = " ".join(expanded).lower()
    assert "cilantro" in joined
    assert "olive oil" in joined
    assert "garlic" in joined
    assert len(expanded) >= 3


def test_storage_keeps_crumbled_feta_when_comma_after_feta() -> None:
    assert (
        clean_ingredient_line_for_storage("1 cup feta, crumbled (about 4 ounces)")
        == "crumbled feta"
    )


def test_storage_expands_such_as_herbs() -> None:
    assert (
        clean_ingredient_line_for_storage(
            "1/4 cup chopped fresh herbs, such as dill, basil, mint or parsley, plus more for serving",
        )
        == "fresh herbs (dill, basil, mint or parsley)"
    )


def test_storage_keeps_or_alternatives_in_name() -> None:
    assert (
        clean_ingredient_line_for_storage("1/3 cup chopped cilantro, dill or parsley")
        == "cilantro, dill or parsley"
    )
    assert (
        clean_ingredient_line_for_storage("3 oregano, rosemary or sage sprigs")
        == "3 oregano, rosemary or sage sprigs"
    )
    assert (
        clean_ingredient_line_for_storage("1/3 cup chopped fresh cilantro or mint")
        == "cilantro or mint"
    )


def test_prepare_merges_split_lemon_lime_juice_lines() -> None:
    prepared = prepare_ingredients_for_notion(
        "2 tablespoons lemon\nlime\njuice\n6 large cloves garlic, finely grated",
    )
    lines = [line.strip().lower() for line in prepared.splitlines()]
    assert "juice" not in lines
    assert "lemon or lime" in prepared
    assert "6 cloves garlic" in prepared


def test_storage_fresh_or_frozen_and_stock_sprigs() -> None:
    assert (
        clean_ingredient_line_for_storage("2 cups/8 ounces/266 grams fresh or frozen cranberries")
        == "fresh or frozen cranberries"
    )
    assert (
        clean_ingredient_line_for_storage(
            "4 1/4 cups/1 liter vegetable stock or water, plus more if needed",
        )
        == "vegetable stock"
    )
    assert (
        clean_ingredient_line_for_storage("12 cilantro sprigs tied with kitchen twine")
        == "12 cilantro sprigs"
    )


def test_prepare_merges_unclosed_paren_and_continuation_after_split() -> None:
    prepared = prepare_ingredients_for_notion(
        "1 1/2 cups tightly packed mixed herb leaves (such as cilantro, mint\n"
        "Thai basil), torn if large\n"
        "4 ounces rice\n"
        "vermicelli noodles",
    )
    assert "Thai basil" not in prepared or "herb" in prepared.lower()
    assert "vermicelli" in prepared.lower()


def test_prepare_drops_box_grater_prep_line() -> None:
    prepared = prepare_ingredients_for_notion(
        "1 large tomato\n"
        "grated on the large holes of a box grater or finely chopped, juices reserved\n"
        "1 onion",
    )
    assert "grater" not in prepared.lower()
    assert "1 large tomato" in prepared
    assert "1 onion" in prepared


def test_prepare_drops_crosswise_prep_only_line() -> None:
    prepared = prepare_ingredients_for_notion(
        "1 romaine heart\nsliced crosswise into 1/2-inch pieces\n1 can chickpeas",
    )
    assert "crosswise" not in prepared
    assert "1 romaine heart" in prepared
    assert "1 can chickpeas" in prepared


def test_prepare_ingredients_does_not_merge_ground_cumin_continuation() -> None:
    stored = (
        "2 lemons\n"
        "3 cilantro flat leaves parsley olive oil cloves garlic\n"
        "ground cumin\n"
        "1 teaspoon fine sea salt, plus more to taste granulated sugar"
    )
    prepared = prepare_ingredients_for_notion(stored, force_full_format=True)
    lines = prepared.splitlines()
    assert "ground cumin" in lines
    assert not any("ground cumin cloves" in line for line in lines)
    assert any(line == "granulated sugar" for line in lines)


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("1 (1-inch) piece fresh ginger, peeled and grated", "fresh ginger"),
        ("cilantro leaves", "cilantro"),
        ("asparagus trimmed thinly sliced on an angle", "asparagus"),
        (
            "1 pound boneless, skinless chicken thighs, cut into 1-inch pieces",
            "boneless, skinless chicken thighs",
        ),
        ("¼ cup loosely packed basil leaves, rolled and julienned", "basil"),
        ("2 garlic cloves, smashed and peeled", "garlic"),
        ("1, 15oz can cannellini beans, drained and rinsed", "cannellini beans"),
    ],
)
def test_normalize_ingredient_display_name_fixes(raw: str, expected: str) -> None:
    assert normalize_ingredient(raw) == expected


def test_parse_amount_fractional_lime() -> None:
    name, amount = parse_amount("1/2 lime")
    assert name == "limes"
    assert amount == "1/2"


def test_aggregate_amounts_rounds_up_limes() -> None:
    assert aggregate_amounts(["1", "1/2"]) == "2"


@pytest.mark.parametrize(
    ("raw", "expected_name", "expected_amount"),
    [
        ("1 lemon", "lemons", "1"),
        ("2 lemons", "lemons", "2"),
    ],
)
def test_parse_amount_lemon_variants(raw: str, expected_name: str, expected_amount: str) -> None:
    name, amount = parse_amount(raw)
    assert name == expected_name
    assert amount == expected_amount


@pytest.mark.parametrize(
    "raw",
    [
        "juice of half a lemon",
        "zest of 1 lemon",
        "Juice of 1/2 lemon, to taste",
        "lemon zest",
    ],
)
def test_parse_amount_drops_zest_and_juice_only_lines(raw: str) -> None:
    assert parse_amount(raw) == ("", None)


def test_aggregate_amounts_consolidates_lemon_variants() -> None:
    amounts = [
        parse_amount("1 lemon")[1],
        parse_amount("2 lemons")[1],
    ]
    assert aggregate_amounts(amounts) == "3"


def test_aggregate_amounts_consolidates_lemon_variants_with_two_whole() -> None:
    amounts = [
        parse_amount(clean_ingredient_line_for_storage("1 lemon"))[1],
        parse_amount(clean_ingredient_line_for_storage("2 lemons"))[1],
    ]
    assert aggregate_amounts(amounts) == "3"


def test_aggregate_amounts_consolidates_lime_variants() -> None:
    amounts = [
        parse_amount("1 lime")[1],
        parse_amount("1/2 lime")[1],
    ]
    assert aggregate_amounts(amounts, name="limes") == "2"


def test_aggregate_amounts_garlic_cloves_do_not_sum() -> None:
    amounts = [
        parse_amount("3 cloves garlic, minced")[1],
        parse_amount("2 cloves garlic, smashed and peeled")[1],
    ]
    assert aggregate_amounts(amounts, name="garlic") is None


def test_aggregate_amounts_garlic_over_ten_cloves_shows_two_heads() -> None:
    amounts = [
        parse_amount("6 cloves garlic, minced")[1],
        parse_amount("6 cloves garlic, smashed and peeled")[1],
    ]
    assert aggregate_amounts(amounts, name="garlic") == "2"


def test_aggregate_amounts_garlic_six_cloves_shows_clove_count() -> None:
    amounts = [parse_amount("6 cloves garlic, minced")[1]]
    assert aggregate_amounts(amounts, name="garlic") == "6 cloves"


def test_aggregate_amounts_garlic_sums_explicit_heads() -> None:
    amounts = [
        parse_amount(clean_ingredient_line_for_storage("1 head garlic"))[1],
        parse_amount(clean_ingredient_line_for_storage("2 heads garlic"))[1],
    ]
    assert aggregate_amounts(amounts, name="garlic") == "3"


def test_aggregate_amounts_garlic_mixed_cloves_and_head() -> None:
    amounts = [
        parse_amount("3 cloves garlic, minced")[1],
        parse_amount("1 head garlic")[1],
    ]
    assert aggregate_amounts(amounts, name="garlic") == "1"


def test_aggregate_amounts_garlic_many_cloves_with_head() -> None:
    amounts = [
        parse_amount("12 cloves garlic, minced")[1],
        parse_amount("1 head garlic")[1],
    ]
    assert aggregate_amounts(amounts, name="garlic") == "2"


def test_clean_ingredient_line_for_storage_head_garlic() -> None:
    assert clean_ingredient_line_for_storage("1 head garlic") == "1 head garlic"
    assert clean_ingredient_line_for_storage("2 heads garlic") == "2 head garlic"
    assert clean_ingredient_line_for_storage("12 cloves garlic, minced") == "12 cloves garlic"


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("or canned chickpeas", "canned chickpeas"),
        ("sherry vinegar more", "sherry vinegar"),
        ("extra-virgin olive oil more", "extra-virgin olive oil"),
        ("to 2 cups loosely packed celery leaves", "celery"),
        ("4 or 6 small celery stalks", "celery"),
        ("juice of half a lemons", ""),
        ("zest of 1 lemons", ""),
        ("lemon zest", ""),
        ("3 tablespoons sherry vinegar, more as needed", "sherry vinegar"),
        ("4 cups cooked or canned chickpeas", "cooked or canned chickpeas"),
        (
            "4 large or 6 small celery stalks, trimmed (reserve the leaves)",
            "celery",
        ),
        ("1 to 2 cups loosely packed celery leaves", "celery"),
    ],
)
def test_normalize_ingredient_grocery_list_fixes(raw: str, expected: str) -> None:
    assert normalize_ingredient(raw) == expected


def test_parse_amount_quantity_range_uses_higher_bound() -> None:
    name, amount = parse_amount("4 or 6 small celery stalks")
    assert name == "celery"
    assert amount == "6"


def test_composite_amount_canola_oil_does_not_crash() -> None:
    from src.grocery_manager.ingredients.parsed import format_ingredient_for_storage

    stored = format_ingredient_for_storage("½ teaspoon plus ¼ cup canola oil")
    assert stored == "canola oil"
    name, amount = parse_amount(stored)
    assert name == "canola oil"
    assert amount is None


def test_stock_or_alternative_preserved() -> None:
    from src.grocery_manager.ingredients.parsed import format_ingredient_for_storage

    raw = "1 ¾ cups low-sodium chicken or vegetable stock"
    stored = format_ingredient_for_storage(raw)
    assert stored == "low-sodium chicken or vegetable stock"
    assert normalize_ingredient(stored) == "low-sodium chicken or vegetable stock"


def test_ground_black_pepper_not_truncated() -> None:
    name, amount = parse_amount("ground black pepper")
    assert name == "black pepper"
    assert amount is None


def test_aggregate_stored_lemon_zest_with_whole_lemons() -> None:
    assert aggregate_amounts(["zest:1", "2"], name="lemons") == "3"


def test_legacy_lemon_zest_stored_format() -> None:
    from src.grocery_manager.ingredients.parsed import format_ingredient_for_storage

    assert format_ingredient_for_storage("lemon zest") == ""
    assert format_ingredient_for_storage("1/2 teaspoon lemon zest") == ""
    assert format_ingredient_for_storage("1 teaspoon finely grated lemon zest (from 1 lemon)") == ""
    assert format_ingredient_for_storage("1/2 teaspoon lemon zest (from 1/2 lemon)") == ""
    assert parse_amount("lemon zest") == ("", None)


def test_celery_stalks_store_as_celery() -> None:
    from src.grocery_manager.ingredients.parsed import format_ingredient_for_storage

    stored = format_ingredient_for_storage("4 large or 6 small celery stalks")
    assert stored == "6 celery"
    name, amount = parse_amount(stored)
    assert name == "celery"
    assert amount == "6"
    assert normalize_ingredient(stored) == "celery"


def test_notion_fixture_normalize(notion_case: dict) -> None:
    """Notion-derived lines: normalize_ingredient matches fixture expectations."""
    from src.grocery_manager.ingredients.sync import prepare_ingredients_for_notion

    raw = notion_case["raw_line"]
    expected = notion_case["expect_normalized"]

    if expected is None:
        assert normalize_ingredient(raw) == ""
        return
    if "|" in expected:
        prepared = prepare_ingredients_for_notion(raw)
        results = [normalize_ingredient(line) for line in prepared.splitlines() if line.strip()]
        assert results == expected.split("|")
        return

    assert normalize_ingredient(raw) == expected


# ---------------------------------------------------------------------------
# Issue #79: "2 red" bogus grocery lines
# ---------------------------------------------------------------------------


def test_red_or_yellow_onions_not_parsed_as_bare_red() -> None:
    line = "2 medium red or yellow onions"
    assert expand_ingredient_line(line) == [line]
    assert normalize_ingredient(line) == "red or yellow onions"
    name, amount = parse_amount(line)
    assert name == "red or yellow onions"
    assert amount == "2"


def test_red_and_yellow_bell_peppers_not_split_to_two_red() -> None:
    line = "2 red and yellow bell peppers"
    assert expand_ingredient_line(line) == [line]
    assert normalize_ingredient(line) == "red and yellow bell peppers"
    name, amount = parse_amount(line)
    assert name == "red and yellow bell peppers"
    assert amount == "2"


# ---------------------------------------------------------------------------
# Issue #27: remaining grocery list quality fixes
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "raw",
    [
        "ribs removed, then minced",
        "shelled",
    ],
)
def test_nyt_prep_only_lines_are_junk(raw: str) -> None:
    assert is_junk_ingredient(raw)
    assert normalize_ingredient(raw) == ""


def test_prepare_ingredients_formats_can_with_package_size() -> None:
    prepared = prepare_ingredients_for_notion("2 (15-ounce) cans beans")
    assert prepared.splitlines() == ["2 cans beans"]


@pytest.mark.parametrize(
    ("raw", "expect_stored"),
    [
        ("1/3 cup/40 grams chopped pecans", "pecans"),
        ("1 cup/240 milliliters heavy cream", "heavy cream"),
        ("6 tablespoons/85 grams unsalted butter", "unsalted butter"),
        ("1 pound/454 grams strawberries", "1 lb strawberries"),
        ("1/2 cup/4 ounces/113 grams cream cheese, cold", "cream cheese"),
        ("3 large/100 grams egg whites", "3 large egg whites"),
        ("2 packed cups baby spinach", "baby spinach"),
        ("11/2 packed cups mint leaves", "mint"),
        ("1 pound medium or small shrimp", "1 lb shrimp"),
        ("1 scant cup/190 grams granulated sugar", "granulated sugar"),
        ("About 1 heaping cup coarsely grated Parmesan", "Parmesan"),
    ],
)
def test_format_ingredient_for_storage_strips_dual_measures(raw: str, expect_stored: str) -> None:
    assert clean_ingredient_line_for_storage(raw) == expect_stored


def test_nyt_url_uses_full_format_and_drops_prep_only_lines() -> None:
    prepared = prepare_ingredients_for_notion(
        "ribs removed, then minced\nshelled\n1 3/4 cups low-sodium chicken or vegetable stock",
        source_url="https://cooking.nytimes.com/recipes/12345-test",
    )
    lines = prepared.splitlines()
    assert "ribs removed, then minced" not in lines
    assert "shelled" not in lines
    assert any("low-sodium chicken or vegetable stock" in line for line in lines)


def test_stock_or_alternative_not_split_on_expand() -> None:
    line = "1 3/4 cups low-sodium chicken or vegetable stock"
    assert expand_ingredient_line(line) == [line]
    assert normalize_ingredient(line) == "low-sodium chicken or vegetable stock"


# ---------------------------------------------------------------------------
# Ingredient "or" alternatives must NOT be split (pantry bug fixes)
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "line",
    [
        "lemons or limes",
        "limes or lemons",
        "lemon or lime",
        "lime or lemon",
        "butter or oil",
        "honey or maple syrup",
        "red or white wine vinegar",
    ],
)
def test_ingredient_or_alternative_not_split(line: str) -> None:
    """'X or Y' ingredient alternatives must stay as a single item."""
    result = expand_ingredient_line(line)
    assert result == [line], f"Expected [{line!r}] but got {result!r}"


def test_lemon_or_lime_juice_kept_as_valid_ingredient() -> None:
    """'lemon or lime juice' must not be treated as junk."""
    line = "lemon or lime juice"
    assert not is_junk_ingredient(line)
    result = expand_ingredient_line(line)
    assert result == [line]


def test_juice_of_lemons_or_limes_kept_as_valid_ingredient() -> None:
    """'juice of 2 lemons or limes' must survive as a single, non-junk line."""
    line = "juice of 2 lemons or limes"
    assert not is_junk_ingredient(line)
    result = expand_ingredient_line(line)
    assert result == [line]


def test_lemon_juice_not_filtered_as_junk() -> None:
    """'lemon juice' must not be classified as junk (regression for 'juice' removal)."""
    assert not is_junk_ingredient("lemon juice")
    assert not is_junk_ingredient("lime juice")
    assert normalize_ingredient("lemon juice") == "lemons"
    assert normalize_ingredient("lime juice") == "limes"


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("1/2 lime, juiced", "limes"),
        ("oyster mushrooms (torn into bite-size pieces)", "oyster mushrooms"),
        ("Lemon wedges", "lemons"),
    ],
)
def test_grocery_display_strips_prep_phrases(raw: str, expected: str) -> None:
    assert normalize_ingredient(raw) == expected


def test_corn_tortillas_not_split_by_title_bleed() -> None:
    assert expand_ingredient_line("8 corn tortillas") == ["8 corn tortillas"]
    name, amount = parse_amount("8 corn tortillas")
    assert name == "corn tortillas"
    assert amount == "8"


def test_cilantro_sprigs_normalized_to_lowercase() -> None:
    assert normalize_ingredient("Cilantro sprigs") == "cilantro sprigs"


def test_issue_233_lemon_prep_stripped_from_grocery_name() -> None:
    raw = "1 lemon, 1/2 cut into thin rounds the remaining 1/2 left intact"
    assert normalize_ingredient(raw) == "lemons"
    name, amount = parse_amount(raw)
    assert name == "lemons"
    assert amount == "1"


def test_issue_234_fine_stems_is_junk() -> None:
    assert is_junk_ingredient("fine stems")
    assert normalize_ingredient("fine stems") == ""


def test_issue_234_broccolini_stem_prep_stripped() -> None:
    raw = "1 bunch broccolini, fine stems trimmed"
    assert normalize_ingredient(raw) == "broccolini bunch"
    name, amount = parse_amount(raw)
    assert name == "broccolini bunch"
    assert amount == "1"


@pytest.mark.parametrize(
    ("raw", "expected_key"),
    [
        ("2 red or russet potatoes", "potatoes"),
        ("1 lb Yukon Gold potatoes", "potatoes"),
        ("1/2 teaspoon turmeric", "turmeric"),
        ("1 lb chicken breast", "chicken"),
        ("boneless skinless chicken breasts", "chicken"),
        ("2 cans white beans", "white beans"),
        ("butter beans", "butter beans"),
        ("2 tablespoons olive oil", "olive oil"),
        ("balsamic vinegar", "balsamic vinegar"),
        ("red or yellow onions", "onions"),
        ("low-sodium chicken or vegetable stock", "stock"),
    ],
)
def test_filter_ingredient_key_staple_granularity(raw: str, expected_key: str) -> None:
    assert filter_ingredient_key(raw) == expected_key


def test_filter_ingredient_key_does_not_change_grocery_normalize() -> None:
    """Grocery-list names stay line-specific while filter keys stay coarse."""
    russet = normalize_ingredient("2 red or russet potatoes")
    yukon = normalize_ingredient("1 lb Yukon Gold potatoes")
    assert russet != yukon
    assert filter_ingredient_key("2 red or russet potatoes") == filter_ingredient_key(
        "1 lb Yukon Gold potatoes",
    )


@pytest.mark.parametrize(
    "raw",
    [
        "potatoes, unpeeled but scrubbed clean",
        "1 pound potatoes, unpeeled but scrubbed clean",
        "waxy white or yellow potatoes, roughly about the same size",
    ],
)
def test_filter_ingredient_keys_potato_prep_lines(raw: str) -> None:
    assert filter_ingredient_keys(raw) == {"potatoes"}


def test_filter_ingredient_keys_comma_separated_list() -> None:
    assert filter_ingredient_keys("sweet potato, carrots, parsnips") == {
        "potatoes",
        "carrots",
        "parsnips",
    }


def test_filter_ingredient_keys_strips_notion_checkbox_prefix() -> None:
    assert filter_ingredient_keys("[x] 1 tablespoon framboise liqueur") == {
        "framboise liqueur",
    }
    assert filter_ingredient_keys("[x] vanilla ice cream, for serving") == {"ice cream"}


def test_filter_ingredient_keys_drop_prose_and_dimension_fragments() -> None:
    assert filter_ingredient_keys("-inch thick") == set()
    assert filter_ingredient_keys("a combination") == set()
    assert filter_ingredient_keys("a mix") == set()
    assert filter_ingredient_keys("1/2-inch thick slices") == set()
    assert filter_ingredient_keys("sliced lengthwise 1/4-inch") == set()
    assert filter_ingredient_keys("pitted and diced") == set()
    assert filter_ingredient_keys("pitted and diced, optional") == set()


def test_filter_ingredient_keys_drop_quantity_only_fragments() -> None:
    assert filter_ingredient_keys("2 pounds") == set()
    assert filter_ingredient_keys("24 pieces") == set()
    assert filter_ingredient_keys("about 2 pounds") == set()
    assert filter_ingredient_keys("▢2 pounds") == set()
    assert filter_ingredient_keys("2 pounds 24 pieces") == set()
    assert filter_ingredient_keys("2 pounds\n24 pieces") == set()
    assert filter_ingredient_keys("1 tablespoon") == set()


def test_filter_ingredient_keys_grated_cheese_lines() -> None:
    fontina = "about 1 heaping cup coarsely grated fontina"
    parmesan = "about 1 heaping cup coarsely grated parmesan"
    assert filter_ingredient_keys(fontina) == {"fontina"}
    assert filter_ingredient_keys(parmesan) == {"parmesan"}
    assert filter_ingredient_keys("a few drops vanilla extract") == {"vanilla extract"}


@pytest.mark.parametrize(
    ("raw", "stored", "name"),
    [
        ("1 bay leaf", "1 bay leaf", "bay leaf"),
        ("2 bay leaves", "2 bay leaf", "bay leaf"),
        ("4 dried bay leaves", "4 bay leaf", "bay leaf"),
        ("1 small bay leaf ((tej patta, optional))", "1 small bay leaf", "bay leaf"),
        ("10 curry leaves", "10 curry leaf", "curry leaf"),
        ("2 kaffir lime leaves", "2 kaffir lime leaf", "kaffir lime leaf"),
        ("bay leaves", "bay leaf", "bay leaf"),
    ],
)
def test_leaf_products_keep_leaf_in_name(raw: str, stored: str, name: str) -> None:
    assert clean_ingredient_line_for_storage(raw) == stored
    assert normalize_ingredient(raw) == name
    assert normalize_ingredient(stored) == name


@pytest.mark.parametrize(
    ("raw", "stored"),
    [
        ("1 teaspoon sea salt ( (adjust to taste))", "sea salt"),
        ("¾ to 1 teaspoon garam masala ( (adjust to taste))", "garam masala"),
        ("1 teaspoon coriander powder ((daniya powder) (optional))", "coriander powder"),
        (
            (
                "¾ to 1 teaspoon Kashmiri red chilli powder "
                "((or paprika) (adjust to heat & color preference))"
            ),
            "Kashmiri red chilli powder",
        ),
        (
            (
                "1 inch (10 grams) ginger "
                "((peeled & sliced or use 1½ to 2 teaspoon ginger garlic paste, read notes))"
            ),
            "ginger",
        ),
    ],
)
def test_nested_parenthetical_notes_do_not_leak_into_storage(raw: str, stored: str) -> None:
    assert clean_ingredient_line_for_storage(raw) == stored
    assert normalize_ingredient(stored) == stored.lower()


def test_ampersand_inside_parentheses_does_not_split_line() -> None:
    line = "1 inch ginger (peeled & sliced or use ginger garlic paste)"
    assert expand_ingredient_line(line) == [line]


def test_spice_cloves_without_garlic_are_kept() -> None:
    assert clean_ingredient_line_for_storage("3 cloves (laung, optional)") == "3 cloves"
    assert parse_amount("3 cloves") == ("cloves", "3")
    assert not is_junk_ingredient("3 cloves")


def test_parse_notion_ingredient_does_not_reformat_stored_line() -> None:
    from src.grocery_manager.ingredients.normalize import (
        parse_amount,
        parse_notion_ingredient_for_grocery,
    )

    assert parse_notion_ingredient_for_grocery("sliced cheese") == ("sliced cheese", None)
    assert parse_amount("sliced cheese") == ("sliced cheese", None)
    # Legacy raw NYT lines are for storage-time cleanup, not silent list-time rewrite.
    assert parse_notion_ingredient_for_grocery("2 (15-ounce) cans beans") == ("beans", "2 cans")
    assert parse_notion_ingredient_for_grocery("2 cans beans") == ("beans", "2 cans")


@pytest.mark.parametrize(
    "raw",
    [
        "sliced cheese",
        "sliced swiss cheese",
        "3/4 cup sliced almonds",
        "1 cup crumbled feta",
        "8 ounces crumbled feta",
        "1 cup crumbled fresh goat cheese (4 ounces)",
        "2 scallions",
        "pecans",
        "2 cans beans",
        "2 blocks feta",
        "1 pound fusilli or rotini",
        "12 ounces fontina or Gruyère",
    ],
)
def test_grocery_item_is_stable_when_cleaned_a_second_time(raw: str) -> None:
    """Later list stages re-read built items; a second clean must not strip anything more."""
    first = normalize_grocery_list_item(raw)
    assert normalize_grocery_list_item(first) == first


@pytest.mark.parametrize(
    ("raw", "stored"),
    [
        ("85 g (6 tablespoons) cold butter, cubed", "butter"),
        ("1 stick cold butter, cubed", "1 stick butter"),
        ("1 cup cold water", "water"),
        ("Clear coarse sanding sugar, for a generous sprinkle", "coarse sanding sugar"),
        ("2 tablespoons clear honey", "clear honey"),
        ("1 tbsp ground sea salt", "ground sea salt"),
    ],
)
def test_cold_and_clear_sprinkle_words_are_cleaned(raw: str, stored: str) -> None:
    assert clean_ingredient_line_for_storage(raw) == stored


def test_obsessed_cakes_apple_fritter_coffee_cake_ingredients_store_clean_names() -> None:
    lines = [
        "115 g (about 1 cup) all-purpose flour",
        "40 g (3 tablespoons + 1 teaspoon) granulated sugar",
        "85 g (6 tablespoons) cold butter, cubed",
        "200 g (3/4 cup + 1 tablespoon) plain Greek yogurt, room temperature",
        "135 g (1/2 cup + 1 tablespoon) milk, room temperature",
        (
            "200 g (about 2 cups) Granny Smith apple, peeled, cored, "
            "and cut into roughly 1/2-inch pieces"
        ),
        "Clear coarse sanding sugar, for a generous sprinkle",
        "220 g (about 1 3/4 cups + 1 tablespoon) powdered sugar",
        "115 g (about 1 cup) all-purpose flour",
        "40 g (3 tablespoons) brown sugar, packed",
    ]
    assert prepare_ingredients_for_notion("\n".join(lines)).splitlines() == [
        "flour",
        "granulated sugar",
        "butter",
        "plain Greek yogurt",
        "milk",
        "2 Granny Smith apples",
        "coarse sanding sugar",
        "powdered sugar",
        "brown sugar",
    ]


def test_gram_first_apple_line_keeps_piece_count_from_parenthetical_cups() -> None:
    raw = (
        "200 g (about 2 cups) Granny Smith apple, peeled, cored, "
        "and cut into roughly 1/2-inch pieces"
    )
    assert clean_ingredient_line_for_storage(raw) == "2 Granny Smith apples"


@pytest.mark.parametrize(
    ("raw", "stored"),
    [
        ("2 cans beans", "2 cans beans"),
        ("2 cans black beans", "2 cans black beans"),
        ("2 (15-ounce) cans beans", "2 cans beans"),
        ("2 15-ounce cans beans", "2 cans beans"),
        ("2 15-oz cans pinto beans", "2 cans pinto beans"),
        ("Two 15-ounce cans beans", "2 cans beans"),
        ("1 15-ounce can beans", "1 can beans"),
        ("2 14.5-ounce cans diced tomatoes", "2 cans diced tomatoes"),
        ("2 16-ounce packages tofu", "2 pkgs tofu"),
        ("3 8-ounce blocks cream cheese", "3 blocks cream cheese"),
    ],
)
def test_can_and_package_counts_survive_unparenthesized_package_size(raw: str, stored: str) -> None:
    assert clean_ingredient_line_for_storage(raw) == stored


@pytest.mark.parametrize(
    ("raw", "stored"),
    [
        ("4 dates", "dates"),
        ("12 Medjool dates", "Medjool dates"),
        ("8 medjool dates, pitted", "medjool dates"),
        ("1 cup pitted dates", "pitted dates"),
        ("1/2 cup raisins", "raisins"),
        ("1/4 cup dried cranberries", "dried cranberries"),
        ("4 apples", "4 apples"),
        ("4 large apples", "4 large apples"),
        ("2 bananas", "2 bananas"),
    ],
)
def test_box_style_dried_fruit_counts_are_stripped_at_storage(raw: str, stored: str) -> None:
    assert clean_ingredient_line_for_storage(raw) == stored


@pytest.mark.parametrize(
    ("stored", "grocery"),
    [
        ("4 dates", "dates"),
        ("12 medjool dates", "medjool dates"),
        ("2 cans beans", "2 cans beans"),
        ("2 cans black beans", "2 cans black beans"),
        ("4 apples", "4 apples"),
    ],
)
def test_grocery_list_strips_box_item_counts_and_keeps_can_counts(
    stored: str,
    grocery: str,
) -> None:
    assert normalize_grocery_list_item(stored) == grocery


@pytest.mark.parametrize(
    ("raw", "stored", "name"),
    [
        ("1 tbsp fresh ginger, grated", "fresh ginger", "fresh ginger"),
        ("1 tablespoon minced fresh ginger", "fresh ginger", "fresh ginger"),
        ("1 (1-inch) piece fresh ginger", "1 piece fresh ginger", "fresh ginger"),
        ("1 tbsp grated fresh turmeric", "fresh turmeric", "fresh turmeric"),
        ("1 tsp ground ginger", "ground ginger", "ground ginger"),
        ("2 tbsp fresh basil, chopped", "basil", "basil"),
    ],
)
def test_fresh_kept_on_ginger_and_turmeric(raw: str, stored: str, name: str) -> None:
    assert clean_ingredient_line_for_storage(raw) == stored
    assert normalize_ingredient(raw) == name
    assert parse_notion_ingredient_for_grocery(stored)[0] == name
