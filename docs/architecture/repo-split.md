# Repository split (2026)

**Grocery Hub** stays in this repository. After merge, rename it on GitHub to **`grocery-manager`** so issues and history stay put.

Personal snippets live in a separate repo: **[`rg-playground`](https://github.com/rachelgramlich/rg-playground)**.

## After merging the split PR

1. GitHub → **Settings → General → Repository name** → `grocery-manager`.
2. Create an empty repo **`rg-playground`** on GitHub.
3. Seed it from branch **`rg-playground/initial`** on this repo (until merge, on `personal-repo`):
   ```shell
   git clone --branch rg-playground/initial \
     https://github.com/rachelgramlich/grocery-manager.git rg-playground
   cd rg-playground
   git remote set-url origin git@github.com:rachelgramlich/rg-playground.git
   git push -u origin main
   ```
   (Use `personal-repo` in the clone URL until you have renamed to `grocery-manager`.)
4. Local remotes:
   ```shell
   git remote set-url origin git@github.com:rachelgramlich/grocery-manager.git
   ```
5. Cursor Cloud environment: point at `grocery-manager` if it still references the old name.

## What moved to `rg-playground`

| Path | Notes |
| --- | --- |
| `src/python_practice/` | Practice exercises |
| `src/fisher_jenks_natural_breaks/` | Fisher Jenks scratch (not runnable without BigQuery env) |
| `src/color_calendar_events/` | Calendar color helper (JS) |
