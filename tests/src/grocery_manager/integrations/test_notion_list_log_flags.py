"""Tests for flagging grocery list logs as needing aisle fixes."""

from __future__ import annotations

from unittest.mock import MagicMock

from src.grocery_manager.integrations.notion.list_logs import NotionListDebugLogsDB
from src.grocery_manager.integrations.notion.table import NotionPageRow


def _logs(column_types: dict[str, str]) -> tuple[NotionListDebugLogsDB, MagicMock]:
    db = MagicMock()
    db.column_types = dict(column_types)
    db.property_payload.side_effect = lambda column, value: {column: value}
    db.read.side_effect = lambda row, column: row.properties.get(column)

    def add_columns(props: dict) -> dict:
        db.column_types.update({name: next(iter(spec)) for name, spec in props.items()})
        return {}

    db.update_data_source_properties.side_effect = add_columns
    logs = NotionListDebugLogsDB.__new__(NotionListDebugLogsDB)
    logs._db = db
    return logs, db


BASE = {"Name": "title", "Log JSON": "rich_text"}


def test_flag_adds_columns_and_ticks_existing_row() -> None:
    logs, db = _logs(BASE)
    assert logs.flag_for_aisle_fixes(["salsa", "furikake"], page_id="p1") == "p1"
    db.update_data_source_properties.assert_called_once_with(
        {"Needs aisle fixes": {"checkbox": {}}, "Grocery list": {"rich_text": {}}},
    )
    db.update_page.assert_called_once_with(
        "p1", {"Needs aisle fixes": True, "Grocery list": "salsa\nfurikake"}
    )


def test_flag_creates_row_when_build_was_not_logged() -> None:
    logs, db = _logs({**BASE, "Needs aisle fixes": "checkbox", "Grocery list": "rich_text"})
    db.create_page.return_value = NotionPageRow(page_id="new", properties={})
    assert logs.flag_for_aisle_fixes(["salsa"]) == "new"
    db.update_data_source_properties.assert_not_called()
    props = db.create_page.call_args[0][0]
    assert props["Needs aisle fixes"] is True
    assert props["Grocery list"] == "salsa"


def test_flagged_lists_reads_items_and_clear_unticks() -> None:
    logs, db = _logs({**BASE, "Needs aisle fixes": "checkbox", "Grocery list": "rich_text"})
    db.query_all_pages.return_value = [
        NotionPageRow("p1", {"Name": "[weekly list] Dec 12", "Grocery list": "salsa\n\n cotija "}),
    ]
    flagged = logs.flagged_lists()
    assert [(f.page_id, f.title, f.items) for f in flagged] == [
        ("p1", "[weekly list] Dec 12", ("salsa", "cotija")),
    ]
    assert db.query_all_pages.call_args.kwargs["filter"]["checkbox"] == {"equals": True}
    logs.clear_aisle_fix_flag("p1")
    db.update_page.assert_called_once_with("p1", {"Needs aisle fixes": False})


def test_flagged_lists_empty_before_first_flag() -> None:
    logs, db = _logs(BASE)
    assert logs.flagged_lists() == []
    db.query_all_pages.assert_not_called()
