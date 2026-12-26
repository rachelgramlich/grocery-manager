"""Tapping a page link on a phone closes the sidebar that covers the page."""

from __future__ import annotations

from ui_source import app_source

from src.grocery_manager.ui.components.sidebar_autocollapse import sidebar_autocollapse_iframe_html
from src.grocery_manager.ui.ids import CONTROL_GLOBAL_PAGE_PICKER, control_streamlit_key
from src.grocery_manager.ui.theme import SIDEBAR_AUTOCOLLAPSE_JS


def _js() -> str:
    return SIDEBAR_AUTOCOLLAPSE_JS.read_text(encoding="utf-8")


def test_script_reacts_only_to_page_links() -> None:
    assert f"st-key-{control_streamlit_key(CONTROL_GLOBAL_PAGE_PICKER)}" in _js()


def test_script_leaves_desktop_sidebar_open() -> None:
    js = _js()
    assert '"(max-width: 768px)"' in js
    assert "window.matchMedia(OVERLAY_SIDEBAR).matches" in js


def test_script_presses_streamlit_collapse_button() -> None:
    assert '[data-testid="stSidebarCollapseButton"] button' in _js()


def test_iframe_installs_script_in_parent_document() -> None:
    html = sidebar_autocollapse_iframe_html()
    assert "window.parent.document" in html
    assert "__gwSidebarAutocollapse" in html


def test_app_installs_sidebar_autocollapse() -> None:
    assert "install_sidebar_autocollapse()" in app_source()
