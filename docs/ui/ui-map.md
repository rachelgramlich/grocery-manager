# Grocery Hub UI map

Vocabulary for issues, feedback, tests, and agents.

**Weekly tab behavior** (rail, collapse, happy path): see [`weekly-flow-ui.md`](weekly-flow-ui.md).

## Terms

| Term | Meaning |
|------|---------|
| **Page** | Top segmented nav item, or pseudo-page `global` for app-wide controls |
| **Block** | Named UI region; use `{page}.{block}` IDs (nested blocks add segments) |
| **Control** | One widget; use `{page}.{block}.{control}` when precision matters |

**Store layout:** say **store aisle**, not “section” (legacy code may still use `section` in identifiers).

## Pages

| Slug | Segmented control label |
|------|-------------------------|
| `global` | *(not in picker)* |
| `weekly` | Create weekly plan |
| `browse` | Browse recipes |
| `add` | Add Recipe |
| `pantry` | Pantry & recurring |
| `maintenance` | Recipe maintenance |

Constants: `src/grocery_manager/ui/ids.py`, labels: `src/grocery_manager/ui/views/__init__.py`.

## Global controls

| ID | UI |
|----|-----|
| `global.global.page_picker` | Top pages segmented control (includes **Browse recipes**) |
| `global.global.refresh` | Refresh from Notion (centered under title, above page picker) |
| `global.global.feedback` | Send feedback popover (centered under title, peer to refresh) |
| `global.global.loading` | Global loading banner |

## Blocks by page

### `weekly` (order matters)

Rail steps (user-facing, not numbered): **Get started** → **Plan meals** → **Grocery list** (includes review + copy). Details: [`weekly-flow-ui.md`](weekly-flow-ui.md).

| Block ID | UI (internal / legacy labels) |
|----------|-------------------------------|
| `weekly.plan_start` | How do you want to start? (boxes: new, saved, Quick list, dev) |
| `weekly.meals` | Plan meals — meal count |
| `weekly.meals.build` | Plan meals — build / pin / **Build my plan** |
| `weekly.meals.list` | Plan meals — your meals (swap) |
| `weekly.meals.save` | Plan meals — save to Notion |
| `weekly.grocery_pre_build` | Grocery list — pre-build options (Quick list: pasted items) |
| `weekly.grocery_recipe_review` | Grocery list — review ingredients (main path) |
| `weekly.grocery_result` | Grocery list — built list |
| `weekly.grocery_result.summary` | Grocery list — summary (build result) |
| `weekly.grocery_result.customize` | Grocery list — customize / copy |
| `weekly.grocery_result.view_debug_log_notion` | Grocery list — open latest debug log in Notion |
| `weekly.grocery_result.download_debug_log` | Grocery list — optional JSON download (advanced) |
| `weekly.grocery_result.fix_aisle` | Grocery list — fix an item's aisle (saved to Notion **Aisle fixes**, used for every future list) |
| `weekly.grocery_result.flag_aisle_fixes` | Next to **Copy list** — flag this list in Notion Debug Logs (**Needs aisle fixes**) to fix its aisles later in one batch |

### `add`

| Block ID | UI |
|----------|-----|
| `add.url` | Recipe URL |
| `add.manual` | Type it in myself |
| `add.nyt` | Sync from NYT Cooking |

### `pantry`

| Block ID | UI |
|----------|-----|
| `pantry.recurring` | Recurring weekly items |
| `pantry.staples` | Pantry: names only, shown grouped by the in-app aisles (computed, not stored) |
| `pantry.aisle_fixes` | Aisle overrides to promote (from the grocery list); goal is empty |
| `pantry.aisle_fixes.remove` | Remove one aisle override (back to the built-in aisle) |
| `pantry.aisle_fixes.clear_promoted` | Remove every override the built-in list now agrees with |
| `pantry.flagged_lists` | Lists flagged for aisle fixes: every item in one table to re-aisle at once |
| `pantry.flagged_lists.save` | Save the aisle changes from the table and clear the flags |

### `browse`

| Block / control ID | UI |
|--------------------|-----|
| `browse.filters` | Meal-plan filter controls on page (none applied by default) |
| `browse.search` | Search recipes (grid updates as you type; ignores case, accents, apostrophes and word order; allows small typos; falls back to ingredients, instructions and tags, then to the closest names) |
| `browse.filters.has_image` | Has image (grid can show a photo URL) |
| `browse.filters.include_paused` | Include Paused meal-plan status |
| `browse.filters.include_deprecated` | Include Deprecated meal-plan status |
| `browse.apply` | Apply filters |
| `browse.reset` | Reset (clears all filters) |
| `browse.grid` | Recipe image grid |
| `browse.card.open` | Tap a card's photo: flips it to show its actions (one card open at a time) |
| `browse.card.edit` | Card back: View / Edit (pop-up with every field, Copy ingredients, Save, and Delete to Notion trash) |
| `browse.card.link` | Card back: Open link (new tab; greyed out when no link) |
| `browse.card.add` | Card back: Add to weekly list |
| `browse.card.close` | Card back: flip back to the photo |
| `browse.load_more` | Load more (+24) |

### `maintenance`

| Block ID | UI |
|----------|-----|
| `maintenance.meal_plan_status` | Meal plan status |
| `maintenance.saved_plans` | Saved meal plans (view, delete) |
| `maintenance.backfill_auto` | Automatic backfill |
| `maintenance.backfill_manual` | Manual backfill in Notion |

## Code layout

| Area | Python |
|------|--------|
| App entry, page routing | `ui/app.py` |
| IDs | `ui/ids.py` |
| Page labels / slugs | `ui/views/__init__.py` |
| Page bodies | `ui/views/*.py`, `ui/views/weekly_plan/` |
| Weekly grocery build logic | `shopping/weekly_grocery_build.py`, `shopping/grocery_list_edits.py` |
| Weekly grocery UI session | `ui/grocery_flow.py` (Streamlit state only) |
| Shared widgets | `ui/components/` (`loading`, `feedback`, `dropdown_dismiss`, `sidebar_autocollapse`), `ui/notion_cache.py`, … |

Feedback backlog **Surface** should use a **page slug** (`weekly`, `add`, …) unless a block ID is more helpful.
