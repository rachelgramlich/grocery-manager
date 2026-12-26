"""Parse and format ingredient lines for Notion storage (qty + name strings).

Grocery-list naming and aggregation live in ``normalize.py`` — see
``ARCHITECTURE.md`` for which entry points to use.
"""

from __future__ import annotations

__all__ = [
    "aggregate_amounts",
    "format_ingredient_for_storage",
    "format_storage_from_name_and_amount",
    "grocery_merge_key_for_display_name",
    "ingredient_name",
    "minimal_clean_for_storage",
    "name_from_stored_line",
    "parse_stored_ingredient",
    "should_show_amount",
]

import math
import re
from fractions import Fraction
from typing import TYPE_CHECKING
from urllib.parse import urlparse

from ingredient_parser import parse_ingredient

from src.grocery_manager.ingredients._cleaning import (
    mask_parenthetical_groups,
    strip_parenthetical_groups,
)
from src.grocery_manager.ingredients._patterns import (
    _AMOUNT_STR_RE,
    _BOXED_DRIED_FRUIT_NAME_RE,
    _LEADING_QTY_RE,
)
from src.grocery_manager.ingredients.ingredient_unicode import (
    _normalize_unicode,
    _normalize_unicode_for_storage,
)
from src.grocery_manager.ingredients.junk import is_junk_ingredient
from src.grocery_manager.ingredients.line_strips import (
    _strip_leading_to_prefix,
    _strip_optional_prefix,
    _strip_or_prefix,
    optional_prefix,
)
from src.grocery_manager.ingredients.nltk_bootstrap import ensure_nltk_data

if TYPE_CHECKING:
    from ingredient_parser.dataclasses import IngredientAmount, ParsedIngredient

_VOLUME_UNITS = frozenset(
    {
        "teaspoon",
        "teaspoons",
        "tsp",
        "tablespoon",
        "tablespoons",
        "tbsp",
        "cup",
        "cups",
        "milliliter",
        "milliliters",
        "ml",
        "liter",
        "liters",
        "l",
        "pinch",
        "pinches",
        "dash",
        "dashes",
        "gram",
        "grams",
        "g",
        "kilogram",
        "kilograms",
        "kg",
    },
)

_COUNT_UNITS = frozenset(
    {
        "clove",
        "cloves",
        "head",
        "heads",
        "bunch",
        "bunches",
        "sprig",
        "sprigs",
        "slice",
        "slices",
        "piece",
        "pieces",
        "can",
        "cans",
        "package",
        "packages",
        "pkg",
        "pkgs",
        "stick",
        "sticks",
        "bag",
        "bags",
        "jar",
        "jars",
        "box",
        "boxes",
        "block",
        "blocks",
        "container",
        "containers",
        "packet",
        "packets",
        "sheet",
        "sheets",
        "leaf",
        "leaves",
        "stalk",
        "stalks",
        "ounce",
        "ounces",
        "oz",
        "pound",
        "pounds",
        "lb",
        "lbs",
    },
)

_PRESERVED_PRODUCTS = (
    "crushed red pepper",
    "red pepper flakes",
    "tomato paste",
    "tomato sauce",
    "coconut milk",
    "chicken broth",
    "chicken stock",
    "vegetable broth",
    "vegetable stock",
)

_UNIT_CANONICAL: dict[str, str] = {
    "tablespoon": "tbsp",
    "tablespoons": "tbsp",
    "tbsp": "tbsp",
    "tbsps": "tbsp",
    "teaspoon": "tsp",
    "teaspoons": "tsp",
    "tsp": "tsp",
    "tsps": "tsp",
    "cup": "cup",
    "cups": "cup",
    "ounce": "oz",
    "ounces": "oz",
    "oz": "oz",
    "pound": "lb",
    "pounds": "lb",
    "lb": "lb",
    "lbs": "lb",
    "gram": "g",
    "grams": "g",
    "g": "g",
    "kilogram": "kg",
    "kilograms": "kg",
    "kg": "kg",
    "milliliter": "ml",
    "milliliters": "ml",
    "ml": "ml",
    "liter": "l",
    "liters": "l",
    "l": "l",
    "pinch": "pinch",
    "pinches": "pinch",
    "dash": "dash",
    "dashes": "dash",
    "clove": "clove",
    "cloves": "clove",
    "head": "head",
    "heads": "head",
    "bunch": "bunch",
    "bunches": "bunch",
    "sprig": "sprig",
    "sprigs": "sprig",
    "slice": "slice",
    "slices": "slice",
    "piece": "piece",
    "pieces": "piece",
    "can": "can",
    "cans": "can",
    "package": "pkg",
    "packages": "pkg",
    "pkg": "pkg",
    "pkgs": "pkg",
    "stick": "stick",
    "sticks": "stick",
    "bag": "bag",
    "bags": "bag",
    "jar": "jar",
    "jars": "jar",
    "box": "box",
    "boxes": "box",
    "block": "block",
    "blocks": "block",
    "container": "container",
    "containers": "container",
    "packet": "packet",
    "packets": "packet",
    "sheet": "sheet",
    "sheets": "sheet",
    "leaf": "leaf",
    "leaves": "leaf",
    "stalk": "stalk",
    "stalks": "stalk",
}

_UNIT_DISPLAY: dict[str, tuple[str, str]] = {
    "tsp": ("tsp", "tsp"),
    "tbsp": ("tbsp", "tbsp"),
    "cup": ("cup", "cups"),
    "oz": ("oz", "oz"),
    "lb": ("lb", "lb"),
    "g": ("g", "g"),
    "kg": ("kg", "kg"),
    "ml": ("ml", "ml"),
    "l": ("l", "l"),
    "pinch": ("pinch", "pinches"),
    "dash": ("dash", "dashes"),
    "clove": ("clove", "cloves"),
    "head": ("head", "heads"),
    "bunch": ("bunch", "bunches"),
    "sprig": ("sprig", "sprigs"),
    "slice": ("slice", "slices"),
    "piece": ("piece", "pieces"),
    "can": ("can", "cans"),
    "pkg": ("pkg", "pkgs"),
    "stick": ("stick", "sticks"),
    "bag": ("bag", "bags"),
    "jar": ("jar", "jars"),
    "box": ("box", "boxes"),
    "block": ("block", "blocks"),
    "container": ("container", "containers"),
    "packet": ("packet", "packets"),
    "sheet": ("sheet", "sheets"),
    "leaf": ("leaf", "leaves"),
    "stalk": ("stalk", "stalks"),
}

_PLURALS: dict[str, str] = {
    "egg": "eggs",
    "tomato": "tomatoes",
    "potato": "potatoes",
    "onion": "onions",
    "carrot": "carrots",
    "mushroom": "mushrooms",
    "lemon": "lemons",
    "lime": "limes",
    "apple": "apples",
    "banana": "bananas",
    "avocado": "avocados",
    "grapefruit": "grapefruits",
    "scallion": "scallions",
    "shallot": "shallots",
}

_INVERSE_PLURALS: dict[str, str] = {plural: singular for singular, plural in _PLURALS.items()}


def grocery_merge_key_for_display_name(name: str) -> str:
    """Stable merge key for grocery lines: singular/plural variants share one key."""
    lowered = name.lower().strip()
    if not lowered:
        return ""
    return _INVERSE_PLURALS.get(lowered, lowered)


_HIDE_AMOUNT_UNITS_RE = re.compile(
    r"\b(tsp|teaspoons?|tbsp|tablespoons?|cups?|packed|ounces?|oz)\b",
    re.IGNORECASE,
)

_TRAILING_CLAUSE_RE = re.compile(
    r"\b(?:plus more for|plus more\b|or to taste|to taste|for garnish|optional|"
    r"as needed|if needed|for serving|for topping|to serve)\b.*",
    re.IGNORECASE,
)

_TRAILING_MORE_RE = re.compile(r"\s+more$", re.IGNORECASE)

_MORE_MODIFIERS_RE = re.compile(
    r",?\s*(?:plus\s+)?more"
    r"(?:\s+(?:to taste|as needed|for seasoning|for serving|for drizzling))?\b.*$",
    re.IGNORECASE,
)

_SUCH_AS_HERBS_RE = re.compile(r"\bsuch as\s+(.+)$", re.IGNORECASE)

_OR_ALTERNATIVE_RE = re.compile(r"\s+or\s+", re.IGNORECASE)

_INLINE_OZ_CAN_RE = re.compile(r"\d+\s*oz\s+(can|cans)\b", re.IGNORECASE)

