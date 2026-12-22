"""Weekly tab step rail, block state, and expand/collapse hooks (#328)."""

from __future__ import annotations

import json
from contextlib import contextmanager
from enum import StrEnum
from typing import TYPE_CHECKING, Literal

import streamlit as st

from src.grocery_manager.ui.ids import (
    BLOCK_WEEKLY_GROCERY_PRE_BUILD,
    BLOCK_WEEKLY_MEALS,
    BLOCK_WEEKLY_PLAN_START,
)
from src.grocery_manager.ui.views.weekly_plan.state import (
    _DEV_PLAN_MEALS_ACK_FP_KEY,
    _plan_meals_step_done,
    _quick_list_mode,
    _weekly_plan_mode,
)

if TYPE_CHECKING:
    from collections.abc import Iterator

WEEKLY_EXPANDED_STEP_KEY = "weekly_expanded_step"
WEEKLY_SCROLL_TARGET_KEY = "weekly_scroll_target"

WeeklyStepState = Literal["active", "done", "upcoming"]


class WeeklyRailStep(StrEnum):
    GET_STARTED = "get_started"
    PLAN_MEALS = "plan_meals"
    GROCERY_LIST = "grocery_list"


RAIL_STEP_LABELS: dict[WeeklyRailStep, str] = {
    WeeklyRailStep.GET_STARTED: "Get started",
    WeeklyRailStep.PLAN_MEALS: "Plan meals",
    WeeklyRailStep.GROCERY_LIST: "Grocery list",
}

RAIL_STEP_ORDER: tuple[WeeklyRailStep, ...] = (
    WeeklyRailStep.GET_STARTED,
    WeeklyRailStep.PLAN_MEALS,
    WeeklyRailStep.GROCERY_LIST,
)

_BLOCK_ID_BY_STEP: dict[WeeklyRailStep, str] = {
    WeeklyRailStep.GET_STARTED: BLOCK_WEEKLY_PLAN_START,
    WeeklyRailStep.PLAN_MEALS: BLOCK_WEEKLY_MEALS,
    WeeklyRailStep.GROCERY_LIST: BLOCK_WEEKLY_GROCERY_PRE_BUILD,
}


def weekly_plan_has_started() -> bool:
    return _weekly_plan_mode() is not None


def _get_started_done() -> bool:
    return weekly_plan_has_started()


def _plan_meals_done(recipe_names: list[str]) -> bool:
    return _plan_meals_step_done(recipe_names)


def _grocery_list_done() -> bool:
    return bool(st.session_state.get("grocery_result"))


def _grocery_in_progress() -> bool:
    return _grocery_list_done() or st.session_state.get("grocery_per_recipe_review") is not None


def _natural_active_step(*, recipe_names: list[str]) -> WeeklyRailStep:
    if not _get_started_done():
        return WeeklyRailStep.GET_STARTED
    if not _plan_meals_done(recipe_names) and not _grocery_in_progress():
        return WeeklyRailStep.PLAN_MEALS
    if not _grocery_list_done():
        return WeeklyRailStep.GROCERY_LIST
    return WeeklyRailStep.GROCERY_LIST


def weekly_step_state(step: WeeklyRailStep, *, recipe_names: list[str]) -> WeeklyStepState:
    if step == WeeklyRailStep.GET_STARTED:
        return "done" if _get_started_done() else "active"

    if not _get_started_done():
        return "upcoming"

    active = _natural_active_step(recipe_names=recipe_names)

    if step == WeeklyRailStep.PLAN_MEALS:
        if _plan_meals_done(recipe_names):
            return "done"
        return "active" if active == step else "upcoming"

    if _grocery_list_done():
        return "done"
    if not recipe_names and not _grocery_in_progress() and not _quick_list_mode():
        return "upcoming"
    return "active" if active == step else "upcoming"


def effective_expanded_step(*, recipe_names: list[str]) -> WeeklyRailStep:
    stored = st.session_state.get(WEEKLY_EXPANDED_STEP_KEY)
    if stored in WeeklyRailStep._value2member_map_:
        return WeeklyRailStep(stored)
    return _natural_active_step(recipe_names=recipe_names)


def set_expanded_step(step: WeeklyRailStep) -> None:
    st.session_state[WEEKLY_EXPANDED_STEP_KEY] = step.value


def clear_expanded_step_override() -> None:
    st.session_state.pop(WEEKLY_EXPANDED_STEP_KEY, None)


def collapse_after_plan_saved_to_notion() -> None:
    """Drop rail expand override so plan meals collapses and grocery step opens (#329)."""
    clear_expanded_step_override()


def queue_weekly_scroll(block_id: str) -> None:
    """Scroll to a block anchor on the next run (see ``render_weekly_scroll_into_view``)."""
    st.session_state[WEEKLY_SCROLL_TARGET_KEY] = block_id


def render_weekly_sub_block_anchor(block_id: str) -> None:
    """Hidden marker for grocery sub-stages within a rail step."""
    st.markdown(
        (
            f'<p class="gw-weekly-sub-block-anchor" '
            f'data-gw-block-id="{block_id}" '
            f'aria-hidden="true"></p>'
        ),
        unsafe_allow_html=True,
    )


def grocery_rail_subcaption() -> str | None:
    if st.session_state.get("grocery_result"):
        return "Your list"
    if st.session_state.get("grocery_per_recipe_review") is not None:
        return "Review ingredients"
    return None


