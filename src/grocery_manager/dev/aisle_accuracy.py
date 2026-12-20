"""Measure store-aisle accuracy against the labeled sets in ``tests/fixtures/aisle_eval``.

Usage: ``just aisle-accuracy`` (add ``--misses`` to list every miss).
"""

from __future__ import annotations

import argparse
from dataclasses import dataclass, field

from src.grocery_manager.paths import AISLE_EVAL_DIR
from src.grocery_manager.shopping.store_aisles import classify_aisle

EVAL_DIR = AISLE_EVAL_DIR
EVAL_SETS = (
    "your_items",
    "recipe_items",
    "new_items",
    "recipe_items_holdout",
    "new_items_holdout",
    "final_check",
    "final_check_2",
    "logged_lists",
    "promoted_overrides",
)

AISLE_CODES = {
    "FL": "flowers",
    "F": "fruit",
    "V": "vegetables",
    "R": "refrigerated",
    "S": "snacks/crackers",
    "P": "pet treats",
    "D": "drinks",
    "E": "dairy/eggs",
    "H": "household/personal care",
    "M": "meat/fish",
    "B": "bakery",
    "N": "nuts/desserts",
    "C": "candy",
    "O": "oils & vinegars",
    "G": "cereal",
    "SP": "spices",
    "PG": "pasta/grains",
    "K": "baking",
    "SC": "sauces/condiments",
    "CG": "canned goods",
    "CF": "coffee",
    "FZ": "frozen",
    "OT": "other",
}
SKIP_CODE = "X"


@dataclass
class EvalResult:
    name: str
    total: int = 0
    right: int = 0
    other: list[tuple[str, str]] = field(default_factory=list)
    wrong: list[tuple[str, str, str]] = field(default_factory=list)

    @property
    def accuracy(self) -> float:
        # An empty set (nothing promoted yet) has nothing to get wrong.
        return self.right / self.total if self.total else 1.0


def load_eval_set(name: str) -> list[tuple[str, tuple[str, ...]]]:
    rows: list[tuple[str, tuple[str, ...]]] = []
    for raw in (EVAL_DIR / f"{name}.tsv").read_text(encoding="utf-8").splitlines():
        if not raw.strip() or raw.startswith("#"):
            continue
        item, codes = raw.split("\t")
        code_list = tuple(code.strip() for code in codes.split("|"))
        if SKIP_CODE in code_list:
            continue
        rows.append((item, tuple(AISLE_CODES[code] for code in code_list)))
    return rows


def evaluate(name: str) -> EvalResult:
    result = EvalResult(name)
    for item, accepted in load_eval_set(name):
        got = classify_aisle(item)
        result.total += 1
        if got in accepted:
            result.right += 1
        elif got == "other":
            result.other.append((item, "|".join(accepted)))
        else:
            result.wrong.append((item, got, "|".join(accepted)))
    return result


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--misses", action="store_true", help="list every miss")
    args = parser.parse_args()
    for name in EVAL_SETS:
        res = evaluate(name)
        print(
            f"{name:21s} {res.right:4d}/{res.total:<4d} right {res.accuracy:6.1%}  "
            f"other {len(res.other):3d}  wrong aisle {len(res.wrong):3d}",
        )
        if args.misses:
            for item, want in res.other:
                print(f"    OTHER  {item!r} (want {want})")
            for item, got, want in res.wrong:
                print(f"    WRONG  {item!r} -> {got} (want {want})")


if __name__ == "__main__":
    main()
