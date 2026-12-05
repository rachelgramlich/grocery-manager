# Scripts

Small **maintainer** Python scripts that are not part of the installable package. Run from the **repo root** with `PYTHONPATH=src` (or via `uv run` after `just setup`).

| Script | Purpose |
| --- | --- |
| `recipe_metadata_repair.py` | Strip invalid Dinner/Lunch Category tags and/or backfill empty metadata (`--strip`, `--backfill`, `--dry-run`) |
| `record_weekly_loading_smoke.py` | Capture weekly-plan loading smoke for UI perf work |
| `keep_awake.py` | Visit the deployed app in headless Chromium so Streamlit Cloud doesn't put it to sleep; run every 6 hours by `.github/workflows/keep-awake.yml` (`uv run scripts/keep_awake.py URL`) |

Product entry points live in **`Justfile`** (`just grocery-ui`, `just check`, …) and **`src/grocery_manager/`**, not here.

For paths under the repo, import `src.grocery_manager.paths` (after `PYTHONPATH=src`) instead of computing `parents[N]` locally — see [`docs/architecture/path-anchors.md`](../docs/architecture/path-anchors.md).
