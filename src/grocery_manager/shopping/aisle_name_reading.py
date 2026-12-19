"""Read a grocery list line into the names used for store-aisle lookup.

Everything here is deterministic text cleanup: no network, no model calls.
:func:`aisle_lookup_candidates` returns names from most to least faithful to the
line; :func:`~src.grocery_manager.shopping.store_aisles.classify_aisle` tries them
in order and keeps the first that lands in a real aisle. Nothing here changes
what the shopper sees on the list; it only affects which aisle an item sorts into.
"""

from __future__ import annotations

__all__ = [
    "aisle_fix_key",
    "aisle_lookup_candidates",
    "clean_lookup_text",
    "closest_known_word",
    "fold_text",
    "without_noise_words",
]

import re
import unicodedata
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from collections.abc import Iterable

_QUOTE_TRANSLATION = str.maketrans(
    {"\u2018": "'", "\u2019": "'", "\u201c": '"', "\u201d": '"', "\u2013": "-", "\u2014": "-"},
)

# Shorthand Rachel and recipe sites use; expanded before lookup.
_ABBREVIATIONS = {
    "choc": "chocolate",
    "bfast": "breakfast",
    "brkfst": "breakfast",
    "pb": "peanut butter",
    "oj": "orange juice",
    "evoo": "extra-virgin olive oil",
    "tp": "toilet paper",
}

_PARENTHETICAL_RE = re.compile(r"\([^)]*\)?")
# Counts and sizes typed into the name: ``lemons x4``, ``12pk``, ``5lb bag``, ``93%``.
_INLINE_QUANTITY_RE = re.compile(
    r"(?:^|(?<=\s))(?:x\s?\d+|\d+\s?x|\d+(?:\.\d+)?\s?(?:pk|pack|ct|count|lbs?|oz|gal|qt|%))(?=\s|$)"
    r"|(?<=\d)%",
)
_SPOKEN_AND_RE = re.compile(r"\s(?:n|&|'n'|'n)\s")
_NON_WORD_RE = re.compile(r"[^\w\s'&-]+")
_SPACES_RE = re.compile(r"\s+")

# Notes left in a line that say nothing about what the item is.
_NOTE_RES = tuple(
    re.compile(pattern)
    for pattern in (
        r"\bat least\b.*$",
        r"\bsome kind of\b",
        r"\bof some kind\b",
        r"\bof (?:your )?choice\b",
        r"\bin a bag\b",
        r"\bindividual servings?\b",
        r"\bto taste\b",
        r"\boptional\b",
        r"\bif (?:needed|desired|you like|available)\b.*$",
        r"\bstore[- ]bought\b",
        r"\bhomemade\b",
        r"\bsee notes?\b.*$",
        r"\bas (?:needed|required)\b.*$",
        r"\bor (?:a )?combination\b.*$",
        r"\bor (?:a )?mix\b.*$",
        r"^maybe\b",
        r"\s+for\s+\S.*$",
    )
)
_DANGLING_JOINER_RE = re.compile(r"(?:^|\s)(?:or|and|and/or|plus|with)\s*$")
_ALTERNATIVE_SPLIT_RE = re.compile(r",|/|\+|\band/or\b|\bor\b|\band\b")

