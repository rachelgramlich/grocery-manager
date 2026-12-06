"""Sidebar brand and Notion hub link for the Streamlit shell."""

from __future__ import annotations

import streamlit as st

from src.grocery_manager.config import load_config

_APP_TITLE_HTML = (
    '<div class="gw-brand">🛒 Grocery Manager</div>'
    '<div class="gw-brand-sub">Weekly meals and shopping</div>'
)


def render_app_title() -> None:
    """Sidebar brand (name + subtitle), matching Gift Manager's sidebar header."""
    st.markdown(_APP_TITLE_HTML, unsafe_allow_html=True)


def render_notion_hub_link() -> None:
    """Link to the Notion page that groups the grocery databases (``NOTION_HUB_URL``)."""
    try:
        url = load_config().notion_hub_url
    except ValueError:
        return
    if not url or not url.startswith(("http://", "https://")):
        return
    st.link_button("Open Notion hub ↗", url.strip(), width="stretch")