_WEIGHT_UNITS_STRIP_AT_STORAGE = frozenset(
    {"oz", "ounce", "ounces", "g", "gram", "grams", "kg", "kilogram", "kilograms"},
)


def _is_boxed_dried_fruit_name(name: str) -> bool:
    """Dried fruit bought by the box/bag, so a piece count is not a shopping amount."""
    return _BOXED_DRIED_FRUIT_NAME_RE.search(name.strip()) is not None


def _is_spice_or_seasoning_name(name: str) -> bool:
    """Dry spices and seasonings — stored in Notion without tsp/cup amounts."""
    lowered = name.lower()
    ground_match = re.search(r"\bground\s+(\w+)", lowered)
    if ground_match:
        return ground_match.group(1) not in {
            "beef",
            "pork",
            "lamb",
            "turkey",
            "chicken",
            "meat",
        }
    if re.search(r"\b(?:powder|granulated|flakes|crushed)\b", lowered):
        return True
    seasonings = (
        "salt",
        "pepper",
        "cumin",
        "coriander",
        "turmeric",
        "paprika",
        "oregano",
        "thyme",
        "cinnamon",
        "nutmeg",
        "garam masala",
        "curry powder",
        "chile powder",
        "chili powder",
        "old bay",
        "gochujang",
        "allspice",
        "cardamom",
        "red-pepper flakes",
        "pepper flakes",
        "mustard seed",
        "fennel seed",
        "celery seed",
    )
    return any(token in lowered for token in seasonings)


_LEMON_LINE_RE = re.compile(
    r"^(?:juice|zest|grated zest) of\s+",
    re.IGNORECASE,
)

_CITRUS_ZEST_LEGACY_RE = re.compile(
    r"^(?:\d+(?:\s+\d+/\d+|\d+/\d+|\.\d+)?\s+)?"
    r"(?:(?:finely|freshly)\s+)?(?:grated\s+)?(?:lemon|lime)\s+zest\b",
    re.IGNORECASE,
)

_FROM_CITRUS_RE = re.compile(
    r"\(from\s+(half(?:\s+a)?|(?:\d+\s+)?\d+/\d+|\d+(?:\.\d+)?)\s+(?:lemons?|limes?)\)",
    re.IGNORECASE,
)

_CITRUS_NOUN_IN_TEXT_RE = re.compile(r"\b(?:lemons?|limes?)\b", re.IGNORECASE)

_SUBSTITUTION_PAREN_RE = re.compile(
    r"\((?:or\s+)?(?:substitute|see notes|frozen|fresh)\b",
    re.IGNORECASE,
)

_TO_TASTE_RE = re.compile(r"\bto taste\b", re.IGNORECASE)

_PREP_TRAILING_RE = re.compile(
    r",\s*(?:"
    r"beaten|chopped|diced|minced|sliced|grated|shredded|crumbled|crushed|peeled|seeded|shelled|"
    r"cored|"
    r"trimmed|halved|quartered|julienned|cubed|mashed|softened|melted|thawed|rinsed|drained|"
    r"juiced|zested|"
    r"smashed(?:\s+and\s+peeled)?|peeled\s+and\s+grated|minced\s+or\s+grated|"
    r"(?:\d+(?:/\d+)?\s+)?cut\s+into|fine\s+stems\s+trimmed|left\s+intact|"
    r"(?:light\s+green(?:\s+\w+)*\s+)?(?:white\s+)?parts\s+only"
    r")(?:\s+.*)?$",
    re.IGNORECASE,
)

# Parenthetical prep instructions (not product descriptors like ``(15-ounce)``).
_PREP_PAREN_RE = re.compile(
    r"\([^)]*(?:"
    r"torn|cut\s+into|diced|chopped|minced|sliced|grated|peeled|seeded|"
    r"bite[- ]size|into\s+\w+\s+pieces|reserve\s+the|optional"
    r")[^)]*\)",
    re.IGNORECASE,
)


def _needs_display_prep_strip(text: str) -> bool:
    return bool(_PREP_TRAILING_RE.search(text) or _PREP_PAREN_RE.search(text))


def _strip_prep_parenthetical_notes(text: str) -> str:
    return _PREP_PAREN_RE.sub("", text).strip()


def is_nyt_cooking_url(url: str | None) -> bool:
    """Return True when *url* points at NYT Cooking."""
    if not url:
        return False
    parsed = urlparse(url.strip())
    host = parsed.netloc.lower()
    return host.endswith("cooking.nytimes.com") or (
        "nytimes.com" in host and "/recipes/" in parsed.path
    )


def _fraction_to_float(value: Fraction | str | float | int | None) -> float | None:
    if value is None:
        return None
    if isinstance(value, Fraction):
        return float(value)
    if isinstance(value, str):
        lowered = value.strip().lower()
        if lowered in {"half", "a half"}:
            return 0.5
        if "/" in lowered:
            return _parse_qty(lowered)
        try:
            return float(lowered)
        except ValueError:
            return None
    return float(value)


def _parse_qty(value: str) -> float:
    text = value.strip()
    if " " in text:
        whole, frac = text.split(None, 1)
        return float(whole) + _parse_qty(frac)
    if "/" in text:
        num, denom = text.split("/", 1)
        return float(num) / float(denom)
    return float(text)


def _format_qty(qty: float) -> str:
    if qty == int(qty):
        return str(int(qty))
    whole = int(qty)
    frac = qty - whole
    for num, denom in ((1, 4), (1, 3), (1, 2), (2, 3), (3, 4)):
        if abs(frac - num / denom) < 0.005:
            if whole:
                return f"{whole} {num}/{denom}"
            return f"{num}/{denom}"
    return f"{qty:.2f}".rstrip("0").rstrip(".")


def _unit_key(unit: str | None) -> str | None:
    if unit is None:
        return None
    cleaned = unit.strip().lower().rstrip(".")
    if not cleaned:
        return None
    return _UNIT_CANONICAL.get(cleaned, cleaned)


def _is_volume_unit(unit: str | None) -> bool:
    if unit is None:
        return False
    canonical = _unit_key(unit)
    return canonical in {"tsp", "tbsp", "cup", "ml", "l", "pinch", "dash"}


def _is_weight_unit_strip_at_storage(unit: str | None) -> bool:
    if unit is None:
        return False
    canonical = _unit_key(unit)
    return canonical in _WEIGHT_UNITS_STRIP_AT_STORAGE


def _has_inline_oz_before_can(original: str) -> bool:
    return bool(_INLINE_OZ_CAN_RE.search(original))


def _is_count_unit(unit: str | None) -> bool:
    if unit is None:
        return False
    return unit.strip().lower().rstrip(".") in _COUNT_UNITS


def _default_unit_display(unit: str) -> tuple[str, str]:
    """Singular/plural for units missing from ``_UNIT_DISPLAY`` (never ``blockss``)."""
    if unit.endswith("s"):
        return unit, unit
    return unit, f"{unit}s"


def _display_unit(canonical: str, qty: float) -> str:
    singular, plural = _UNIT_DISPLAY.get(canonical, _default_unit_display(canonical))
    return plural if qty > 1 else singular


def _first_alternative(name: str) -> str:
    if " or " not in name.lower():
        return name.strip()
    if re.search(r"\bor\b.*\b(?:stock|broth)\b", name, re.IGNORECASE):
        return name.strip()
    parts = [part.strip() for part in _OR_ALTERNATIVE_RE.split(name.strip()) if part.strip()]
    if not parts:
        return name.strip()
    for part in parts:
        if _match_preserved_product(part):
            return part
    if len(parts) == 2:
        first_words, second_words = parts[0].split(), parts[1].split()
        if first_words and all(word.lower() in _DESCRIPTOR_WORDS for word in first_words):
            return parts[1]
        if (
            len(second_words) >= 2
            and second_words[-1].lower() not in parts[0].lower()
            and len(first_words) <= 2
        ):
            return name.strip()
    return max(parts, key=lambda part: len(part.split()))


def _strip_more_modifiers(text: str) -> str:
    cleaned = _MORE_MODIFIERS_RE.sub("", text).strip()
    return _TRAILING_CLAUSE_RE.sub("", cleaned).strip(" ,")


def _format_or_option_list(options: list[str]) -> str:
    cleaned = [part.strip() for part in options if part.strip()]
    if not cleaned:
        return ""
    if len(cleaned) == 1:
        return cleaned[0]
    if len(cleaned) == 2:
        return f"{cleaned[0]} or {cleaned[1]}"
    return ", ".join(cleaned[:-1]) + f" or {cleaned[-1]}"


