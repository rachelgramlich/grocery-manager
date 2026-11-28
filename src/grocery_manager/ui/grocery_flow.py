"""Streamlit session state and UI wiring for the weekly grocery plan flow."""

from __future__ import annotations

import hashlib
from typing import Any

from src.grocery_manager.config import load_config
from src.grocery_manager.integrations.notion import NotionRecipesDB, Recipe, recipe_lookup_key
from src.grocery_manager.shopping.recurring_weekly_items import apply_recurring_session_overrides
from src.grocery_manager.shopping.weekly_grocery_build import (
    GroceryPreBuildOptions,
    fetch_recipe_review_text,
    ingredient_overrides_from_review,
    persist_reviewed_ingredients_to_notion,
    persist_single_recipe_review_to_notion,
    sync_list_debug_log_adjustments,
)
from src.grocery_manager.shopping.weekly_grocery_build import (
    build_grocery_result_payload as _build_grocery_result_payload,
)
from src.grocery_manager.ui import notion_cache
from src.grocery_manager.ui.notion_cache import cached_pantry_names, cached_recurring_items

GROCERY_STASH_NOTION_GENERATION_KEY = "grocery_stash_notion_generation"

__all__ = [
    "GROCERY_STASH_NOTION_GENERATION_KEY",
    "GroceryPreBuildOptions",
    "build_grocery_result_payload",
    "bump_grocery_pre_extra_items_widget",
    "clear_grocery_session_overrides",
    "clear_recipe_review_widget_keys",
    "collect_recipe_review_overrides",
    "default_pre_build_grocery_options",
    "effective_recurring_items",
    "fetch_recipe_review_text",
    "grocery_pre_extra_items_widget_key",
    "ingredient_overrides_from_review",
    "persist_reviewed_ingredients_to_notion",
    "persist_single_recipe_review_to_notion",
    "recipe_review_has_unsaved_edits",
    "recipe_review_plan_fingerprint",
    "recipe_review_save_button_key",
    "recipe_review_widget_key",
    "session_pantry_extra",
    "session_recurring_additions",
    "session_recurring_removals",
    "stash_grocery_result",
    "stash_recipe_review",
    "sync_grocery_stash_notion_generation",
    "sync_list_debug_log_adjustments",
    "sync_recipe_review_overrides_to_session",
]


def grocery_pre_extra_items_widget_key(session_state: Any) -> str:
    epoch = int(session_state.get("grocery_pre_extra_items_epoch", 0))
    return f"grocery_pre_extra_items_{epoch}"


def bump_grocery_pre_extra_items_widget(session_state: Any) -> None:
    session_state["grocery_pre_extra_items_epoch"] = (
        int(session_state.get("grocery_pre_extra_items_epoch", 0)) + 1
    )


def session_pantry_extra(session_state: Any) -> set[str]:
    if "grocery_session_pantry" not in session_state:
        session_state["grocery_session_pantry"] = set()
    return session_state["grocery_session_pantry"]


def session_recurring_removals(session_state: Any) -> set[str]:
    if "grocery_session_recurring_removals" not in session_state:
        session_state["grocery_session_recurring_removals"] = set()
    return session_state["grocery_session_recurring_removals"]


def session_recurring_additions(session_state: Any) -> list[str]:
    if "grocery_session_recurring_additions" not in session_state:
        session_state["grocery_session_recurring_additions"] = []
    return session_state["grocery_session_recurring_additions"]


def clear_grocery_session_overrides(session_state: Any) -> None:
    session_state.pop("grocery_session_pantry", None)
    session_state.pop("grocery_session_recurring_removals", None)
    session_state.pop("grocery_session_recurring_additions", None)
    bump_grocery_pre_extra_items_widget(session_state)


def effective_recurring_items(session_state: Any, template: list[str]) -> list[str]:
    return apply_recurring_session_overrides(
        template,
        additions=session_recurring_additions(session_state),
        removals=session_recurring_removals(session_state),
    )


def default_pre_build_grocery_options(session_state: Any) -> GroceryPreBuildOptions:
    """Defaults matching section **2. Grocery list** before the user edits widgets."""
    template_recurring = cached_recurring_items()
    default_recurring = effective_recurring_items(session_state, template_recurring)
    extra_key = grocery_pre_extra_items_widget_key(session_state)
    extra_items_text = str(session_state.get(extra_key, "") or "")
    return GroceryPreBuildOptions(
        exclude_pantry=True,
        recurring_text="\n".join(default_recurring),
        default_recurring=list(default_recurring),
        extra_items_text=extra_items_text,
    )


def recipe_review_widget_key(recipe_name: str) -> str:
    digest = hashlib.sha256(recipe_name.strip().lower().encode()).hexdigest()[:16]
    return f"review_ing_{digest}"


def recipe_review_save_button_key(recipe_name: str) -> str:
    digest = hashlib.sha256(recipe_name.strip().lower().encode()).hexdigest()[:16]
    return f"review_save_{digest}"


