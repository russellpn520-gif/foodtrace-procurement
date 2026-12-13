"""Exercise the saved comparisons. No wallet, live chain or balance is required."""
import os
import sys
from pathlib import Path
from urllib.parse import urlsplit

from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
os.environ.update(CHAIN_MODE="demo", DATABASE_URL="", RPC_URL="")
from app import app

ROOT_URL = "http://127.0.0.1"
output = os.getenv("QA_CAPTURE")
if output:
    Path(output).mkdir(exist_ok=True, parents=True)


def verify(browser, view, width):
    failures = []
    client = app.test_client()
    context = browser.new_context(
        viewport={"width": width, "height": 880},
        service_workers="block", has_touch=width <= 600, is_mobile=width <= 600)

    def route(handler):
        req = handler.request
        path = urlsplit(req.url)
        if (req.method != "GET" or f"{path.scheme}://{path.netloc}" != ROOT_URL
                or path.path.startswith("/api/")):
            failures.append(req.url)
            return handler.abort()
        with client.get(path.path) as reply:
            if reply.status_code != 200:
                failures.append((path.path, reply.status_code))
            handler.fulfill(status=reply.status_code, body=reply.data, content_type=reply.content_type)

    try:
        context.route("**/*", route)
        page = context.new_page()
        page.set_default_timeout(5000)
        page.on("pageerror", lambda e: failures.append(str(e)))
        page.goto(f"{ROOT_URL}/example" if view == "a" else f"{ROOT_URL}/example?view={view}")
        loc = page.locator
        loc("#check").wait_for()
        assert "view=" not in page.url and not loc("[data-view], #view-menu").count()
        page.evaluate("document.fonts.ready")

        def inspect(name):
            assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
            assert not failures, failures
            if output and name:
                page.screenshot(path=Path(output) / f"{view}{width}{name}.png", full_page=True)

        assert loc("#case").input_value() == "substitution"
        assert loc(".sum strong").all_text_contents() == ["S$1,182.50"] * 2
        inspect("saved")
        loc("#check").click()
        assert loc(".flag").count() == 2
        assert "FT-007" in loc(".flag").last.inner_text()
        inspect("mismatch")
        loc("#correct").click()
        assert loc("#finding.success").is_visible()
        assert loc(".sum strong").all_text_contents() == ["S$1,182.50"] * 2
        assert loc(".slip").last.locator("li strong").first.inner_text() == "Strawberry"
        inspect("fixed")
        loc("#repeat").click()
        assert not loc("#finding").count()
        ids = loc("#case option").evaluate_all("list => list.map(x => x.value)")
        assert len(set(ids)) == len(ids) == 10
        for key in ids:
            loc("#case").select_option(key)
            loc("#check").click()
            assert loc("#finding.success").is_visible() == (key in ("complete", "reordered"))
            inspect("")
        loc("#trials summary").click()
        assert loc("#trials td.bad").count() == 5
        assert loc("#trials tbody tr").count() == 10
        inspect("comparisons")
        loc('[data-trial="substitution"]').click()
        assert loc("#check").is_visible() and loc("#case").input_value() == "substitution"
        assert not failures, failures
        print(f"{view} {width}px: ten lists, correction and reset passed. No API calls.")
    finally:
        context.close()


if __name__ == "__main__":
    with sync_playwright() as tools:
        browser = tools.chromium.launch(channel=os.getenv("QA_BROWSER_CHANNEL") or None)
        try:
            for variant in "abc":
                for w in (320, 390, 1440):
                    verify(browser, variant, w)
        finally:
            browser.close()