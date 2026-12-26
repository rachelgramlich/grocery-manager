"""Streamlit UI for Grocery Manager."""

from __future__ import annotations

import html
import os
import sys
from pathlib import Path

# Streamlit executes this file as a script; add repo root so `src.*` imports work.
_BOOTSTRAP_REPO_ROOT = Path(__file__).resolve().parents[3]
if str(_BOOTSTRAP_REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(_BOOTSTRAP_REPO_ROOT))

from src.grocery_manager.paths import REPO_ROOT

# Streamlit only reloads modules under the script folder (`ui/`) or on PYTHONPATH. Without this,
# a hot deploy reloads `ui/` but keeps stale `shopping/`, `integrations/`, ... in memory, which
# causes errors like "unexpected keyword argument".
_PYTHONPATH_ENTRIES = [p for p in os.environ.get("PYTHONPATH", "").split(os.pathsep) if p]
if str(REPO_ROOT) not in _PYTHONPATH_ENTRIES:
    os.environ["PYTHONPATH"] = os.pathsep.join([*_PYTHONPATH_ENTRIES, str(REPO_ROOT)])

import streamlit as st

from src.grocery_manager.config import (
    ensure_streamlit_secrets_symlink,
    warn_if_missing_github_feedback_token_when_deployed,
)
from src.grocery_manager.ui.access_gate import enforce_access_gate
from src.grocery_manager.ui.app_title import render_app_title, render_notion_hub_link
from src.grocery_manager.ui.components.dropdown_dismiss import install_dropdown_dismiss
from src.grocery_manager.ui.components.feedback import render_feedback_controls
from src.grocery_manager.ui.components.loading import loading_indicator, mount_global_loading_banner
from src.grocery_manager.ui.components.search_as_you_type import install_search_as_you_type
from src.grocery_manager.ui.components.sidebar_autocollapse import install_sidebar_autocollapse
from src.grocery_manager.ui.db_access import get_db
from src.grocery_manager.ui.external_links import install_external_links
from src.grocery_manager.ui.ids import (
    CONTROL_GLOBAL_FEEDBACK,
    CONTROL_GLOBAL_PAGE_PICKER,
    CONTROL_GLOBAL_REFRESH,
    PAGE_SLUG_ADD,
    PAGE_SLUG_BROWSE,
    PAGE_SLUG_MAINTENANCE,
    PAGE_SLUG_PANTRY,
    PAGE_SLUG_WEEKLY,
    control_streamlit_key,
)
from src.grocery_manager.ui.notion_cache import invalidate_notion_cache
from src.grocery_manager.ui.styles import inject_app_styles
from src.grocery_manager.ui.views import (
    PAGE_LABEL_WEEKLY,
    PAGE_PICKER_LABELS,
    page_label_for_slug,
    page_slug_for_label,
)
from src.grocery_manager.ui.views.add_recipe import render_add_recipe
from src.grocery_manager.ui.views.browse_recipes import render_browse_recipes
from src.grocery_manager.ui.views.pantry_recurring import render_pantry_and_recurring
from src.grocery_manager.ui.views.recipe_maintenance import render_recipe_maintenance
from src.grocery_manager.ui.views.weekly_plan import render_create_weekly_plan

_GW_RENDER_PAGE_SLUG = "gw_render_page_slug"
_SKIP_PICKER_RENDER_SYNC = "gw_skip_picker_render_sync"
_PAGE_PICKER_SESSION_KEY = control_streamlit_key(CONTROL_GLOBAL_PAGE_PICKER)

# Re-export for tests and AppTest entry points that import from app.
__all__ = [
    "get_db",
    "main",
    "render_add_recipe",
    "render_create_weekly_plan",
    "render_pantry_and_recurring",
    "render_recipe_maintenance",
]


def _init_page_navigation_state() -> None:
    if _PAGE_PICKER_SESSION_KEY not in st.session_state:
        st.session_state[_PAGE_PICKER_SESSION_KEY] = PAGE_LABEL_WEEKLY
    if _GW_RENDER_PAGE_SLUG not in st.session_state:
        st.session_state[_GW_RENDER_PAGE_SLUG] = PAGE_SLUG_WEEKLY


def _on_active_page_change() -> None:
    label = st.session_state[_PAGE_PICKER_SESSION_KEY]
    st.session_state[_GW_RENDER_PAGE_SLUG] = page_slug_for_label(label)


def _sync_render_page_from_picker() -> None:
    """Keep body page aligned when the picker changes without on_change."""
    if st.session_state.get(_SKIP_PICKER_RENDER_SYNC):
        st.session_state[_SKIP_PICKER_RENDER_SYNC] = False
        return
    picker_label = st.session_state.get(_PAGE_PICKER_SESSION_KEY)
    if picker_label:
        picker_slug = page_slug_for_label(picker_label)
        if picker_slug != st.session_state.get(_GW_RENDER_PAGE_SLUG):
            st.session_state[_GW_RENDER_PAGE_SLUG] = picker_slug


