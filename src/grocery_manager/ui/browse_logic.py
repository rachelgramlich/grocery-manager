"""Filter, sort, and grid HTML for Browse recipes."""

from __future__ import annotations

import hashlib
import html
import random
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import TYPE_CHECKING, Any, Final

from src.grocery_manager.planning.meal_planner import (
    MealPlanFilters,
    default_filters,
    filter_recipes,
)
from src.grocery_manager.recipes.recipe_images import recipe_has_cover_image
from src.grocery_manager.recipes.recipe_meal_plan_stats import (
    STATUS_DEPRECATED,
    STATUS_PAUSED,
    meal_plan_status,
    meal_plan_status_column_name,
    plan_selection_count,
    recipe_eligible_for_manual_pick,
    rejection_count_column_name,
    selection_count_column_name,
    suggestion_rejection_count,
)

if TYPE_CHECKING:
    from src.grocery_manager.integrations.notion import (
        ColumnInfo,
        DatabaseSchema,
        NotionRecipesDB,
        Recipe,
    )

BROWSE_PAGE_SIZE = 24
BROWSE_EMPTY_FILTER_HTML: Final[str] = (
    '<p class="gw-browse-empty">No recipes match these filters.</p>'
)


def recipe_displayable_image_url(recipe: Recipe) -> str | None:
    """HTTPS URL the browse grid can render, if any."""
    url = recipe.image_file_url
    if isinstance(url, str) and url.startswith(("http://", "https://")):
        return url.strip()
    return None


BROWSE_FILTER_KEY_PREFIX = "browse"
BROWSE_EMPTY_SEARCH_HTML: Final[str] = (
    '<p class="gw-browse-empty">No recipes match your search and filters.</p>'
)

_SESSION_APPLIED = "browse_applied_filters"
_SESSION_SORT_SEED = "browse_sort_seed"
_SESSION_VISIBLE_COUNT = "browse_visible_count"
_SESSION_ADD_CONFIRMATION = "browse_last_add_confirmation"
_SESSION_SEARCH_EPOCH = "browse_search_epoch"
_SESSION_OPEN_CARD = "browse_open_card_page_id"
_SESSION_FILTERS_EPOCH = "browse_filters_panel_epoch"
_SESSION_RESERVED_KEYS = frozenset(
    {
        _SESSION_APPLIED,
        _SESSION_SORT_SEED,
        _SESSION_VISIBLE_COUNT,
        _SESSION_ADD_CONFIRMATION,
        _SESSION_SEARCH_EPOCH,
        _SESSION_OPEN_CARD,
        _SESSION_FILTERS_EPOCH,
    },
)


@dataclass
class BrowseAppliedFilters:
    """Last-applied browse filters (meal-plan filters + browse-only has-image)."""

    meal_filters: MealPlanFilters
    has_image: bool = True
    include_paused: bool = False
    include_deprecated: bool = False


def default_browse_applied(schema_columns: dict[str, ColumnInfo]) -> BrowseAppliedFilters:
    return BrowseAppliedFilters(meal_filters=default_filters(schema_columns), has_image=True)


def empty_browse_applied() -> BrowseAppliedFilters:
    return BrowseAppliedFilters(meal_filters=MealPlanFilters(), has_image=False)


def applied_to_dict(state: BrowseAppliedFilters) -> dict[str, Any]:
    return {
        "values": dict(state.meal_filters.values),
        "ingredient_names": list(state.meal_filters.ingredient_names),
        "ingredient_mode": state.meal_filters.ingredient_mode,
        "has_image": state.has_image,
        "include_paused": state.include_paused,
        "include_deprecated": state.include_deprecated,
    }


def applied_from_dict(raw: dict[str, Any] | None) -> BrowseAppliedFilters | None:
    if not raw or not isinstance(raw, dict):
        return None
    values = raw.get("values")
    if not isinstance(values, dict):
        values = {}
    ingredient_names = raw.get("ingredient_names")
    if not isinstance(ingredient_names, list):
        ingredient_names = []
    ingredient_mode = raw.get("ingredient_mode")
    if ingredient_mode not in ("include", "exclude"):
        ingredient_mode = "include"
    has_image = raw.get("has_image")
    if not isinstance(has_image, bool):
        has_image = True
    include_paused = raw.get("include_paused")
    if not isinstance(include_paused, bool):
        include_paused = False
    include_deprecated = raw.get("include_deprecated")
    if not isinstance(include_deprecated, bool):
        include_deprecated = False
    return BrowseAppliedFilters(
        meal_filters=MealPlanFilters(
            values=values,
            ingredient_names=[str(n) for n in ingredient_names if n],
            ingredient_mode=str(ingredient_mode),
        ),
        has_image=has_image,
        include_paused=include_paused,
        include_deprecated=include_deprecated,
    )


