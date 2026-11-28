"""Shared helpers for ingredient pipeline integration tests."""

from __future__ import annotations

import re
from dataclasses import dataclass

from src.grocery_manager.ingredients.normalize import (
    aggregate_amounts,
    clean_ingredient_line_for_storage,
    should_show_amount,
)
from src.grocery_manager.shopping.grocery_list import format_grocery_item


@dataclass(frozen=True)
class ProcessedIngredientLine:
    raw: str
    stored: str
    name: str
    amount: str | None
    grocery_line: str
    grocery_amount: str | None


def process_ingredient_line(raw: str, *, nyt: bool = False) -> ProcessedIngredientLine:
    """Run one ingredient line through storage, parse, and grocery formatting."""
    stored = clean_ingredient_line_for_storage(raw)
    _ = nyt  # legacy fixture flag; storage always uses full format now
    from src.grocery_manager.ingredients.normalize import parse_notion_ingredient_for_grocery

    name, amount = parse_notion_ingredient_for_grocery(stored or raw)
    show_amount = should_show_amount(amount, stored or raw)
    keeps_amount = amount and not str(amount).startswith(("head:", "clove:", "zest:"))
    if name == "garlic":
        agg = aggregate_amounts([amount], name=name)
        if agg is not None and not re.search(r"\bcloves?\b", agg, re.IGNORECASE):
            grocery_amount = agg
        else:
            grocery_amount = None
    else:
        grocery_amount = amount if show_amount and keeps_amount else None
    grocery_line = format_grocery_item(name, grocery_amount)
    return ProcessedIngredientLine(
        raw=raw,
        stored=stored,
        name=name,
        amount=amount,
        grocery_line=grocery_line,
        grocery_amount=grocery_amount,
    )


def aggregate_pipeline_lines(lines: list[ProcessedIngredientLine]) -> str | None:
    """Aggregate parsed amounts across lines and format a grocery item."""
    amounts = [line.amount for line in lines if line.name]
    names = [line.name for line in lines if line.name]
    display_name = names[0] if names else ""
    agg = aggregate_amounts(amounts, name=display_name)
    return format_grocery_item(display_name, agg)