def _expand_such_as_herb_options(tail: str) -> list[str]:
    options: list[str] = []
    for raw_segment in tail.split(","):
        segment = raw_segment.strip()
        if not segment:
            continue
        for raw_part in re.split(r"\s+or\s+", segment, flags=re.IGNORECASE):
            option = raw_part.strip()
            if option:
                options.append(option)
    return options


def _herb_name_from_such_as(source_line: str, name: str) -> str:
    if "herb" not in name.lower():
        return name
    match = _SUCH_AS_HERBS_RE.search(source_line)
    if not match:
        return name
    tail = _strip_more_modifiers(match.group(1))
    options = _expand_such_as_herb_options(tail)
    if options:
        return f"fresh herbs ({_format_or_option_list(options)})"
    return name


def _prefer_stock_over_water(name: str) -> str:
    lowered = name.lower()
    if re.search(r"\b(?:stock|broth)\s+or\s+water\b", lowered):
        return re.sub(r"\s+or\s+water\b", "", name, flags=re.IGNORECASE).strip()
    if re.search(r"\bwater\s+or\s+(?:\w+\s+)?(?:stock|broth)\b", lowered):
        match = re.search(r"(?:\w+\s+)?(?:stock|broth)", name, re.IGNORECASE)
        if match:
            return match.group(0).strip()
    return name


_TIED_WITH_TWINE_RE = re.compile(r"\s+tied with\b.*$", re.IGNORECASE)

_LEMON_AND_LIME_RE = re.compile(
    r"\blemon\b.*\blime\b|\blime\b.*\blemon\b",
    re.IGNORECASE,
)


def _stored_lemon_or_lime_choice(text: str) -> str | None:
    if not _LEMON_AND_LIME_RE.search(text):
        return None
    return "lemon or lime"


def _is_citrus_zest_or_juice_only_line(text: str) -> bool:
    stripped = text.strip()
    if not stripped:
        return False
    lowered = stripped.lower()
    if lowered in {"lemon juice", "lime juice"}:
        return True
    if re.match(r"^juice\s+of\s+", lowered):
        return True
    if re.search(r"\b(?:lemon|lime)\s+zest\b", lowered):
        return True
    if re.match(r"^(?:finely|freshly\s+grated\s+)?(?:lemon|lime)\s+zest\Z", lowered):
        return True
    return bool(_LEMON_LINE_RE.match(stripped) and re.search(r"\bjuice\b", lowered, re.IGNORECASE))


# Roots sold fresh *and* ground: ``fresh`` is what tells the shopper which one to buy, so it
# stays in the name (``fresh ginger``) instead of being stripped like a prep word.
_FRESH_KEPT_ROOTS = frozenset({"ginger", "turmeric"})
_FRESH_ROOT_CONTEXT_RE = re.compile(
    r"\bfresh(?:ly)?\s+(?:[a-z-]+\s+){0,2}?(ginger|turmeric)\b",
    re.IGNORECASE,
)


def _is_fresh_kept_root_name(name: str) -> bool:
    """True for ``fresh ginger`` / ``fresh turmeric`` (the name keeps ``fresh``)."""
    words = name.strip().lower().split()
    return len(words) == 2 and words[0] == "fresh" and words[1] in _FRESH_KEPT_ROOTS


def _keep_fresh_on_root(context: str, name: str) -> str:
    """``1 tbsp grated fresh ginger`` → ``fresh ginger`` when the parser dropped ``fresh``."""
    lowered = name.strip().lower()
    if lowered not in _FRESH_KEPT_ROOTS:
        return name
    match = _FRESH_ROOT_CONTEXT_RE.search(context)
    if match and match.group(1).lower() == lowered:
        return f"fresh {lowered}"
    return name


_PACKAGED_PRODUCT_RE = re.compile(
    r"\b(?:frozen|canned)(?:\s+(?!(?:thawed|defrosted|drained|rinsed)\b)[a-z]+(?:-[a-z]+)*)+",
)


def _match_preserved_product(name: str) -> str | None:
    lowered = name.lower()
    if re.search(r"\bor\b.*\b(?:stock|broth)\b", lowered):
        return None
    for product in sorted(_PRESERVED_PRODUCTS, key=len, reverse=True):
        if product in lowered:
            return product
    # ground meats (not ground pepper/spices)
    ground_match = re.search(r"\bground\s+([a-z]+)", lowered)
    if ground_match and "pepper" not in lowered and "salt" not in lowered:
        return f"ground {ground_match.group(1)}"
    # The whole product name: ``frozen shredded hash browns``, not ``frozen shredded hash``.
    packaged_match = _PACKAGED_PRODUCT_RE.search(lowered)
    if packaged_match:
        return " ".join(packaged_match.group(0).split())
    for form in ("diced", "crushed", "stewed", "fire-roasted", "whole peeled", "whole"):
        if re.search(rf"\b{re.escape(form)}\s+tomatoes?\b", lowered):
            if form == "whole peeled":
                return "whole peeled tomatoes"
            return f"{form} tomatoes"
    return None


def _is_garlic_name(name: str) -> bool:
    return name.strip().lower() == "garlic"


def _is_garlic_clove_unit(unit: str | None, name: str) -> bool:
    return _is_garlic_name(name) and _unit_key(unit or "") == "clove"


def garlic_clove_count_from_line(line: str) -> float | None:
    """Return the clove count from a raw garlic-clove ingredient line, if any."""
    text = _strip_parenthetical_notes(
        _strip_or_prefix(_strip_optional_prefix(_normalize_unicode(line.strip()))),
    )
    if not text:
        return None

    match = _GARLIC_CLOVE_LINE_RE.match(text)
    if match:
        return _parse_qty(match.group(1))

    parsed = _parse_with_library(text)
    if not parsed.name:
        return None
    name = _simplify_parsed_name(parsed.name[0].text)
    if not _is_garlic_name(name):
        return None
    selected = _select_amount(list(parsed.amount or []), text)
    if selected is None:
        return None
    unit = _unit_key(_amount_unit(selected))
    if unit != "clove":
        return None
    return _amount_quantity(selected)


def _prefer_plural_form(name: str) -> str:
    words = name.split()
    if not words:
        return name
    last = words[-1].lower()
    if last in _PLURALS:
        words[-1] = _PLURALS[last]
        return " ".join(words)
    if last == "garlic" and len(words) > 1 and words[0].lower() in {"clove", "cloves"}:
        return "garlic"
    return name


def _name_for_count(name: str, qty: float | None) -> str:
    """Use singular nouns when the stored quantity is exactly one."""
    if qty is not None and qty != 1:
        return _prefer_plural_form(name)
    words = name.split()
    if not words:
        return name
    last = words[-1].lower()
    if last in _INVERSE_PLURALS:
        words[-1] = _INVERSE_PLURALS[last]
        return " ".join(words)
    return name


_FLOUR_TYPE_RE = re.compile(
    r"\b(?:all[\s-]?purpose|bread|cake|pastry|self[\s-]?raising|self[\s-]?rising)\s+flour\b",
    re.IGNORECASE,
)


# The leaf is the product (``bay leaf``), unlike herb leaves (``basil leaves`` → ``basil``).
_LEAF_PRODUCT_RE = re.compile(
    r"^(?:(?:fresh|dried|dry|whole|extra-large|large|medium|small)\s+)*"
    r"((?:[a-z]+\s+)?(?:bay|curry|kaffir\s+lime|makrut\s+lime|pandan|banana|grape|fenugreek))"
    r"\s+(?:leaf|leaves)$",
    re.IGNORECASE,
)


def _leaf_product_name(lowered: str) -> str | None:
    match = _LEAF_PRODUCT_RE.match(lowered)
    if not match:
        return None
    product = " ".join(match.group(1).split())
    return f"{product} leaf"


def _is_alternative_list_name(name: str) -> bool:
    return bool(re.search(r",\s*\S.+?\s+or\s+\S", name, re.IGNORECASE))


def _keeps_or_alternative_phrasing(name: str) -> bool:
    return bool(re.search(r"\s+or\s+", name, re.IGNORECASE)) and not re.search(
        r"\bor\b.*\b(?:stock|broth)\b",
        name,
        re.IGNORECASE,
    )


