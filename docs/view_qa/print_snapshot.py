"""Loopback regression for Trace's Print batch record button in all three views."""
import argparse
import hashlib
import json
import logging
import os
import re
import sys
from pathlib import Path
from threading import Event, Thread

import pymupdf
from playwright.sync_api import expect, sync_playwright
from web3 import EthereumTesterProvider, Web3
from werkzeug.serving import make_server


def seed(app):
    ledger = app.extensions["ledger"]
    assert ledger.mode == "demo" and isinstance(ledger.w3.provider, EthereumTesterProvider)
    assert str(app.extensions["projection"].engine.url) == "sqlite://"
    # Fixed calldata replays the same ID and transaction hashes on both demo chains.
    roles = ledger.accounts
    ledger.submit("producer", "registerFood", [
        "Mango", "Sample orchard", 1704067200, roles["buyer"], roles["inspector"],
        Web3.to_hex(Web3.keccak(text="PRINT-QA-005")),
    ])
    ledger.submit("buyer", "createOrder", [5, 18250])
    ledger.submit("inspector", "inspectFood", [5, True, "Intact"])
    with app.test_client() as c:
        session = c.get("/api/config").get_json()["demoSession"]
        row = c.get("/api/foods/5").get_json()
    return session, [e["txHash"] for e in row["history"]]


def paper(page, view, hashes, received, folder):
    # Serialize actual print media, independently of the stubbed native dialog.
    pdf = page.pdf(format="A4", prefer_css_page_size=True)
    with pymupdf.open(stream=pdf, filetype="pdf") as document:
        assert len(document) == 1
        size = document[0].rect
        assert abs(size.width - 595.28) < 2 and abs(size.height - 841.89) < 2
        text = " ".join(document[0].get_text().split())
    status = "Ready for approval." if received else "Awaiting delivery confirmation."
    receipt = "Confirmed" if received else "Not confirmed"
    for word in ("FT-005", "Mango", "S$182.50", status, "Buyer receipt " + receipt):
        assert word in text, (view, word)
    assert ("Receipt confirmed" in text) == received and "Print batch record" not in text
    assert re.findall(r"Transaction(0x[0-9a-fA-F]{64})", text.replace(" ", "")) == hashes
    if folder:
        (folder / f"{view}-{'received' if received else 'pending'}.pdf").write_bytes(pdf)


def exercise(ctx, url, host, b, hashes, folder):
    pages, rows, errors = {}, [], []
    ctx.add_init_script("window.printCalls = 0; window.print = () => { window.printCalls++; };")
    for view in "abc":
        page = ctx.new_page()
        page.on("pageerror", lambda e: errors.append(str(e)))
        page.goto(f"{url}/trace?id=5" if view == "a" else f"{url}/trace?id=5&view={view}")
        expect(page.locator("#choose-view, #view-menu, [data-view]")).to_have_count(0)
        assert "view=" not in page.url
        expect(page.locator(".event")).to_have_count(3)
        pages[view] = page

    for case in ("normal", "offline", "retry", "double", "restart", "changed", "reloaded"):
        if case == "restart":
            host.live = b
        if case == "changed":
            b.extensions["ledger"].submit("buyer", "confirmReceipt", [5])
            with b.test_client() as c:
                last = c.get("/api/foods/5").get_json()["history"][-1]
            assert last["event"] == "ReceiptConfirmed"
            hashes = [*hashes, last["txHash"]]
        for view, page in pages.items():
            page.bring_to_front()  # Avoid background-tab timer throttling.
            button, alert = page.locator(".print-pass"), page.locator("#print-feedback")
            host.reads = 0
            before = page.evaluate("printCalls")
            if case == "offline":
                ctx.set_offline(True)
            if case == "double":
                host.gate.clear()
            try:
                button.click()
                if case == "double":
                    expect(button).to_be_disabled()
                    box = button.bounding_box()
                    page.mouse.click(box["x"] + box["width"] / 2, box["y"] + box["height"] / 2)
                if case == "offline":
                    expect(alert).to_contain_text("Try printing again")
            finally:
                host.gate.set()
                if case == "offline":
                    ctx.set_offline(False)
            expect(button).to_be_enabled()
            stale = case in ("restart", "changed")
            if stale:
                link = alert.get_by_role("link", name="Reload batch")
                expect(link).to_be_focused()
            elif case != "offline":
                page.wait_for_function("n => printCalls > n", arg=before, timeout=3000)
                expect(alert).to_be_hidden()
            calls = page.evaluate("printCalls") - before
            assert calls == int(not stale and case != "offline"), (case, view, calls)
            assert host.reads == int(case != "offline"), (case, view, host.reads)
            if stale:
                with page.expect_response(lambda r: r.request.resource_type == "document"):
                    link.click()
                expect(alert).to_be_hidden()
                expect(page.locator("#choose-view, #view-menu, [data-view]")).to_have_count(0)
                assert "view=" not in page.url
                expect(page.locator(".event")).to_have_count(4 if case == "changed" else 3)
            row = dict(case=case, view=view, reads=host.reads, prints=calls, passed=True)
            if case in ("normal", "reloaded"):
                paper(page, view, hashes, case == "reloaded", folder)
                row.update(pdf="A4", pages=1, matchedHashes=len(hashes), received=case == "reloaded")
            rows.append(row)
        print("PASS", case, "A B C", flush=True)
    assert not errors and not host.bad_request
    return rows


