"""Notion "Aisle fixes" database: aisle overrides Rachel set by hand.

The one place overrides live (grocery list fixes and Pantry aisle changes alike). The
goal is to keep it empty: ``just promote-aisle-overrides`` copies overrides into the
built-in list (``store_aisles.txt``), and the Pantry page clears the ones the list covers.

One row per item: ``Item`` (title, as shown on the list) and ``Store Aisle`` (select,
same labels as Pantry). ``classify_aisle`` checks these before any rule.

The database id comes from ``NOTION_AISLE_FIXES_DATABASE_ID`` when set. Otherwise the
app looks for a database titled "Aisle fixes" shared with the integration, and on the
first save creates one on the same Notion page as the Pantry database.
"""

from __future__ import annotations

__all__ = [
    "AISLE_FIXES_DATABASE_TITLE",
    "AisleFix",
    "NotionAisleFixesDB",
]

from dataclasses import dataclass
from typing import TYPE_CHECKING, Any

from notion_client import Client

from src.grocery_manager.config import Config, load_config
from src.grocery_manager.integrations.notion.table import NotionDatabase
from src.grocery_manager.shopping.aisle_name_reading import aisle_fix_key
from src.grocery_manager.shopping.store_aisles import (
    load_store_aisles,
    pantry_aisle_section_labels,
    resolve_pantry_aisle_id,
)

if TYPE_CHECKING:
    from src.grocery_manager.integrations.notion.table import NotionPageRow

AISLE_FIXES_DATABASE_TITLE = "Aisle fixes"
ITEM_COLUMN = "Item"
AISLE_COLUMN = "Store Aisle"

# Found or created database id per API key, so each run searches Notion at most once.
_RESOLVED_DATABASE_IDS: dict[str, str] = {}


@dataclass(frozen=True)
class AisleFix:
    page_id: str
    item: str
    aisle_id: str


class NotionAisleFixesDB:
    """Read and write saved aisle fixes."""

    def __init__(self, config: Config | None = None) -> None:
        self._config = config or load_config()
        self._client = Client(auth=self._config.notion_api_key)
        self._db: NotionDatabase | None = None

    # --- database lookup -------------------------------------------------------------

    def _known_database_id(self) -> str | None:
        configured = self._config.notion_aisle_fixes_database_id
        if configured:
            return configured
        return _RESOLVED_DATABASE_IDS.get(self._config.notion_api_key)

    def _find_database_id(self) -> str | None:
        response = self._client.search(
            query=AISLE_FIXES_DATABASE_TITLE,
            filter={"property": "object", "value": "data_source"},
        )
        for result in response.get("results", []):
            if _plain_title(result) != AISLE_FIXES_DATABASE_TITLE.lower():
                continue
            if result.get("in_trash") or result.get("archived"):
                continue
            parent = result.get("parent") or {}
            database_id = parent.get("database_id") or result.get("database_parent", {}).get(
                "database_id",
            )
            if database_id:
                return str(database_id)
        return None

    def _create_database(self) -> str:
        pantry = self._client.databases.retrieve(
            database_id=self._config.notion_pantry_database_id,
        )
        parent = pantry.get("parent") or {}
        if parent.get("type") != "page_id" or not parent.get("page_id"):
            raise ValueError(
                "Can't create the Aisle fixes database: the Pantry database is not on a page. "
                "Create a database titled 'Aisle fixes' (columns Item, Store Aisle) and share "
                "it with the integration, or set NOTION_AISLE_FIXES_DATABASE_ID.",
            )
        labels = pantry_aisle_section_labels(config=load_store_aisles())
        created = self._client.databases.create(
            parent={"type": "page_id", "page_id": parent["page_id"]},
            title=[{"type": "text", "text": {"content": AISLE_FIXES_DATABASE_TITLE}}],
            initial_data_source={
                "properties": {
                    ITEM_COLUMN: {"title": {}},
                    AISLE_COLUMN: {"select": {"options": [{"name": label} for label in labels]}},
                },
            },
        )
        return str(created["id"])

    def _database(self, *, create: bool) -> NotionDatabase | None:
        if self._db is not None:
            return self._db
        database_id = self._known_database_id() or self._find_database_id()
        if database_id is None:
            if not create:
                return None
            database_id = self._create_database()
        _RESOLVED_DATABASE_IDS[self._config.notion_api_key] = database_id
        self._db = NotionDatabase(self._config, database_id)
        return self._db

    # --- rows --------------------------------------------------------------------------

    def list_fixes(self) -> list[AisleFix]:
        """Every saved fix (empty when the database doesn't exist yet)."""
        db = self._database(create=False)
        if db is None:
            return []
        cfg = load_store_aisles()
        fixes: list[AisleFix] = []
        for row in db.query_all_pages():
            item = str(db.read(row, ITEM_COLUMN) or "").strip()
            aisle_id = resolve_pantry_aisle_id(db.read(row, AISLE_COLUMN), config=cfg)
            if item and aisle_id:
                fixes.append(AisleFix(page_id=row.page_id, item=item, aisle_id=aisle_id))
        return fixes

    def save_fix(self, item: str, aisle_label: str) -> None:
        """Save (or change) the aisle for *item*; one row per item."""
        db = self._database(create=True)
        if db is None:
            raise RuntimeError("Aisle fixes database could not be found or created")
        key = aisle_fix_key(item)
        properties = {
            **db.property_payload(ITEM_COLUMN, item.strip()),
            **db.property_payload(AISLE_COLUMN, aisle_label),
        }
        existing = [row for row in db.query_all_pages() if _row_key(db, row) == key]
        if existing:
            db.update_page(existing[0].page_id, properties)
            for duplicate in existing[1:]:
                db.archive_page(duplicate.page_id)
        else:
            db.create_page(properties)

    def remove_fix_for_item(self, item: str) -> int:
        """Remove every saved fix for *item* (same key rules as saving). Returns how many."""
        db = self._database(create=False)
        if db is None:
            return 0
        key = aisle_fix_key(item)
        rows = [row for row in db.query_all_pages() if key and _row_key(db, row) == key]
        for row in rows:
            db.archive_page(row.page_id)
        return len(rows)

    def remove_fix(self, page_id: str) -> None:
        db = self._database(create=False)
        if db is not None:
            db.archive_page(page_id)


def _row_key(db: NotionDatabase, row: NotionPageRow) -> str:
    return aisle_fix_key(str(db.read(row, ITEM_COLUMN) or ""))


def _plain_title(result: dict[str, Any]) -> str:
    parts = result.get("title") or []
    return "".join(str(part.get("plain_text", "")) for part in parts).strip().lower()
