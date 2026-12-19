"""Notion database for weekly grocery list build debug logs (one row per build).

Only the weekly grocery list flow writes here today; other app surfaces do not log yet.
"""

from __future__ import annotations

__all__ = [
    "LIST_LOG_AISLE_ITEMS_COLUMN",
    "LIST_LOG_BUILT_AT_COLUMN",
    "LIST_LOG_JSON_COLUMN",
    "LIST_LOG_MEALS_COLUMN",
    "LIST_LOG_NAME_COLUMN",
    "LIST_LOG_NEEDS_AISLE_FIXES_COLUMN",
    "LIST_LOG_TYPE_VALUE",
    "WEEKLY_LIST_LOG_TITLE_PREFIX",
    "FlaggedListLog",
    "NotionListDebugLogsDB",
    "list_log_notion_title",
    "persist_list_log_to_notion",
]

import logging
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any

from src.grocery_manager.config import Config, load_config
from src.grocery_manager.integrations.notion.recipes import notion_page_url
from src.grocery_manager.integrations.notion.table import NotionDatabase
from src.grocery_manager.integrations.notion_io_errors import NOTION_BOUNDARY_ERRORS
from src.grocery_manager.shopping.list_log import dump_list_log

LIST_LOG_NAME_COLUMN = "Name"
LIST_LOG_BUILT_AT_COLUMN = "Built at"
LIST_LOG_MEALS_COLUMN = "Meals"
LIST_LOG_JSON_COLUMN = "Log JSON"
LIST_LOG_TYPE_COLUMNS = ("Type", "Surface")
LIST_LOG_TYPE_VALUE = "weekly grocery list"
WEEKLY_LIST_LOG_TITLE_PREFIX = "[weekly list]"
# "Flag for aisle fixes": a checkbox plus the list as plain lines, so flagged lists can be
# fetched and fixed in one go (the app adds both columns the first time it flags a list).
LIST_LOG_NEEDS_AISLE_FIXES_COLUMN = "Needs aisle fixes"
LIST_LOG_AISLE_ITEMS_COLUMN = "Grocery list"


@dataclass(frozen=True)
class FlaggedListLog:
    page_id: str
    title: str
    items: tuple[str, ...]


_LOG = logging.getLogger(__name__)


def list_log_notion_title(log: dict[str, Any]) -> str:
    """Short title for the Notion row (timestamp + meal names)."""
    meals = [str(entry.get("name") or "").strip() for entry in log.get("meals", [])]
    meals = [name for name in meals if name]
    created = str(log.get("created_at") or "")
    try:
        dt = datetime.fromisoformat(created)
        stamp = dt.astimezone(UTC).strftime("%Y-%m-%d %H:%M UTC")
    except ValueError:
        stamp = created[:19] if created else "Grocery list build"
    if not meals:
        body = stamp
    else:
        preview = ", ".join(meals[:3])
        if len(meals) > 3:
            preview = f"{preview} (+{len(meals) - 3} more)"
        body = f"{stamp} · {preview}"
    title = f"{WEEKLY_LIST_LOG_TITLE_PREFIX} {body}"
    return title[:2000]


