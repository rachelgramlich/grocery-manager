"""Notion databases for pantry staples, recurring items, and weekly meal plans."""

from __future__ import annotations

__all__ = [
    "NotionPantryDB",
    "NotionRecurringDB",
    "NotionWeeklyPlansDB",
    "PantryEntry",
]

from dataclasses import dataclass
from datetime import date

from src.grocery_manager.config import Config, load_config
from src.grocery_manager.integrations.notion.recipes import (
    NotionRecipesDB,
    Recipe,
    recipe_lookup_key,
)
from src.grocery_manager.integrations.notion.table import NotionDatabase, NotionPageRow
from src.grocery_manager.planning.saved_weekly_plans import (
    PlanSaveOutcome,
    SavedWeeklyPlan,
    SaveWeekChoice,
    WeeklyPlanSaveResult,
    canonical_plan_name,
    normalize_recipe_names,
    saved_plan_week_start,
)
from src.grocery_manager.shopping.pantry import (
    DEFAULT_EMPTY_PANTRY_LINES,
    PantrySection,
    parse_pantry_file_from_lines,
)
from src.grocery_manager.shopping.pantry_matching import _matches_pantry_search
from src.grocery_manager.shopping.store_aisles import (
    aisle_label,
    classify_aisle,
    load_store_aisles,
)

PANTRY_NAME_COLUMN = "Name"
RECURRING_NAME_COLUMN = "Name"


PLAN_NAME_COLUMN = "Name"
PLAN_WEEK_START_COLUMN = "Week start"
PLAN_RECIPES_COLUMN = "Recipes"


def _prefer_plan_for_week(plans: list[SavedWeeklyPlan], week_start: date) -> SavedWeeklyPlan | None:
    """Pick one plan row when Notion has duplicates for the same week (legacy data)."""
    week_plans = [plan for plan in plans if plan.week_start == week_start]
    if not week_plans:
        return None
    expected = canonical_plan_name(week_start)
    for plan in week_plans:
        if plan.name == expected:
            return plan
    return week_plans[0]


def _dedupe_plans_by_week(plans: list[SavedWeeklyPlan]) -> list[SavedWeeklyPlan]:
    by_week: dict[date, SavedWeeklyPlan] = {}
    for plan in sorted(
        plans,
        key=lambda p: (p.name == canonical_plan_name(p.week_start), p.name),
    ):
        by_week[plan.week_start] = plan
    return sorted(by_week.values(), key=lambda plan: plan.week_start, reverse=True)


def _section_header(label: str | None) -> str | None:
    if not label or not str(label).strip():
        return None
    text = str(label).strip()
    if text.startswith("#"):
        return text
    return f"# --- {text} ---"


@dataclass(frozen=True)
class PantryEntry:
    """A pantry row: just the item. Aisles come from the built-in list, never Pantry."""

    page_id: str
    name: str


class NotionPantryDB:
    def __init__(self, config: Config | None = None) -> None:
        cfg = config or load_config()
        db_id = cfg.notion_pantry_database_id
        if not db_id:
            raise ValueError("NOTION_PANTRY_DATABASE_ID is required")
        self._db = NotionDatabase(cfg, db_id)

    def load_item_names(self) -> set[str]:
        return {entry.name.strip().lower() for entry in self.list_entries() if entry.name.strip()}

    def list_entries(self) -> list[PantryEntry]:
        rows = self._db.query_all_pages()
        entries: list[PantryEntry] = []
        for row in rows:
            name = self._db.read(row, PANTRY_NAME_COLUMN)
            if not name or not str(name).strip():
                continue
            entries.append(PantryEntry(page_id=row.page_id, name=str(name).strip()))
        return entries

    def load_as_pantry_lines(self) -> tuple[list[str], list[PantrySection]]:
        entries = self.list_entries()
        if not entries:
            lines = list(DEFAULT_EMPTY_PANTRY_LINES)
            return lines, [PantrySection(header="# --- Uncategorized ---")]

        cfg = load_store_aisles()
        by_aisle: dict[str, list[PantryEntry]] = {aisle: [] for aisle in cfg.aisle_order}
        for entry in entries:
            aisle = classify_aisle(entry.name, config=cfg)
            by_aisle.setdefault(aisle, []).append(entry)

        lines: list[str] = []
        for aisle_id in cfg.aisle_order:
            group = by_aisle.get(aisle_id, [])
            if not group:
                continue
            label = aisle_label(aisle_id, config=cfg)
            lines.append(_section_header(label) or f"# --- {label} ---")
            for entry in sorted(group, key=lambda e: e.name.lower()):
                lines.append(entry.name)
        if not lines:
            lines = ["# --- Uncategorized ---"]
        return parse_pantry_file_from_lines(lines)

    def sync_from_lines(self, lines: list[str]) -> None:
        """Replace Notion pantry rows to match in-memory pantry file lines (names only)."""
        _, sections = parse_pantry_file_from_lines(lines)
        desired = [item.strip() for section in sections for _idx, item in section.items]

        existing = self.list_entries()
        by_name: dict[str, PantryEntry] = {e.name.strip().lower(): e for e in existing}
        seen: set[str] = set()

        for name in desired:
            key = name.lower()
            if not key or key in seen:
                continue
            seen.add(key)
            if key not in by_name:
                self._db.create_page(self._db.property_payload(PANTRY_NAME_COLUMN, name))

        for entry in existing:
            if entry.name.strip().lower() not in seen:
                self._db.archive_page(entry.page_id)

    def append_item(self, name: str) -> bool:
        """Add *name* to the pantry. Returns False when empty or already there."""
        cleaned = name.strip()
        if not cleaned:
            return False
        key = cleaned.lower()
        if any(e.name.strip().lower() == key for e in self.list_entries()):
            return False
        self._db.create_page(self._db.property_payload(PANTRY_NAME_COLUMN, cleaned))
        return True

    def remove_item_by_name(self, search: str) -> bool:
        lowered = search.strip()
        if not lowered:
            return False
        for entry in self.list_entries():
            if _matches_pantry_search(lowered, entry.name):
                self._db.archive_page(entry.page_id)
                return True
        return False


