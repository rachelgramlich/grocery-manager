"""Steps read from a recipe's link for recipes that have none saved."""

from __future__ import annotations

import json
from types import SimpleNamespace

import pytest

from src.grocery_manager.integrations.nyt_cooking import NytAuthError, NYTCookingClient
from src.grocery_manager.recipes import recipe_instructions
from src.grocery_manager.recipes.recipe_instructions import (
    fetch_instructions,
    instructions_from_html,
)
from src.grocery_manager.recipes.scraper import ScrapeError


def _page(instructions: object) -> str:
    recipe = {"@type": ["Recipe"], "name": "Soup", "recipeInstructions": instructions}
    data = json.dumps({"@graph": [{"@type": "WebPage"}, recipe]})
    return f'<script type="application/ld+json">{data}</script>'


@pytest.mark.parametrize(
    ("instructions", "expected"),
    [
        (
            [
                {"@type": "HowToStep", "text": "Heat &amp; stir."},
                {"@type": "HowToStep", "text": "Serve."},
            ],
            ["Heat & stir.", "Serve."],
        ),
        (["Heat.", "Serve."], ["Heat.", "Serve."]),
        ("<p>Heat <b>oil</b>.</p><p>Serve.</p>", ["Heat oil.", "Serve."]),
        (
            [
                {
                    "@type": "HowToSection",
                    "name": "Sauce",
                    "itemListElement": [{"@type": "HowToStep", "text": "Whisk."}],
                }
            ],
            ["Sauce:", "Whisk."],
        ),
        (None, []),
    ],
)
def test_instructions_from_html(instructions: object, expected: list[str]) -> None:
    assert instructions_from_html(_page(instructions)) == expected


def test_page_without_usable_data_has_no_steps() -> None:
    assert instructions_from_html('<script type="application/ld+json">{bad</script>') == []


def test_fetch_reads_other_sites(monkeypatch: pytest.MonkeyPatch) -> None:
    response = SimpleNamespace(content=_page(["Heat.", "Serve."]), raise_for_status=lambda: None)
    monkeypatch.setattr(recipe_instructions.requests, "get", lambda *_a, **_k: response)
    assert fetch_instructions("https://example.com/soup") == "Heat.\nServe."


def test_fetch_reads_nyt_with_the_signed_in_session(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(
        NYTCookingClient, "get_recipe_page", lambda _self, _url: _page(["Heat."]).encode()
    )
    assert fetch_instructions("https://cooking.nytimes.com/recipes/1-soup") == "Heat."


def test_fetch_failures_are_scrape_errors(monkeypatch: pytest.MonkeyPatch) -> None:
    def _reject(_self: object, _url: str) -> bytes:
        raise NytAuthError("expired")

    monkeypatch.setattr(NYTCookingClient, "get_recipe_page", _reject)
    for url in ("https://cooking.nytimes.com/recipes/1-soup", "https://www.tiktok.com/t/x"):
        with pytest.raises(ScrapeError):
            fetch_instructions(url)
