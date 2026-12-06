"""Regression tests for issue #205: Refresh from Notion vs active page."""

from __future__ import annotations

from ui_source import (
    app_source,
    apptest_from_app,
    apptest_page_picker,
)


def test_notion_refresh_uses_on_click_not_inline_rerun() -> None:
    app = app_source()
    assert "def _refresh_notion_cache_from_ui()" in app
    assert "on_click=_refresh_notion_cache_from_ui" in app
    refresh_block = app.split("def _render_global_header_controls(")[1].split("def main")[0]
    assert "st.rerun()" not in refresh_block
    assert "Recipes load from Notion" not in app
    assert "render_app_title()" in app
    assert "render_notion_hub_link()" in refresh_block
    assert 'key="gw_global_header"' in refresh_block
    assert 'width="stretch"' in app


def test_notion_refresh_controls_render_below_sidebar_page_links() -> None:
    """Gift Manager layout: sidebar brand, page links, then refresh / Notion / feedback."""
    app = app_source()
    sidebar = app.split("def _render_sidebar(")[1].split("def _render_page_body(")[0]
    title_idx = sidebar.index("render_app_title()")
    picker_idx = sidebar.index("_render_page_picker(")
    refresh_idx = sidebar.index("_render_global_header_controls(")
    assert title_idx < picker_idx < refresh_idx


def test_active_page_render_is_keyed_container() -> None:
    app = app_source()
    assert "_GW_RENDER_PAGE_SLUG" in app
    assert 'st.container(key=f"gw_page_{active_slug}")' in app or "gw_page_browse" in app
    assert 'persist_state="session"' in app


def test_page_body_branches_on_render_slug_not_picker_return() -> None:
    app = app_source()
    assert "active_slug = st.session_state[_GW_RENDER_PAGE_SLUG]" in app
    assert "_sync_render_page_from_picker()" in app
    assert "_SKIP_PICKER_RENDER_SYNC" in app


def test_picker_sync_updates_render_slug_without_on_change() -> None:

    at = apptest_from_app(timeout=60)
    at.run(timeout=60)
    apptest_page_picker(at).set_value("Pantry & recurring").run(timeout=60)
    at.session_state["gw_render_page_slug"] = "weekly"
    at.run(timeout=60)
    assert at.session_state["gw_render_page_slug"] == "pantry"
    assert not any(s.value == "Create weekly plan" for s in at.subheader)


def test_refresh_keeps_pantry_body_when_picker_state_desyncs() -> None:

    at = apptest_from_app(timeout=60)
    at.run(timeout=60)
    apptest_page_picker(at).set_value("Pantry & recurring").run(timeout=60)
    at.session_state["global_global_page_picker"] = "Create weekly plan"
    refresh = [b for b in at.button if b.label == "Refresh from Notion"]
    refresh[0].click().run(timeout=60)
    assert not at.exception
    assert at.session_state["gw_render_page_slug"] == "pantry"
    assert at.session_state["global_global_page_picker"] == "Pantry & recurring"
    assert not any(s.value == "Create weekly plan" for s in at.subheader)


def test_pantry_page_after_notion_refresh_does_not_show_weekly_plan() -> None:

    at = apptest_from_app(timeout=60)
    at.run(timeout=60)

    apptest_page_picker(at).set_value("Pantry & recurring").run(timeout=60)
    assert not at.exception

    refresh = [b for b in at.button if b.label == "Refresh from Notion"]
    assert refresh, "Refresh from Notion button missing"
    refresh[0].click().run(timeout=60)
    assert not at.exception

    markdown_blob = " ".join(m.value or "" for m in at.markdown)
    assert "Create weekly plan" not in markdown_blob
    assert "### Pantry" in markdown_blob or "### Recurring weekly items" in markdown_blob