# Package, count and portion words: ``1 kale bunch`` is kale, ``2 blocks feta`` is feta.
_CONTAINER_WORDS = frozenset(
    {
        "bag",
        "bags",
        "ball",
        "balls",
        "block",
        "blocks",
        "blockss",
        "bottle",
        "bottles",
        "box",
        "boxes",
        "bulb",
        "bulbs",
        "bunch",
        "bunches",
        "can",
        "cans",
        "carton",
        "cartons",
        "clove",
        "cloves",
        "container",
        "containers",
        "cube",
        "cubes",
        "dash",
        "dozen",
        "ear",
        "ears",
        "earss",
        "floret",
        "florets",
        "handful",
        "handfuls",
        "head",
        "heads",
        "jar",
        "jars",
        "knob",
        "knobs",
        "leaf",
        "leaves",
        "loaf",
        "loaves",
        "log",
        "logs",
        "pack",
        "packs",
        "package",
        "packages",
        "packet",
        "packets",
        "piece",
        "pieces",
        "pinch",
        "pint",
        "pints",
        "pkg",
        "pkgs",
        "portion",
        "portions",
        "quart",
        "quarts",
        "sheet",
        "sheets",
        "slice",
        "slices",
        "sprig",
        "sprigs",
        "stalk",
        "stalks",
        "stem",
        "stems",
        "stick",
        "sticks",
        "strip",
        "strips",
        "tub",
        "tubs",
        "wedge",
        "wedges",
        "crumbles",
        "shreds",
        "caps",
        "crowns",
        "half",
        "halves",
        "kernel",
        "kernels",
        "tabs",
        "refill",
        "refills",
        "blend",
        "whites",
        "greens",
        "tops",
    },
)
# Size, freshness and other describing words that never decide the aisle.
_FILLER_WORDS = frozenset(
    {
        "a",
        "an",
        "the",
        "of",
        "from",
        "some",
        "few",
        "more",
        "any",
        "other",
        "another",
        "big",
        "large",
        "small",
        "medium",
        "mini",
        "jumbo",
        "extra",
        "generous",
        "heaping",
        "fresh",
        "ripe",
        "firm-ripe",
        "raw",
        "good",
        "good-quality",
        "quality",
        "organic",
        "natural",
        "pure",
        "plain",
        "whole",
        "mixed",
        "assorted",
        "multicolor",
        "multicolored",
        "colored",
        "heirloom",
        "local",
        "baby",
        "cold",
        "warm",
        "very",
        "thing",
        "things",
        "stuff",
        "type",
        "kind",
        "sort",
        "bite-size",
        "bite-sized",
        "boneless",
        "skinless",
        "bone-in",
        "skin-on",
        "lean",
        "thick",
        "thin",
        "thinly",
        "cut",
        "chopped",
        "sliced",
        "diced",
        "minced",
        "grated",
        "shredded",
        "torn",
        "trimmed",
        "peeled",
        "cooked",
        "precooked",
        "pre-cooked",
        "leftover",
        "entire",
        "fat",
        "tender",
        "mild",
        "sweet",
        "fine",
        "coarse",
        "coarsely",
        "roughly",
        "white",
        "green",
        "red",
        "yellow",
        "orange",
        "purple",
        "gold",
        "golden",
        "black",
        "brown",
        "dark",
        "light",
        "unsalted",
        "salted",
        "low-sodium",
        "reduced-sodium",
        "full-fat",
        "low-fat",
        "nonfat",
        "fat-free",
        "unsweetened",
        "sweetened",
    },
)
_UNIT_WORDS = frozenset(
    {
        "cup",
        "cups",
        "lb",
        "lbs",
        "pound",
        "pounds",
        "oz",
        "ounce",
        "ounces",
        "tb",
        "tbsp",
        "tbsps",
        "tablespoon",
        "tablespoons",
        "tsp",
        "tsps",
        "teaspoon",
        "teaspoons",
        "g",
        "gram",
        "grams",
        "kg",
        "ml",
        "l",
        "liter",
        "liters",
        "qt",
        "gallon",
        "gallons",
        "inch",
        "inches",
    },
)
_NUMBER_RE = re.compile(r"^[\d./-]+\+?$")


def fold_text(text: str) -> str:
    """Lowercase, straighten quotes, and drop accents (``Gruyère`` → ``gruyere``)."""
    text = text.translate(_QUOTE_TRANSLATION).lower()
    decomposed = unicodedata.normalize("NFKD", text)
    return "".join(char for char in decomposed if not unicodedata.combining(char))


def _expand_abbreviations(text: str) -> str:
    words = text.split()
    return " ".join(_ABBREVIATIONS.get(word, word) for word in words)


def clean_lookup_text(text: str) -> str:
    """Fold, drop parentheticals, notes and stray punctuation; keep word order."""
    text = fold_text(text)
    if ":" in text:
        head = text.split(":", 1)[0]
        if head.strip():
            text = head
    text = _PARENTHETICAL_RE.sub(" ", text)
    text = _INLINE_QUANTITY_RE.sub(" ", text)
    text = _SPOKEN_AND_RE.sub(" and ", text)
    for note_re in _NOTE_RES:
        text = note_re.sub(" ", text)
    text = _NON_WORD_RE.sub(lambda match: "," if "," in match.group(0) else " ", text)
    text = _SPACES_RE.sub(" ", text).strip(" ,-")
    previous = None
    while previous != text:
        previous = text
        text = _DANGLING_JOINER_RE.sub("", text).strip(" ,-")
    return _expand_abbreviations(text)


def without_noise_words(text: str) -> str:
    """Drop amounts, containers and describing words: ``1 large kale bunch`` → ``kale``."""
    words = [
        word
        for word in text.replace(",", " ").split()
        if word not in _CONTAINER_WORDS
        and word not in _FILLER_WORDS
        and word not in _UNIT_WORDS
        and not _NUMBER_RE.match(word)
    ]
    return " ".join(words)


