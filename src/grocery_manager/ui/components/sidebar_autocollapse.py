"""Close the sidebar after a page link tap on phones (iframe pattern as dropdown dismiss)."""

from __future__ import annotations

import json

import streamlit as st

from src.grocery_manager.ui.theme import SIDEBAR_AUTOCOLLAPSE_JS


def sidebar_autocollapse_iframe_html() -> str:
    """HTML for a 1px iframe that installs the tap listener in the parent document."""
    code = json.dumps(SIDEBAR_AUTOCOLLAPSE_JS.read_text(encoding="utf-8"))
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


def install_sidebar_autocollapse() -> None:
    """Install the parent-document listener (idempotent in the browser)."""
    st.iframe(sidebar_autocollapse_iframe_html(), height=1)