def _simplify_parsed_name(name: str) -> str:
    stripped = name.strip()
    keep_or_options = _is_alternative_list_name(stripped) or _keeps_or_alternative_phrasing(
        stripped,
    )
    if keep_or_options:
        cleaned = strip_parenthetical_groups(stripped)
        cleaned = _strip_more_modifiers(cleaned)
        cleaned = _TRAILING_MORE_RE.sub("", cleaned).strip(" ,")
        if cleaned.lower().startswith("fresh ") and not re.search(
            r"\bfresh\s+or\s+",
            cleaned,
            re.IGNORECASE,
        ):
            cleaned = cleaned[6:].strip()
        return _prefer_stock_over_water(cleaned)
    cleaned = _first_alternative(stripped)
    cleaned = strip_parenthetical_groups(cleaned)
    cleaned = _TRAILING_CLAUSE_RE.sub("", cleaned).strip()
    cleaned = _TRAILING_MORE_RE.sub("", cleaned).strip(" ,")
    preserved = _match_preserved_product(cleaned)
    if preserved:
        return preserved
    if _FLOUR_TYPE_RE.search(cleaned):
        return "flour"
    lowered = cleaned.lower()
    if lowered in {"lemon", "lemons", "lemon wedges", "lemon juice"}:
        return "lemons"
    if lowered in {"lime", "limes", "lime wedges", "lime juice"}:
        return "limes"
    leaf_product = _leaf_product_name(lowered)
    if leaf_product:
        return leaf_product
    if lowered.endswith(" leaves"):
        return lowered.replace(" leaves", "")
    if lowered.startswith("freshly ground "):
        cleaned = cleaned[15:].strip()
    elif lowered.startswith("ground ") and "pepper" in lowered:
        cleaned = cleaned[7:].strip()
    elif lowered.startswith("fresh ") and not _is_fresh_kept_root_name(lowered):
        cleaned = cleaned[6:].strip()
    cleaned = _LEADING_CLEAR_SPRINKLE_RE.sub("", cleaned)
    cleaned = _LEADING_COLD_RE.sub("", cleaned)
    words = cleaned.split()
    while words and words[0].lower() in _DESCRIPTOR_WORDS:
        words.pop(0)
    while words and words[0].lower() in {"or", "and"}:
        words.pop(0)
    cleaned = " ".join(words)
    cleaned = _strip_more_modifiers(cleaned)
    return _prefer_plural_form(cleaned)


def _flatten_amounts(amounts: list[IngredientAmount]) -> list[IngredientAmount]:
    """Expand composite amounts (e.g. ``1 tsp plus 1/4 cup``) into flat parts."""
    flattened: list[IngredientAmount] = []
    for amount in amounts:
        nested = getattr(amount, "amounts", None)
        if nested:
            flattened.extend(nested)
        else:
            flattened.append(amount)
    return flattened


def _amount_unit(amount: IngredientAmount) -> str:
    return str(getattr(amount, "unit", None) or "").strip()


def _amount_quantity(amount: IngredientAmount) -> float | None:
    if getattr(amount, "RANGE", False):
        low = _fraction_to_float(amount.quantity)
        high = _fraction_to_float(amount.quantity_max)
        if low is None and high is None:
            return None
        if low is None:
            return high
        if high is None:
            return low
        return max(low, high)
    return _fraction_to_float(amount.quantity)


_APPLE_NAME_RE = re.compile(r"\bapples?\b", re.IGNORECASE)


def _shopping_count_from_parenthetical_volume(
    name: str,
    amounts: list[IngredientAmount],
    original: str,
) -> tuple[float, str] | None:
    """Use cup amounts from ``(about N cups)`` as a piece count for whole apples."""
    if not _APPLE_NAME_RE.search(name):
        return None
    if "(" not in original:
        return None
    paren_text = " ".join(re.findall(r"\([^)]*\)", original)).lower()
    best_qty: float | None = None
    for amount in _flatten_amounts(amounts):
        unit = _amount_unit(amount)
        if not _is_volume_unit(unit):
            continue
        text = str(getattr(amount, "text", "") or "").lower()
        if text and text not in paren_text:
            continue
        qty = _amount_quantity(amount)
        if qty is None or qty <= 0:
            continue
        if best_qty is None or qty > best_qty:
            best_qty = qty
    if best_qty is None:
        cup_match = re.search(
            r"\(\s*(?:about\s+)?((?:\d+\s+)?\d+/\d+|\d+(?:\.\d+)?)\s+cups?\b",
            original,
            re.IGNORECASE,
        )
        if cup_match:
            best_qty = _parse_qty(cup_match.group(1).strip())
    if best_qty is None:
        return None
    display = _name_for_count(_prefer_plural_form(name), best_qty)
    return best_qty, display


def format_storage_from_name_and_amount(name: str, amount: str | None) -> str:
    """Rebuild a Notion storage line from parsed name and amount parts."""
    if not name:
        return ""
    if amount is None:
        return name
    stripped = amount.strip()
    if re.fullmatch(r"(?:\d+\s+)?\d+/\d+|\d+(?:\.\d+)?", stripped):
        qty = _parse_qty(stripped)
        return f"{_format_qty(qty)} {_name_for_count(name, qty)}".strip()
    return f"{stripped} {name}".strip()


def _amounts_from_original_context(
    amounts: list[IngredientAmount],
    original: str,
) -> list[IngredientAmount]:
    """Drop amounts that only appear inside parenthetical weight notes."""
    amounts = _flatten_amounts(amounts)
    if "(" not in original:
        return amounts
    paren_chunks = re.findall(r"\([^)]*\)", original)
    paren_text = " ".join(paren_chunks).lower()
    filtered: list[IngredientAmount] = []
    for amount in amounts:
        text = str(getattr(amount, "text", "") or "").lower()
        if text and text in paren_text and _is_count_unit(_amount_unit(amount)) is False:
            unit = _amount_unit(amount).lower()
            if unit in {
                "pound",
                "pounds",
                "lb",
                "lbs",
                "ounce",
                "ounces",
                "oz",
                "gram",
                "grams",
                "g",
            }:
                continue
        filtered.append(amount)
    return filtered or amounts


def _include_size_in_name(parsed: ParsedIngredient, name: str) -> str:
    if parsed.size is None:
        return name
    if len(parsed.amount or []) > 1:
        return name
    if name.lower() in {"egg", "eggs"}:
        return _prefer_plural_form(name)
    size = parsed.size.text.strip().rstrip(",")
    if not size or re.search(r"\bor\b", size, re.IGNORECASE):
        return name
    if size.lower() in name.lower():
        return name
    return f"{size} {name}".strip()


def _strip_size_descriptors(name: str) -> str:
    words = name.split()
    while words and words[0].lower().rstrip(",") in _SIZE_WORDS:
        words.pop(0)
    return " ".join(words) if words else name


def _format_with_descriptor_unit(qty: float, unit: str, name: str) -> str:
    canonical = _unit_key(unit)
    if canonical is None:
        return f"{_format_qty(qty)} {name}".strip()
    display = _display_unit(canonical, qty)
    if canonical == "head" and _is_garlic_name(name):
        return f"{_format_qty(qty)} head garlic"
    if canonical in {"can", "pkg", "jar", "box", "bag"}:
        return f"{_format_qty(qty)} {display} {name}".strip()
    if display in name.lower().split():
        return f"{_format_qty(qty)} {name}".strip()
    return f"{_format_qty(qty)} {name} {display}".strip()


def _container_amount_beside_package_size(
    amounts: list[IngredientAmount],
) -> IngredientAmount | None:
    """Pick ``2 cans`` over the ``15 ounces`` in ``2 15-ounce cans beans``.

    Without parentheses the parser sees two amounts and the larger number (the
    package size) would otherwise win, dropping the can count.
    """
    containers = [
        amount
        for amount in amounts
        if _is_count_unit(_amount_unit(amount))
        and not _is_weight_unit_strip_at_storage(_amount_unit(amount))
        and _unit_key(_amount_unit(amount)) != "lb"
    ]
    package_sizes = [
        amount for amount in amounts if _is_weight_unit_strip_at_storage(_amount_unit(amount))
    ]
    if not containers or len(containers) + len(package_sizes) != len(amounts):
        return None
    return max(containers, key=lambda amount: _amount_quantity(amount) or 0.0)