def aisle_fix_key(text: str) -> str:
    """Key a saved aisle fix by the item, not the amount: ``2 bunches kale`` → ``kale``.

    Describing words stay (``red onion`` and ``onion`` are different fixes); amounts,
    package words and a plural ending do not, so ``1 lemons`` and ``lemon`` share a key.
    """
    words = [
        word
        for word in clean_lookup_text(text).replace(",", " ").split()
        if word not in _CONTAINER_WORDS and word not in _UNIT_WORDS and not _NUMBER_RE.match(word)
    ]
    if not words:
        return ""
    words[-1] = _singular(words[-1])
    return " ".join(words)


def _singular(word: str) -> str:
    if len(word) > 4 and word.endswith("ies"):
        return word[:-3] + "y"
    if len(word) > 3 and word.endswith(("oes", "ches", "shes", "xes")):
        return word[:-2]
    if len(word) > 3 and word.endswith("s") and not word.endswith(("ss", "us")):
        return word[:-1]
    return word


def _alternatives(text: str) -> list[str]:
    """Each side of ``X or Y`` / ``X, Y`` lists, cleaned: ``basil or cilantro`` → both."""
    parts = [without_noise_words(part) for part in _ALTERNATIVE_SPLIT_RE.split(text)]
    return [part for part in parts if part]


def closest_known_word(word: str, vocabulary: frozenset[str]) -> str | None:
    """Fix a one-letter typo (``parmesean`` → ``parmesan``) when exactly one word fits.

    Only words of 5+ letters that are not already known are considered, and only a
    single insert, delete, substitute or swap of neighbours is allowed.
    """
    if len(word) < 5 or word in vocabulary:
        return None
    matches = {known for known in _one_edit_variants(word) if known in vocabulary}
    if len(matches) == 1:
        return next(iter(matches))
    return None


def _one_edit_variants(word: str) -> set[str]:
    letters = "abcdefghijklmnopqrstuvwxyz"
    splits = [(word[:index], word[index:]) for index in range(len(word) + 1)]
    deletes = {left + right[1:] for left, right in splits if right}
    swaps = {left + right[1] + right[0] + right[2:] for left, right in splits if len(right) > 1}
    replaces = {left + char + right[1:] for left, right in splits if right for char in letters}
    inserts = {left + char + right for left, right in splits for char in letters}
    return deletes | swaps | replaces | inserts


def _typo_fixed(text: str, vocabulary: frozenset[str]) -> str:
    return " ".join(closest_known_word(word, vocabulary) or word for word in text.split())


def _without_leading_amount(text: str) -> str:
    """``2 -2.5 cups milk`` → ``milk``; keeps every other word as typed."""
    words = text.split()
    while words and (_NUMBER_RE.match(words[0]) or words[0] in _UNIT_WORDS):
        words.pop(0)
    if words and words[0] in ("can", "cans"):
        words[0] = "canned"
    return " ".join(words)


def _leading_word_runs(text: str) -> list[str]:
    """``red cabbage half`` → ``red cabbage``, ``red``: for notes typed after the item."""
    words = text.split()
    return [" ".join(words[:end]) for end in range(len(words) - 1, 0, -1)]


def aisle_lookup_candidates(
    base_name: str,
    raw_item: str,
    *,
    vocabulary: frozenset[str] = frozenset(),
) -> list[str]:
    """Names to try for aisle lookup, most faithful first.

    *base_name* is the amount-stripped name; *raw_item* the full list line. Order:
    the cleaned name, each ``or``/comma alternative (without container/size words),
    the whole name without those words, one-letter typo fixes of all of them, and
    finally the name with trailing words dropped (``almonds roasted`` → ``almonds``).
    """
    cleaned_base = clean_lookup_text(base_name)
    cleaned_raw = clean_lookup_text(raw_item)
    ordered: list[str] = []

    def add(names: Iterable[str]) -> None:
        for raw_name in names:
            name = raw_name.strip(" ,")
            if name and name not in ordered:
                ordered.append(name)

    # The line as typed (minus its amount) first: amount stripping can drop a deciding
    # word (``fresh pasta`` → ``pasta``). Then the amount-stripped name.
    add([_without_leading_amount(cleaned_raw.replace(",", " "))])
    add([cleaned_base.replace(",", " ")])
    add(_alternatives(cleaned_base))
    add([without_noise_words(cleaned_base), without_noise_words(cleaned_raw)])
    if vocabulary:
        add([_typo_fixed(name, vocabulary) for name in list(ordered)])
    add(_leading_word_runs(without_noise_words(cleaned_base)))
    return [_SPACES_RE.sub(" ", name) for name in ordered]
