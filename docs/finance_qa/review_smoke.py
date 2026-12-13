"""Automated Accounts acceptance checks against a private, disposable demo app."""

import argparse
import copy
import json
import logging
import os
import re
import sys
from datetime import datetime, timezone
from pathlib import Path
from threading import Thread
from urllib.parse import urlsplit

import pymupdf
from playwright.sync_api import expect, sync_playwright
from sqlalchemy import update
from werkzeug.serving import make_server


def fits(page, stage):
    # Include the expanded evidence table and dialogs, not just the body element.
    issues = page.evaluate("""() => {
        const root = document.documentElement, w = root.clientWidth;
        const bad = [...document.querySelectorAll(
            '#statement,#finance-lines,.proof,.proof-entry,.hash,#comparison,#modal[open],#subtotals button'
        )].filter(e => {
            const r = e.getBoundingClientRect();
            return r.width && (r.right > w + 1 || r.left < -1 || e.scrollWidth > e.clientWidth + 1);
        });
        return [root.scrollWidth - w, bad.map(e => e.id || e.className).slice(0, 6)];
    }""")
    assert issues[0] <= 1 and not issues[1], (stage, issues)


def amounts(page, ready, approved, waiting):
    for key, value in zip(("ready", "approved", "waiting", "blocked"),
                          (ready, approved, waiting, "320.00")):
        expect(page.locator(f'[data-bucket="{key}"] b')).to_have_text("S$" + value)


def download(page, selector, prefix):
    with page.expect_download() as received:
        page.locator(selector).click()
    item = received.value
    assert re.fullmatch(prefix + r"-block-[0-9]+\.json", item.suggested_filename)
    result = json.loads(item.path().read_text(encoding="utf8"))
    item.delete()
    return result


def compare(page, payload, headline):
    if page.locator("#reset-input").count():
        page.locator("#reset-input").click()
    with page.expect_file_chooser() as chosen:
        page.locator("#upload").click()
    chosen.value.set_files({"name": "local-input.json", "mimeType": "application/json",
                            "buffer": json.dumps(payload).encode("utf8")})
    expect(page.locator("#comparison h3")).to_contain_text(headline)
    fits(page, headline)


def operate(page, method):
    page.locator(f'#tx[data-method="{method}"] button.primary').click()
    dialog = page.locator("#modal[open]")
    expect(dialog).to_contain_text("FT-003")
    expect(dialog).to_contain_text("S$765.00")
    fits(page, method)
    with page.expect_response("**/api/demo/tx") as response:
        dialog.locator("#confirm-action").click()
    tx = response.value.json()
    assert response.value.ok and tx["id"] == 3, tx
    expect(page.locator(".note.good .hash")).to_have_text(tx["txHash"])
    return tx["txHash"]


def focus_refresh(page):
    # Dispatch the focus event deterministically, without touching desktop focus.
    assert page.evaluate("!document.hidden")
    with page.expect_response("**/api/finance") as result:
        page.evaluate("window.dispatchEvent(new Event('focus'))")
    assert result.value.ok
    expect(page.locator("#main")).not_to_have_attribute("aria-busy", "true")
    return result.value.json()


def verify_pdf(page, snapshot, output, key):
    # Chromium dispatches beforeprint and afterprint through its PDF pipeline.
    page.evaluate("document.fonts.ready")
    data = page.pdf(format="A4", print_background=True)
    if output:
        (output / f"{key}.pdf").write_bytes(data)
    with pymupdf.open(stream=data, filetype="pdf") as doc:
        assert len(doc) >= 2
        for sheet in doc:
            assert abs(sheet.rect.width - 595.28) < 2 and abs(sheet.rect.height - 841.89) < 2
            assert sheet.get_text().strip(), "Blank printed page"
        lines = [line.strip() for sheet in doc for line in sheet.get_text().splitlines()]
        text = " ".join(" ".join(lines).split())
        compact = "".join(text.split())
        for item in ("FoodTrace", "Accounts", str(snapshot["chainId"]), snapshot["blockHash"],
                     snapshot["foodAddress"], snapshot["settlementAddress"],
                     "Block " + str(snapshot["blockNumber"]), "S$1,265.00", "S$765.00"):
            assert "".join(item.split()) in compact, ("print header", item)
        assert re.search(r"14 events checked.*?\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2} UTC", text)
        # Check each transaction under its own batch, even when the screen has an active filter.
        sections = text.partition("Supporting transactions")[2]
        assert sections and "Every approval matches" in text
        for row in snapshot["rows"]:
            label = f'FT-{row["id"]:03}'
            section = re.split(r"FT-\d{3}", sections.partition(label)[2], maxsplit=1)[0]
            assert row["name"] in section and row["orderHash"] in section
            if row["amountCents"]:
                dollars, cents = divmod(row["amountCents"], 100)
                assert f"S${dollars:,}.{cents:02d}" in section, ("amount", label)
            else:
                assert "No order" in section
            for event in row["history"]:
                assert any(event["txHash"] in line for line in lines), ("wrapped or missing hash", label)
                assert event["actor"] in section and event["txHash"] in section
                when = datetime.fromtimestamp(event["timestamp"], timezone.utc)
                assert when.strftime("%Y-%m-%d %H:%M:%S UTC") in section, ("missing event time", label)
        return len(doc)


