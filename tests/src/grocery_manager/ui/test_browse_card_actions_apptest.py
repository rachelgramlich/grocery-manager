"""Browse: tapping a card flips it to Show ingredients / Open link / Add to weekly list."""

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
    CONTROL_BROWSE_CARD_INGREDIENTS,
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
    # Default filters (e.g. Has image) hide the photo-less test recipe; Reset shows all.
    at.button(key=control_streamlit_key(CONTROL_BROWSE_RESET)).click().run(timeout=120)
    apptest_assert_no_exception(at, context="browse page")
    return at


def test_card_shows_front_only_until_tapped() -> None:
    at = _open_browse()
    assert len(_buttons(at, CONTROL_BROWSE_CARD_OPEN)) == 1
    assert not _buttons(at, CONTROL_BROWSE_CARD_ADD)
    assert not _buttons(at, CONTROL_BROWSE_CARD_INGREDIENTS)


def test_tap_flips_card_to_three_actions_and_back() -> None:
    at = _open_browse()
    _buttons(at, CONTROL_BROWSE_CARD_OPEN)[0].click().run(timeout=120)
    apptest_assert_no_exception(at, context="open card")

    assert at.session_state[browse_session_open_card_key()] == "pytest-recipe-1"
    assert not _buttons(at, CONTROL_BROWSE_CARD_OPEN)
    ingredients = _buttons(at, CONTROL_BROWSE_CARD_INGREDIENTS)
    add = _buttons(at, CONTROL_BROWSE_CARD_ADD)
    assert [b.label for b in ingredients] == ["Show ingredients"]
    assert not ingredients[0].disabled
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


def test_show_ingredients_lists_notion_lines() -> None:
    at = _open_browse()
    _buttons(at, CONTROL_BROWSE_CARD_OPEN)[0].click().run(timeout=120)
    _buttons(at, CONTROL_BROWSE_CARD_INGREDIENTS)[0].click().run(timeout=120)
    apptest_assert_no_exception(at, context="show ingredients")
    blob = " ".join(m.value or "" for m in at.markdown)
    assert "<li>1 cup flour</li>" in blob
    captions = " ".join(c.value or "" for c in at.caption)
    assert "one ingredient per line" in captions


def test_add_to_weekly_list_confirms_and_closes_card() -> None:
    at = _open_browse()
    _buttons(at, CONTROL_BROWSE_CARD_OPEN)[0].click().run(timeout=120)
    _buttons(at, CONTROL_BROWSE_CARD_ADD)[0].click().run(timeout=120)
    apptest_assert_no_exception(at, context="add to week")
    assert at.success, "add confirmation missing"
    assert "Test Soup" in at.success[0].value
    assert browse_session_open_card_key() not in at.session_state
    assert _buttons(at, CONTROL_BROWSE_CARD_OPEN)


def _name_box(at):
    prefix = control_streamlit_key(CONTROL_BROWSE_SEARCH)
    return next(sb for sb in at.selectbox if str(sb.key).startswith(prefix))


def test_recipe_name_is_first_filter_and_suggests_names() -> None:
    at = _open_browse()
    box = _name_box(at)
    assert box.label == "Recipe name"
    assert at.selectbox[0].key == box.key, "Recipe name should be the first filter"
    assert box.options == ["Test Soup"]
    assert box.value is None
    assert box.proto.accept_new_options


def test_picking_a_suggested_name_narrows_grid() -> None:
    at = _open_browse()
    _name_box(at).set_value("Test Soup").run(timeout=120)
    apptest_assert_no_exception(at, context="pick suggestion")
    assert len(_buttons(at, CONTROL_BROWSE_CARD_OPEN)) == 1


def _filters_panel(at):
    panels = [e for e in at.expander if e.label == "Filters"]
    assert len(panels) == 1, "Filters panel missing"
    return panels[0]


def test_filters_panel_starts_collapsed_with_name_outside() -> None:
    at = _open_browse()
    panel = _filters_panel(at)
    assert panel.proto.expanded is False
    # Recipe name stays visible above the collapsed panel.
    assert not [sb for sb in panel.selectbox if sb.label == "Recipe name"]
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