def _select_amount(amounts: list[IngredientAmount], original: str = "") -> IngredientAmount | None:
    if not amounts:
        return None

    amounts = _amounts_from_original_context(amounts, original)

    container_with_package_size = _container_amount_beside_package_size(amounts)
    if container_with_package_size is not None:
        return container_with_package_size

    if len(amounts) > 1:
        comparable = [amount for amount in amounts if _amount_quantity(amount) is not None]
        if comparable:
            return max(comparable, key=lambda amount: _amount_quantity(amount) or 0.0)

    bare_counts = [amount for amount in amounts if not _amount_unit(amount)]
    if bare_counts:
        return max(bare_counts, key=lambda amount: _amount_quantity(amount) or 0.0)

    count_amounts = [amount for amount in amounts if _is_count_unit(_amount_unit(amount))]
    if count_amounts:
        weight_amounts = [
            amount for amount in amounts if _is_weight_unit_strip_at_storage(_amount_unit(amount))
        ]
        if weight_amounts:
            return max(count_amounts, key=lambda amount: _amount_quantity(amount) or 0.0)
        return max(count_amounts, key=lambda amount: _amount_quantity(amount) or 0.0)

    non_volume = [
        amount
        for amount in amounts
        if not _is_volume_unit(_amount_unit(amount)) and _amount_unit(amount)
    ]
    if non_volume:
        return max(non_volume, key=lambda amount: _amount_quantity(amount) or 0.0)

    return amounts[0]


def _append_unit_to_name(name: str, unit: str, qty: float) -> str:
    canonical = _unit_key(unit)
    if canonical is None:
        return name
    if canonical == "clove" and "garlic" in name.lower():
        return name
    display = _display_unit(canonical, qty)
    if name.lower().endswith(f" {display}"):
        return name
    if display in name.lower().split():
        return name
    return f"{name} {display}"


def _split_size_from_unit(unit: str) -> tuple[str | None, str]:
    parts = unit.strip().split()
    if len(parts) >= 2 and parts[0].lower() in _SIZE_WORDS:
        return parts[0], " ".join(parts[1:])
    return None, unit


def _format_amount_text(amount: IngredientAmount) -> str | None:
    qty = _amount_quantity(amount)
    if qty is None or qty <= 0:
        return None
    unit = _amount_unit(amount)
    if not unit:
        return _format_qty(qty)
    _size, unit_part = _split_size_from_unit(unit)
    canonical = _unit_key(unit_part)
    if canonical is None:
        return f"{_format_qty(qty)} {unit_part}"
    display = _display_unit(canonical, qty)
    return f"{_format_qty(qty)} {display}"


def _citrus_plural_from_text(text: str, parsed_name: str = "") -> str | None:
    stripped = text.strip()
    if _LEMON_LINE_RE.match(stripped) or re.match(r"^zest\b", stripped, re.IGNORECASE):
        match = _CITRUS_NOUN_IN_TEXT_RE.search(stripped)
        if match:
            word = match.group(0).lower()
            return "limes" if word.startswith("lime") else "lemons"
    lowered_name = parsed_name.lower()
    if lowered_name in {"lime", "limes", "lime wedges", "lemon", "lemons", "lemon wedges"}:
        return "limes" if "lime" in lowered_name else "lemons"
    if re.match(
        r"^(?:\d+\s+)?(?:\d+/\d+|\d+(?:\.\d+)?)\s+(?:lemons?|limes?)\b",
        stripped,
        re.IGNORECASE,
    ):
        match = _CITRUS_NOUN_IN_TEXT_RE.search(stripped)
        if match:
            word = match.group(0).lower()
            return "limes" if word.startswith("lime") else "lemons"
    return None


def _citrus_quantity_from_parsed(parsed: ParsedIngredient, original: str) -> float | None:
    text = _normalize_unicode(original.strip().lower())
    if _LEMON_LINE_RE.match(text):
        if parsed.amount:
            qty = _amount_quantity(parsed.amount[0])
            if qty is not None:
                return qty
        if "half" in text:
            return 0.5
    if parsed.name and parsed.amount:
        fruit = parsed.name[0].text.lower()
        if fruit in {"lemon", "lemons", "lime", "limes"}:
            return _amount_quantity(parsed.amount[0])
    return None


def _is_citrus_zest_ingredient(original: str, name: str = "") -> bool:
    stripped = original.strip()
    if _LEMON_LINE_RE.match(stripped) and re.search(r"\bzest\b", stripped, re.IGNORECASE):
        return True
    if re.search(r"\b(?:lemon|lime)\s+zest\b", stripped, re.IGNORECASE):
        return True
    return bool(name and re.search(r"\b(?:lemon|lime)\s+zest\b", name, re.IGNORECASE))


def _citrus_zest_quantity(original: str, parsed: ParsedIngredient) -> float:
    from_match = _FROM_CITRUS_RE.search(original)
    if from_match:
        value = from_match.group(1).lower().strip()
        if value in {"half", "a half"}:
            return 0.5
        return _parse_qty(value)
    qty = _citrus_quantity_from_parsed(parsed, original)
    if qty is not None:
        return qty
    return 1.0


def _format_citrus_zest_storage(qty: float, fruit_plural: str) -> str:
    if qty != 1:
        return f"zest {_format_qty(qty)} {fruit_plural}"
    return f"zest {fruit_plural}"


def format_citrus_grocery_amount(amount: str) -> str:
    """Render a citrus amount for the grocery list (whole fruit counts)."""
    if amount.startswith("zest:"):
        qty_str = amount[5:].strip() or "1"
        return _format_qty(_parse_qty(qty_str))
    qty_str, _ = _split_amount_str(amount)
    qty = _parse_qty(qty_str)
    if qty < 1:
        return "1"
    return _format_qty(qty)


def _canonicalize_grocery_name(name: str) -> str:
    lowered = name.lower().strip()
    if lowered in {"celery stalk", "celery stalks"}:
        return "celery"
    if re.match(r"^(?:\d+\s+)?(?:small|large|medium\s+)?celery\s+stalks?\Z", lowered):
        return "celery"
    return name


def _is_celery_stalk_unit(unit: str, name: str) -> bool:
    return "celery" in name.lower() and bool(re.search(r"stalks?", unit.lower()))


def _should_preserve_raw_line(line: str) -> bool:
    stripped = _strip_more_modifiers(line.strip())
    return bool(
        _SUBSTITUTION_PAREN_RE.search(stripped) or stripped.startswith(("[x]", "▢", "•", "*")),
    )


def _strip_trailing_prep_commas(text: str) -> str:
    changed = True
    while changed:
        changed = False
        updated = _PREP_TRAILING_RE.sub("", text).strip(" ,")
        if updated != text:
            text = updated
            changed = True
    return text


_DESCRIPTOR_WORDS = frozenset(
    {"curly", "tuscan", "loosely", "firmly", "ripe", "coarsely", "packed"},
)

_LEADING_CLEAR_SPRINKLE_RE = re.compile(
    r"^clear\s+(?=(?:coarse|sanding|sparkling|decorating)\b)",
    re.IGNORECASE,
)

_LEADING_COLD_RE = re.compile(r"^cold\s+(?!foam\b|brew\b|cuts?\b|press)", re.IGNORECASE)

_SIZE_WORDS = frozenset(
    {"large", "medium", "small", "extra-large", "extra", "jumbo", "baby", "thin", "thick"},
)

_DESCRIPTOR_COUNT_UNITS = frozenset(
    {"stalk", "stalks", "clove", "cloves", "can", "cans", "head", "heads", "bunch", "bunches"},
)


def _purchased_shredded_product(source_line: str, parsed_name: str) -> str | None:
    """Bagged ``shredded carrots`` etc. — not prep to strip at storage time."""
    if "," in source_line:
        return None
    match = re.search(
        r"\bshredded\s+([a-z]+(?:\s+[a-z]+)?)\b",
        source_line,
        re.IGNORECASE,
    )
    if not match:
        return None
    product = match.group(1).strip().lower()
    simplified = parsed_name.strip().lower()
    if simplified == product or product.endswith(f" {simplified}") or simplified in product:
        return _prefer_plural_form(f"shredded {match.group(1).strip()}".lower())
    return None


# The prep word is part of the product for these (``sliced almonds``, deli ``sliced cheese``,
# ``sliced cheddar``, ``crumbled feta``), unlike home prep on produce
# (``thinly sliced scallions``) which is stripped.
_PRODUCT_FORM_PATTERN = (
    r"(?:sliced\s+(?:[a-z]+\s+)?(?:cheese|almonds?|cheddar|provolone|swiss|havarti|muenster)"
    r"|crumbled\s+(?:[a-z]+\s+){0,2}(?:feta|cheese))"
)
_PRODUCT_FORM_LINE_RE = re.compile(rf"^{_PRODUCT_FORM_PATTERN}\Z", re.IGNORECASE)
_PRODUCT_FORM_RE = re.compile(rf"\b({_PRODUCT_FORM_PATTERN})\b", re.IGNORECASE)


