# /// script
# requires-python = ">=3.12"
# dependencies = ["playwright==1.65.3"]
# ///
"""Visit deployed apps in a real browser so Streamlit Community Cloud keeps them awake.

Community Cloud puts an app to sleep after 12 hours with no visitors. A plain HTTP
request doesn't count: the server answers any GET with a static HTML shell, and only
the browser-side JavaScript in that shell opens the session that counts as a visit.
So this opens each page in headless Chromium, clicks "Yes, get this app back up!" if
the app is already asleep, and stays on the page long enough for the session to start.

Usage: uv run scripts/keep_awake.py https://<app>.streamlit.app [https://<app2>.streamlit.app ...]
"""

import sys

from playwright.sync_api import Browser, Locator, Page, sync_playwright
from playwright.sync_api import Error as PlaywrightError

WAKE_BUTTON = "Yes, get this app back up!"
# How long to stay on the page so the app's session registers as a visit.
STAY_MS = 30_000
# How long a sleeping app can take to boot after the wake button is clicked.
WAKE_MS = 120_000


def find_wake_button(page: Page) -> Locator | None:
    """Return the wake button if it is on the page or in any of its frames, else None."""
    for frame in page.frames:
        button = frame.get_by_role("button", name=WAKE_BUTTON)
        if button.count() > 0:
            return button.first
    return None


def visit(browser: Browser, url: str) -> str:
    """Visit one app and return what happened. Raises if the app won't wake."""
    page = browser.new_page()
    try:
        page.goto(url, wait_until="domcontentloaded", timeout=120_000)
        page.wait_for_timeout(10_000)

        button = find_wake_button(page)
        if button is None:
            page.wait_for_timeout(STAY_MS)
            return "awake"
        button.click()
        # Give the app time to boot, then stay a while on the running app.
        page.wait_for_timeout(WAKE_MS)
        if find_wake_button(page) is not None:
            raise RuntimeError("clicked the wake button but the app is still asleep")
        page.wait_for_timeout(STAY_MS)
        return "was asleep, woke it"
    finally:
        page.close()


def main() -> None:
    urls = sys.argv[1:]
    if not urls or not all(url.startswith("https://") for url in urls):
        raise SystemExit("usage: keep_awake.py https://<app>.streamlit.app [...]")

    failed = []
    with sync_playwright() as p:
        browser = p.chromium.launch()
        # Visit every app even if an earlier one fails, then fail the run at the end.
        for url in urls:
            try:
                print(f"{url}: {visit(browser, url)}", flush=True)
            except (PlaywrightError, RuntimeError) as exc:
                print(f"{url}: FAILED: {exc}", flush=True)
                failed.append(url)
        browser.close()
    if failed:
        raise SystemExit(f"{len(failed)} of {len(urls)} apps failed: {', '.join(failed)}")


if __name__ == "__main__":
    main()
