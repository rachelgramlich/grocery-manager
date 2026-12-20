"""Tests for reading grocery list lines into aisle lookup names."""

from __future__ import annotations

import pytest

from src.grocery_manager.dev.aisle_accuracy import EVAL_SETS, evaluate
from src.grocery_manager.shopping.aisle_name_reading import (
    aisle_lookup_candidates,
    clean_lookup_text,
    closest_known_word,
    fold_text,
    without_noise_words,
)
from src.grocery_manager.shopping.store_aisles import classify_aisle


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("Gruyère", "gruyere"),
        ("tomato purée", "tomato puree"),
        ("bird\u2019s-eye chile", "bird's-eye chile"),
        ("Jalapeño", "jalapeno"),
    ],
)
def test_fold_text_drops_accents_and_curly_quotes(raw: str, expected: str) -> None:
    assert fold_text(raw) == expected


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("milk at least 4 cups", "milk"),
        ("cold foam of some kind", "cold foam"),
        ("gummy candy in a bag", "gummy candy"),
        ("sneaky cheese individual servings", "sneaky cheese"),
        ("fresh spinach (or frozen, see notes below)", "fresh spinach"),
        ("dried apricots :", "dried apricots"),
        ("sugar, or", "sugar"),
        ("lemons x4", "lemons"),
        ("diet coke 12pk", "diet coke"),
        ("ground turkey 93%", "ground turkey"),
        ("half n half", "half and half"),
        ("semi sweet choc chips", "semi sweet chocolate chips"),
    ],
)
def test_clean_lookup_text_drops_notes_and_counts(raw: str, expected: str) -> None:
    assert clean_lookup_text(raw) == expected


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("1 kale bunch", "kale"),
        ("2 blocks feta", "feta"),
        ("bite-size broccoli florets", "broccoli"),
        ("1 large red onion", "onion"),
        ("12 cilantro sprigs", "cilantro"),
    ],
)
def test_without_noise_words(raw: str, expected: str) -> None:
    assert without_noise_words(raw) == expected


def test_closest_known_word_fixes_one_letter_typos_only() -> None:
    vocabulary = frozenset({"parmesan", "peas", "pears", "cilantro"})
    assert closest_known_word("parmesean", vocabulary) == "parmesan"
    assert closest_known_word("cilantr", vocabulary) == "cilantro"
    assert closest_known_word("pears", vocabulary) is None  # already known
    assert closest_known_word("pea", vocabulary) is None  # too short to guess
    assert closest_known_word("parmigiano", vocabulary) is None  # too far


def test_candidates_try_each_side_of_or() -> None:
    candidates = aisle_lookup_candidates("basil or cilantro leaves", "basil or cilantro leaves")
    assert candidates[0] == "basil or cilantro leaves"
    assert "basil" in candidates
    assert "cilantro" in candidates


@pytest.mark.parametrize(
    ("item", "expected_aisle"),
    [
        # Word order and package words anywhere.
        ("1 broccolini bunch", "vegetables"),
        ("1 kale bunch", "vegetables"),
        ("1/2 napa cabbage head", "vegetables"),
        # Notes left in.
        ("milk at least 4 cups", "dairy/eggs"),
        ("2 -2.5 cups milk or cream", "dairy/eggs"),
        # "or" choices.
        ("basil or cilantro leaves", "vegetables"),
        ("1 handful tarragon or parsley leaves", "vegetables"),
        ("ketchup or vegan barbecue sauce", "sauces/condiments"),
        # Accents and typos.
        ("Gruyère", "refrigerated"),
        ("1 can tomato purée", "canned goods"),
        ("parmesean", "refrigerated"),
        # Forms of known spices and herbs.
        ("coriander powder", "spices"),
        ("cumin seeds", "spices"),
        ("dried fennel seeds", "spices"),
        ("onion powder", "spices"),
        ("granulated garlic", "spices"),
        ("dried thyme", "spices"),
        ("freeze dried pineapple", "nuts/desserts"),
        # Jarred and canned look-alikes of fresh produce.
        ("roasted red peppers", "sauces/condiments"),
        ("1 can chopped mild green chiles", "canned goods"),
        ("calabrian chiles", "sauces/condiments"),
        ("2 ripe red bell peppers or other peppers", "vegetables"),
        ("1 sheet frozen puff pastry", "frozen"),
        # Head word beats a phrase earlier in the name.
        ("dark choc granola", "cereal"),
        ("a few mini red bag of dark choc pretzels", "snacks/crackers"),
        ("peanut sauce", "sauces/condiments"),
        ("mints", "candy"),
        ("cashew butter", "sauces/condiments"),
    ],
)
def test_reading_problems_from_list_logs(item: str, expected_aisle: str) -> None:
    assert classify_aisle(item) == expected_aisle


# Accuracy floors on the labeled sets (see tests/fixtures/aisle_eval/README.md).
# Lower one only on purpose, with the reason in the commit.
ACCURACY_FLOORS = {
    "your_items": 0.98,
    "recipe_items": 0.98,
    "new_items": 0.97,
    "recipe_items_holdout": 0.95,
    "new_items_holdout": 0.95,
    "final_check": 0.94,
    "final_check_2": 0.95,
    "logged_lists": 0.98,
    "promoted_overrides": 1.0,
}


@pytest.mark.parametrize("eval_set", EVAL_SETS)
def test_aisle_accuracy_floor(eval_set: str) -> None:
    result = evaluate(eval_set)
    misses = [item for item, _want in result.other] + [item for item, *_ in result.wrong]
    assert result.accuracy >= ACCURACY_FLOORS[eval_set], misses


def test_aisle_fix_key_ignores_amounts_containers_and_plurals() -> None:
    from src.grocery_manager.shopping.aisle_name_reading import aisle_fix_key

    assert aisle_fix_key("1 kale bunch") == "kale"
    assert aisle_fix_key("2 cans white beans") == "white bean"
    assert aisle_fix_key("1 lemons") == aisle_fix_key("lemon")


def test_saved_aisle_fix_wins_over_rules() -> None:
    from src.grocery_manager.shopping.store_aisles import (
        classify_aisle,
        set_saved_aisle_fixes,
    )

    assert classify_aisle("pepperoni") == "meat/fish"
    set_saved_aisle_fixes({"pepperoni": "refrigerated"})
    try:
        assert classify_aisle("pepperoni") == "refrigerated"
        assert classify_aisle("1 pepperoni") == "refrigerated"
        assert classify_aisle("salami") != "refrigerated"
    finally:
        set_saved_aisle_fixes({})
    assert classify_aisle("pepperoni") == "meat/fish"
