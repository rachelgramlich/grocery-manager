"""Promote saved aisle overrides (Notion "Aisle fixes") into the built-in list.

Usage: ``just promote-aisle-overrides`` (add ``--dry-run`` to only print the plan).

For each override the built-in list disagrees with:

- a one-word item (``kiwi``) becomes a keyword under its aisle in ``store_aisles.txt``,
  and is taken out of any other aisle's keywords;
- a longer item (``vegan meatballs``) becomes a product override line, which is checked
  before keywords.

Every promoted item is also added to ``tests/fixtures/aisle_eval/promoted_overrides.tsv``
so CI keeps checking it. The command then re-measures every labeled set and refuses to
write if anything that was right before turns wrong. Open a PR with the changes; once
it is live, press **Clear overrides the list now covers** on the Pantry page.

Nothing here talks to a model: the result is plain lines in a text file.
"""

from __future__ import annotations

import argparse
import sys
from dataclasses import dataclass
from typing import TYPE_CHECKING

from src.grocery_manager.config import STORE_AISLES_PATH
from src.grocery_manager.paths import AISLE_EVAL_DIR
from src.grocery_manager.shopping.aisle_name_reading import aisle_fix_key
from src.grocery_manager.shopping.store_aisles import (
    StoreAisleConfig,
    built_in_aisle,
    parse_store_aisles_file,
)

if TYPE_CHECKING:
    from pathlib import Path

PROMOTED_SET = "promoted_overrides"
_PRODUCTS_HEADER = "# --- products: Product overrides ---"
_PROMOTED_PRODUCTS_NOTE = "# Promoted from aisle overrides (just promote-aisle-overrides)."


@dataclass(frozen=True)
class Promotion:
    item: str
    key: str
    aisle_id: str
    was: str

    @property
    def as_keyword(self) -> bool:
        return len(self.key.split()) == 1


def plan_promotions(
    overrides: list[tuple[str, str]],
    cfg: StoreAisleConfig,
) -> list[Promotion]:
    """Overrides (item, aisle id) the built-in list doesn't already agree with."""
    plan: dict[str, Promotion] = {}
    for item, aisle_id in overrides:
        key = aisle_fix_key(item)
        if not key or aisle_id not in cfg.aisle_order:
            continue
        was = built_in_aisle(item, config=cfg)
        if was != aisle_id:
            plan[key] = Promotion(item=item.strip(), key=key, aisle_id=aisle_id, was=was)
    return sorted(plan.values(), key=lambda p: p.key)


def apply_promotions(text: str, promotions: list[Promotion]) -> str:
    """Return ``store_aisles.txt`` text with *promotions* written in."""
    lines = text.splitlines()
    keyword_moves = {p.key: p.aisle_id for p in promotions if p.as_keyword}
    products = [p for p in promotions if not p.as_keyword]

    out: list[str] = []
    current: str | None = None
    for line in lines:
        stripped = line.strip()
        if stripped.startswith("# ---") and ":" in stripped:
            current = stripped.removeprefix("# ---").split(":", 1)[0].strip().lower()
            out.append(line)
            if current == "products" and products:
                out.append(_PROMOTED_PRODUCTS_NOTE)
                out.extend(f"{p.aisle_id}: {p.key}" for p in products)
            elif current in keyword_moves.values():
                out.extend(k for k, aisle in sorted(keyword_moves.items()) if aisle == current)
            continue
        if (
            current not in (None, "products")
            and stripped in keyword_moves
            and keyword_moves[stripped] != current
        ):
            continue  # the keyword moves to its new aisle
        out.append(line)
    if products and _PRODUCTS_HEADER not in lines:
        raise ValueError(f"store_aisles.txt has no {_PRODUCTS_HEADER!r} section")
    return "\n".join(out) + "\n"


