# Agent instructions (grocery_manager)

## Issues (slash commands = primary UX)

**Cursor Cloud Agents:** the `/` menu may not list repo workflows. The agent still loads **`.cursor/rules/repo-slash-workflows.mdc`** (`alwaysApply: true`) — it maps each **`/<name>`** to the prompt file under **`.cursor/commands/`**; say the workflow name or `@` that rule and the agent follows the same steps as desktop.

| You type | Purpose |
| --- | --- |
| **`/create-issues`** | One or more notes → auto **bug vs backlog**, merge by **code area**, create GitHub issue(s) via **`gh`** |
| **`/triage-feedback-inbox`** | GitHub `user-feedback-inbox` → merge/split draft → promote backlog via **`gh`** (`.cursor/commands/grocery-manager/triage-feedback-inbox.md`) |
| **`/create-issues-from-backlog`** | Alias → **`/triage-feedback-inbox`** (`.cursor/commands/grocery-manager/create-issues-from-backlog.md`) |
| **`/app-review`** | Hands-on Streamlit UAT → findings → optional grouped **`gh`** issues (see `.cursor/commands/grocery-manager/app-review.md`) |
| **`/app-smoke`** | Holistic headless + browser sign-off before UI work is done (`.cursor/commands/grocery-manager/app-smoke.md`) |
| **`/grocery-quality-review`** | Weekly grocery list sign-off: golden weeks + smoke (`.cursor/commands/grocery-manager/grocery-quality-review.md`, **`docs/quality/grocery-quality.md`**) |
| **`/architecture-review`** | Standards audit + optional **`audit`** issues (shared: `.cursor/commands/shared/architecture-review.md`) |
| **`/list-enhancements`** | Open backlog (`grocery-manager` label) via **`gh`** (`.cursor/commands/grocery-manager/list-enhancements.md`) |
| **`/work-on-issue N`** | Implement one issue — area → files and UAT rules **below** + shared `.cursor/commands/shared/work-on-issue.md` |
| **`/tidy-project`** | Repo-wide structure-only tidy PR(s) (shared: `.cursor/commands/shared/tidy-project.md`) |
| **`/create-command`** | Add slash command or skill without name collisions (shared: `.cursor/commands/shared/create-command.md`) |
| **`/performance-audit`** | Time every control (`just performance-audit`), rank slowest-first, research fixes, file grouped issues, fix and re-measure (`.cursor/commands/grocery-manager/performance-audit.md`, harness: `docs/quality/performance-audit.md`, report: `docs/quality/performance.md`) |
| **`/sync-store-aisles`** | Notion → `store_aisles.txt` keyword sync (`.cursor/commands/grocery-manager/sync-store-aisles.md`) |
| *(automatic)* **`tidy-first` skill** | While implementing work: tidy inline, **S** vs **B** in separate commits; may file follow-up issues for **B** spotted during tidy (not in **S** commits) |

