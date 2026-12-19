"""Tests for the Notion "Aisle fixes" store."""

from __future__ import annotations

from typing import Any
from unittest.mock import MagicMock

from src.grocery_manager.integrations.notion import aisle_fixes
from src.grocery_manager.integrations.notion.aisle_fixes import NotionAisleFixesDB
from src.grocery_manager.integrations.notion.table import NotionPageRow


def _fake_db(rows: list[tuple[str, str, str]]) -> MagicMock:
    db = MagicMock()
    db.query_all_pages.return_value = [
        NotionPageRow(page_id=page_id, properties={"Item": item, "Store Aisle": aisle})
        for page_id, item, aisle in rows
    ]
    db.read.side_effect = lambda row, column: row.properties[column]
    db.property_payload.side_effect = lambda column, value: {column: value}
    return db


def _store(db: Any) -> NotionAisleFixesDB:
    store = NotionAisleFixesDB.__new__(NotionAisleFixesDB)
    store._db = db
    return store


def test_list_fixes_reads_item_and_aisle_label() -> None:
    store = _store(_fake_db([("p1", "dog food", "Pet treats"), ("p2", "", "Spices")]))
    fixes = store.list_fixes()
    assert [(f.page_id, f.item, f.aisle_id) for f in fixes] == [("p1", "dog food", "pet treats")]


def test_save_fix_creates_row_for_new_item() -> None:
    db = _fake_db([])
    _store(db).save_fix("pepperoni", "Meat & fish")
    db.create_page.assert_called_once_with({"Item": "pepperoni", "Store Aisle": "Meat & fish"})


def test_save_fix_updates_same_item_and_archives_duplicates() -> None:
    db = _fake_db([("p1", "2 cans white beans", "Other"), ("p2", "white bean", "Other")])
    _store(db).save_fix("white beans", "Canned goods")
    db.update_page.assert_called_once_with(
        "p1", {"Item": "white beans", "Store Aisle": "Canned goods"}
    )
    db.archive_page.assert_called_once_with("p2")
    db.create_page.assert_not_called()


def test_list_fixes_is_empty_when_database_missing(monkeypatch: Any) -> None:
    store = NotionAisleFixesDB.__new__(NotionAisleFixesDB)
    store._db = None
    store._config = MagicMock(notion_aisle_fixes_database_id=None, notion_api_key="k-missing")
    store._client = MagicMock()
    store._client.search.return_value = {"results": []}
    monkeypatch.setattr(aisle_fixes, "_RESOLVED_DATABASE_IDS", {})
    assert store.list_fixes() == []
    store._client.databases.create.assert_not_called()
