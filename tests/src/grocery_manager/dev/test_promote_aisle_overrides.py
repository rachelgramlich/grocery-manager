"""Promoting Notion aisle overrides into store_aisles.txt (no Notion calls)."""

from __future__ import annotations

import shutil
from typing import TYPE_CHECKING

from src.grocery_manager.config import STORE_AISLES_PATH
from src.grocery_manager.dev.promote_aisle_overrides import (
    apply_promotions,
    plan_promotions,
    promote,
)
from src.grocery_manager.shopping.store_aisles import (
    built_in_aisle,
    load_store_aisles,
    parse_store_aisles_file,
)

if TYPE_CHECKING:
    from pathlib import Path


def _copy_store_file(tmp_path: Path) -> Path:
    path = tmp_path / "store_aisles.txt"
    shutil.copy(STORE_AISLES_PATH, path)
    return path


def test_plan_skips_overrides_the_list_already_agrees_with() -> None:
    cfg = load_store_aisles()
    plan = plan_promotions([("2 kiwis", "fruit"), ("coconut yogurt", "refrigerated")], cfg)
    assert [(p.key, p.aisle_id, p.was) for p in plan] == [
        ("coconut yogurt", "refrigerated", "dairy/eggs"),
    ]


def test_one_word_item_becomes_a_keyword_and_leaves_its_old_aisle() -> None:
    text = (
        "# --- products: Product overrides ---\n"
        "frozen: cauliflower rice\n"
        "# --- fruit: Fruit ---\n"
        "kiwi\n"
        "apple\n"
        "# --- baking: Baking ---\n"
        "flour\n"
    )
    cfg_text = apply_promotions(
        text,
        plan_promotions([("kiwi", "baking")], _cfg_from(text)),
    )
    assert "kiwi" not in cfg_text.split("# --- baking")[0].split("# --- fruit")[1]
    assert cfg_text.split("# --- baking: Baking ---\n")[1].startswith("kiwi\n")


def _cfg_from(text: str):
    import tempfile
    from pathlib import Path

    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp) / "s.txt"
        path.write_text(text, encoding="utf-8")
        return parse_store_aisles_file(path)


def test_promote_writes_list_and_eval_row_and_is_idempotent(tmp_path: Path) -> None:
    store = _copy_store_file(tmp_path)
    eval_path = tmp_path / "promoted_overrides.tsv"
    eval_path.write_text("# header\n", encoding="utf-8")

    promotions, problems = promote(
        [("Coconut yogurts", "refrigerated"), ("kiwi", "fruit")],
        store_path=store,
        eval_path=eval_path,
    )

    assert problems == []
    assert [p.key for p in promotions] == ["coconut yogurt"]
    after = parse_store_aisles_file(store)
    assert built_in_aisle("2 coconut yogurts", config=after) == "refrigerated"
    assert "Coconut yogurts\tR" in eval_path.read_text(encoding="utf-8")

    again, problems = promote(
        [("Coconut yogurts", "refrigerated")],
        store_path=store,
        eval_path=eval_path,
    )
    assert again == []
    assert problems == []


def test_promote_refuses_to_write_when_a_labeled_item_would_break(tmp_path: Path) -> None:
    store = _copy_store_file(tmp_path)
    before = store.read_text(encoding="utf-8")
    eval_path = tmp_path / "promoted_overrides.tsv"

    # "butter" as a keyword in Frozen would drag real butter out of Dairy.
    _promotions, problems = promote(
        [("butter", "frozen")],
        store_path=store,
        eval_path=eval_path,
    )

    assert problems
    assert store.read_text(encoding="utf-8") == before
    assert not eval_path.exists()


def test_dry_run_writes_nothing(tmp_path: Path) -> None:
    store = _copy_store_file(tmp_path)
    before = store.read_text(encoding="utf-8")
    promotions, problems = promote(
        [("coconut yogurt", "refrigerated")],
        store_path=store,
        eval_path=tmp_path / "e.tsv",
        dry_run=True,
    )
    assert promotions
    assert problems == []
    assert store.read_text(encoding="utf-8") == before
