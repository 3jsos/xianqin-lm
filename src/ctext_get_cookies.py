"""Obtain a cf_clearance cookie for ctext.org with a real Chrome window.

ctext.org puts a Cloudflare Turnstile in front of HTML pages after a burst of
requests.  The official API needs an API key, so for a one-off corpus build we
open a real browser once, let the managed challenge settle, and export the
cookies for the polite fetcher.
"""

import json
import sys
import time
from pathlib import Path

from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parents[1]
STATE = ROOT / "data" / "cache" / "ctext_state.json"
TEST_URL = "https://ctext.org/analects/xue-er/zhs"


def solve(url: str = TEST_URL, timeout_s: int = 90) -> bool:
    with sync_playwright() as p:
        browser = p.chromium.launch(channel="chrome", headless=False, args=["--start-minimized"])
        ctx = browser.new_context(locale="zh-CN")
        page = ctx.new_page()
        page.goto(url, wait_until="domcontentloaded", timeout=60000)
        deadline = time.time() + timeout_s
        ok = False
        while time.time() < deadline:
            n = page.locator("td.ctext").count()
            title = page.title()
            if n > 0:
                ok = True
                break
            if "security" in page.content()[:2000] or "Checking" in page.content():
                pass
            try:
                page.wait_for_timeout(2000)
            except Exception:
                break
        print("title:", title, "| td.ctext:", n, "| ok:", ok)
        state = ctx.storage_state()
        STATE.parent.mkdir(parents=True, exist_ok=True)
        STATE.write_text(json.dumps(state, ensure_ascii=False, indent=2), encoding="utf-8")
        ua = page.evaluate("navigator.userAgent")
        (STATE.parent / "ctext_ua.txt").write_text(ua, encoding="utf-8")
        print("saved", STATE, "ua:", ua)
        browser.close()
        return ok


if __name__ == "__main__":
    url = sys.argv[1] if len(sys.argv) > 1 else TEST_URL
    sys.exit(0 if solve(url) else 1)
