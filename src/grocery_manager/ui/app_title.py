"""Decorative app title (word art) for the Streamlit shell."""

from __future__ import annotations

import html

import streamlit as st

from src.grocery_manager.config import load_config

_APP_TITLE_HTML = """
<div class="gw-app-title-block">
  <h1 class="gw-app-title">
    <span class="gw-app-title__spark gw-app-title__spark--left" aria-hidden="true">✦</span>
    <span class="gw-app-title__grocery">Grocery</span>
    <span class="gw-app-title__manager">Manager</span>
    <span class="gw-app-title__spark gw-app-title__spark--right" aria-hidden="true">✦</span>
  </h1>
</div>
"""


def render_app_title() -> None:
    """Render the Grocery Manager word-art title instead of plain ``st.title``."""
    st.markdown(_APP_TITLE_HTML, unsafe_allow_html=True)


def render_notion_hub_link() -> None:
    """Link to the Notion page that groups the grocery databases (``NOTION_HUB_URL``)."""
    try:
        url = load_config().notion_hub_url
    except ValueError:
        return
    if not url or not url.startswith(("http://", "https://")):
        return
    safe_url = html.escape(url.strip(), quote=True)
    st.markdown(
        f'<p class="gw-notion-hub-link"><a href="{safe_url}" target="_blank" '
        'rel="noopener noreferrer">Open in Notion ↗</a></p>',
        unsafe_allow_html=True,
    )
