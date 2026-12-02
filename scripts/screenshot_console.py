"""Capture the /console admin page."""

from pathlib import Path

from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "reports"

with sync_playwright() as p:
    browser = p.chromium.launch(channel="chrome", headless=True)
    page = browser.new_page(viewport={"width": 1280, "height": 1100}, device_scale_factor=1)
    page.goto("http://127.0.0.1:8770/console", wait_until="networkidle", timeout=60000)
    page.wait_for_timeout(1200)
    page.screenshot(path=str(OUT / "ui_console.png"), full_page=True)
    print("console ok")
    page.click("#run")
    page.wait_for_timeout(45000)
    page.screenshot(path=str(OUT / "ui_console_test.png"), full_page=True)
    print("test ok:", page.inner_text("#out")[:60])
    browser.close()