def recipe_review_has_unsaved_edits(
    name: str,
    *,
    session_state: Any,
    baseline_review: dict[str, str],
) -> bool:
    widget_key = recipe_review_widget_key(name)
    current = str(session_state.get(widget_key, "") or "")
    baseline = baseline_review.get(name, "")
    return current.strip() != baseline.strip()


def clear_recipe_review_widget_keys(session_state: Any) -> None:
    for key in list(session_state.keys()):
        if str(key).startswith("review_ing_"):
            session_state.pop(key, None)


def recipe_review_plan_fingerprint(selected: list[str]) -> tuple[str, ...]:
    return tuple(name.strip().lower() for name in selected if name.strip())


def collect_recipe_review_overrides(session_state: Any, selected: list[str]) -> dict[str, str]:
    """Read per-recipe review text areas (lowercase recipe name → edited text)."""
    review: dict[str, str] = session_state.get("grocery_per_recipe_review") or {}
    overrides: dict[str, str] = {}
    for name in selected:
        widget_key = recipe_review_widget_key(name)
        text = session_state.get(widget_key, review.get(name, ""))
        overrides[recipe_lookup_key(name)] = str(text or "")
    return overrides


def sync_recipe_review_overrides_to_session(
    session_state: Any,
    selected: list[str],
) -> dict[str, str]:
    """Keep ``grocery_per_recipe_review`` aligned with widget state before building."""
    overrides = collect_recipe_review_overrides(session_state, selected)
    review = dict(session_state.get("grocery_per_recipe_review") or {})
    for name in selected:
        review[name] = overrides.get(recipe_lookup_key(name), review.get(name, ""))
    session_state["grocery_per_recipe_review"] = review
    return overrides


def _mark_grocery_stash_notion_generation(session_state: Any) -> None:
    session_state[GROCERY_STASH_NOTION_GENERATION_KEY] = notion_cache.notion_cache_generation()


def sync_grocery_stash_notion_generation(session_state: Any) -> None:
    """After a Notion write during grocery/review, keep stash aligned with cache generation."""
    _mark_grocery_stash_notion_generation(session_state)


def stash_recipe_review(
    session_state: Any,
    selected: list[str],
    recipes: list[Recipe],
    options: GroceryPreBuildOptions,
) -> None:
    clear_recipe_review_widget_keys(session_state)
    review = fetch_recipe_review_text(selected, recipes)
    _mark_grocery_stash_notion_generation(session_state)
    session_state["grocery_per_recipe_review"] = review
    session_state["grocery_review_recipes"] = recipes
    session_state["grocery_review_plan_fingerprint"] = recipe_review_plan_fingerprint(selected)
    session_state["grocery_review_baseline"] = dict(review)
    session_state["grocery_review_options"] = {
        "exclude_pantry": options.exclude_pantry,
        "recurring_text": options.recurring_text,
        "default_recurring": options.default_recurring,
        "extra_items_text": options.extra_items_text,
    }
    for name in selected:
        session_state[recipe_review_widget_key(name)] = review.get(name, "")


def build_grocery_result_payload(
    db: NotionRecipesDB,
    selected: list[str],
    *,
    exclude_pantry: bool,
    recurring_text: str,
    extra_items_text: str,
    pantry_extra: set[str],
    ingredient_overrides: dict[str, str] | None,
    recipes: list[Recipe] | None = None,
    pantry_names: set[str] | None = None,
) -> dict[str, Any]:
    resolved_pantry_names = pantry_names
    if resolved_pantry_names is None:
        clear_pantry = getattr(notion_cache._load_pantry_cached, "clear", None)
        if clear_pantry is not None:
            clear_pantry()
        resolved_pantry_names = cached_pantry_names(
            pantry_database_id=load_config().notion_pantry_database_id,
        )
    return _build_grocery_result_payload(
        db,
        selected,
        exclude_pantry=exclude_pantry,
        recurring_text=recurring_text,
        extra_items_text=extra_items_text,
        pantry_extra=pantry_extra,
        ingredient_overrides=ingredient_overrides,
        pantry_names=resolved_pantry_names,
        recipes=recipes,
    )


def stash_grocery_result(
    session_state: Any,
    db: NotionRecipesDB,
    selected: list[str],
    options: GroceryPreBuildOptions,
    *,
    recipes: list[Recipe],
    review: dict[str, str] | None = None,
) -> None:
    """Build final list as if the user confirmed review (defaults: formatted Notion lines)."""
    review_text = review if review is not None else fetch_recipe_review_text(selected, recipes)
    _mark_grocery_stash_notion_generation(session_state)
    session_state["grocery_result"] = build_grocery_result_payload(
        db,
        selected,
        exclude_pantry=options.exclude_pantry,
        recurring_text=options.recurring_text,
        extra_items_text=options.extra_items_text,
        pantry_extra=session_pantry_extra(session_state),
        ingredient_overrides=ingredient_overrides_from_review(review_text),
        recipes=recipes,
    )
