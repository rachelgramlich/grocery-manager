"""AppTest: Quick list shortcut on the weekly start step (ad hoc pasted list)."""

from __future__ import annotations

import pytest
from ui_source import apptest_assert_no_exception, apptest_open_page, apptest_start_app

from src.grocery_manager.ui import grocery_flow
from src.grocery_manager.ui.ids import (
    CONTROL_BROWSE_CARD_ADD,
    CONTROL_BROWSE_CARD_OPEN,
    CONTROL_BROWSE_RESET,
    control_streamlit_key,
)
from src.grocery_manager.ui.views import PAGE_LABEL_BROWSE

_PASTED = "2 lbs Chicken thighs, diced\nolive oil\nBananas"


@pytest.fixture(autouse=True)
def _household(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(grocery_flow, "cached_recurring_items", lambda: ["Oat milk"])
    monkeypatch.setattr(grocery_flow, "cached_pantry_names", lambda **_kwargs: {"olive oil"})
    monkeypatch.setattr(
        "src.grocery_manager.shopping.weekly_grocery_build.persist_list_log_to_notion",
        lambda _log, **_kwargs: (None, None),
    )
    monkeypatch.setattr(
        "src.grocery_manager.shopping.weekly_grocery_build.write_list_log",
        lambda _log: None,
    )


def _open_quick_list():
    at = apptest_start_app(timeout=120)
    radio = at.radio(key="weekly_plan_mode_choice")
    assert radio.options[2].startswith("Quick list")
    assert radio.value == "new", "existing default must not change"
    radio.set_value("quick").run(timeout=120)
    at.button(key="weekly_plan_mode_continue").click().run(timeout=120)
    apptest_assert_no_exception(at, context="open quick list")
    return at


def _build(at) -> list[str]:
    at.button(key="create_quick_list").click().run(timeout=120)
    apptest_assert_no_exception(at, context="build quick list")
    return at.session_state["grocery_final_list"].splitlines()


def test_quick_list_ships_items_as_typed_without_pantry_or_recurring() -> None:
    at = _open_quick_list()
    assert not [b for b in at.button if b.label.endswith("Plan meals")]
    at.text_area[0].set_value(_PASTED).run(timeout=120)
    lines = _build(at)
    for item in _PASTED.splitlines():
        assert any(line.endswith(item) for line in lines), (item, lines)
    assert not any("Oat milk" in line for line in lines)
    assert not [t for t in at.text_area if t.label == "Meals"]
    assert "weekly_plan_last_saved_name" not in at.session_state


def test_quick_list_adds_recurring_only_when_ticked() -> None:
    at = _open_quick_list()
    at.text_area[0].set_value(_PASTED).run(timeout=120)
    box = next(c for c in at.checkbox if c.label == "Add recurring items")
    assert box.value is False
    box.check().run(timeout=120)
    assert any("oat milk" in line.lower() for line in _build(at))


def test_quick_list_empty_warns() -> None:
    at = _open_quick_list()
    at.button(key="create_quick_list").click().run(timeout=120)
    apptest_assert_no_exception(at, context="empty quick list")
    assert [w.value for w in at.warning] == ["Add at least one item first."]
    assert "grocery_result" not in at.session_state


def test_browse_add_during_quick_list_starts_a_weekly_plan() -> None:
    at = _open_quick_list()
    apptest_open_page(at, PAGE_LABEL_BROWSE, timeout=120)
    at.button(key=control_streamlit_key(CONTROL_BROWSE_RESET)).click().run(timeout=120)
    for control in (CONTROL_BROWSE_CARD_OPEN, CONTROL_BROWSE_CARD_ADD):
        prefix = control_streamlit_key(control)
        next(b for b in at.button if str(b.key).startswith(prefix)).click().run(timeout=120)
    apptest_assert_no_exception(at, context="browse add")
    assert at.session_state["weekly_plan_mode"] == "new"
    assert at.session_state["plan_prebuild_pinned_recipes"] == ["Test Soup"]
