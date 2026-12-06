"""Shared UI shell (docs/UI_SHELL.md): utilities live in the sidebar, the main area stays clean."""

from __future__ import annotations

import pytest
from ui_source import apptest_start_app

pytestmark = pytest.mark.holistic_ui_smoke

_HUB_URL = "https://app.notion.com/p/example-grocery-hub"


def _types(node) -> list[str]:
    found = [getattr(node, "type", "")]
    for child in getattr(node, "children", {}).values():
        found.extend(_types(child))
    return found


def _labels(node) -> list[str]:
    found = [getattr(node, "label", "") or ""]
    for child in getattr(node, "children", {}).values():
        found.extend(_labels(child))
    return found


@pytest.fixture
def hub_url(monkeypatch: pytest.MonkeyPatch) -> str:
    monkeypatch.setenv("NOTION_HUB_URL", _HUB_URL)
    return _HUB_URL


def test_sidebar_holds_brand_pages_notion_refresh_and_feedback(hub_url: str) -> None:
    at = apptest_start_app(timeout=120)
    sidebar_md = " ".join(m.value or "" for m in at.sidebar.markdown)
    assert "gw-brand" in sidebar_md
    assert "Grocery Manager" in sidebar_md

    assert [r.label for r in at.sidebar.radio] == ["Page"], "page links belong in the sidebar"
    labels = _labels(at.sidebar)
    assert "Refresh from Notion" in labels
    assert "Open Notion hub ↗" in labels
    assert "popover" in _types(at.sidebar), "Send feedback belongs in the sidebar"


def test_main_area_has_no_utility_controls(hub_url: str) -> None:
    at = apptest_start_app(timeout=120)
    main_labels = _labels(at.main)
    assert "Refresh from Notion" not in main_labels
    assert "Open Notion hub ↗" not in main_labels
    assert "Send feedback" not in main_labels
    main_md = " ".join(m.value or "" for m in at.main.markdown)
    assert "gw-app-title" not in main_md, "the word-art title was replaced by the sidebar brand"
