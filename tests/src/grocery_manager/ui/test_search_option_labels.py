"""Recipe name typeahead: free-text option reads as a search, not "Add:"."""

from __future__ import annotations

from ui_source import APP_PATH

from src.grocery_manager.ui.components.search_option_labels import (
    search_option_labels_iframe_html,
)
from src.grocery_manager.ui.ids import CONTROL_BROWSE_SEARCH, control_streamlit_key
from src.grocery_manager.ui.theme import SEARCH_OPTION_LABELS_JS


def test_script_targets_only_the_browse_search_box() -> None:
    js = SEARCH_OPTION_LABELS_JS.read_text(encoding="utf-8")
    assert f"st-key-{control_streamlit_key(CONTROL_BROWSE_SEARCH)}_" in js
    assert '"Add: "' in js
    assert "Show all names containing" in js


def test_iframe_installs_script_in_parent_document() -> None:
    html = search_option_labels_iframe_html()
    assert "window.parent.document" in html
    assert "__gwSearchOptionLabels" in html


def test_app_installs_search_option_labels() -> None:
    assert "install_search_option_labels()" in APP_PATH.read_text(encoding="utf-8")