def _product_form_from_comma_prep(source_line: str, parsed_name: str) -> str | None:
    """NYT often writes ``feta, crumbled`` — still store as ``crumbled feta``."""
    head = source_line.split("(")[0]
    if re.search(r",\s*crumbled\b", head, re.IGNORECASE):
        lowered = parsed_name.strip().lower()
        if "feta" in lowered and "cheese" in lowered:
            return "crumbled feta cheese"
        if "feta" in lowered:
            return "crumbled feta"
        if "cheese" in lowered:
            return "crumbled cheese"
    sliced = re.search(r",\s*(sliced\s+(?:cheese|almonds?))\b", head, re.IGNORECASE)
    if sliced:
        product = " ".join(sliced.group(1).lower().split())
        if parsed_name.strip().lower() in product or "cheese" in parsed_name.lower():
            return product
    return None


def _purchased_product_form(source_line: str, parsed_name: str) -> str | None:
    """Keep the prep word for products sold that way; ``mozzarella, thinly sliced`` is prep."""
    from_comma = _product_form_from_comma_prep(source_line, parsed_name)
    if from_comma:
        return from_comma
    if "," in source_line:
        return None
    match = _PRODUCT_FORM_RE.search(source_line)
    if not match:
        return None
    product = " ".join(match.group(1).lower().split())
    if parsed_name.strip().lower() in product:
        return product
    return None


def _normalize_legacy_stored_garlic_line(text: str) -> str | None:
    match = _STORED_CLOVE_GARLIC_RE.match(text.strip())
    if match:
        qty = _parse_qty(match.group(1).strip())
        return f"{_format_qty(qty)} {_display_unit('clove', qty)} garlic"
    bare = re.match(
        r"^((?:\d+\s+)?\d+/\d+|\d+(?:\.\d+)?)\s+garlic\Z",
        text.strip(),
        re.IGNORECASE,
    )
    if bare:
        qty = _parse_qty(bare.group(1).strip())
        return f"{_format_qty(qty)} {_display_unit('clove', qty)} garlic"
    return None


def _restore_preserved_product_split_by_parser(context: str, name: str) -> str:
    """Undo parser splits like ``Crushed`` (prep) + ``red pepper`` (name)."""
    lowered_context = context.lower()
    lowered_name = name.lower()
    for product in sorted(_PRESERVED_PRODUCTS, key=len, reverse=True):
        if product in lowered_context and lowered_name != product and lowered_name in product:
            return product
    return name


def _build_storage_line(
    parsed: ParsedIngredient,
    original: str,
    *,
    source_line: str | None = None,
) -> str:
    if not parsed.name:
        return _strip_trailing_prep_commas(original.strip())

    raw_context = source_line or original
    context = _strip_more_modifiers(raw_context)
    lemon_or_lime = _stored_lemon_or_lime_choice(raw_context) or _stored_lemon_or_lime_choice(
        original,
    )
    if lemon_or_lime:
        return lemon_or_lime
    name = _simplify_parsed_name(parsed.name[0].text)
    name = _restore_preserved_product_split_by_parser(context, name)
    purchased_shredded = _purchased_shredded_product(context, name)
    if purchased_shredded:
        name = purchased_shredded
    purchased_product_form = _purchased_product_form(context, name)
    if purchased_product_form:
        name = purchased_product_form
    name = _herb_name_from_such_as(raw_context, name)
    name = _keep_fresh_on_root(raw_context, name)
    name = _include_size_in_name(parsed, name)
    amounts = list(parsed.amount or [])
    selected = _select_amount(amounts, original)

    citrus_plural = _citrus_plural_from_text(context, name)
    if _is_citrus_zest_ingredient(context, name):
        return ""

    if selected is None and not amounts:
        bare = original.strip().lower()
        if bare in {"lemon", "lemons"}:
            return "lemon"
        if bare in {"lime", "limes"}:
            return "lime"

    if _LEMON_LINE_RE.match(original.strip()) or citrus_plural or name in {"lemons", "limes"}:
        if re.search(r"\bzest\b", context, re.IGNORECASE) or re.search(
            r"\bjuice\b",
            context,
            re.IGNORECASE,
        ):
            return ""
        fruit = citrus_plural or (name if name in {"lemons", "limes"} else "lemons")
        citrus_qty = _citrus_quantity_from_parsed(parsed, original)
        if citrus_qty is not None:
            return f"{_format_qty(citrus_qty)} {_name_for_count(fruit, citrus_qty)}"
        if selected is not None:
            qty = _amount_quantity(selected)
            if qty is not None:
                return f"{_format_qty(qty)} {_name_for_count(fruit, qty)}"
        if re.search(r"\b(?:lime|lemon)\s+wedges?\b", context, re.IGNORECASE):
            return "1 lime" if "lime" in fruit.lower() else "1 lemon"
        return _name_for_count(fruit, 1.0)

    if selected is None:
        bare_fruit = name.lower()
        if bare_fruit in {"avocado", "avocados", "lime", "limes", "lemon", "lemons"}:
            return f"1 {_name_for_count(bare_fruit, 1.0)}"
        return _prefer_plural_form(name)

    unit = _amount_unit(selected)
    _size, unit_part = _split_size_from_unit(unit)
    qty = _amount_quantity(selected)
    if qty is None:
        return _prefer_plural_form(name)

    if _is_celery_stalk_unit(unit_part, name):
        return f"{_format_qty(qty)} celery"

    if _is_volume_unit(unit_part):
        return _strip_more_modifiers(name)

    if _has_inline_oz_before_can(original):
        return _prefer_plural_form(name)

    unit_lower = unit_part.lower()
    if _is_weight_unit_strip_at_storage(unit_part):
        paren_count = _shopping_count_from_parenthetical_volume(name, amounts, raw_context)
        if paren_count is not None:
            count_qty, display_name = paren_count
            return f"{_format_qty(count_qty)} {display_name}".strip()
        return _prefer_plural_form(name)

    if _is_garlic_clove_unit(unit_part, name):
        return f"{_format_qty(qty)} {_display_unit('clove', qty)} garlic"

    if _unit_key(unit_part) == "sprig":
        herb = _TIED_WITH_TWINE_RE.sub("", name).strip()
        herb = re.sub(r"\bsprigs?\b", "", herb, flags=re.IGNORECASE).strip(" ,")
        if herb:
            sprig_word = _display_unit("sprig", qty)
            return f"{_format_qty(qty)} {herb} {sprig_word}".strip()

    if _is_spice_or_seasoning_name(name) and not unit_part.strip() and qty is not None and qty < 1:
        return _prefer_plural_form(name)

    if not unit_part.strip() and _is_boxed_dried_fruit_name(name):
        return _prefer_plural_form(name)

    if unit_lower in _DESCRIPTOR_COUNT_UNITS or unit_lower in {"stalk", "stalks"}:
        if "celery" in name.lower():
            return f"{_format_qty(qty)} celery".strip()
        return _format_with_descriptor_unit(qty, unit_part, name)

    amount_text = _format_amount_text(selected)
    display_name = _name_for_count(name, qty)
    if amount_text is None:
        return f"{_format_qty(qty)} {display_name}".strip()
    return f"{amount_text} {display_name}".strip()


def _parse_with_library(line: str) -> ParsedIngredient:
    ensure_nltk_data()
    return parse_ingredient(line, string_units=True, separate_names=False)


# ``1 inch ginger`` is a prep size, not a shopping amount.
_LEADING_INCH_RE = re.compile(
    r"^(?:\d+\s+\d+/\d+|\d+/\d+|\d+(?:\.\d+)?)\s*-?\s*inch(?:es)?\s+"
    r"(?:(?:piece|pieces|knob|knobs)\s+(?:of\s+)?)?",
    re.IGNORECASE,
)


def _format_ingredient_body_for_storage(line: str) -> str:
    """The storage line for *line* without its leading ``(Optional)``."""
    if is_junk_ingredient(line):
        return ""
    text = _strip_leading_to_prefix(
        _strip_or_prefix(_strip_optional_prefix(_normalize_unicode_for_storage(line.strip()))),
    )
    text = _strip_more_modifiers(text)
    if not text:
        return ""
    legacy_garlic = _normalize_legacy_stored_garlic_line(text)
    if legacy_garlic:
        return legacy_garlic
    if _is_citrus_zest_or_juice_only_line(text):
        return ""
    if _should_preserve_raw_line(line):
        return _strip_trailing_prep_commas(_normalize_unicode_for_storage(line.strip()))
    parse_text = _LEADING_INCH_RE.sub("", _strip_parenthetical_notes(text)).strip()
    if not parse_text:
        return ""
    parsed = _parse_with_library(parse_text)
    raw_source = _strip_leading_to_prefix(
        _strip_or_prefix(_strip_optional_prefix(_normalize_unicode_for_storage(line.strip()))),
    )
    return _build_storage_line(parsed, parse_text, source_line=raw_source)


