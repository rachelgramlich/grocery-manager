"""Relabel the Recipe name typeahead free-text option (iframe pattern as dropdown dismiss)."""

from __future__ import annotations

import json

import streamlit as st

from src.grocery_manager.ui.theme import SEARCH_OPTION_LABELS_JS


def search_option_labels_iframe_html() -> str:
    """HTML for a 1px iframe that installs the relabel observer in the parent document."""
    code = json.dumps(SEARCH_OPTION_LABELS_JS.read_text(encoding="utf-8"))
    return f"""
    <script>
    (function () {{
      var parentDoc = window.parent.document;
      var script = parentDoc.createElement("script");
      script.textContent = {code};
      parentDoc.head.appendChild(script);
      script.remove();
    }})();
    </script>
    """


def install_search_option_labels() -> None:
    """Install the parent-document observer (idempotent in the browser)."""
    st.iframe(search_option_labels_iframe_html(), height=1)
