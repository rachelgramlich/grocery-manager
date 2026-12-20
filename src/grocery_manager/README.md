# Grocery Hub

Notion-driven recipe tool: add recipes, plan meals, generate grocery lists.

## What do I run?

**Primary workflow — Streamlit:**

```shell
just grocery-ui
```

Use the app to add recipes, plan meals, edit pantry staples, and build your grocery list.

### I found a new recipe online

Open **Add recipe** in the Streamlit app and paste the URL. The app saves the recipe to Notion and scrapes ingredients from the page.

### I need to plan dinners or build a grocery list

Use **Create weekly plan** in the Streamlit app (same `just grocery-ui` command).

Plan meals, adjust pantry exclusions, add recurring items, and export your list from the browser. The app persists plans in Notion and keeps a local `.local/grocery_manager/week_plan.json` cache for diversity hints.

### My pantry staples changed

Use **Pantry & recurring** in the Streamlit app to update your Notion pantry database — items there won't show up on your shopping list.

### I want to sync my NYT Cooking recipe box to Notion

NYT credentials come from environment variables only (no `nyt auth` command).

#### Get credentials from your browser

1. Log into [NYT Cooking](https://cooking.nytimes.com).
2. Open DevTools → **Application** (Chrome) or **Storage** (Firefox) → **Cookies** → `cooking.nytimes.com`.
3. Copy the **NYT-S** cookie value → set as `NYT_S_COOKIE`.
4. Copy **regi_id** from the **regi_cookie** value (or paste the full cookie; the numeric id is extracted automatically) → set as `NYT_REGI_ID`.

#### Set environment variables

**Local** — add to `.env` in the repo root (see `.env.example`):

```shell
NYT_S_COOKIE=your-nyt-s-cookie-value
NYT_REGI_ID=12345678
```

`NYT_USER_ID` is accepted as an alias for `NYT_REGI_ID`.

**Cloud Agent / dashboard** — add the same names as Secrets (`NYT_S_COOKIE`, `NYT_REGI_ID` or `NYT_USER_ID`).

#### Sync in the Streamlit app

1. Run `just grocery-ui` (or `uv run streamlit run src/grocery_manager/ui/app.py`).
2. Under the title, expand **Sync from NYT Cooking**.
3. Pick a recipe-box folder (or **All saved recipes**), optionally enable **Dry run**, then click **Sync to Notion** or **Preview sync**.

NYT sync adds **name, link, ingredients** (from the NYT Cooking API, with URL scrape as fallback), **classified metadata**, and the **"Synced from NYT recipe box" checkbox**. Add a **checkbox** column with that exact name in Notion (or set `NYT_SYNCED_COLUMN` if you name it differently). Ingredient lines use the same Notion storage format as **Recipe URL** add.

**Dry run** previews new recipes and shows how many ingredients would be fetched — it does not write to Notion.

After sync, the app shows a **Metadata review** expander. The last sync report is also available from **Last sync metadata review**. Ask your agent to fix flagged recipes if needed.

**Weeknight friendly** is set automatically when you add any recipe (NYT sync or the Streamlit UI). For **Dinner** recipes it is checked when total cook time is under 60 minutes (from the scraper's JSON-LD data or NYT API) or the title suggests a quick/easy dish (weeknight, one-pot, sheet pan, stir fry, etc.). You do not need to set the checkbox manually during review.

#### Recipe box write API (maintenance / scripts)

`NYTCookingClient` can **save**, **unsave**, and **manage folders** on NYT (same cookies). The Streamlit NYT sync section can **file unfiled recipes** into a folder (default `1 to make`). Details: [`docs/operations/nyt-recipe-box-api.md`](../../docs/operations/nyt-recipe-box-api.md).

## Project layout

Grocery Hub is a package under `src/grocery_manager/`. Folders group code by **what it does**; tests mirror the same folders under `tests/src/grocery_manager/`.

### Source (`src/grocery_manager/`)

| Folder | Key files | Responsibility |
|--------|-----------|----------------|
| `cli/` | `main.py`, `deprecated.py` | Removed-command hints only (product is Streamlit) |
| `ui/` | `app.py`, `views/`, `ids.py`, `notion_cache.py` | Streamlit app: segmented pages (see `docs/ui/ui-map.md`) |
| `config/` | `__init__.py`, `store_aisles.txt` | Env settings and committed store walk order |
| `integrations/` | `notion.py`, `notion_household.py`, `nyt_cooking.py` | Notion API; pantry/recurring/plans DBs; NYT sync |
| `recipes/` | `scraper.py`, `classify.py`, `add_recipe.py` | Scrape URLs, classify metadata, save new recipes |
| `ingredients/` | `parsed.py`, `sync.py`, `ARCHITECTURE.md` | Two pipelines: storage vs grocery list (`normalize`); see doc |
| `planning/` | `meal_planner.py` | Meal suggestion and filter logic (Streamlit) |
| `shopping/` | `grocery_list.py`, `pantry.py` | Build shopping list; pantry load/match/edit |
| `lib/` | `prompts.py` | Shared interactive prompts |

### Tests (`tests/src/grocery_manager/`)

Same subfolders as source — e.g. `recipes/test_scraper.py` tests `recipes/scraper.py`.

### Local runtime data (gitignored)

| Path | Purpose |
|------|---------|
| `.local/grocery_manager/week_plan.json` | This week's planned recipe names |
| `.env` | Notion API key and database IDs, NYT credentials (see `.env.example`) |

### Entry points

```shell
# Streamlit (primary) — run from repository root so .streamlit/config.toml loads
just grocery-ui
# or: uv run streamlit run src/grocery_manager/ui/app.py
```

```
grocery-manager/
├── src/grocery_manager/          # package (table above); paths.py = repo anchors
├── tests/src/grocery_manager/    # tests (mirrors package folders; see tests/README.md)
├── docs/                        # guides (see docs/README.md)
└── .local/grocery_manager/       # your week plan (not committed)
```

Full tree: [`docs/architecture/repo-layout.md`](../../docs/architecture/repo-layout.md).

## Architecture notes

Ingredient **storage** (Notion write) and **grocery-list** (read/normalize) pipelines are documented in [`ingredients/ARCHITECTURE.md`](ingredients/ARCHITECTURE.md).

## How ingredients are stored

Ingredients are scraped **once** and stored in Notion's `Ingredients` column — the full scraped list, including pantry staples:

1. **Add recipe** — scrapes the URL and saves all raw ingredient lines to `Ingredients`
2. **Grocery list** — reads `Ingredients` from Notion; normalizes and excludes pantry staples by default

Normalization and pantry exclusion happen at grocery-list time only — not when adding or syncing to Notion.

## One-time setup

1. Create a [Notion integration](https://www.notion.so/my-integrations) and copy the API key.
2. Share your **Recipes** database with the integration (⋯ → Connections).
3. Create Notion databases for pantry staples, recurring weekly items, and saved weekly meal plans (see `config/README.md`). Connect the same integration to each.
4. Copy `.env.example` to `.env` and fill in:
   - `NOTION_API_KEY` — integration secret
   - `NOTION_RECIPE_DATABASE_ID` — Recipes database ID
   - `NOTION_PANTRY_DATABASE_ID`, `NOTION_RECURRING_WEEKLY_DATABASE_ID`, `NOTION_WEEKLY_MEAL_PLANS_DATABASE_ID`, `NOTION_DEBUG_LOGS_DATABASE_ID` (alias `NOTION_LIST_DEBUG_LOGS_DATABASE_ID`)
5. From repo root: `just setup`
6. Open **`just grocery-ui`** and confirm your Notion recipes load.

## Meal planning

Use **`just grocery-ui`** for weekly planning. Default filters in the UI match the former CLI defaults:

| Filter | Default |
|--------|---------|
| Meal | Dinner |
| Dinner: Weeknight Friendly | yes |

Suggestions maximize variety across **Protein**, **Dinner/Lunch Category** (for dinner and lunch meals), and **Cuisine**. Plans are stored in Notion; the app also writes `{"recipes": ["Name1", ...]}` to `.local/grocery_manager/week_plan.json` for session hints.

Optional **Recipes** database columns (add manually in Notion; override names via env if needed):

| Column | Type | Purpose |
| --- | --- | --- |
| `Rejection count` | Number | Lifetime count when you swap away an auto-suggested slot |
| `Selection count` | Number | +1 when a recipe is added to that week’s saved plan; −1 when removed (min 0). One saved plan row per week. |
| `Meal plan status` | Select | `Active` (default), `Favorite` (boosted in auto-pick), `Paused` (manual pick only), `Deprecated` (hidden from pickers). Empty in Notion behaves as Active in the app; the column is set to **Active** only when **Selection count** increments on a new saved weekly plan and status was empty. Set **Favorite**, **Paused**, or **Deprecated** yourself in Notion. |

Env overrides: `SUGGESTION_REJECTIONS_COLUMN`, `PLAN_SELECTIONS_COLUMN`, `MEAL_PLAN_STATUS_COLUMN`.

## Configuration vs local data

Committed config lives in the package; per-week data stays local:

| Path | Committed? | Purpose |
|------|------------|---------|
| `src/grocery_manager/config/store_aisles.txt` | yes | Store walk order, aisle labels, and ingredient keywords |
| `src/grocery_manager/config/__init__.py` | yes | Env vars and Notion database IDs |
| Notion pantry / recurring / weekly-plans DBs | — | Pantry staples, recurring items, saved meal plans |
| `.local/grocery_manager/week_plan.json` | no | This week's planned recipes (session cache) |

## Pantry staples

Edit pantry staples in the **Pantry & recurring** section of the Streamlit app (Notion pantry database). Matching uses phrase boundaries: `kosher salt` matches pantry item `salt`, but `beef` does not match `beef stock`.

## Recurring weekly items

The **Notion recurring weekly items** database lists defaults added every week (berries, milk, etc.). In the Streamlit grocery flow you can accept, edit, or skip them for the current week — and optionally save edits back to Notion for future weeks.

## Grocery list aisle order

The app sorts items by store walk order using aisle section headers. Edit `src/grocery_manager/config/store_aisles.txt` to change walk order, labels, or keywords:

```text
# --- fruit: Fruit ---
banana
berries

# --- vegetables: Vegetables ---
onion
garlic
...
```

Unmatched items land in **Other** (always last). Longer keyword phrases win over shorter ones (`potato chips` → snacks, not produce).

Matching is fully deterministic (no model or network calls). `shopping/aisle_name_reading.py` reads each list line into a few lookup names, most faithful first: accents and curly quotes folded, notes dropped (`milk at least 4 cups`), each side of `X or Y` tried, package and size words ignored wherever they sit (`1 kale bunch`), one-letter typos fixed against known words (`parmesean`). `classify_aisle` then checks, in order: `products` overrides and brands against the whole line, `frozen`/`canned`, a phrase ending at the last word, the last word itself, then any phrase. Dried/ground/seed/powder forms of herbs move to spices and dried fruit to *Nuts dessert & dried fruit*. Display text is never changed; only the aisle it sorts into.

Check accuracy with `just aisle-accuracy` (`--misses` for detail) after editing keywords; the labeled sets live in `tests/fixtures/aisle_eval/`.

### Fixing an item's aisle from the app

Under **Grocery list**, open **Fix an item's aisle**, pick the item and the aisle, and press **Save aisle**. The choice is saved to a Notion database titled **Aisle fixes** (`Item`, `Store Aisle`) and wins over every rule from then on, for any line with the same item (amounts, package words and plurals are ignored, so `2 cans white beans` and `white bean` match). The app creates that database on the first save, on the same Notion page as Pantry; set `NOTION_AISLE_FIXES_DATABASE_ID` to point at a different one. Saved fixes are listed on the **Pantry** page, each with a **Remove** button.

To fix several lists at once, press **Flag for aisle fixes** next to **Copy list**. That ticks **Needs aisle fixes** on the list's row in the Debug Logs database and saves the list as plain lines in its **Grocery list** column (the app adds both columns the first time). The **Pantry** page then shows every item from all flagged lists in one table: change **Move to** for anything in the wrong aisle and press **Save aisle changes and clear flags**. Changed rows become aisle fixes; the flags are cleared.

**One source of truth, kept empty.** The built-in list (`store_aisles.txt`) decides every aisle, for grocery lists and the Pantry page alike. Hand changes, from **Fix an item's aisle**, the flagged-lists table, **Change an item's store aisle** or an aisle picked when adding a Pantry item, all go to **Aisle fixes** as overrides. The Pantry `Store Aisle` column in Notion is no longer read (the app still fills it in for reference); if it is edited by hand in Notion, the Pantry page lists the difference and offers to save it as an override. When adding a Pantry item, the aisle is optional and defaults to the built-in list.

The goal is an empty overrides table. The Pantry page shows **Aisle overrides to promote**. To promote, run `just promote-aisle-overrides` (`--dry-run` to preview): one-word items become keywords under their aisle, longer ones product overrides; each is added to `tests/fixtures/aisle_eval/promoted_overrides.tsv`, and nothing is written if any labeled item would change aisle. Open a PR; once it is live, press **Clear overrides the list now covers**.

Current walk order (matches the store; `products` overrides are checked first):

1. Flowers
2. Fruit
3. Vegetables
4. Refrigerated (cheese/tofu)
5. Crackers chips & snacks
6. Pet treats (after crackers/chips, before drinks)
7. Drinks
8. Dairy & eggs
9. Household and personal care
10. Meat & fish
11. Bakery
12. Nuts dessert & dried fruit
13. Candy
14. Oils & vinegars
15. Cereal & granola
16. Spices & seasonings
17. Pasta grains & rice
18. Baking
19. Sauces & condiments
20. Canned goods soups & broths
21. Coffee & tea
22. Frozen
23. Other

**Peppers:** fresh peppers (`jalapeño pepper`, `red pepper`, `banana pepper`, …) are product overrides that route to vegetables, because the spices keyword `pepper` would otherwise win. Spice forms (`red pepper flakes`, `crushed red pepper`, `black pepper`) stay in spices. Jarred peppers (`roasted red pepper`, `pepperoncini`) are not handled yet.

## Streamlit UI

```shell
just grocery-ui
# or: uv run streamlit run src/grocery_manager/ui/app.py
```

Sections (segmented control): **Create weekly plan** (meal planning, ingredient review, grocery list), **Add recipe**, **Pantry & recurring**.

**Phone / remote access:** see [`docs/operations/remote-access.md`](../../docs/operations/remote-access.md) (local Wi‑Fi by default; always-on host only if we implement #138).

UI performance research (Streamlit rerun model, Notion caching, phased roadmap): [`docs/ui/ui-performance-research.md`](../../docs/ui/ui-performance-research.md).

## Supported recipe sources

Most recipe blogs with structured HTML or JSON-LD work well. When available, **total cook time** is read from JSON-LD (`totalTime`, or `prepTime` + `cookTime`) for weeknight-friendly classification. TikTok and Instagram are **partially supported** — ingredients must appear in the caption text. When scraping fails, paste ingredients manually into Notion or use a blog link.

## Notion database schema (auto-detected)

Key columns:

| Column | Type | Used for |
|--------|------|----------|
| Name | title | Recipe name |
| Link | url | Source URL |
| Ingredients | rich_text | Full raw ingredient lines |
| Meal | select | Breakfast, Lunch, Dinner, … |
| Protein | multi_select | Chicken, Fish, Beans, … |
| Cuisine | multi_select | Italian, Asian, Mexican, … |
| Dinner/Lunch Category | multi_select | Curry, Pasta, Bowl, …; include **N/A** for dessert/drink/breakfast |
| Cuisine / Tags | multi_select | Include **N/A** when a value is not applicable (optional explicit tag) |
| Protein | multi_select | **N/A** = no primary protein (**None** is legacy; normalize via repair) |
| Dinner: Weeknight Friendly | checkbox | Meal-planning filter |
| Synced from NYT recipe box | checkbox | Set automatically by NYT recipe-box sync in the Streamlit app |

Optional env overrides: `NAME_COLUMN`, `LINK_COLUMN`, `INGREDIENTS_COLUMN`.