class NotionRecurringDB:
    def __init__(self, config: Config | None = None) -> None:
        cfg = config or load_config()
        db_id = cfg.notion_recurring_weekly_database_id
        if not db_id:
            raise ValueError("NOTION_RECURRING_WEEKLY_DATABASE_ID is required")
        self._db = NotionDatabase(cfg, db_id)

    def load_items(self) -> list[str]:
        rows = self._db.query_all_pages()
        items: list[str] = []
        for row in rows:
            name = self._db.read(row, RECURRING_NAME_COLUMN)
            if name and str(name).strip():
                items.append(str(name).strip())
        return items

    def replace_all(self, items: list[str]) -> None:
        cleaned = [item.strip() for item in items if item.strip()]
        existing = self._load_rows_by_name()
        seen: set[str] = set()
        for item in cleaned:
            key = item.lower()
            if key in seen:
                continue
            seen.add(key)
            if key not in existing:
                self._db.create_page(self._db.property_payload(RECURRING_NAME_COLUMN, item))
        for key, row in existing.items():
            if key not in seen:
                self._db.archive_page(row.page_id)

    def append_item(self, name: str) -> bool:
        cleaned = name.strip()
        if not cleaned:
            return False
        if any(existing.lower() == cleaned.lower() for existing in self.load_items()):
            return False
        self._db.create_page(self._db.property_payload(RECURRING_NAME_COLUMN, cleaned))
        return True

    def remove_item(self, search: str) -> bool:
        lowered = search.strip().lower()
        if not lowered:
            return False
        for row in self._load_rows_by_name().values():
            name = self._db.read(row, RECURRING_NAME_COLUMN)
            if name and str(name).strip().lower() == lowered:
                self._db.archive_page(row.page_id)
                return True
        return False

    def _load_rows_by_name(self) -> dict[str, NotionPageRow]:
        rows = self._db.query_all_pages()
        by_name: dict[str, NotionPageRow] = {}
        for row in rows:
            name = self._db.read(row, RECURRING_NAME_COLUMN)
            if name and str(name).strip():
                by_name[str(name).strip().lower()] = row
        return by_name