class Host:
    """Switch between real ledgers and temporarily hold the double-click response."""
    def __init__(self, app):
        self.live, self.reads, self.bad_request = app, 0, False
        self.gate = Event()
        self.gate.set()

    def __call__(self, env, respond):
        if env["REQUEST_METHOD"] != "GET":
            self.bad_request = True
        if env["PATH_INFO"] == "/api/foods":
            self.reads += 1
            if not self.gate.wait(5):
                self.bad_request = True
        return self.live(env, respond)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--project", type=Path, default=Path(__file__).resolve().parents[2])
    parser.add_argument("--output", type=Path, help="Optional local JSON result file")
    parser.add_argument("--pdf-dir", type=Path, help="Optional new directory for six print samples")
    args = parser.parse_args()
    root = args.project.resolve()
    if args.pdf_dir:
        args.pdf_dir.mkdir(parents=True, exist_ok=False)
    os.environ.update(CHAIN_MODE="demo", RPC_URL="", DATABASE_URL="", PYTHON_DOTENV_DISABLED="1")
    sys.dont_write_bytecode = True
    sys.path[:0] = [str(root), str(root / "docs/view_qa")]
    from app import app, create_app
    from restart import launch

    files = ("app.py", "ledger.py", "projection.py", "static/app.js", "static/views.js", "static/views.css")
    sources = {f: hashlib.sha256((root / f).read_bytes()).hexdigest() for f in files}
    a, b = app, create_app()
    first, tx = seed(a)
    second, replay = seed(b)
    assert first and second and first != second and len(tx) == 3 and tx == replay
    logging.getLogger("werkzeug").setLevel(logging.ERROR)
    host = Host(a)
    server = make_server("127.0.0.1", 0, host, threaded=True)
    Thread(target=server.serve_forever, daemon=True).start()
    url = f"http://127.0.0.1:{server.server_port}"
    try:
        with sync_playwright() as pw:
            browser = launch(pw)
            ctx = browser.new_context(service_workers="block")
            ctx.route("**/*", lambda r: r.continue_() if r.request.url.startswith(url + "/") else r.abort())
            rows = exercise(ctx, url, host, b, tx, args.pdf_dir)
            browser.close()
    finally:
        server.shutdown()
        server.server_close()
        for instance in (a, b):
            instance.extensions["projection"].engine.dispose()
    assert all(hashlib.sha256((root / f).read_bytes()).hexdigest() == h for f, h in sources.items())
    if args.output:
        report = dict(distinctSessions=True, sameTransactions=True, sha256=sources, cases=rows)
        args.output.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
