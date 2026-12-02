"""Render the local web app and capture screenshots for review."""

import time
from pathlib import Path

from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "reports"
OUT.mkdir(exist_ok=True)
URL = "http://127.0.0.1:8770"

with sync_playwright() as p:
    browser = p.chromium.launch(channel="chrome", headless=True)
    page = browser.new_page(viewport={"width": 1280, "height": 1000}, device_scale_factor=1)
    page.goto(URL, wait_until="networkidle", timeout=60000)
    page.wait_for_timeout(1500)
    page.screenshot(path=str(OUT / "ui_home.png"), full_page=True)
    print("home ok")

    page.fill("#input", "老板又让周末加班，我想拒绝")
    page.wait_for_timeout(300)
    page.screenshot(path=str(OUT / "ui_typed.png"), full_page=True)

    page.click("#go")
    try:
        page.wait_for_selector("#resultPanel:not([hidden])", timeout=90000)
        page.wait_for_timeout(800)
        page.screenshot(path=str(OUT / "ui_result.png"), full_page=True)
        print("result ok:", page.inner_text("#output")[:80])
    except Exception as exc:  # noqa: BLE001
        print("result failed:", exc)
        page.screenshot(path=str(OUT / "ui_error.png"), full_page=True)

    # 释礼 tab
    page.click('.tab[data-dir="to_plain"]')
    page.fill("#input", "我听闻，古人设宴，并非只为一餐之饱，也是借饭食来观朋友情义。今日正逢星期四，我开口求一食，看似嘴馋，其实是在给诸位一个行仁义、修情分的机会。")
    page.click("#go")
    try:
        page.wait_for_selector("#resultPanel:not([hidden])", timeout=90000)
        page.wait_for_timeout(600)
        page.screenshot(path=str(OUT / "ui_plain.png"), full_page=True)
        print("plain ok:", page.inner_text("#output")[:60])
    except Exception as exc:  # noqa: BLE001
        print("plain failed:", exc)

    browser.close()
