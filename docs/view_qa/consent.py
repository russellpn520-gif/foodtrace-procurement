"""Run python docs/view_qa/consent.py from the repo root, with Playwright installed."""
import json
import os
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path
from urllib.parse import urlsplit

from playwright.sync_api import expect, sync_playwright

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
os.environ.update(CHAIN_MODE="demo", DATABASE_URL="", RPC_URL="")
from app import app

ORIGIN = "http://127.0.0.1"
DIALOG = "dialog[open]"


def run(browser):
    if app.extensions["ledger"].mode != "demo":
        raise RuntimeError("Requires a fresh demo ledger.")
    client = app.test_client()
    errors, posts = [], []
    context = browser.new_context(viewport={"width": 390, "height": 844},
                                  is_mobile=True, has_touch=True, service_workers="block")

    def route_local(route):
        req = route.request
        url = urlsplit(req.url)
        if f"{url.scheme}://{url.netloc}" != ORIGIN or req.method not in ("GET", "POST"):
            errors.append("Unexpected request")
            return route.abort()
        if req.method == "POST":
            posts.append(req.post_data_json["method"])
        path = url.path + ("?" + url.query if url.query else "")
        with client.open(path, method=req.method, data=req.post_data,
                         content_type=req.headers.get("content-type")) as response:
            route.fulfill(status=response.status_code, body=response.data,
                          content_type=response.content_type)

    def state(*expected):
        row = client.get("/api/foods/3").get_json()
        events = [h["event"] for h in row["history"]]
        if (events != ["FoodRegistered", "OrderCreated", "FoodInspected", *expected]
                or row["approved"] != ("PayableApproved" in expected) or row["amountCents"] != 76500):
            raise AssertionError((events, row["approved"], row["amountCents"]))

    def operator():
        page = context.new_page()
        page.on("pageerror", lambda error: errors.append(str(error)))
        # Only the browser clock is paused. The EVM and Flask responses are real.
        now = datetime.now(timezone.utc)
        page.clock.install(time=now)
        page.clock.pause_at(now + timedelta(minutes=1))
        page.goto(ORIGIN + "/manage?id=3")
        page.locator("#tx button").wait_for()
        return page

    def center(locator):
        rect = locator.bounding_box()
        return (rect["x"] + rect["width"] / 2, rect["y"] + rect["height"] / 2)

    def review(page, repeat=False):
        # Use the original regression point when it lies inside the triggering button.
        start = page.locator("#tx button")
        xy = (294, 603) if start.evaluate("b => document.elementFromPoint(294,603) === b") else center(start)
        page.touchscreen.tap(*xy)
        dialog = page.locator(DIALOG)
        expect(dialog).to_contain_text("FT-003")
        expect(dialog).to_contain_text("S$765.00")
        expect(dialog.locator("[value=cancel]")).to_be_focused()
        action = dialog.locator("#confirm-action")
        expect(action).to_be_disabled()
        page.clock.fast_forward(291)
        if repeat:
            page.touchscreen.tap(*xy)
        expect(dialog).to_be_visible()
        expect(action).to_be_disabled()
        return action

    def consent(page):
        action = review(page)
        page.clock.fast_forward(360)
        expect(action).to_be_enabled()
        page.keyboard.press("Tab")
        expect(action).to_be_focused()
        page.keyboard.press("Enter")
        expect(page.locator(DIALOG)).to_have_count(0)

    context.route("**/*", route_local)
    try:
        first, stale = operator(), operator()
        state()
        for key in ("Enter", "Escape"):
            review(first)
            first.keyboard.press(key)
            expect(first.locator(DIALOG)).to_have_count(0)
            state()
        review(stale, repeat=True)
        consent(first)
        first.locator(".result-note.good").wait_for()
        state("ReceiptConfirmed")

        stale.clock.fast_forward(360)
        stale.locator("#confirm-action").tap()
        expect(stale.locator("#notice")).to_contain_text("record changed")
        state("ReceiptConfirmed")

        review(first, repeat=True)
        first.locator("dialog [value=cancel]").tap()
        expect(first.locator(DIALOG)).to_have_count(0)
        state("ReceiptConfirmed")
        consent(first)
        expect(first.locator(".result-note.good")).to_contain_text("Payable approved")
        state("ReceiptConfirmed", "PayableApproved")
        if errors or posts != ["confirmReceipt", "approvePayable"]:
            raise AssertionError((errors, posts))
        return {"batch": "FT-003", "writes": posts, "repeatedTapMs": 291, "passed": True}
    finally:
        context.close()


if __name__ == "__main__":
    with sync_playwright() as pw:
        chrome = pw.chromium.launch(channel=os.getenv("QA_BROWSER_CHANNEL") or None)
        try:
            print(json.dumps(run(chrome)))
        finally:
            chrome.close()