def format_ingredient_for_storage(line: str) -> str:
    """Parse a raw ingredient line into a cleaned ``{qty} {name}`` string for Notion.

    A leading ``(Optional)`` stays in the stored line.
    """
    stored = _format_ingredient_body_for_storage(line)
    prefix = optional_prefix(line)
    if stored and prefix.startswith("(") and not optional_prefix(stored):
        return f"{prefix} {stored}"
    return stored


def minimal_clean_for_storage(line: str) -> str:
    """Deprecated: use :func:`format_ingredient_for_storage` (full parser) instead."""
    return format_ingredient_for_storage(line)


def name_from_stored_line(line: str) -> str:
    """Return the item name embedded in a Notion storage line (``{qty} {name}``)."""
    name, _ = parse_stored_ingredient(line)
    return name


def ingredient_name(line: str) -> str:
    """Alias for :func:`name_from_stored_line` (storage pipeline only).

    For grocery-list keys and display names, use
    :func:`src.grocery_manager.ingredients.normalize.normalize_ingredient`.
    """
    return name_from_stored_line(line)


def _strip_parenthetical_notes(text: str) -> str:
    return strip_parenthetical_groups(text)


def _parse_stored_rest(qty_str: str, rest: str) -> tuple[str, str | None]:
    words = rest.split()
    if not words:
        return "", qty_str

    first = words[0].lower().rstrip(".,")
    if _is_volume_unit(first):
        name = " ".join(words[1:])
        return _prefer_plural_form(_strip_size_descriptors(_simplify_parsed_name(name))), None
    if rest.strip().lower() == "garlic":
        return "garlic", qty_str or None
    if _is_count_unit(first) or _unit_key(first) in {"lb", "oz", "g", "kg"}:
        unit = words[0]
        name = " ".join(words[1:])
        canonical = _unit_key(unit)
        if not name and canonical == "clove":
            return "cloves", qty_str
        name = _prefer_plural_form(_strip_size_descriptors(_simplify_parsed_name(name)))
        return name, f"{qty_str} {unit}"

    rest_words = rest.split()
    # ``2 scallions bunch`` → count applies to the bunch unit, not multiple bunches.
    # Keep ``1 kale bunch`` / ``1 broccolini bunch`` storage shapes unchanged.
    if (
        qty_str
        and len(rest_words) >= 2
        and rest_words[-1].lower() in {"bunch", "bunches"}
        and any(word.lower().rstrip(".,) ") in _BUNCH_TAIL_COUNT_ROOTS for word in rest_words[:-1])
    ):
        base = " ".join(rest_words[:-1])
        name = _prefer_plural_form(_strip_size_descriptors(_simplify_parsed_name(base)))
        name = _canonicalize_grocery_name(name)
        if _is_boxed_dried_fruit_name(name):
            return name, None
        return name, qty_str

    name = _prefer_plural_form(_strip_size_descriptors(_simplify_parsed_name(rest)))
    if len(rest.split()) >= 2 and rest.split()[-1].lower() in {
        "stalks",
        "stalk",
        "cloves",
        "clove",
        "cans",
        "can",
    }:
        words = rest.split()
        unit_word = words[-1]
        base = " ".join(words[:-1])
        name = _prefer_plural_form(
            _strip_size_descriptors(_simplify_parsed_name(f"{base} {unit_word}")),
        )
    name = _canonicalize_grocery_name(name)
    if _is_boxed_dried_fruit_name(name):
        return name, None
    return name, qty_str


# ``2 scallions bunch`` / ``4 carrots bunch``: count is pieces from one bunch, not bags.
_BUNCH_TAIL_COUNT_ROOTS = frozenset({"scallion", "scallions", "carrot", "carrots", "celery"})


_ZEST_CITRUS_RE = re.compile(
    r"^zest(?:\s+((?:\d+\s+)?\d+/\d+|\d+(?:\.\d+)?))?\s+(?:lemons?|limes?)\Z",
    re.IGNORECASE,
)

_HEAD_GARLIC_RE = re.compile(
    r"^((?:\d+\s+)?\d+/\d+|\d+(?:\.\d+)?)\s+head(?:s)?\s+garlic\Z",
    re.IGNORECASE,
)

_STORED_CLOVE_GARLIC_RE = re.compile(
    r"^clove:((?:\d+\s+)?\d+/\d+|\d+(?:\.\d+)?)\s+garlic\Z",
    re.IGNORECASE,
)

_STORED_ZEST_CITRUS_RE = re.compile(
    r"^zest:((?:\d+\s+)?\d+/\d+|\d+(?:\.\d+)?)\s+(?:lemons?|limes?)\Z",
    re.IGNORECASE,
)

_GARLIC_HEAD_LEGACY_RE = re.compile(
    r"^((?:\d+\s+)?\d+/\d+|\d+(?:\.\d+)?)\s+garlic\s+heads?\Z",
    re.IGNORECASE,
)

_GARLIC_CLOVE_HEAD_THRESHOLD = 10


def format_lemon_zest_grocery_line(amount: str) -> str:
    """Turn ``zest:N`` internal encoding into a full grocery list line."""
    qty_str = amount[5:].strip() if amount.startswith("zest:") else amount.strip()
    if not qty_str:
        qty_str = "1"
    qty = _parse_qty(qty_str)
    noun = "lemon" if qty == 1 else "lemons"
    return f"zest of {_format_qty(qty)} {noun}"


def format_garlic_grocery_amount(amount: str) -> str:
    """Turn internal garlic encodings (``clove:``, ``head:``) into list-facing text."""
    if amount.startswith("clove:"):
        qty = _parse_qty(amount[6:])
        unit = _display_unit("clove", qty)
        return f"{_format_qty(qty)} {unit}"
    if amount.startswith("head:"):
        qty = _parse_qty(amount[5:])
        unit = _display_unit("head", qty)
        return f"{_format_qty(qty)} {unit}"
    return amount


def format_stored_line_for_display(line: str) -> str:
    """Render a Notion line for the review UI: as written, with storage codes spelled out."""
    text = _normalize_unicode(line.strip())
    if not text:
        return line
    name, amount = parse_stored_ingredient(text)
    if not name:
        return line
    if amount is None:
        return line
    if amount.startswith(("clove:", "head:")) and name.lower() == "garlic":
        return f"{format_garlic_grocery_amount(amount)} {name}"
    if amount.startswith("zest:") and name.lower() == "lemons":
        return format_lemon_zest_grocery_line(amount)
    if amount.startswith(("clove:", "head:", "zest:")):
        return line
    return line


_GARLIC_CLOVE_LINE_RE = re.compile(
    r"^((?:\d+\s+)?\d+/\d+|\d+(?:\.\d+)?)\s+"
    r"(?:(?:cloves?|clove)\s+(?:of\s+)?garlic|garlic\s+cloves?)\b",
    re.IGNORECASE,
)