def clear_browse_widget_session_state(session_state: Any) -> None:
    """Remove draft filter widget keys so Reset leaves empty controls."""
    to_delete = [
        key
        for key in list(session_state.keys())
        if isinstance(key, str)
        and key.startswith(BROWSE_FILTER_KEY_PREFIX)
        and key not in _SESSION_RESERVED_KEYS
    ]
    for key in to_delete:
        del session_state[key]
    # New widget key so the search box visibly empties (deleting state alone leaves stale text).
    session_state[_SESSION_SEARCH_EPOCH] = int(session_state.get(_SESSION_SEARCH_EPOCH, 0)) + 1


def browse_search_widget_key(session_state: Any, base_key: str) -> str:
    """Streamlit key for the search box; changes on Reset so the text clears."""
    return f"{base_key}_{int(session_state.get(_SESSION_SEARCH_EPOCH, 0))}"


def browse_filters_panel_key(session_state: Any) -> str:
    """Key for the collapsible Filters panel; a new key re-renders it collapsed."""
    return f"gw_browse_filters_panel_{int(session_state.get(_SESSION_FILTERS_EPOCH, 0))}"


def collapse_browse_filters_panel(session_state: Any) -> None:
    """Collapse the Filters panel on the next run (after Apply or Reset)."""
    session_state[_SESSION_FILTERS_EPOCH] = int(session_state.get(_SESSION_FILTERS_EPOCH, 0)) + 1


def browse_session_applied_key() -> str:
    return _SESSION_APPLIED


def browse_session_sort_seed_key() -> str:
    return _SESSION_SORT_SEED


def browse_session_visible_count_key() -> str:
    return _SESSION_VISIBLE_COUNT


def browse_session_add_confirmation_key() -> str:
    return _SESSION_ADD_CONFIRMATION


def browse_session_open_card_key() -> str:
    """Session key for the one card showing its back (actions), by Notion page id."""
    return _SESSION_OPEN_CARD


def browse_recipe_ingredient_lines(recipe: Recipe) -> list[str]:
    """Non-empty ingredient lines as stored in Notion (one ingredient per line)."""
    return [line.strip() for line in (recipe.ingredients or "").splitlines() if line.strip()]


def browse_recipe_link(recipe: Recipe) -> str | None:
    """Source URL for Open link, or None when the recipe has no http(s) link."""
    link = (recipe.link or "").strip()
    if link.lower().startswith(("http://", "https://")):
        return link
    return None


def browse_recipe_passes_status_filter(
    recipe: Recipe,
    *,
    applied: BrowseAppliedFilters,
    status_column: str | None,
) -> bool:
    status = meal_plan_status(recipe, status_column=status_column)
    if status == STATUS_PAUSED and not applied.include_paused:
        return False
    return not (status == STATUS_DEPRECATED and not applied.include_deprecated)


def browse_recipe_can_add(recipe: Recipe, *, status_column: str | None) -> tuple[bool, str]:
    if recipe_eligible_for_manual_pick(recipe, status_column=status_column):
        return True, ""
    return False, "Deprecated recipes cannot be added to your week."


def recipe_matches_search(recipe: Recipe, query: str) -> bool:
    """Case-insensitive name match; every whitespace-separated term must appear."""
    terms = query.casefold().split()
    name = (recipe.name or "").casefold()
    return all(term in name for term in terms)


def browse_recipe_name_options(recipes: list[Recipe]) -> list[str]:
    """Unique recipe names, sorted case-insensitively, for the name typeahead."""
    names = {(recipe.name or "").strip() for recipe in recipes}
    names.discard("")
    return sorted(names, key=str.casefold)


def filter_recipes_by_search(recipes: list[Recipe], query: str) -> list[Recipe]:
    if not query.strip():
        return recipes
    return [recipe for recipe in recipes if recipe_matches_search(recipe, query)]


def browse_recipes_for_applied(
    recipes: list[Recipe],
    db: NotionRecipesDB,
    applied: BrowseAppliedFilters,
    *,
    ingredient_index: dict[str, set[str]] | None,
    sort_seed: int,
    search_query: str = "",
) -> list[Recipe]:
    """Filter, search by name, and sort the recipe library for the browse grid."""
    schema_columns = db.schema.all_columns
    filtered = filter_recipes(
        recipes,
        applied.meal_filters,
        schema_columns,
        ingredient_index=ingredient_index,
    )
    status_column = meal_plan_status_column_name(db)
    filtered = [
        recipe
        for recipe in filtered
        if browse_recipe_passes_status_filter(recipe, applied=applied, status_column=status_column)
    ]
    if applied.has_image:
        filtered = [recipe for recipe in filtered if recipe_displayable_image_url(recipe)]
    filtered = filter_recipes_by_search(filtered, search_query)
    selection_column = selection_count_column_name(db)
    rejections_column = rejection_count_column_name(db)
    return sort_browse_recipes(
        filtered,
        sort_seed=sort_seed,
        selection_column=selection_column,
        rejections_column=rejections_column,
    )