class NotionWeeklyPlansDB:
    def __init__(
        self,
        config: Config | None = None,
        *,
        recipes_db: NotionRecipesDB | None = None,
    ) -> None:
        cfg = config or load_config()
        db_id = cfg.notion_weekly_meal_plans_database_id
        if not db_id:
            raise ValueError("NOTION_WEEKLY_MEAL_PLANS_DATABASE_ID is required")
        self._db = NotionDatabase(cfg, db_id)
        self._recipes_db = recipes_db or NotionRecipesDB(cfg)

    def list_plans(
        self,
        *,
        recipe_names_by_page_id: dict[str, str] | None = None,
    ) -> list[SavedWeeklyPlan]:
        recipe_names_by_id = (
            recipe_names_by_page_id
            if recipe_names_by_page_id is not None
            else self._recipe_names_by_page_id()
        )
        plans = self._plans_from_rows(self._db.query_all_pages(), recipe_names_by_id)
        return _dedupe_plans_by_week(plans)

    def delete_plan(self, page_id: str) -> None:
        """Move a saved plan to Notion's trash (recoverable there for 30 days)."""
        self._db.archive_page(page_id)

    def load_plan_recipes(self, plan_name: str) -> list[str]:
        for plan in self.list_plans():
            if plan.name == plan_name:
                return list(plan.recipes)
        return []

    def find_plan_for_week(self, week_start: date) -> SavedWeeklyPlan | None:
        recipe_names_by_id = self._recipe_names_by_page_id()
        week_filter = {
            "property": PLAN_WEEK_START_COLUMN,
            "date": {"equals": week_start.isoformat()},
        }
        plans = self._plans_from_rows(
            self._db.query_all_pages(filter=week_filter),
            recipe_names_by_id,
        )
        return _prefer_plan_for_week(plans, week_start)

    def ensure_plan(
        self,
        recipe_names: list[str],
        *,
        reference_date: date | None = None,
        week_choice: SaveWeekChoice | None = None,
        cached_recipes: list[Recipe] | None = None,
    ) -> WeeklyPlanSaveResult:
        from datetime import UTC, datetime

        when = reference_date or datetime.now(tz=UTC).date()
        week_start = saved_plan_week_start(when, week_choice=week_choice)
        recipes = normalize_recipe_names(recipe_names)
        if not recipes:
            raise ValueError("recipe_names must not be empty")

        if cached_recipes is not None:
            recipe_rows = cached_recipes
        else:
            recipe_rows = self._recipes_db.query_recipes()
        recipe_names_by_id = {recipe.page_id: recipe.name for recipe in recipe_rows}
        page_id_by_name = {recipe_lookup_key(recipe.name): recipe.page_id for recipe in recipe_rows}

        week_filter = {
            "property": PLAN_WEEK_START_COLUMN,
            "date": {"equals": week_start.isoformat()},
        }
        plans = self._plans_from_rows(
            self._db.query_all_pages(filter=week_filter),
            recipe_names_by_id,
        )
        canonical = _prefer_plan_for_week(plans, week_start)
        previous = canonical.recipes if canonical is not None else ()

        if canonical is not None and canonical.recipes == recipes:
            return WeeklyPlanSaveResult(canonical, "unchanged", previous)

        relation_ids: list[str] = []
        for recipe_name in recipes:
            page_id = page_id_by_name.get(recipe_lookup_key(recipe_name))
            if page_id:
                relation_ids.append(page_id)

        name = canonical_plan_name(week_start)
        props = {
            **self._db.property_payload(PLAN_NAME_COLUMN, name),
            **self._db.property_payload(PLAN_WEEK_START_COLUMN, week_start.isoformat()),
            **self._db.property_payload(PLAN_RECIPES_COLUMN, relation_ids),
        }

        if canonical is not None and canonical.page_id:
            row = self._db.update_page(canonical.page_id, props)
            outcome: PlanSaveOutcome = "updated"
        else:
            row = self._db.create_page(props)
            outcome = "created"

        plan = self._row_to_plan(row, recipe_names_by_id)
        if plan is None:
            raise RuntimeError("Failed to read plan after Notion write")
        return WeeklyPlanSaveResult(plan, outcome, previous)

    def _plans_from_rows(
        self,
        rows: list[NotionPageRow],
        recipe_names_by_id: dict[str, str],
    ) -> list[SavedWeeklyPlan]:
        plans: list[SavedWeeklyPlan] = []
        for row in rows:
            plan = self._row_to_plan(row, recipe_names_by_id)
            if plan is not None:
                plans.append(plan)
        return plans

    def _row_to_plan(
        self,
        row: NotionPageRow,
        recipe_names_by_id: dict[str, str],
    ) -> SavedWeeklyPlan | None:
        name = self._db.read(row, PLAN_NAME_COLUMN)
        if not name or not str(name).strip():
            return None
        week_raw = self._db.read(row, PLAN_WEEK_START_COLUMN)
        try:
            week_start = date.fromisoformat(str(week_raw).strip())
        except (TypeError, ValueError):
            return None
        relation_ids = self._db.read(row, PLAN_RECIPES_COLUMN) or []
        recipe_names: list[str] = []
        for page_id in relation_ids:
            recipe_name = recipe_names_by_id.get(page_id)
            if recipe_name:
                recipe_names.append(recipe_name)
        return SavedWeeklyPlan(
            week_start=week_start,
            name=str(name).strip(),
            recipes=tuple(recipe_names),
            page_id=row.page_id,
        )

    def _recipe_names_by_page_id(self) -> dict[str, str]:
        return {recipe.page_id: recipe.name for recipe in self._recipes_db.query_recipes()}

    def _recipe_page_ids_for_names(self, recipe_names: tuple[str, ...]) -> list[str]:
        recipes = self._recipes_db.query_recipes()
        by_name = {recipe_lookup_key(recipe.name): recipe.page_id for recipe in recipes}
        ids: list[str] = []
        for name in recipe_names:
            page_id = by_name.get(recipe_lookup_key(name))
            if page_id:
                ids.append(page_id)
        return ids
