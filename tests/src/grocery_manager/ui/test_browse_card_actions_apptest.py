"""Browse: tapping a card flips it to View / Edit, Open link, Add to weekly list."""

from __future__ import annotations

from ui_source import apptest_assert_no_exception, apptest_open_page, apptest_start_app

from src.grocery_manager.ui.browse_logic import (
    browse_filters_panel_key,
    browse_session_open_card_key,
)
from src.grocery_manager.ui.ids import (
    CONTROL_BROWSE_APPLY,
    CONTROL_BROWSE_CARD_ADD,
    CONTROL_BROWSE_CARD_CLOSE,
    CONTROL_BROWSE_CARD_EDIT,
    CONTROL_BROWSE_CARD_OPEN,
    CONTROL_BROWSE_RESET,
    CONTROL_BROWSE_SEARCH,
    control_streamlit_key,
)
from src.grocery_manager.ui.views import PAGE_LABEL_BROWSE


def _buttons(at, control_id: str) -> list:
    prefix = control_streamlit_key(control_id)
    return [b for b in at.button if str(b.key).startswith(prefix)]


def _open_browse():
    at = apptest_start_app(timeout=120)
    apptest_open_page(at, PAGE_LABEL_BROWSE, timeout=120)
    apptest_assert_no_exception(at, context="browse page")
    return at


def test_card_shows_front_only_until_tapped() -> None:
    at = _open_browse()
    assert len(_buttons(at, CONTROL_BROWSE_CARD_OPEN)) == 1
    assert not _buttons(at, CONTROL_BROWSE_CARD_ADD)
    assert not _buttons(at, CONTROL_BROWSE_CARD_EDIT)


def test_tap_flips_card_to_three_actions_and_back() -> None:
    at = _open_browse()
    _buttons(at, CONTROL_BROWSE_CARD_OPEN)[0].click().run(timeout=120)
    apptest_assert_no_exception(at, context="open card")

    assert at.session_state[browse_session_open_card_key()] == "pytest-recipe-1"
    assert not _buttons(at, CONTROL_BROWSE_CARD_OPEN)
    edit = _buttons(at, CONTROL_BROWSE_CARD_EDIT)
    add = _buttons(at, CONTROL_BROWSE_CARD_ADD)
    assert [b.label for b in edit] == ["View / Edit"]
    assert not edit[0].disabled
    assert [b.label for b in add] == ["Add to weekly list"]
    assert not add[0].disabled

    # The test recipe has no link, so Open link renders greyed out.
    link_buttons = [el for el in at.get("link_button") if getattr(el, "proto", None) is not None]
    assert link_buttons, "Open link button missing"
    assert link_buttons[0].proto.label == "Open link"
    assert link_buttons[0].proto.disabled

    _buttons(at, CONTROL_BROWSE_CARD_CLOSE)[0].click().run(timeout=120)
    apptest_assert_no_exception(at, context="close card")
    assert _buttons(at, CONTROL_BROWSE_CARD_OPEN)
    assert not _buttons(at, CONTROL_BROWSE_CARD_ADD)


def test_add_to_weekly_list_confirms_and_closes_card() -> None:
    at = _open_browse()
    _buttons(at, CONTROL_BROWSE_CARD_OPEN)[0].click().run(timeout=120)
    _buttons(at, CONTROL_BROWSE_CARD_ADD)[0].click().run(timeout=120)
    apptest_assert_no_exception(at, context="add to week")
    assert at.success, "add confirmation missing"
    assert "Test Soup" in at.success[0].value
    assert browse_session_open_card_key() not in at.session_state
    assert _buttons(at, CONTROL_BROWSE_CARD_OPEN)


def _search_box(at):
    prefix = control_streamlit_key(CONTROL_BROWSE_SEARCH)
    return next(box for box in at.text_input if str(box.key).startswith(prefix))


def test_search_narrows_the_grid_and_says_when_nothing_matches() -> None:
    at = _open_browse()
    _search_box(at).set_value("soup test").run(timeout=120)
    apptest_assert_no_exception(at, context="search")
    assert len(_buttons(at, CONTROL_BROWSE_CARD_OPEN)) == 1
    _search_box(at).set_value("xyzzyq").run(timeout=120)
    assert not _buttons(at, CONTROL_BROWSE_CARD_OPEN)
    assert "No recipes match" in " ".join(m.value or "" for m in at.markdown)


def test_search_with_an_extra_word_shows_the_closest_recipe() -> None:
    at = _open_browse()
    _search_box(at).set_value("soup zucchini").run(timeout=120)
    assert len(_buttons(at, CONTROL_BROWSE_CARD_OPEN)) == 1
    assert "closest names" in " ".join(c.value or "" for c in at.caption)


def _filters_panel(at):
    panels = [e for e in at.expander if e.label == "Filters"]
    assert len(panels) == 1, "Filters panel missing"
    return panels[0]


def test_filters_panel_starts_collapsed_with_search_outside() -> None:
    at = _open_browse()
    panel = _filters_panel(at)
    assert panel.proto.expanded is False
    # Search stays visible above the collapsed panel.
    assert _search_box(at).key not in {box.key for box in panel.text_input}
    assert [b for b in panel.button if b.label == "Apply filters"]


def test_apply_and_reset_re_render_filters_panel_collapsed() -> None:
    at = _open_browse()
    # A new panel key makes the browser mount a fresh, collapsed panel.
    before = browse_filters_panel_key(at.session_state)
    at.button(key=control_streamlit_key(CONTROL_BROWSE_APPLY)).click().run(timeout=120)
    apptest_assert_no_exception(at, context="apply")
    after_apply = browse_filters_panel_key(at.session_state)
    assert after_apply != before
    assert _filters_panel(at).proto.expanded is False
    at.button(key=control_streamlit_key(CONTROL_BROWSE_RESET)).click().run(timeout=120)
    assert browse_filters_panel_key(at.session_state) not in {before, after_apply}
