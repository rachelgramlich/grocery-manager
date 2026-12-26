"""Make the Browse recipe search update while typing (iframe pattern as dropdown dismiss)."""

from __future__ import annotations

import json

import streamlit as st

from src.grocery_manager.ui.theme import SEARCH_AS_YOU_TYPE_JS


def search_as_you_type_iframe_html() -> str:
    """HTML for a 1px iframe that installs the typing listener in the parent document."""
    code = json.dumps(SEARCH_AS_YOU_TYPE_JS.read_text(encoding="utf-8"))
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


def install_search_as_you_type() -> None:
    """Install the parent-document listener (idempotent in the browser)."""
    st.iframe(search_as_you_type_iframe_html(), height=1)
