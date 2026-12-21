"""Browse recipes — image grid with meal-plan filters; tap a card for its actions."""

from __future__ import annotations

import hashlib
import html
from typing import TYPE_CHECKING

import streamlit as st

from src.grocery_manager.planning.meal_planner import build_ingredient_index
from src.grocery_manager.recipes.recipe_meal_plan_stats import meal_plan_status_column_name
from src.grocery_manager.ui.browse_logic import (
    BROWSE_EMPTY_FILTER_HTML,
    BROWSE_EMPTY_SEARCH_HTML,
    BROWSE_FILTER_KEY_PREFIX,
    BROWSE_PAGE_SIZE,
    BrowseAppliedFilters,
    applied_from_dict,
    applied_to_dict,
    browse_filters_panel_key,
    browse_recipe_can_add,
    browse_recipe_ingredient_lines,
    browse_recipe_link,
    browse_recipe_name_options,
    browse_recipes_for_applied,
    browse_search_widget_key,
    browse_session_add_confirmation_key,
    browse_session_applied_key,
    browse_session_open_card_key,
    browse_session_sort_seed_key,
    browse_session_visible_count_key,
    clear_browse_widget_session_state,
    collapse_browse_filters_panel,
    default_browse_applied,
    empty_browse_applied,
    ensure_browse_sort_seed,
    new_browse_sort_seed,
    render_browse_card_box_html,
    render_browse_card_caption_html,
)
from src.grocery_manager.ui.components.loading import loading_indicator
from src.grocery_manager.ui.db_access import get_db
from src.grocery_manager.ui.grocery_helpers import render_copy_button
from src.grocery_manager.ui.ids import (
    CONTROL_BROWSE_APPLY,
    CONTROL_BROWSE_CARD_ADD,
    CONTROL_BROWSE_CARD_CLOSE,
    CONTROL_BROWSE_CARD_INGREDIENTS,
    CONTROL_BROWSE_CARD_LINK,
    CONTROL_BROWSE_CARD_OPEN,
    CONTROL_BROWSE_FILTERS_HAS_IMAGE,
    CONTROL_BROWSE_FILTERS_INCLUDE_DEPRECATED,
    CONTROL_BROWSE_FILTERS_INCLUDE_PAUSED,
    CONTROL_BROWSE_LOAD_MORE,
    CONTROL_BROWSE_RESET,
    CONTROL_BROWSE_SEARCH,
    control_streamlit_key,
)
from src.grocery_manager.ui.ingredient_index_warm import (
    recipes_ingredient_cache_key,
    schedule_ingredient_index_warm,
    warmed_ingredient_index_if_ready,
)
from src.grocery_manager.ui.meal_plan_filters import render_meal_plan_filters
from src.grocery_manager.ui.notion_cache import cached_query_recipes, notion_cache_generation
from src.grocery_manager.ui.weekly_plan_add import (
    WeeklyPlanAddOutcome,
    add_recipe_to_week_from_browse,
)

if TYPE_CHECKING:
    from src.grocery_manager.integrations.notion import DatabaseSchema, NotionRecipesDB, Recipe

_BROWSE_GRID_COLUMNS = 4
_BROWSE_RECIPES_WARM_KEY = "_browse_recipes_warm_generation"
_WEEKLY_RECIPES_WARM_KEY = "_weekly_plan_recipes_warm_generation"
_BROWSE_LOADING_MESSAGE = "Loading recipes from Notion…"


def _recipes_warm_for_session() -> bool:
    """True after recipes were loaded this session (weekly or browse tab)."""
    generation = notion_cache_generation()
    return (
        st.session_state.get(_BROWSE_RECIPES_WARM_KEY) == generation
        or st.session_state.get(_WEEKLY_RECIPES_WARM_KEY) == generation
    )


def _mark_browse_recipes_warm() -> None:
    st.session_state[_BROWSE_RECIPES_WARM_KEY] = notion_cache_generation()


