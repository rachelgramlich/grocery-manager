# Household apps UI shell

Gift Manager, Maintenance Manager and Grocery Manager share one layout so they feel like
one family of apps. **Gift Manager is the reference.** Keep this file identical in all three
repos; change it in all three at once.

## Principle

Utilities live in the left sidebar. The main area holds only the page's own work: a title,
an optional stats row, and the content (cards, forms, lists).

## Sidebar, top to bottom

1. **Brand**: emoji + app name (bold, ~19-20px) and a one-line muted subtitle.
2. **Page links**: one row per page, current page tinted. No buttons-as-boxes for nav.
3. Divider.
4. **Page controls**: filters and pickers for the current page only (occasion, month,
   categories...). Hidden on pages that don't use them.
5. Divider (when page controls are shown).
6. **Utilities**, full-width, in this order: `Refresh from Notion` (if the app has one),
   `Open Notion hub ↗`, `Send feedback`, then any debug expander.
7. **Caption**: `Today: Sun Dec 6, 2026 · <timezone>`, then sign-in / sign-out if enabled.

The sidebar starts open on desktop and collapsed on phones (`initial_sidebar_state="auto"`).

## Main area

- Page title as the first thing on the page (e.g. "Christmas 2026", "December 2026",
  "Create weekly plan"). The app name is in the sidebar brand, not repeated here.
- Optional pill on the right of the title (Gift's countdown).
- Stats row, then content. White cards (radius 14px, soft shadow) on the tinted page.
- No Notion links, feedback, refresh or page pickers in the main area.

## Tokens (`.streamlit/config.toml`)

Same keys in every app; only the hue changes per app.

| Role | Key | Gift | Maintenance | Grocery |
|------|-----|------|-------------|---------|
| Accent | `primaryColor`, `linkColor` | `#3461c1` | `#6341a5` | `#8b1a5c` |
| Page | `backgroundColor` | `#b8cdf4` | `#e6e0f2` | `#ffe4f0` |
| Cards / inputs | `secondaryBackgroundColor` | `#ffffff` | `#f8f6fc` | `#fff9fc` |
| Text | `textColor` | `#1e2f55` | `#3a2849` | `#5c1040` |
| Border | `borderColor` | `#bccdee` | `#a894c8` | `#d48aad` |
| Sidebar | `[theme.sidebar] backgroundColor` | `#e8effc` | `#f8f6fc` | `#fff9fc` |

Shared: `base = "light"`, `baseRadius = "10px"`, `showWidgetBorder = true`,
`toolbarMode = "minimal"`, `gatherUsageStats = false`.

## Guard against drift

Each repo has a small test that renders the app headless and checks the sidebar holds the
brand, page links, Notion hub link and feedback, and that the main area holds none of the
utilities (`tests/ui/test_ui_shell.py` in maintenance,
`tests/src/grocery_manager/ui/test_ui_shell.py` in grocery; Gift can add one the same way). If an app moves a utility back into the main area, CI fails.
