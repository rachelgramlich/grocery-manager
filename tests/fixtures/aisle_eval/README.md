# Store aisle accuracy sets

Labeled grocery lines used to measure `classify_aisle`. Run `just aisle-accuracy`
(add `--misses` to list every miss). `test_aisle_accuracy_floor` fails CI if a set
drops below its floor.

| File | What it is | Tuned on? |
| --- | --- | --- |
| `your_items.tsv` | Every distinct item from Rachel's saved grocery list logs (Notion debug logs, Dec 2026) | yes |
| `recipe_items.tsv` | 300 grocery lines built from her Notion recipes (shuffle seed 18, positions 1-300) | yes |
| `new_items.tsv` | Common grocery items she had not bought yet | yes, after its first measurement |
| `recipe_items_holdout.tsv` | 200 more recipe lines (positions 301-500) | small fixes after its first measurement |
| `new_items_holdout.tsv` | Everyday items typed the way a list gets typed (brands, `x4`, typos) | small fixes after its first measurement |
| `final_check.tsv` | Written after the first tuning round, measured once (96.2%) | yes, on Dec 19 2026 (Rachel asked to fix its misses) |
| `final_check_2.tsv` | Written after the second round (Dec 19 2026), measured once | **no — keep it that way** |
| `logged_lists.tsv` | Every line typed or pulled from a recipe in the logged lists (Nov 5 - Dec 18 2026) not already in another set, plus every Pantry item with its Notion Store Aisle | no (measured once, 100%) |
| `promoted_overrides.tsv` | Items promoted from Notion aisle overrides by `just promote-aisle-overrides`; floor 100% so a promotion never quietly breaks | written by the command |

When you change matching or the item list, add a fresh set rather than tuning
against `final_check_2.tsv`, so there is always one honest "never seen" number.

## Format

`item<TAB>codes`, where codes are one or more accepted aisles separated by `|`
(several when more than one aisle is reasonable, e.g. pesto is `R|SC`).

| Code | Aisle id | Code | Aisle id |
| --- | --- | --- | --- |
| FL | flowers | B | bakery |
| F | fruit | N | nuts/desserts |
| V | vegetables | C | candy |
| R | refrigerated | O | oils & vinegars |
| S | snacks/crackers | G | cereal |
| P | pet treats | SP | spices |
| D | drinks | PG | pasta/grains |
| E | dairy/eggs | K | baking |
| H | household/personal care | SC | sauces/condiments |
| M | meat/fish | CG | canned goods |
| CF | coffee | FZ | frozen |
| OT | other (Other is the right answer) | X | not a grocery item; skipped |