def _load_browse_recipe_library(
    db: NotionRecipesDB,
) -> tuple[list[Recipe], dict[str, set[str]] | None]:
    all_recipes = cached_query_recipes(db)
    _mark_browse_recipes_warm()
    return all_recipes, _ingredient_index(all_recipes)


def _ingredient_index(recipes: list[Recipe]) -> dict[str, set[str]] | None:
    cache_key = recipes_ingredient_cache_key(recipes)
    warmed = warmed_ingredient_index_if_ready(cache_key)
    if warmed is not None:
        return warmed
    schedule_ingredient_index_warm(recipes)
    return build_ingredient_index(recipes)


def _ensure_first_visit_applied(schema_columns: dict) -> None:
    key = browse_session_applied_key()
    if applied_from_dict(st.session_state.get(key)) is not None:
        return
    defaults = default_browse_applied(schema_columns)
    st.session_state[key] = applied_to_dict(defaults)
    st.session_state[browse_session_sort_seed_key()] = new_browse_sort_seed()
    st.session_state[browse_session_visible_count_key()] = BROWSE_PAGE_SIZE


def _browse_card_digest(page_id: str) -> str:
    return hashlib.sha256(page_id.encode("utf-8")).hexdigest()[:16]


def _browse_card_control_key(control_id: str, page_id: str) -> str:
    return control_streamlit_key(f"{control_id}.{_browse_card_digest(page_id)}")


def _show_ingredients_dialog(name: str, lines: list[str], *, page_id: str) -> None:
    """Modal list of the recipe's Notion ingredient lines, selectable and with Copy."""

    def _body() -> None:
        items = "".join(f"<li>{html.escape(line)}</li>" for line in lines)
        st.markdown(
            f'<ul class="gw-browse-ingredients">{items}</ul>',
            unsafe_allow_html=True,
        )
        render_copy_button(
            "\n".join(lines),
            label="Copy ingredients",
            key=f"browse_ingredients_copy_{_browse_card_digest(page_id)}",
            caption="Copies one ingredient per line. You can also select part of the list.",
        )

    st.dialog(name, width="small")(_body)()


def _add_from_card(name: str) -> None:
    result = add_recipe_to_week_from_browse(st.session_state, name)
    confirm_key = browse_session_add_confirmation_key()
    if result.outcome in (WeeklyPlanAddOutcome.PINNED, WeeklyPlanAddOutcome.ADDED):
        st.session_state[confirm_key] = result.message
        st.session_state.pop(browse_session_open_card_key(), None)
        st.toast(result.message, icon="🍽️")
        st.rerun()
    st.session_state.pop(confirm_key, None)
    if result.message:
        st.warning(result.message)


def _render_browse_card_front(recipe: Recipe, *, schema: DatabaseSchema, muted: bool) -> None:
    """Photo + caption; an invisible button over the photo flips the card to its actions."""
    name = recipe.name or "Untitled"
    with st.container(key=f"browse_card_front_{_browse_card_digest(recipe.page_id)}"):
        st.markdown(
            render_browse_card_box_html(recipe, schema=schema, muted=muted),
            unsafe_allow_html=True,
        )
        if st.button(
            f"Open {name}",
            key=_browse_card_control_key(CONTROL_BROWSE_CARD_OPEN, recipe.page_id),
            type="secondary",
            width="stretch",
        ):
            st.session_state[browse_session_open_card_key()] = recipe.page_id
            st.rerun()