def render_weekly_scroll_into_view() -> None:
    block_id = st.session_state.pop(WEEKLY_SCROLL_TARGET_KEY, None)
    if not block_id:
        return
    payload = json.dumps(block_id)
    st.iframe(
        f"""
        <script>
        (function () {{
          const blockId = {payload};
          function findAnchor() {{
            return document.parentDocument.querySelector(
              'p.gw-weekly-sub-block-anchor[data-gw-block-id="' + blockId + '"],' +
              'p.gw-weekly-block-anchor[data-gw-block-id="' + blockId + '"]'
            );
          }}
          function scrollTarget() {{
            const anchor = findAnchor();
            if (!anchor) {{
              return false;
            }}
            const block = anchor.closest('[data-testid="stVerticalBlock"]');
            if (block) {{
              block.scrollIntoView({{ behavior: 'smooth', block: 'start' }});
              return true;
            }}
            return false;
          }}
          if (!scrollTarget()) {{
            let tries = 0;
            const timer = setInterval(function () {{
              tries += 1;
              if (scrollTarget() || tries > 25) {{
                clearInterval(timer);
              }}
            }}, 100);
          }}
        }})();
        </script>
        """,
        height=1,
    )


def _render_block_anchor(
    step: WeeklyRailStep,
    *,
    state: WeeklyStepState,
    expanded: bool,
) -> None:
    block_id = _BLOCK_ID_BY_STEP[step]
    expanded_attr = "true" if expanded else "false"
    st.markdown(
        (
            f'<p class="gw-weekly-block-anchor" '
            f'data-gw-weekly-step="{step.value}" '
            f'data-gw-block-id="{block_id}" '
            f'data-gw-weekly-state="{state}" '
            f'data-gw-weekly-expanded="{expanded_attr}" '
            f'aria-hidden="true"></p>'
        ),
        unsafe_allow_html=True,
    )


def _render_collapsed_summary(step: WeeklyRailStep) -> None:
    if step == WeeklyRailStep.GET_STARTED:
        # Done get-started is rail-only (no summary above Plan meals).
        return

    if step == WeeklyRailStep.PLAN_MEALS:
        saved = st.session_state.get("weekly_plan_last_saved_name")
        if saved:
            st.caption(f"Plan saved to Notion ({saved}). Expand to edit meals.")
        elif _weekly_plan_mode() == "dev" and st.session_state.get(_DEV_PLAN_MEALS_ACK_FP_KEY):
            st.caption("Meals ready in dev mode (not saved to Notion). Expand to edit.")
        else:
            st.caption("Meals in progress. Expand to edit your plan.")
        return

    if step == WeeklyRailStep.GROCERY_LIST:
        if _grocery_list_done():
            st.caption("Grocery list built. Expand to review or copy.")
        elif st.session_state.get("grocery_per_recipe_review") is not None:
            st.caption("Review ingredients, then build your final list.")
        else:
            st.caption("Build your grocery list when meals are ready.")


@contextmanager
def weekly_step_block(
    step: WeeklyRailStep,
    *,
    recipe_names: list[str],
) -> Iterator[bool]:
    """Render a weekly block shell; yield True when the full body should render."""
    expanded_step = effective_expanded_step(recipe_names=recipe_names)
    state = weekly_step_state(step, recipe_names=recipe_names)
    expanded = step == expanded_step
    container_key = f"weekly_block_{step.value}"
    with st.container(key=container_key):
        _render_block_anchor(step, state=state, expanded=expanded)
        if expanded:
            yield True
        elif state == "done":
            _render_collapsed_summary(step)
            yield False
        elif state == "upcoming":
            st.caption("Complete the earlier step to unlock this section.")
            yield False
        else:
            _render_collapsed_summary(step)
            yield False


def _rail_segment_state(
    step: WeeklyRailStep,
    *,
    recipe_names: list[str],
    expanded_step: WeeklyRailStep,
) -> WeeklyStepState:
    state = weekly_step_state(step, recipe_names=recipe_names)
    if step == expanded_step and state != "upcoming":
        return "active"
    return state


def render_weekly_step_rail(*, recipe_names: list[str]) -> None:
    """Progress rail (quick lists skip Plan meals); clicking a segment expands that block."""
    if not weekly_plan_has_started():
        return

    expanded_step = effective_expanded_step(recipe_names=recipe_names)
    st.markdown('<p class="gw-weekly-rail-anchor" aria-hidden="true"></p>', unsafe_allow_html=True)
    subcaption = grocery_rail_subcaption()
    if subcaption:
        st.caption(subcaption)
    with st.container(key="weekly_step_rail"):
        steps = [
            step
            for step in RAIL_STEP_ORDER
            if not (step == WeeklyRailStep.PLAN_MEALS and _quick_list_mode())
        ]
        cols = st.columns(len(steps))
        for col, step in zip(cols, steps, strict=True):
            segment_state = _rail_segment_state(
                step,
                recipe_names=recipe_names,
                expanded_step=expanded_step,
            )
            label = RAIL_STEP_LABELS[step]
            prefix = "✓ " if segment_state == "done" else ""
            with col:
                if st.button(
                    f"{prefix}{label}",
                    key=f"weekly_rail_{step.value}",
                    use_container_width=True,
                    type="primary" if segment_state == "active" else "secondary",
                ):
                    set_expanded_step(step)
                    queue_weekly_scroll(_BLOCK_ID_BY_STEP[step])
                    st.rerun()