def ensure_browse_sort_seed(session_state: dict[str, Any]) -> int:
    """One random browse order per session (new seed when the session starts)."""
    key = browse_session_sort_seed_key()
    if key not in session_state:
        session_state[key] = new_browse_sort_seed()
    return int(session_state[key])


def sort_browse_recipes(
    recipes: list[Recipe],
    *,
    sort_seed: int,
    selection_column: str | None,
    rejections_column: str | None,
) -> list[Recipe]:
    """Seeded shuffle per session / Apply; stable until the sort seed changes."""

    def tie_break(recipe: Recipe) -> int:
        digest = hashlib.md5(f"{recipe.page_id}:{sort_seed}".encode(), usedforsecurity=False)
        return int.from_bytes(digest.digest()[:4], "big")

    def sort_key(recipe: Recipe) -> tuple[int, int, int, datetime]:
        selection = plan_selection_count(recipe, selection_column=selection_column)
        rejection = suggestion_rejection_count(recipe, rejections_column=rejections_column)
        edited = recipe.last_edited_time
        if edited is None:
            edited = datetime.min.replace(tzinfo=UTC)
        elif edited.tzinfo is None:
            edited = edited.replace(tzinfo=UTC)
        return (tie_break(recipe), selection, rejection, edited)

    return sorted(recipes, key=sort_key)


def render_browse_tile_media_html(
    recipe: Recipe,
    *,
    schema: DatabaseSchema | None = None,
) -> str:
    """Image / placeholder markup for the photo area of a browse card."""
    url = recipe_displayable_image_url(recipe)
    if url:
        safe_url = html.escape(url, quote=True)
        return f'<img class="gw-browse-tile-img" src="{safe_url}" alt="" loading="lazy" />'
    if schema and recipe_has_cover_image(recipe, schema):
        return (
            '<div class="gw-browse-tile-placeholder gw-browse-tile-not-loaded">'
            "<span>Photo in Notion</span></div>"
        )
    return '<div class="gw-browse-tile-placeholder"><span>No photo</span></div>'


def render_meal_slot_thumb_html(recipe: Recipe | None) -> str:
    """Small photo (or placeholder) shown beside a meal name in the weekly plan."""
    url = recipe_displayable_image_url(recipe) if recipe else None
    if url:
        safe_url = html.escape(url, quote=True)
        return f'<img class="gw-meal-slot-thumb" src="{safe_url}" alt="" loading="lazy" />'
    return '<span class="gw-meal-slot-thumb gw-meal-slot-thumb-empty" aria-hidden="true"></span>'


def render_browse_card_caption_html(recipe: Recipe) -> str:
    """Recipe name under a card (front or back), wrapped so grid CSS still finds the card."""
    name = html.escape(recipe.name or "Untitled")
    return (
        '<div class="gw-browse-card-host gw-browse-card-host-back" aria-hidden="true">'
        f'<p class="gw-browse-tile-title gw-browse-card-caption">{name}</p>'
        "</div>"
    )


def render_browse_card_box_html(
    recipe: Recipe,
    *,
    schema: DatabaseSchema | None = None,
    muted: bool = False,
) -> str:
    """Square photo frame + caption below; an invisible button over the photo opens the card."""
    name = html.escape(recipe.name or "Untitled")
    media = render_browse_tile_media_html(recipe, schema=schema)
    box_class = "gw-browse-card-box gw-browse-card-box-muted" if muted else "gw-browse-card-box"
    return (
        '<div class="gw-browse-card-host" aria-hidden="true">'
        f'<div class="{box_class}">'
        f'<div class="gw-browse-card-photo">{media}</div>'
        f"</div>"
        f'<p class="gw-browse-tile-title gw-browse-card-caption">{name}</p>'
        f"</div>"
    )


def render_browse_grid_html(
    recipes: list[Recipe],
    *,
    limit: int,
    schema: DatabaseSchema | None = None,
) -> str:
    """Build a static HTML grid (tests / legacy); interactive Browse uses Streamlit buttons."""
    visible = recipes[:limit]
    tiles: list[str] = []
    for recipe in visible:
        name = html.escape(recipe.name or "Untitled")
        tiles.append(
            f'<article class="gw-browse-tile gw-browse-tile-static" aria-label="{name}">'
            f"{render_browse_card_box_html(recipe, schema=schema)}"
            f"</article>",
        )
    if not tiles:
        return BROWSE_EMPTY_FILTER_HTML
    return f'<div class="gw-browse-grid">{"".join(tiles)}</div>'


def new_browse_sort_seed() -> int:
    return random.randint(0, 2**31 - 1)
