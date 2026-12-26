"""Cooking steps for a recipe, read from the page it links to."""

from __future__ import annotations

import html
import json
import re
from typing import TYPE_CHECKING, Any
from urllib.parse import urlparse

import requests
from bs4 import BeautifulSoup

from src.grocery_manager.integrations.nyt_cooking import NYTCookingClient, NYTCookingError
from src.grocery_manager.recipes.scraper import USER_AGENT, ScrapeError

if TYPE_CHECKING:
    from collections.abc import Iterator

# Someone is waiting on an open recipe, so give up sooner than the bulk scrapers do.
_TIMEOUT_SECONDS = 10
_TAGS = re.compile(r"<[^>]+>")
_BREAKS = re.compile(r"<\s*(?:br\s*/?|/p|/li|/div)\s*>", re.IGNORECASE)
_STEP_TEXT_KEYS = ("text", "description", "name")
# Videos and posts carry no recipe markup.
_NO_STEPS_HOSTS = ("tiktok.com", "instagram.com", "youtube.com", "youtu.be")


def fetch_instructions(url: str) -> str:
    """The linked recipe's steps, one per line. Raises ``ScrapeError`` when there are none."""
    host = (urlparse(url).hostname or "").lower()
    if _is_host(host, *_NO_STEPS_HOSTS):
        raise ScrapeError("Videos and posts don't list their steps.")
    steps = _nyt_steps(url) if _is_host(host, "cooking.nytimes.com") else _page_steps(url)
    if not steps:
        raise ScrapeError("No steps found on the recipe page.")
    return "\n".join(steps)


def instructions_from_html(page: str | bytes) -> list[str]:
    """Steps from the schema.org recipe data that recipe sites embed in the page."""
    soup = BeautifulSoup(page, "html.parser")
    for script in soup.find_all("script", type="application/ld+json"):
        try:
            data = json.loads(script.string or script.get_text(), strict=False)
        except json.JSONDecodeError:
            continue
        for recipe in _recipes_in(data):
            steps = _steps_in(recipe.get("recipeInstructions"))
            if steps:
                return steps
    return []


def _is_host(host: str, *names: str) -> bool:
    return any(host == name or host.endswith(f".{name}") for name in names)


def _page_steps(url: str) -> list[str]:
    try:
        response = requests.get(url, headers={"User-Agent": USER_AGENT}, timeout=_TIMEOUT_SECONDS)
        response.raise_for_status()
    except requests.RequestException as exc:
        raise ScrapeError(f"Could not fetch recipe page: {exc}") from exc
    return instructions_from_html(response.content)


def _nyt_steps(url: str) -> list[str]:
    try:
        return instructions_from_html(NYTCookingClient().get_recipe_page(url))
    except NYTCookingError as exc:
        raise ScrapeError(str(exc)) from exc


def _recipes_in(data: Any) -> Iterator[dict[str, Any]]:
    if isinstance(data, list):
        for item in data:
            yield from _recipes_in(item)
    elif isinstance(data, dict):
        kind = data.get("@type", "")
        if "recipe" in [str(k).casefold() for k in (kind if isinstance(kind, list) else [kind])]:
            yield data
        for key in ("@graph", "mainEntity"):
            yield from _recipes_in(data.get(key))


def _steps_in(value: Any) -> list[str]:
    """Flatten text, ``HowToStep`` and ``HowToSection`` (its name becomes a heading line)."""
    if isinstance(value, str):
        text = html.unescape(_TAGS.sub("", _BREAKS.sub("\n", html.unescape(value))))
        return [line for raw in text.splitlines() if (line := " ".join(raw.split()))]
    if isinstance(value, list):
        return [step for item in value for step in _steps_in(item)]
    if not isinstance(value, dict):
        return []
    nested = _steps_in(value.get("itemListElement"))
    if nested and "section" in str(value.get("@type", "")).casefold():
        heading = _steps_in(value.get("name"))
        return [*(f"{line.rstrip(':')}:" for line in heading), *nested]
    for key in _STEP_TEXT_KEYS:
        if steps := _steps_in(value.get(key)):
            return steps
    return nested
