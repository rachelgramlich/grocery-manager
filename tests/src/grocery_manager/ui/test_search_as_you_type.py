"""Browse recipe search sends its text while typing, without Enter."""

from __future__ import annotations

from ui_source import APP_PATH

from src.grocery_manager.ui.components.search_as_you_type import search_as_you_type_iframe_html
from src.grocery_manager.ui.ids import CONTROL_BROWSE_SEARCH, control_streamlit_key
from src.grocery_manager.ui.theme import SEARCH_AS_YOU_TYPE_JS


def test_script_targets_only_the_browse_search_box() -> None:
    js = SEARCH_AS_YOU_TYPE_JS.read_text(encoding="utf-8")
    assert f"st-key-{control_streamlit_key(CONTROL_BROWSE_SEARCH)}_" in js
    assert 'key: "Enter"' in js


def test_iframe_installs_script_in_parent_document() -> None:
    html = search_as_you_type_iframe_html()
    assert "window.parent.document" in html
    assert "__gwSearchAsYouType" in html


def test_app_installs_search_as_you_type() -> None:
    assert "install_search_as_you_type()" in APP_PATH.read_text(encoding="utf-8")
