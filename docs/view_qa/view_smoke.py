"""Replay one FoodTrace demo journey at three viewport widths with Playwright."""
import json
import os
import sys
from importlib.metadata import version
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

from playwright.sync_api import sync_playwright

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
os.environ.update(CHAIN_MODE="demo", DATABASE_URL="", RPC_URL="")
from app import app, create_app

ORIGIN = "http://127.0.0.1"
SIZES = [(320, 844), (390, 844), (1440, 900)]


def run_viewport(browser, service, width, height):
    if service.extensions["ledger"].mode != "demo":
        raise RuntimeError("This check requires a disposable demo ledger.")
    client = service.test_client()
    mobile = width < 600
    context = browser.new_context(
        service_workers="block", viewport={"width": width, "height": height},
        is_mobile=mobile, has_touch=mobile,
    )
    context.add_init_script("sessionStorage.setItem('ft-view', 'c')")
    errors = []

    def intercept(route):
        req = route.request
        url = urlsplit(req.url)
        if f"{url.scheme}://{url.netloc}" != ORIGIN or req.method not in ("GET", "POST"):
            errors.append("Unexpected network request")
            return route.abort()
        path = url.path + ("?" + url.query if url.query else "")
        with client.open(path, method=req.method, data=req.post_data,
                         content_type=req.headers.get("content-type")) as result:
            route.fulfill(status=result.status_code, body=result.data,
                          content_type=result.content_type)

    context.route("**/*", intercept)
    page = context.new_page()
    page.set_default_timeout(8000)
    page.on("pageerror", lambda exc: errors.append(str(exc)))
    loc = page.locator
    passed = 0

    def check(label, condition):
        nonlocal passed
        fits = page.evaluate("() => document.documentElement.scrollWidth <= innerWidth + 1")
        if not condition or not fits:
            reason = "horizontal overflow" if not fits else label
            raise AssertionError(f"{width}px, check {passed + 1}, {page.url}: {reason}")
        passed += 1

    def go(path, selector):
        page.goto(ORIGIN + path)
        loc(selector).first.wait_for()

    def press(selector):
        target = loc(selector)
        target.tap() if mobile else target.click()

    def batch(number):
        return client.get(f"/api/foods/{number}").get_json()

    def selected(number):
        return (loc("#pick").input_value() == str(number)
                and parse_qs(urlsplit(page.url).query).get("id") == [str(number)])

    def single_layout():
        return ("view" not in parse_qs(urlsplit(page.url).query)
                and not loc("#choose-view, #view-menu, [data-view]").count())

    def check_bookmarks(number):
        assert selected(number)
        for view in "cba":
            go(f"/manage?id={number}&view={view}", "#pick")
            check(f"Retain batch {number} in bookmark {view}",
                  single_layout() and selected(number))

    def record_order():
        loc("[name=amount]").fill("182.50")
        press("#tx button")
        loc("input[name=note]").wait_for()

    def pending():
        tomato = batch(4)
        return tomato["status"] == "Pending" and len(tomato["history"]) == 2

    try:
        for view in "abc":
            home = "/" if view == "a" else f"/?view={view}"
            go(home, ".samples")
            assert not loc('a[href="/deploy"]').count()
            press("#contracts")
            loc("#modal[open]").wait_for()
            assert "No wallet is needed" in loc("#modal").inner_text()
            assert not loc('#modal a[href="/deploy"]').count()
            press("#close")
            check(f"Shared examples in {view}",
                  single_layout() and loc("main h1").inner_text() == "Receiving"
                  and "Shared demo" in loc(".samples").inner_text()
                  and loc(".samples a").count() == 2)
            if loc("#filter").is_visible():
                loc("#filter").select_option("Blocked")
            else:
                press('[data-show="Blocked"]')
            check("Blocked filter and global total",
                  loc("#match-count").inner_text() == "Showing 1 of 4 batches"
                  and "all batches" in loc(".kicker").inner_text().lower()
                  and loc(".amt").inner_text() == "S$500.00"
                  and "FT-002" in loc("tbody").inner_text())
            loc("#search").fill("Strawberry")
            check("Empty filtered list", loc("#none").is_visible()
                  and loc("#match-count").inner_text() == "Showing 0 of 4 batches")
            press("#clear-filters")
            check("Clear filters", loc("tr[data-id]").count() == 4
                  and not loc("#match-count").is_visible() and not loc("#search").input_value())
            for number, events, amount in [(1, 5, "S$500.00"), (2, 3, "S$0.00")]:
                press(f'.samples a[href="/trace?id={number}"]')
                loc(".event").first.wait_for()
                check(f"Example {number} history", loc(".event").count() == events
                      and amount in loc("main").inner_text())
                go(home, ".samples")
            for key in ("9999", "1&id=3", "0", "FT-000", ""):
                go(f"/manage?id={key}&view={view}", "main h1")
                check(f"Reject ID {key!r}", not loc("#tx, #pick").count()
                      and loc("h1").inner_text() in ("Invalid batch ID", "Batch not found"))

        go("/manage?id=1&view=a", "#pick")
        loc("#pick").select_option("4")
        check_bookmarks(4)
        page.reload()
        loc("#pick").wait_for()
        check("Selection after reload", selected(4))

        record_order()
        result = loc("select[name=result]")
        note = loc("input[name=note]")
        check("No preset outcome", not result.input_value() and pending())
        note.fill("Valid notes alone")
        press("#tx button")
        check("Require explicit decision", result.evaluate("e => !e.validity.valid") and pending())
        for decision in ("pass", "fail"):
            result.select_option(decision)
            note.fill("    ")
            press("#tx button")
            loc("#notice.error").wait_for()
            check(f"Reject blank note for {decision}",
                  "inspection note" in loc("#notice").inner_text() and pending())

        note.fill("Synthetic evidence")
        press("#tx button")
        press(".negative-tests summary")
        loc("#tx button.danger").first.wait_for()
        check("Failed inspection", batch(4)["status"] == "Failed"
              and loc("#tx button.danger").count() == 2)
        press("#tx button:last-child")
        loc(".work > .result-note.bad").wait_for()
        tomato = batch(4)
        visible = loc(".work > .result-note.bad").evaluate(
            """el => { const r = el.getBoundingClientRect();
              return el === document.activeElement && r.top >= 0 && r.bottom <= innerHeight + 1;
            }""")
        check("Blocked approval with visible receipt",
              visible and len(tomato["history"]) == 3 and not tomato["approved"])

        go("/manage?new=1&role=producer&view=c", "input[name=name]")
        for key, value in [("name", "Kiwi"), ("origin", "SG"), ("ref", "PO-FIRST-USER-02")]:
            loc(f"input[name={key}]").fill(value)
        press("#tx button")
        loc("#pick").wait_for()
        check_bookmarks(5)
        record_order()
        result.select_option("pass")
        note.fill("Synthetic pass")
        press("#tx button")
        loc("[data-method=confirmReceipt]").wait_for()
        kiwi = batch(5)
        check("Receipt still required", kiwi["status"] == "Passed" and not kiwi["approved"])
        press("#tx button")
        press("#confirm-action")
        loc("[data-method=approvePayable]").wait_for()
        press("#tx button")
        press("#confirm-action")
        loc(".negative-tests summary").wait_for()
        loc(".result-note.good").get_by_text("Payable approved", exact=True).wait_for()
        go("/", ".amt")
        check("Total after approval", loc(".amt").inner_text() == "S$682.50"
              and "Shared demo" in loc(".samples").inner_text())
        check(f"Browser errors {errors}", not errors)
        if passed != 49:
            raise AssertionError(f"Expected 49 checkpoints, ran {passed}.")
        return {"viewport": [width, height], "touch": mobile, "passed": passed}
    finally:
        context.close()


def main():
    channel = os.environ.get("QA_BROWSER_CHANNEL") or None
    with sync_playwright() as pw:
        browser = pw.chromium.launch(headless=True, channel=channel)
        try:
            runs = [run_viewport(browser, app if i == 0 else create_app(), width, height)
                    for i, (width, height) in enumerate(SIZES)]
            print(json.dumps({
                "scope": "Local Flask test client, SQLite and PyEVM. Same 49 checks per viewport.",
                "playwright": version("playwright"), "channel": channel or "chromium",
                "browser": browser.version, "runs": runs,
            }, indent=2))
        finally:
            browser.close()


if __name__ == "__main__":
    main()