def parse_stored_ingredient(line: str) -> tuple[str, str | None]:
    """Parse a cleaned ingredient line into ``(name, amount | None)``."""
    text = _strip_optional_prefix(_normalize_unicode(line.strip()))
    if not text:
        return "", None

    if text.lower() in {"lemon juice", "lime juice"}:
        fruit = "limes" if text.lower().startswith("lime") else "lemons"
        return fruit, "1"

    zest_match = _ZEST_CITRUS_RE.match(text)
    if zest_match:
        qty = zest_match.group(1).strip() if zest_match.group(1) else "1"
        fruit = _citrus_plural_from_text(text) or "lemons"
        return fruit, f"zest:{qty}"

    head_garlic_match = _HEAD_GARLIC_RE.match(text) or _GARLIC_HEAD_LEGACY_RE.match(text)
    if head_garlic_match:
        return "garlic", f"head:{head_garlic_match.group(1).strip()}"

    stored_clove_match = _STORED_CLOVE_GARLIC_RE.match(text)
    if stored_clove_match:
        return "garlic", f"clove:{stored_clove_match.group(1).strip()}"

    stored_zest_match = _STORED_ZEST_CITRUS_RE.match(text)
    if stored_zest_match:
        fruit = _citrus_plural_from_text(text) or "lemons"
        return fruit, f"zest:{stored_zest_match.group(1).strip()}"

    if text.lower() == "garlic":
        return "garlic", None

    if _CITRUS_ZEST_LEGACY_RE.match(text) or re.match(
        r"^(?:finely|freshly\s+grated\s+)?(?:lemon|lime)\s+zest\Z",
        text,
        re.IGNORECASE,
    ):
        fruit = _citrus_plural_from_text(text) or "lemons"
        return fruit, "zest:1"

    match = _LEADING_QTY_RE.match(text)
    if match:
        qty_str = match.group(1).strip()
        rest = strip_parenthetical_groups(text[match.end() :].strip()).strip()
        if rest:
            return _parse_stored_rest(qty_str, rest)

    if looks_like_stored_ingredient_line(text):
        name = _prefer_plural_form(_strip_size_descriptors(_simplify_parsed_name(text)))
        return _canonicalize_grocery_name(name), None

    parsed = _parse_with_library(text)
    name = _simplify_parsed_name(parsed.name[0].text) if parsed.name else text
    selected = _select_amount(list(parsed.amount or []), text)
    if selected is None or _is_volume_unit(_amount_unit(selected)):
        return _prefer_plural_form(name), None

    amount_text = _format_amount_text(selected)
    if amount_text is None:
        return _prefer_plural_form(name), None

    unit = _amount_unit(selected)
    qty = _amount_quantity(selected)
    if qty is not None and _is_garlic_clove_unit(unit, name):
        return "garlic", f"clove:{_format_qty(qty)}"
    if qty is not None and unit.lower() in _DESCRIPTOR_COUNT_UNITS:
        name = _append_unit_to_name(name, unit, qty)
        return _prefer_plural_form(name), _format_qty(qty)

    return _prefer_plural_form(name), amount_text


def _is_volume_measure_prefix(text: str) -> bool:
    match = _LEADING_QTY_RE.match(text)
    if not match:
        return False
    rest = text[match.end() :].strip()
    unit_match = re.match(r"^([a-zA-Z]+)", rest)
    if not unit_match:
        return False
    return _is_volume_unit(unit_match.group(1))


def looks_like_stored_ingredient_line(text: str) -> bool:
    stripped = text.strip()
    if re.match(r"^optional:", stripped, re.IGNORECASE):
        return False
    if re.match(r"^or\s+", stripped, re.IGNORECASE):
        return False
    if re.search(r"\d\s+or\s+\d", stripped):
        return False
    if re.search(r"\d(?:\s+\w+)+\s+or\s+\d", stripped):
        return False
    if re.search(r"\d+\s+to\s+\d+", stripped):
        return False
    if re.match(r"^\d+\s+\d+\s+", stripped):
        return False
    if _CITRUS_ZEST_LEGACY_RE.match(stripped):
        return False
    if re.search(
        r"\b(?:packed|coarsely|finely|roughly|thinly)\s+(?:chopped|sliced|diced|minced)\b",
        stripped,
        re.IGNORECASE,
    ):
        return False
    if re.match(
        r"^(?:chopped|freshly ground|fresh|sliced|diced|minced|grated|"
        r"peeled|beaten|smashed|packed)\b",
        stripped,
        re.IGNORECASE,
    ) and not _PRODUCT_FORM_LINE_RE.match(stripped):
        return False
    if _LEMON_LINE_RE.search(stripped):
        return False
    if re.search(
        r",\s*(?:"
        r"minced|diced|chopped|grated|peeled|sliced|crumbled|cut|smashed|drained|rinsed|beaten|"
        r"(?:\d+(?:/\d+)?\s+)?cut\s+into|fine\s+stems|left\s+intact"
        r")\b",
        stripped,
        re.IGNORECASE,
    ):
        return False
    if re.search(r",.+\bor\b", stripped, re.IGNORECASE):
        return False
    if _TO_TASTE_RE.search(stripped):
        return False
    match = _LEADING_QTY_RE.match(stripped)
    if match:
        rest_words = stripped[match.end() :].strip().split()
        if rest_words and _is_volume_unit(rest_words[0]):
            return False
    return not ("(" in stripped and ")" in stripped)


def should_show_amount(amount: str | None, raw_line: str) -> bool:
    """Return whether a parsed amount should appear on the grocery list."""
    if amount is None:
        return False
    # Package sizes like ``(15-ounce)`` must not hide the can/block count.
    return _HIDE_AMOUNT_UNITS_RE.search(mask_parenthetical_groups(raw_line)) is None


def _aggregate_citrus_amounts(amounts: list[str]) -> str:
    """Sum lemon/lime needs: each zest line uses ``zest:N``; other lines count ≥1 fruit."""
    total = 0.0
    for amount in amounts:
        if amount.startswith("zest:"):
            total += _parse_qty(amount[5:] or "1")
            continue
        qty_str, _ = _split_amount_str(amount)
        qty = _parse_qty(qty_str)
        total += qty if qty >= 1 else 1.0
    return str(math.ceil(total))


def _aggregate_garlic_amounts(amounts: list[str | None]) -> str | None:
    """Combine garlic needs: sum explicit heads, convert cloves to implied heads."""
    head_total = 0.0
    clove_total = 0.0
    has_bare_garlic = False

    for amount in amounts:
        if amount is None:
            has_bare_garlic = True
            continue
        if amount.startswith("head:"):
            head_total += _parse_qty(amount[5:])
            continue
        if amount.startswith("clove:"):
            clove_total += _parse_qty(amount[6:])
            continue
        clove_unit_match = re.match(
            r"^(?:(\d+\s+)?\d+/\d+|\d+(?:\.\d+)?)\s+cloves?\Z",
            amount.strip(),
            re.IGNORECASE,
        )
        if clove_unit_match:
            qty_part = amount.strip().rsplit(maxsplit=1)[0]
            clove_total += _parse_qty(qty_part)
            continue
        try:
            clove_total += _parse_qty(amount)
        except (ValueError, ZeroDivisionError):
            has_bare_garlic = True

    clove_heads = 2.0 if clove_total > _GARLIC_CLOVE_HEAD_THRESHOLD else 0.0

    total_heads = max(head_total, clove_heads)
    if total_heads > 0:
        return _format_qty(total_heads)
    if clove_total > 0:
        clove_lines = sum(
            1
            for amount in amounts
            if amount
            and (
                amount.startswith("clove:")
                or re.match(
                    r"^(?:(\d+\s+)?\d+/\d+|\d+(?:\.\d+)?)(?:\s+cloves?)?\Z",
                    amount.strip(),
                    re.IGNORECASE,
                )
            )
        )
        if clove_lines > 1:
            return None
        return format_garlic_grocery_amount(f"clove:{_format_qty(clove_total)}")
    if has_bare_garlic:
        return None
    return None


def aggregate_amounts(amounts: list[str | None], *, name: str | None = None) -> str | None:
    """Aggregate amount strings by summing matched units."""
    non_none = [amount for amount in amounts if amount is not None]
    if not non_none and not amounts:
        return None
    if name and name.lower() == "garlic":
        return _aggregate_garlic_amounts(amounts)
    citrus = name.lower() if name else None
    if citrus in {"lemons", "limes"}:
        if not non_none:
            return None
        if len(non_none) == 1:
            return format_citrus_grocery_amount(non_none[0])
        return _aggregate_citrus_amounts(non_none)
    if not non_none:
        return None
    if len(non_none) == 1:
        return non_none[0]

    if any(amount.startswith("zest:") for amount in non_none):
        return _aggregate_citrus_amounts(non_none)

    parsed = [_split_amount_str(amount) for amount in non_none]
    canon_units = {_canonical_unit(unit) for _, unit in parsed}

    if len(canon_units) != 1:
        return non_none[0]

    canonical = next(iter(canon_units))
    try:
        total = sum(_parse_qty(qty_str) for qty_str, _ in parsed)
    except (ValueError, ZeroDivisionError):
        return non_none[0]

    qty_formatted = _format_qty(total)
    if canonical is None:
        return str(math.ceil(total))

    orig_unit = parsed[0][1]
    singular, plural = _UNIT_DISPLAY.get(canonical, _default_unit_display(orig_unit))
    display_unit = plural if total > 1 else singular
    return f"{qty_formatted} {display_unit}"


def _split_amount_str(amount: str) -> tuple[str, str | None]:
    match = _AMOUNT_STR_RE.match(amount.strip())
    if match is None:
        return (amount, None)
    qty_str = match.group(1).strip()
    unit_part = match.group(2).strip() if match.group(2) else None
    return (qty_str, unit_part or None)


def _canonical_unit(unit: str | None) -> str | None:
    if unit is None:
        return None
    return _UNIT_CANONICAL.get(unit.lower(), unit.lower())