_CODE_BY_AISLE = {
    "flowers": "FL",
    "fruit": "F",
    "vegetables": "V",
    "refrigerated": "R",
    "snacks/crackers": "S",
    "pet treats": "P",
    "drinks": "D",
    "dairy/eggs": "E",
    "household/personal care": "H",
    "meat/fish": "M",
    "bakery": "B",
    "nuts/desserts": "N",
    "candy": "C",
    "oils & vinegars": "O",
    "cereal": "G",
    "spices": "SP",
    "pasta/grains": "PG",
    "baking": "K",
    "sauces/condiments": "SC",
    "canned goods": "CG",
    "coffee": "CF",
    "frozen": "FZ",
    "other": "OT",
}


def append_eval_rows(text: str, promotions: list[Promotion]) -> str:
    """Add each promoted item to the promoted_overrides eval set (one row per item)."""
    existing = {line.split("\t", 1)[0] for line in text.splitlines() if "\t" in line}
    rows = [
        f"{p.item}\t{_CODE_BY_AISLE[p.aisle_id]}"
        for p in promotions
        if p.item not in existing and p.aisle_id in _CODE_BY_AISLE
    ]
    if not rows:
        return text
    return text.rstrip("\n") + "\n" + "\n".join(rows) + "\n"


def _regressions(before: StoreAisleConfig, after: StoreAisleConfig) -> list[str]:
    from src.grocery_manager.dev.aisle_accuracy import EVAL_SETS, load_eval_set

    broken: list[str] = []
    for name in EVAL_SETS:
        if not (AISLE_EVAL_DIR / f"{name}.tsv").exists():
            continue
        for item, accepted in load_eval_set(name):
            if (
                built_in_aisle(item, config=before) in accepted
                and built_in_aisle(item, config=after) not in accepted
            ):
                broken.append(f"{name}: {item!r} -> {built_in_aisle(item, config=after)}")
    return broken


def promote(
    overrides: list[tuple[str, str]],
    *,
    store_path: Path = STORE_AISLES_PATH,
    eval_path: Path = AISLE_EVAL_DIR / f"{PROMOTED_SET}.tsv",
    dry_run: bool = False,
) -> tuple[list[Promotion], list[str]]:
    """Write promotions; returns (promotions, problems). Writes nothing if any problem."""
    before = parse_store_aisles_file(store_path)
    promotions = plan_promotions(overrides, before)
    if not promotions:
        return [], []
    new_text = apply_promotions(store_path.read_text(encoding="utf-8"), promotions)
    tmp = store_path.with_suffix(".promote.tmp")
    tmp.write_text(new_text, encoding="utf-8")
    try:
        after = parse_store_aisles_file(tmp)
    finally:
        tmp.unlink()
    problems = [
        f"{p.item!r} still goes to {built_in_aisle(p.item, config=after)}, not {p.aisle_id}"
        for p in promotions
        if built_in_aisle(p.item, config=after) != p.aisle_id
    ]
    problems += _regressions(before, after)
    if problems or dry_run:
        return promotions, problems
    store_path.write_text(new_text, encoding="utf-8")
    eval_text = eval_path.read_text(encoding="utf-8") if eval_path.exists() else ""
    eval_path.write_text(append_eval_rows(eval_text, promotions), encoding="utf-8")
    return promotions, []


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dry-run", action="store_true", help="print the plan, write nothing")
    args = parser.parse_args()

    from src.grocery_manager.integrations.notion.aisle_fixes import NotionAisleFixesDB

    overrides = [(fix.item, fix.aisle_id) for fix in NotionAisleFixesDB().list_fixes()]
    print(f"{len(overrides)} override(s) in Notion.")
    promotions, problems = promote(overrides, dry_run=args.dry_run)
    for p in promotions:
        where = "keyword" if p.as_keyword else "product override"
        print(f"  {p.item}: {p.was} -> {p.aisle_id} ({where} {p.key!r})")
    if problems:
        print("Not written; fix these by hand in store_aisles.txt first:")
        for problem in problems:
            print(f"  {problem}")
        sys.exit(1)
    if not promotions:
        print("Nothing to promote: the built-in list already agrees with every override.")
    elif args.dry_run:
        print("Dry run: nothing written.")
    else:
        print(
            f"Promoted {len(promotions)}. Open a PR; once it's live, press "
            "'Clear overrides the list now covers' on the Pantry page.",
        )


if __name__ == "__main__":
    main()