def _render_browse_card_back(recipe: Recipe, *, status_column: str | None) -> None:
    """Back of an open card: Show ingredients, Open link, Add to weekly list."""
    name = recipe.name or "Untitled"
    page_id = recipe.page_id
    lines = browse_recipe_ingredient_lines(recipe)
    link = browse_recipe_link(recipe)
    can_add, disabled_help = browse_recipe_can_add(recipe, status_column=status_column)

    with st.container(key=f"browse_card_back_{_browse_card_digest(page_id)}"):
        if st.button(
            "Show ingredients",
            key=_browse_card_control_key(CONTROL_BROWSE_CARD_INGREDIENTS, page_id),
            icon=":material/list:",
            disabled=not lines,
            help=None if lines else "No ingredients saved for this recipe.",
            width="stretch",
        ):
            _show_ingredients_dialog(name, lines, page_id=page_id)
        st.link_button(
            "Open link",
            link or "about:blank",
            key=_browse_card_control_key(CONTROL_BROWSE_CARD_LINK, page_id),
            icon=":material/open_in_new:",
            disabled=link is None,
            help=None if link else "No link saved for this recipe.",
            width="stretch",
        )
        if st.button(
            "Add to weekly list",
            key=_browse_card_control_key(CONTROL_BROWSE_CARD_ADD, page_id),
            icon=":material/playlist_add:",
            type="primary",
            disabled=not can_add,
            help=disabled_help or None,
            width="stretch",
        ):
            _add_from_card(name)
        if st.button(
            "Back to photo",
            key=_browse_card_control_key(CONTROL_BROWSE_CARD_CLOSE, page_id),
            icon=":material/undo:",
            type="secondary",
            width="stretch",
        ):
            st.session_state.pop(browse_session_open_card_key(), None)
            st.rerun()
    st.markdown(render_browse_card_caption_html(recipe), unsafe_allow_html=True)


def _render_browse_grid(
    display_recipes: list[Recipe],
    *,
    limit: int,
    status_column: str | None,
    searching: bool = False,
) -> None:
    visible = display_recipes[:limit]
    if not visible:
        st.markdown(
            BROWSE_EMPTY_SEARCH_HTML if searching else BROWSE_EMPTY_FILTER_HTML,
            unsafe_allow_html=True,
        )
        return

    schema = get_db().schema
    open_page_id = st.session_state.get(browse_session_open_card_key())
    for row_start in range(0, len(visible), _BROWSE_GRID_COLUMNS):
        columns = st.columns(_BROWSE_GRID_COLUMNS, gap="small")
        for column_index, column in enumerate(columns):
            recipe_index = row_start + column_index
            if recipe_index >= len(visible):
                break
            recipe = visible[recipe_index]
            with column:
                if recipe.page_id == open_page_id:
                    _render_browse_card_back(recipe, status_column=status_column)
                else:
                    can_add, _ = browse_recipe_can_add(recipe, status_column=status_column)
                    _render_browse_card_front(recipe, schema=schema, muted=not can_add)