class NotionListDebugLogsDB:
    """Append/update rows in the household list-debug-log database."""

    def __init__(self, config: Config | None = None) -> None:
        cfg = config or load_config()
        db_id = cfg.notion_debug_logs_database_id
        if not db_id:
            raise ValueError("NOTION_DEBUG_LOGS_DATABASE_ID is required")
        self._db = NotionDatabase(cfg, db_id)
        for column in (LIST_LOG_NAME_COLUMN, LIST_LOG_JSON_COLUMN):
            if column not in self._db.column_types:
                raise ValueError(
                    f"List debug log database needs a {column!r} column "
                    f"(found: {sorted(self._db.column_types)})",
                )
        json_type = self._db.column_types.get(LIST_LOG_JSON_COLUMN, "")
        if json_type not in ("rich_text", "text"):
            raise ValueError(
                f"List debug log {LIST_LOG_JSON_COLUMN!r} must be Notion Text "
                f"(API type rich_text or text; found {json_type!r}). Wrong types "
                "(e.g. URL) save empty values. Show the column in your database view.",
            )

    def save_log(self, log: dict[str, Any]) -> str:
        payload_json = dump_list_log(log)
        if len(payload_json.strip()) < 2:
            raise ValueError("Refusing to save an empty grocery list debug log to Notion")
        row = self._db.create_page(self._properties_for_log(log))
        return row.page_id

    def update_log(self, page_id: str, log: dict[str, Any]) -> None:
        props: dict[str, Any] = {}
        props.update(self._db.property_payload(LIST_LOG_JSON_COLUMN, dump_list_log(log)))
        if LIST_LOG_MEALS_COLUMN in self._db.column_types:
            props.update(self._db.property_payload(LIST_LOG_MEALS_COLUMN, _meals_summary(log)))
        self._db.update_page(page_id, props)

    # --- aisle-fix flags ---------------------------------------------------------------

    def _ensure_flag_columns(self) -> None:
        missing: dict[str, Any] = {}
        if LIST_LOG_NEEDS_AISLE_FIXES_COLUMN not in self._db.column_types:
            missing[LIST_LOG_NEEDS_AISLE_FIXES_COLUMN] = {"checkbox": {}}
        if LIST_LOG_AISLE_ITEMS_COLUMN not in self._db.column_types:
            missing[LIST_LOG_AISLE_ITEMS_COLUMN] = {"rich_text": {}}
        if missing:
            self._db.update_data_source_properties(missing)

    def flag_for_aisle_fixes(
        self,
        items: list[str],
        *,
        page_id: str | None = None,
        log: dict[str, Any] | None = None,
    ) -> str:
        """Tick "Needs aisle fixes" on this list's log row (creating the row if needed)."""
        self._ensure_flag_columns()
        props: dict[str, Any] = {}
        props.update(self._db.property_payload(LIST_LOG_NEEDS_AISLE_FIXES_COLUMN, value=True))
        props.update(
            self._db.property_payload(LIST_LOG_AISLE_ITEMS_COLUMN, "\n".join(items)),
        )
        if page_id:
            self._db.update_page(page_id, props)
            return page_id
        base = (
            self._properties_for_log(log)
            if log
            else {
                **self._db.property_payload(
                    LIST_LOG_NAME_COLUMN, f"{WEEKLY_LIST_LOG_TITLE_PREFIX} flagged list"
                ),
            }
        )
        return self._db.create_page({**base, **props}).page_id

    def flagged_lists(self) -> list[FlaggedListLog]:
        """Every log row still flagged "Needs aisle fixes"."""
        if LIST_LOG_NEEDS_AISLE_FIXES_COLUMN not in self._db.column_types:
            return []
        rows = self._db.query_all_pages(
            filter={
                "property": LIST_LOG_NEEDS_AISLE_FIXES_COLUMN,
                "checkbox": {"equals": True},
            },
        )
        flagged: list[FlaggedListLog] = []
        for row in rows:
            text = str(self._db.read(row, LIST_LOG_AISLE_ITEMS_COLUMN) or "")
            items = tuple(line.strip() for line in text.splitlines() if line.strip())
            title = str(self._db.read(row, LIST_LOG_NAME_COLUMN) or "").strip()
            flagged.append(FlaggedListLog(page_id=row.page_id, title=title, items=items))
        return flagged

    def clear_aisle_fix_flag(self, page_id: str) -> None:
        self._db.update_page(
            page_id,
            self._db.property_payload(LIST_LOG_NEEDS_AISLE_FIXES_COLUMN, value=False),
        )

    def _properties_for_log(self, log: dict[str, Any]) -> dict[str, Any]:
        props: dict[str, Any] = {}
        props.update(self._db.property_payload(LIST_LOG_NAME_COLUMN, list_log_notion_title(log)))
        props.update(self._db.property_payload(LIST_LOG_JSON_COLUMN, dump_list_log(log)))
        if LIST_LOG_BUILT_AT_COLUMN in self._db.column_types:
            props.update(
                self._db.property_payload(
                    LIST_LOG_BUILT_AT_COLUMN,
                    _built_at_date(log.get("created_at")),
                ),
            )
        if LIST_LOG_MEALS_COLUMN in self._db.column_types:
            props.update(self._db.property_payload(LIST_LOG_MEALS_COLUMN, _meals_summary(log)))
        props.update(_optional_type_property(self._db))
        return props


def _optional_type_property(db: NotionDatabase) -> dict[str, Any]:
    for column in LIST_LOG_TYPE_COLUMNS:
        if column in db.column_types:
            return db.property_payload(column, LIST_LOG_TYPE_VALUE)
    return {}


def _meals_summary(log: dict[str, Any]) -> str:
    names = [str(entry.get("name") or "").strip() for entry in log.get("meals", [])]
    names = [name for name in names if name]
    return ", ".join(names)


def _built_at_date(created_at: object) -> str | None:
    if not created_at:
        return None
    try:
        dt = datetime.fromisoformat(str(created_at))
        return dt.astimezone(UTC).date().isoformat()
    except ValueError:
        return None


def persist_list_log_to_notion(
    log: dict[str, Any],
    *,
    config: Config | None = None,
    page_id: str | None = None,
) -> tuple[str | None, str | None]:
    """Write or refresh the log in Notion. Returns ``(page_id, url)``; never raises."""
    try:
        db = NotionListDebugLogsDB(config)
        if page_id:
            db.update_log(page_id, log)
            return page_id, notion_page_url(page_id)
        new_id = db.save_log(log)
        return new_id, notion_page_url(new_id)
    except NOTION_BOUNDARY_ERRORS:
        _LOG.warning("Could not persist grocery list debug log to Notion", exc_info=True)
        return None, None