**Layout:** [rg-ai](https://github.com/rachelgramlich/rg-ai) **git submodule** at **`.cursor/rg-ai`**. Shared slash files via **`.cursor/commands/shared/`** → `.cursor/rg-ai/.cursor/commands`. Grocery-only commands live in **`.cursor/commands/grocery-manager/`**. **Discovery:** Cursor also lists each workflow when there is a **`.cursor/commands/<name>.md`** at the repo root of that folder — this repo adds **symlinks** there (same filenames as **`/<name>`**) so the `/` menu finds them reliably; the real files stay under **`shared/`** and **`grocery-manager/`**. After clone or new worktree: **`git submodule update --init --recursive`** once if shared content is missing. **Command-only workflows** must not duplicate the same name under `.cursor/skills/` (see **`/create-command`**).

### Labels and areas (for `/create-issues`, `/work-on-issue`)

| Item | Value |
| --- | --- |
| **Backlog label** | `grocery-manager` |
| **Bug label** | `bug` |
| **Area labels** | `gw-area-ui`, `gw-area-parser`, `gw-area-shopping`, `gw-area-recipes`, `gw-area-cli`, `gw-area-other` |
| **List backlog** | **`/list-enhancements`** or `gh issue list --label grocery-manager --state open` |
| **Verify** | `just check` (includes holistic UI smoke tests) |
| **Holistic UI smoke** | `just smoke-ui` (headless AppTest; mocked Notion in CI) |
| **Grocery list quality** | `just golden-grocery` + **`docs/quality/grocery-quality.md`** (no Notion secrets in CI) |

**Enhancement create example:** `gh issue create … --label grocery-manager --label gw-area-ui` with template sections **Description**, **Expected behavior & manual test hints**, **Area**.

**Area → files (read first):**

| Area | Files |
| --- | --- |
| **ui** | `src/grocery_manager/ui/app.py`, `docs/ui/ui-map.md`, `src/grocery_manager/ui/ids.py`, `src/grocery_manager/ui/views/` |
| **parser** | `src/grocery_manager/ingredients/normalize.py`, `src/grocery_manager/ingredients/_patterns.py` |
| **shopping** | `src/grocery_manager/shopping/grocery_list.py`, `src/grocery_manager/shopping/pantry.py` |
| **recipes** | `src/grocery_manager/recipes/add_recipe.py`, `src/grocery_manager/recipes/scraper.py` |
| **cli** | `src/grocery_manager/cli/` |
| **other** | skim issue + grep |

Area from label `gw-area-<name>` or `### Area` in the issue body.

**UI vocabulary:** **page** / **block** / **control** and dot IDs (`weekly.grocery_pre_build`, `global.global.refresh`, …) — see **`docs/ui/ui-map.md`**. Weekly tab rail, collapse, and happy path: **`docs/ui/weekly-flow-ui.md`**. Say **store aisle** for aisle grouping (not “section”).

**UI tests:** import `APP_PATH`, `UI_ROOT`, `ui_source`, `pantry_page_source` from `tests/src/grocery_manager/ui/ui_source.py` — no ad-hoc path literals.

### Manual verification (UI issues, for `/work-on-issue`)

**Before claiming done / opening a UI PR for review:** run **`just smoke-ui`** (or full **`just check`**). Holistic smoke uses headless **AppTest** and covers app import, first run, weekly saved-plan list load, and every primary page (see **`/app-smoke`**).

**Credential preflight (local prod `.env`):** `test -n "${NOTION_API_KEY:-}" && PYTHONPATH=src uv run python -c "from grocery_manager.config import load_config; load_config(); print('notion ok')"`. Missing `.env` is OK when secrets are in the environment.

**Cursor Cloud Agents — Notion CI secrets (optional live testing):** Configure the same five names as GitHub Actions: **`NOTION_CI_API_KEY`** plus the four **`NOTION_CI_*_DATABASE_ID`** values (see **`docs/operations/notion-ci-setup.md`**). They point at **`[GW CI]`** databases, not household prod. Default agent runs use mocked Notion (`just smoke-ui` / `just check`); no secrets required. **GitHub Actions** live read-only job: **`pull_request`** → **`main`** or manual **`workflow_dispatch`** only (`.github/workflows/notion-nightly-readonly.yml`, #426) — no nightly schedule.

When live Notion is needed (browser smoke, `-k "live and read_only"`, or Streamlit against CI data):

1. Prefer **read-only** paths; undo any accidental writes to CI databases before sign-off.
2. Optional: `export NOTION_CI_LIVE=1` to force CI IDs even if a prod `NOTION_API_KEY` is present in `.env`.
3. **Preflight** (maps `NOTION_CI_*` → `NOTION_*` like Actions, then `load_config()`):

```bash
PYTHONPATH=src uv run python -c "from tests.notion_test_env import apply_notion_ci_env_for_live_tests; apply_notion_ci_env_for_live_tests(); from grocery_manager.config import load_config; load_config(); print('notion ok')"
```

4. **Live pytest:** `uv run pytest tests/src/grocery_manager/ui/test_holistic_ui_smoke_apptest.py -k "live and read_only" -q` (after preflight mapping, or rely on pytest startup via `tests/notion_test_env.py`).

5. **Streamlit:** run preflight mapping in the same shell before `just grocery-ui`, or export `NOTION_CI_LIVE=1` and ensure Cloud secrets are set (no `.env` required).

When preflight succeeds: **browser smoke** required — `just grocery-ui` (or `uv run streamlit run src/grocery_manager/ui/app.py`). Exercise **all** page picker tabs; on **Create weekly plan**, open **Continue a saved weekly plan** and confirm the saved-plan list loads without error. Then user spot-check in chat before `gh pr comment` sign-off (unless user delegates full UAT).

**Notion UAT cleanup:** If browser smoke **writes** to Notion (status, ingredients, plans, pantry, etc.), **undo every test change before sign-off** — same UI/API path, restore prior values, and say what you reverted in chat/PR. Prefer read-only smoke when a write is not required to prove the feature.

Always state in chat and PR:

- **`Holistic smoke: ran`** (`just smoke-ui`), **`Holistic smoke: skipped — <reason>`**, or **`Holistic smoke: N/A (non-UI)`**
- **`Browser smoke: ran`**, **`Browser smoke: skipped — <reason>`**, or **`Browser smoke: N/A (non-UI)`**

Skills (committed): `.cursor/skills/tidy-first/SKILL.md` (mirrored under `.agents/skills/tidy-first/`). Do **not** add a `tidy-project` skill — it collides with the **`/tidy-project`** command in Cursor’s `/` menu.

### Finding `/tidy-project` (command) and `tidy-first` (skill)

**`/tidy-project`** is a **slash command** from `.cursor/commands/shared/tidy-project.md` (also **`.cursor/commands/tidy-project.md`** — symlink for Cursor). Menu label: **`/tidy-project`** (filename). Commands load from **workspace root** `.cursor/commands/`; each command is linked at **`.cursor/commands/<name>.md`** so **`/`** can list it.

1. Open this **repo root** as the workspace (folder that contains `.cursor/commands/`).
2. Confirm **only** the shared tidy-project command exists (no `.cursor/skills/tidy-project/`).
3. **Agent** chat (not Ask-only): type **`/`** → **`tidy-project`** (alongside `/create-issues`, `/work-on-issue`, …).
4. **Customize → Skills** shows **`tidy-first`** only; **`/tidy-project`** is under **commands**, not skills.
5. **Diagnostic:** If other repo commands appear but not **`/tidy-project`**, you likely still have a local **`tidy-project` skill** or ran **`/migrate-to-skills`** (remove `.cursor/skills/tidy-project/` and reload). If **no** repo commands appear, wrong workspace root or chat surface.
6. **Cursor Cloud / web Agents:** **`/`** may stay empty — use **`.cursor/rules/repo-slash-workflows.mdc`** (always on) or name the workflow (e.g. “run **`/app-smoke`**”); the agent reads the mapped **`.cursor/commands/...`** file. **Desktop** still has the **`/`** picker when **`.cursor/commands/<name>.md`** exists.
7. Do **not** run **`/migrate-to-skills`** on this repo if you want to keep **`/tidy-project`** as a command — migration duplicates commands as skills and breaks the menu entry.

**Requires `gh`** authenticated for this repo. **Create issues on This Mac** when possible. Cloud agents should ask the user to switch before running **`/create-issues`**.

### Backlog ship checklist (enhancements)

1. PR title: `#<issue-number>: <issue title>` (truncate title if needed for GitHub limits)
2. PR body: full **`.github/pull_request_template.md`** (Summary, Test plan, Manual verification) plus an **`## Issue`** section with **`Closes #<issue-number>`** — see **Close issues via PR body** below
3. Create PRs **ready for review** (not draft) unless the user asks for a draft.
4. **Cloud Agents — after `create_pr`:** run **`/review`** (follow **`~/.cursor/skills-cursor/review/SKILL.md`**). Incorporate findings (fix, re-run verify, push). **`subscribe_github_pr`**; on review comments, reply, **`resolve_comment`** when fixed, push, re-subscribe until merge/close.
5. Manual UAT: non-UI → agent runs checks and posts sign-off via **`gh pr comment`** (see `/work-on-issue`); UI → run **`just smoke-ui`** before PR ready, and Cloud agents **must** browser-smoke Streamlit when Notion preflight succeeds (**prod** `NOTION_*` in `.env` **or** Cloud **`NOTION_CI_*`** secrets per block above), then user confirms in chat (default) before sign-off. **Always** state **`Holistic smoke: …`** and **`Browser smoke: …`** in chat and the PR — details in `/work-on-issue` and **`/app-smoke`**

Do not close backlog issues by hand — merge with `Closes #N` in the **PR description** (not comments).

### `/work-on-issue` (ship summary)

Full steps: **`.cursor/commands/shared/work-on-issue.md`** (or say **`/work-on-issue N`** on Cloud). **`AGENTS.md` is canonical** for labels, verify, UAT, and PR body rules below.

1. **`gh issue view N`** → branch `cursor/<slug>-<suffix>` off `main` (slug from title; suffix per your Cloud/desktop rules).
2. Implement; run **`just check`** (and issue-specific checks) **before** opening the PR.
3. Review branch diff vs `main`; fix and re-run checks.
4. **Ship:** PR title `#N: <issue title>`; body = **`.github/pull_request_template.md`** filled out + **`## Issue`** / **`Closes #N`** when the PR finishes that issue (`fix: …` title OK for bugs).
5. **UAT:** non-UI vs UI rules in **Manual verification** above; always **`Holistic smoke:`** / **`Browser smoke:`** in chat and PR.
6. Ready for review (not draft) unless the user asks otherwise.

#### `Closes #N` (GitHub + Cloud)

- GitHub closes an issue only when the **merged PR description** contains **`Closes #N`** / **`Fixes #N`** / **`Resolves #N`**. **Title, commits, and comments do not count** (e.g. #490 stayed open after #495 because the body had no `Closes` line).
- **`/work-on-issue`:** require **`Closes #N`** when acceptance criteria are met; use **`Part of #N`** or omit only for a deliberate slice. File follow-ups for gaps; close the parent when the issue itself is done.
- **`ManagePullRequest`:** `create_pr` body must include template + **`Closes #N`**; **`update_pr`** must **append** status notes and **not** remove the **`## Issue`** block. Pre-merge: `gh pr view --json closingIssuesReferences`.
- Already merged without `Closes #N`: tell the user; owner may close **completed** manually.

## User workflow

**Streamlit + Notion only.** Run `just grocery-ui` for recipes, meal planning, pantry, NYT recipe-box sync, and grocery lists.

After `just setup`, `.cursor/skills/developing-with-streamlit` (UI, symlink into `.venv`). **`tidy-first`** skill is committed under `.cursor/skills/`; **`/tidy-project`** is shared under `.cursor/commands/shared/`.

## Structure-only tidy (agents)

- **S vs B:** Follow the **`tidy-first`** skill — structure (**S**) and behavior (**B**) in **separate commits**. Repo-wide structure passes → **`/tidy-project`** (shared command).
- **Verify before push:** `just check` runs `ruff check`, `ruff format --check`, and `pytest` on `src/` and `tests/`. Equivalent: `uv run ruff check && uv run ruff format --check && uv run pytest`.
- **CI:** GitHub Actions runs the same checks via `just ci` on every PR.

### Cloud Agents: GitHub CI on PR branches

When this chat **pushes** a branch that has (or will have) a PR:

1. **Before push (when practical):** run **`just ci`** or **`just check`** locally so obvious failures are caught early.
2. **After push:** use the **subscribe** skill (`~/.cursor/skills-cursor/subscribe/SKILL.md`) — **`cursor-subscriptions-subscribe_github_ci`** on the branch — then end the turn and wait for the result instead of polling in a loop.
3. **On failure notification:** read failed logs (`gh run view --log-failed`, or **`ci-investigator`** / **`ManagePullRequest` `get_ci_status`**), fix, commit, push, and **re-subscribe** until checks are green or you are blocked and must ask the user.
4. **On success:** unsubscribe CI waiters you no longer need (see subscribe skill); say CI is green in chat/PR when signing off.

When this chat **created** the PR, **`subscribe_github_pr`** is required (backlog ship checklist §4), not optional.

- **UI regression tests:** Import `APP_PATH`, `UI_ROOT`, `ui_source`, `pantry_page_source` from `tests/src/grocery_manager/ui/ui_source.py` — do not copy Streamlit path literals into individual tests.
- **Dedupe constants:** One owning module for repeated paths or regex — `src/grocery_manager/paths.py` and `tests/repo_paths.py` for tree anchors; `APP_THEME_STATIC_CSS` in `theme.py`; unicode/qty patterns in `ingredients/_patterns.py`; shared CLI deprecation strings in `cli/` shims. Full map: `docs/architecture/path-anchors.md`.
- **UI / AppTest helpers:** `tests/src/grocery_manager/ui/ui_source.py` (`app_source`, `weekly_plan_source`, `apptest_from_app`, …).
