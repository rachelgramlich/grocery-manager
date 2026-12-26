"""Forgiving recipe search for Browse: names first, then the rest of the recipe."""

from __future__ import annotations

import difflib
import math
import re
import unicodedata
from dataclasses import dataclass
from typing import TYPE_CHECKING, Final

if TYPE_CHECKING:
    from src.grocery_manager.integrations.notion import Recipe

# iPhones type curly apostrophes; Notion names hold a mix of curly and straight ones.
_APOSTROPHES: Final = re.compile("['`\u00b4\u2018\u2019\u02bc\u2032]")
_NON_WORD: Final = re.compile(r"[^a-z0-9]+")
_FILLER_WORDS: Final = frozenset({"a", "an", "and", "for", "of", "or", "recipe", "the", "with"})
_TYPO_MIN_LENGTH: Final = 4
_TYPO_SIMILARITY: Final = 0.8
_MAX_CLOSEST: Final = 8


@dataclass(frozen=True)
class RecipeSearchResult:
    """Matches, best first. ``closest_only`` means no recipe had every searched word."""

    recipes: list[Recipe]
    closest_only: bool = False


def search_words(text: str) -> list[str]:
    """Lowercase words without accents, apostrophes or punctuation (Laura\u2019s -> lauras)."""
    decomposed = unicodedata.normalize("NFKD", _APOSTROPHES.sub("", text))
    plain = "".join(char for char in decomposed if not unicodedata.combining(char))
    return _NON_WORD.sub(" ", plain.casefold()).split()


def _query_words(query: str) -> list[str]:
    words = list(dict.fromkeys(search_words(query)))
    return [word for word in words if word not in _FILLER_WORDS] or words


def _singular(word: str) -> str:
    return word[:-1] if len(word) > 3 and word.endswith("s") else word


def _in_name(word: str, name_words: list[str]) -> bool:
    stem = _singular(word)
    return any(stem in name_word for name_word in name_words)


def _is_typo_of_name(word: str, name_words: list[str]) -> bool:
    if len(word) < _TYPO_MIN_LENGTH:
        return False
    return any(
        difflib.SequenceMatcher(None, word, name_word).ratio() >= _TYPO_SIMILARITY
        for name_word in name_words
        if abs(len(name_word) - len(word)) <= 2
    )


def _detail_words(recipe: Recipe) -> set[str]:
    """Words from ingredients, instructions and tags (every text or tag property)."""
    parts = [recipe.ingredients or ""]
    for value in recipe.properties.values():
        if isinstance(value, str) and not value.startswith(("http://", "https://")):
            parts.append(value)
        elif isinstance(value, list):
            parts.extend(str(item) for item in value)
    return set(search_words(" ".join(parts)))


def search_recipes(recipes: list[Recipe], query: str) -> RecipeSearchResult:
    """Recipes for ``query``, trying the strictest match first.

    1. Every word is in the name (any order, partial words are fine).
    2. The same, allowing a small typo per word.
    3. Every word is in the name, ingredients, instructions or tags.
    4. Otherwise the closest names, where rarer words (a person's name) count for more.
    """
    words = _query_words(query)
    if not words:
        return RecipeSearchResult([] if query.strip() else recipes)
    named = [(recipe, search_words(recipe.name or "")) for recipe in recipes]

    exact = [
        (recipe, name) for recipe, name in named if all(_in_name(word, name) for word in words)
    ]
    if exact:
        return RecipeSearchResult(_whole_words_first(exact, words))

    def name_hit(word: str, name: list[str]) -> bool:
        return _in_name(word, name) or _is_typo_of_name(word, name)

    name_hits = [
        (recipe, {word for word in words if name_hit(word, name)}) for recipe, name in named
    ]
    with_typos = [recipe for recipe, hits in name_hits if len(hits) == len(words)]
    if with_typos:
        return RecipeSearchResult(with_typos)

    everywhere: list[tuple[int, Recipe]] = []
    for recipe, hits in name_hits:
        details = _detail_words(recipe)
        if all(
            word in hits or any(detail.startswith(_singular(word)) for detail in details)
            for word in words
        ):
            everywhere.append((len(hits), recipe))
    if everywhere:
        everywhere.sort(key=lambda item: -item[0])
        return RecipeSearchResult([recipe for _, recipe in everywhere])

    return RecipeSearchResult(_closest_names(name_hits), closest_only=True)


def _whole_words_first(matches: list[tuple[Recipe, list[str]]], words: list[str]) -> list[Recipe]:
    """Names with a word starting like the search come before mid-word matches (egg, veggie)."""

    def mid_word_only(match: tuple[Recipe, list[str]]) -> int:
        _, name = match
        return sum(
            not any(name_word.startswith(_singular(word)) for name_word in name) for word in words
        )

    return [recipe for recipe, _ in sorted(matches, key=mid_word_only)]


def _closest_names(name_hits: list[tuple[Recipe, set[str]]]) -> list[Recipe]:
    counts: dict[str, int] = {}
    for _, hits in name_hits:
        for word in hits:
            counts[word] = counts.get(word, 0) + 1
    scored = [
        (sum(math.log(1 + len(name_hits) / counts[word]) for word in hits), recipe)
        for recipe, hits in name_hits
        if hits
    ]
    scored.sort(key=lambda item: -item[0])
    return [recipe for _, recipe in scored[:_MAX_CLOSEST]]