def render_browse_recipes() -> None:
    """Render the Browse recipes page (filters + grid). The page title comes from the shell."""
    db = get_db()
    _ensure_first_visit_applied(db.schema.all_columns)
    if _recipes_warm_for_session():
        all_recipes, ingredient_index = _load_browse_recipe_library(db)
    else:
        with loading_indicator(_BROWSE_LOADING_MESSAGE):
            all_recipes, ingredient_index = _load_browse_recipe_library(db)

    applied = applied_from_dict(st.session_state.get(browse_session_applied_key()))
    assert applied is not None

    schema = db.schema
    filter_columns = [*schema.filter_columns, *schema.checkbox_columns]

    with st.container(border=True, key="gw_card_browse_recipes_1"):
        search_query = (
            st.selectbox(
                "Recipe name",
                browse_recipe_name_options(
                    browse_recipes_for_applied(
                        all_recipes,
                        db,
                        applied,
                        ingredient_index=ingredient_index,
                        sort_seed=0,
                    ),
                ),
                index=None,
                key=browse_search_widget_key(
                    st.session_state,
                    control_streamlit_key(CONTROL_BROWSE_SEARCH),
                ),
                placeholder="Search recipes by name…",
                help=(
                    "Matching names appear as you type. Pick one, or press Enter to "
                    "show every recipe containing what you typed; no need to Apply."
                ),
                accept_new_options=True,
                filter_mode="contains",
            )
            or ""
        ).strip()
        filters_panel = st.expander(
            "Filters",
            expanded=False,
            key=browse_filters_panel_key(st.session_state),
            icon=":material/tune:",
        )
        with filters_panel:
            draft_filters = render_meal_plan_filters(
                filter_columns,
                applied.meal_filters,
                key_prefix=BROWSE_FILTER_KEY_PREFIX,
                ingredient_index=ingredient_index,
            )
            has_image_draft = st.checkbox(
                "Has image",
                value=applied.has_image,
                key=control_streamlit_key(CONTROL_BROWSE_FILTERS_HAS_IMAGE),
                help="When checked, only recipes whose photo can display in the grid appear.",
            )
            status_col1, status_col2 = st.columns(2)
            include_paused_draft = status_col1.checkbox(
                "Include Paused",
                value=applied.include_paused,
                key=control_streamlit_key(CONTROL_BROWSE_FILTERS_INCLUDE_PAUSED),
                help="Show recipes marked Paused in meal-plan status.",
            )
            include_deprecated_draft = status_col2.checkbox(
                "Include Deprecated",
                value=applied.include_deprecated,
                key=control_streamlit_key(CONTROL_BROWSE_FILTERS_INCLUDE_DEPRECATED),
                help="Show Deprecated recipes (they cannot be added to your week).",
            )

            apply_col, reset_col = st.columns(2)
            apply_clicked = apply_col.button(
                "Apply filters",
                type="primary",
                key=control_streamlit_key(CONTROL_BROWSE_APPLY),
                use_container_width=True,
            )
            reset_clicked = reset_col.button(
                "Reset",
                type="secondary",
                key=control_streamlit_key(CONTROL_BROWSE_RESET),
                use_container_width=True,
            )

    if apply_clicked:
        st.session_state[browse_session_applied_key()] = applied_to_dict(
            BrowseAppliedFilters(
                meal_filters=draft_filters,
                has_image=has_image_draft,
                include_paused=include_paused_draft,
                include_deprecated=include_deprecated_draft,
            ),
        )
        st.session_state[browse_session_sort_seed_key()] = new_browse_sort_seed()
        st.session_state[browse_session_visible_count_key()] = BROWSE_PAGE_SIZE
        collapse_browse_filters_panel(st.session_state)
        st.rerun()

    if reset_clicked:
        clear_browse_widget_session_state(st.session_state)
        collapse_browse_filters_panel(st.session_state)
        st.session_state[browse_session_applied_key()] = applied_to_dict(empty_browse_applied())
        st.session_state[browse_session_sort_seed_key()] = new_browse_sort_seed()
        st.session_state[browse_session_visible_count_key()] = BROWSE_PAGE_SIZE
        st.rerun()

    applied = applied_from_dict(st.session_state.get(browse_session_applied_key()))
    assert applied is not None

    sort_seed = ensure_browse_sort_seed(st.session_state)
    visible_limit = int(st.session_state.get(browse_session_visible_count_key(), BROWSE_PAGE_SIZE))

    display_recipes = browse_recipes_for_applied(
        all_recipes,
        db,
        applied,
        ingredient_index=ingredient_index,
        sort_seed=sort_seed,
        search_query=search_query,
    )
    total = len(display_recipes)
    showing = min(visible_limit, total)
    st.caption(f"Showing {showing} of {total} recipes")

    confirm_message = st.session_state.get(browse_session_add_confirmation_key())
    if confirm_message:
        st.success(confirm_message)

    status_column = meal_plan_status_column_name(db)
    with st.container(key="browse_grid"):
        _render_browse_grid(
            display_recipes,
            limit=visible_limit,
            status_column=status_column,
            searching=bool(search_query),
        )

    if visible_limit < total and st.button(
        "Load more",
        key=control_streamlit_key(CONTROL_BROWSE_LOAD_MORE),
        type="secondary",
    ):
        st.session_state[browse_session_visible_count_key()] = visible_limit + BROWSE_PAGE_SIZE
        st.rerun()