def _refresh_notion_cache_from_ui() -> None:
    """Invalidate Notion caches; Streamlit reruns after the button callback."""
    # Import here (not at module load) so a partial Streamlit Cloud deploy cannot crash startup
    # when app.py updates before integration modules that define these helpers.
    from src.grocery_manager.integrations.notion_table import clear_notion_database_metadata_cache
    from src.grocery_manager.integrations.notion_views import clear_notion_view_url_cache

    st.session_state[_SKIP_PICKER_RENDER_SYNC] = True
    with loading_indicator("Refreshing from Notion…", use_global_banner=True):
        invalidate_notion_cache()
        clear_notion_view_url_cache()
        clear_notion_database_metadata_cache()
    slug = st.session_state[_GW_RENDER_PAGE_SLUG]
    label = page_label_for_slug(slug)
    if label is not None:
        st.session_state[_PAGE_PICKER_SESSION_KEY] = label


def _render_global_header_controls(*, surface: str | None) -> None:
    """Sidebar utilities under the page links: refresh, Notion hub, feedback (as in Gift)."""
    with st.container(key="gw_global_header"):
        st.markdown(
            '<p class="gw-global-header-actions" aria-hidden="true"></p>',
            unsafe_allow_html=True,
        )
        st.button(
            "Refresh from Notion",
            key=control_streamlit_key(CONTROL_GLOBAL_REFRESH),
            type="secondary",
            width="stretch",
            help="Reload recipes, pantry, saved plans, and database column options from Notion",
            on_click=_refresh_notion_cache_from_ui,
        )
        render_notion_hub_link()
        render_feedback_controls(surface=surface, control_id=CONTROL_GLOBAL_FEEDBACK)


def _render_page_picker() -> None:
    """Sidebar page links (one row per page, current page tinted)."""
    st.markdown(
        '<p class="gw-global-page-picker-anchor" aria-hidden="true"></p>',
        unsafe_allow_html=True,
    )
    st.radio(
        "Page",
        PAGE_PICKER_LABELS,
        key=_PAGE_PICKER_SESSION_KEY,
        label_visibility="collapsed",
        width="stretch",
        persist_state="session",
        on_change=_on_active_page_change,
    )
    _sync_render_page_from_picker()


def _render_sidebar(*, surface: str | None) -> None:
    """Gift Manager layout (docs/UI_SHELL.md): brand, page links, then utilities."""
    with st.sidebar:
        render_app_title()
        _render_page_picker()
        st.divider()
        _render_global_header_controls(surface=surface)


def _render_page_title(active_slug: str) -> None:
    """Page name as the main area's title (the app name lives in the sidebar brand)."""
    label = page_label_for_slug(active_slug)
    if label:
        st.markdown(
            f'<h1 class="gw-page-title">{html.escape(label.title())}</h1>',
            unsafe_allow_html=True,
        )


def _render_page_body(active_slug: str) -> None:
    _render_page_title(active_slug)
    with st.container(key=f"gw_page_{active_slug}"):
        if active_slug == PAGE_SLUG_WEEKLY:
            render_create_weekly_plan()
        elif active_slug == PAGE_SLUG_ADD:
            render_add_recipe()
        elif active_slug == PAGE_SLUG_PANTRY:
            render_pantry_and_recurring()
        elif active_slug == PAGE_SLUG_BROWSE:
            render_browse_recipes()
        elif active_slug == PAGE_SLUG_MAINTENANCE:
            render_recipe_maintenance()


def main() -> None:
    ensure_streamlit_secrets_symlink()
    warn_if_missing_github_feedback_token_when_deployed()
    st.set_page_config(
        page_title="Grocery Manager",
        page_icon="🛒",
        layout="wide",  # same as Gift Manager
        initial_sidebar_state="auto",  # open on desktop, collapsed on phones (as in Gift)
    )
    inject_app_styles()
    enforce_access_gate()
    mount_global_loading_banner()

    _init_page_navigation_state()

    active_slug = st.session_state.get(_GW_RENDER_PAGE_SLUG, PAGE_SLUG_WEEKLY)
    _render_sidebar(surface=active_slug)
    active_slug = st.session_state[_GW_RENDER_PAGE_SLUG]
    _render_page_body(active_slug)

    install_dropdown_dismiss()
    install_external_links()
    install_search_as_you_type()
    install_sidebar_autocollapse()


if __name__ == "__main__":
    main()