def exercise(browser, server, view, width, output):
    app = server.app
    base = "http://127.0.0.1:" + str(server.server_port)
    key = f"{view}-{width}"
    ledger = app.extensions["ledger"]
    evm = ledger.w3.provider.ethereum_tester
    checkpoint = evm.take_snapshot()
    context = browser.new_context(viewport={"width": width, "height": 880},
                                  accept_downloads=True, service_workers="block")
    context.set_default_timeout(6000)
    blocked, errors, reads, writes = [], [], [], []
    ops = context.new_page()
    page = context.new_page()
    for tab in (page, ops):
        tab.on("pageerror", lambda exc: errors.append(str(exc)))

    def guard(route):
        req = route.request
        parsed = urlsplit(req.url)
        if parsed.scheme == "blob":
            return route.continue_()
        if parsed.scheme != "http" or parsed.netloc != urlsplit(base).netloc:
            blocked.append("non-local request")
            return route.abort()
        if "qa-file-canary" in req.url + str(req.headers) or b"qa-file-canary" in (req.post_data_buffer or b""):
            blocked.append("local file data in request")
            return route.abort()
        if req.method != "GET":
            if req.frame.page != ops or parsed.path != "/api/demo/tx" or req.method != "POST":
                blocked.append("unexpected write")
                return route.abort()
            writes.append(req.post_data_json)
        if req.frame.page == page:
            # The only permitted dynamic read during file comparison is an unparameterized GET.
            if req.method != "GET" or req.post_data_buffer:
                blocked.append("request with data")
                return route.abort()
            reads.append((parsed.path, parsed.query))
        route.continue_()

    context.route("**/*", guard)
    try:
        ops.goto(f"{base}/manage?id=3" if view == "a" else f"{base}/manage?id=3&view={view}")
        page.goto(f"{base}/review" if view == "a" else f"{base}/review?view={view}")
        expect(page.locator("#choose-view, #view-menu, [data-view]")).to_have_count(0)
        assert "view=" not in page.url
        amounts(page, "0.00", "500.00", "765.00")
        expect(page.locator("#finance-lines .statement-row")).to_have_count(4)
        page.evaluate("document.fonts.ready")
        fits(page, "initial")
        page.locator("#compare").click()
        first = download(page, "#download-list", "approved")
        assert [(r["batch_id"], r["amountCents"]) for r in first["rows"]] == [(1, 50000)]
        start = len(reads)
        compare(page, first, "Every approval matches")
        expect(page.locator("#comparison")).to_have_class("clear")
        receipt = operate(ops, "confirmReceipt")
        amounts(page, "0.00", "500.00", "765.00")
        ready = focus_refresh(page)
        amounts(page, "765.00", "500.00", "0.00")
        assert ready["checkedEvents"] == 13
        expect(page.locator("#comparison.hold")).to_contain_text("differs")
        expect(page.locator('#finance-lines .state-ready a')).to_have_attribute("href", "/manage?id=3")
        approval = operate(ops, "approvePayable")
        amounts(page, "765.00", "500.00", "0.00")
        final = focus_refresh(page)
        amounts(page, "0.00", "1,265.00", "0.00")
        assert final["checkedEvents"] == 14 and ready["asOf"] != final["asOf"]
        assert not page.locator("#finance-lines .state-ready").count()
        page.locator('[data-proof="3"]').click()
        evidence = page.locator("tr.evidence")
        expect(evidence).to_contain_text(receipt)
        expect(evidence).to_contain_text(approval)
        page.locator(".chain-spec summary").click()
        fits(page, "expanded hashes")

        listed = download(page, "#download-list", "approved")
        assert [(r["batch_id"], r["amountCents"]) for r in listed["rows"]] == [(1, 50000), (3, 76500)]
        assert listed["scope"]["blockHash"] == final["blockHash"]
        assert listed["rows"][-1]["txHash"] == approval
        wrong = copy.deepcopy(listed)
        wrong["rows"][1]["amountCents"] += 1
        compare(page, wrong, "The amounts differ")
        expect(page.locator("#comparison")).to_contain_text("Difference S$0.01")
        swapped = copy.deepcopy(listed)
        swapped["rows"][0]["txHash"] = approval
        compare(page, swapped, "The total matches")
        expect(page.locator("#comparison")).to_contain_text("wrong approval transaction")
        page.locator("#example").click()
        expect(page.locator("#comparison.hold")).to_contain_text("The total matches")
        compare(page, {"marker": "qa-file-canary"}, "Cannot check this list")
        compare(page, listed, "Every approval matches")
        assert reads[start:] and all(r == ("/api/finance", "") for r in reads[start:]), reads[start:]
        assert not blocked and not errors, (blocked, errors)
        page.locator("#account-search").fill("Blueberry")
        expect(page.locator("#finance-lines .statement-row")).to_have_count(1)
        snapshot = download(page, "#export", "foodtrace")
        assert snapshot["rows"] == final["rows"] and snapshot["asOf"] == final["asOf"]
        assert snapshot["totals"] == final["totals"]
        if output:
            page.locator("#notice").wait_for(state="hidden")
            page.screenshot(path=output / f"{key}.png", full_page=True)
        pages = verify_pdf(page, snapshot, output, key)

        # Corrupt only this disposable SQL projection. A failed refresh must clear old values.
        from projection import batches
        projection = app.extensions["projection"]
        change = update(batches).where(batches.c.network == projection.network, batches.c.id == 3)
        try:
            with projection.engine.begin() as conn:
                conn.execute(change.values(amountCents=76501))
            with page.expect_response("**/api/finance") as response:
                page.locator("#refresh-statement").click()
            assert response.value.status == 503
            page.locator("#retry").wait_for()
            assert not page.locator("#statement,#comparison,#paper-copy").count()
            assert "S$" not in page.locator("#main").inner_text()
        finally:
            with projection.engine.begin() as conn:
                conn.execute(change.values(amountCents=76500))
        page.locator("#retry").click()
        amounts(page, "0.00", "1,265.00", "0.00")
        assert not blocked and not errors, (blocked, errors)
        session = app.test_client().get("/api/config").get_json()["demoSession"]
        history = next(r for r in final["rows"] if r["id"] == 3)["history"]
        assert writes == [
            {"role": "buyer", "method": method, "args": [3],
             "expected": {"demoSession": session, "lastEvent": history[j]["txHash"]}}
            for j, method in enumerate(("confirmReceipt", "approvePayable"), start=2)
        ], writes
        assert ledger.w3.eth.block_number == first["scope"]["head"] + 2
        print(f"PASS {key} | {pages} A4 pages | {final['checkedEvents']} transaction hashes", flush=True)
    except Exception:
        if output:
            page.screenshot(path=output / f"failure-{key}.png", full_page=True)
        raise
    finally:
        context.close()
        evm.revert_to_snapshot(checkpoint)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--project", type=Path, default=Path(__file__).resolve().parents[2])
    parser.add_argument("--output", type=Path, help="Optional PDF and screenshot directory")
    parser.add_argument("--views", nargs="+", choices=list("abc"), default=list("abc"))
    parser.add_argument("--widths", nargs="+", type=int, default=[320, 390, 1440])
    args = parser.parse_args()
    if args.output:
        args.output.mkdir(parents=True, exist_ok=True)
    os.environ.update(CHAIN_MODE="demo", DATABASE_URL="", RPC_URL="")
    sys.dont_write_bytecode = True
    sys.path.insert(0, str(args.project.resolve()))
    from app import app

    assert app.extensions["ledger"].mode == "demo"
    logging.getLogger("werkzeug").setLevel(logging.ERROR)
    server = make_server("127.0.0.1", 0, app, threaded=True)
    Thread(target=server.serve_forever, daemon=True).start()
    try:
        with sync_playwright() as pw:
            browser = pw.chromium.launch(channel=os.getenv("QA_BROWSER_CHANNEL") or "chromium", headless=True, args=[
                "--disable-background-networking", "--disable-component-update", "--disable-sync",
                "--proxy-server=http://127.0.0.1:9", "--proxy-bypass-list=127.0.0.1",
                "--host-resolver-rules=MAP * ~NOTFOUND, EXCLUDE 127.0.0.1",
            ])
            for view in args.views:
                for width in args.widths:
                    exercise(browser, server, view, width, args.output)
            browser.close()
    finally:
        server.shutdown()
        server.server_close()
        app.extensions["projection"].engine.dispose()


if __name__ == "__main__":
    main()
