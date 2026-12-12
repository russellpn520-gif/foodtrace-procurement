"""Browser regression for reused demo IDs and concurrent writes. Loopback only."""

import argparse
import hashlib
import json
import logging
import os
import sys
from pathlib import Path
from threading import Barrier, BrokenBarrierError, Thread

from playwright.sync_api import expect, sync_playwright
from web3 import EthereumTesterProvider, Web3
from werkzeug.serving import make_server


METHODS = ("createOrder", "inspectFood", "confirmReceipt", "approvePayable")
EVENTS = ("OrderCreated", "FoodInspected", "ReceiptConfirmed", "PayableApproved")


class Host:
    """Two genuine WSGI instances behind one temporary loopback origin."""

    def __init__(self, app):
        self.live = app
        self.on_post = None
        self.gate = None
        self.statuses = []
        self.timed_out = False

    def __call__(self, environ, respond):
        if environ["REQUEST_METHOD"] != "POST":
            return self.live(environ, respond)
        assert environ["PATH_INFO"] == "/api/demo/tx"
        if self.on_post:
            self.live = self.on_post
            self.on_post = None
        if self.gate:
            # Both clients have finished their browser checks. Release their
            # unchanged requests at the same time, before either Flask lock.
            try:
                self.gate.wait(timeout=8)
            except BrokenBarrierError:
                self.timed_out = True

        def reply(status, headers, exc_info=None):
            self.statuses.append(int(status.split()[0]))
            return respond(status, headers, exc_info)

        return self.live(environ, reply)


def seed(app, primary_name):
    ledger = app.extensions["ledger"]
    assert ledger.mode == "demo" and isinstance(ledger.w3.provider, EthereumTesterProvider)
    assert str(app.extensions["projection"].engine.url) == "sqlite://"
    accounts = ledger.accounts
    # Two groups, one for a restart before submission, one for a restart
    # between the last read and the actual POST. The four states repeat.
    for i in range(8):
        batch = 5 + i
        # Identical calldata and account nonces replay the same transaction
        # hashes on both chains in the second group. The instance must differ.
        name = primary_name if i < 4 else "Mango"
        ref = Web3.to_hex(Web3.keccak(text=f"QA-{name}-{batch}"))
        result = ledger.submit("producer", "registerFood", [
            name, "Sample orchard", 1704067200, accounts["buyer"], accounts["inspector"], ref,
        ])
        assert result["id"] == batch
        if i % 4 >= 1:
            ledger.submit("buyer", "createOrder", [batch, 4201])
        if i % 4 >= 2:
            ledger.submit("inspector", "inspectFood", [batch, True, "Intact"])
        if i % 4 >= 3:
            ledger.submit("buyer", "confirmReceipt", [batch])
    with app.test_client() as client:
        assert client.get("/api/finance").status_code == 200


def read(app, batch):
    with app.test_client() as client:
        response = client.get(f"/api/foods/{batch}")
        assert response.status_code == 200
        row = response.get_json()
    return app.extensions["ledger"].w3.eth.block_number, row


def prepare(context, url, batch, step):
    page = context.new_page()
    page.set_default_timeout(12000)
    page.goto(f"{url}/manage?id={batch}")
    expect(page.locator(".dossier h2")).to_have_text("Mango")
    expect(page.locator("#tx")).to_have_attribute("data-method", METHODS[step])
    if step == 0:
        page.fill('[name="amount"]', "42.01")
    if step == 1:
        page.select_option('[name="result"]', "pass")
        page.fill('[name="note"]', "Intact")
    if step >= 2:
        page.click("#tx button.primary")
        expect(page.locator("#modal")).to_contain_text("Mango")
        expect(page.locator("#confirm-action")).to_be_enabled()
    return page


def submit(page, step):
    page.click("#confirm-action" if step >= 2 else "#tx button.primary")


def outcome(page):
    page.wait_for_function("""() => document.querySelector(
        '.result-note, #main [role=alert], #notice:not([hidden])')""")
    if page.locator(".result-note.good").count():
        return "confirmed"
    if page.locator(".result-note.bad").count():
        return "reverted"
    alert = page.locator("#main [role=alert]")
    if alert.count():
        if "The record changed." in alert.inner_text() and "Reload the batch" in alert.inner_text():
            return "reload"
        return "other alert"
    return "changed" if "The record changed." in page.inner_text("#notice") else "other notice"


def exercise(context, host, url, a, b, timing, step):
    batch = (9 if timing == "after-read" else 5) + step
    parallel = timing == "concurrent"
    target = a if parallel else b
    host.live, host.on_post, host.gate = a, None, None
    host.statuses.clear()
    host.timed_out = False
    height, before = read(target, batch)
    assert before["name"] == ("Pear" if timing == "before-submit" else "Mango")
    if timing == "after-read":
        old = read(a, batch)[1]
        assert [e["txHash"] for e in old["history"]] == [e["txHash"] for e in before["history"]]
    pages = [prepare(context, url, batch, step) for _ in range(2 if parallel else 1)]
    if parallel:
        host.gate = Barrier(2)
    elif timing == "before-submit":
        host.live = b
    else:
        host.on_post = b
    try:
        for page in pages:
            submit(page, step)
        results = [outcome(page) for page in pages]
        statuses = sorted(host.statuses)
        assert not host.timed_out, "Two real browser POST requests did not reach the barrier"
        height2, after = read(target, batch)
        blocks = height2 - height
        events = after["history"][len(before["history"]):]
        added = [e["event"] for e in events]
        if parallel:
            passed = (statuses == [200, 409] and sorted(results) == ["confirmed", "reload"]
                      and blocks == 1 and added == [EVENTS[step]])
        else:
            caught = (not statuses and results == ["changed"] if timing == "before-submit"
                      else statuses == [409] and results == ["reload"])
            passed = caught and before == after and blocks == 0
        for page, state in zip(pages, results):
            if state == "changed":
                expect(page.locator(".dossier h2")).to_have_text(after["name"])
            if state == "reload":
                page.get_by_text("Reload the batch", exact=True).click()
                expect(page.locator(".dossier h2")).to_have_text(after["name"])
                expect(page.locator("#main [role=alert]")).to_have_count(0)
            page.wait_for_function("() => [...document.images].every(i => i.complete)")
        return dict(case=timing, batch=batch, method=METHODS[step], http=statuses,
                    visible=sorted(results), blocks=blocks, events=added, passed=passed)
    finally:
        host.gate, host.on_post = None, None
        for page in pages:
            page.close()


def fingerprints(root):
    return {f: hashlib.sha256((root / f).read_bytes()).hexdigest()
            for f in ("app.py", "ledger.py", "projection.py", "static/app.js", "static/style.css")}


def launch(pw):
    return pw.chromium.launch(
        channel=os.getenv("QA_BROWSER_CHANNEL") or "chromium", headless=True,
        args=["--disable-background-networking", "--disable-sync", "--disable-extensions",
              "--disable-component-update", "--proxy-server=http://127.0.0.1:9",
              "--proxy-bypass-list=127.0.0.1",
              "--host-resolver-rules=MAP * ~NOTFOUND, EXCLUDE 127.0.0.1"],
    )


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--project", type=Path, default=Path(__file__).resolve().parents[2])
    parser.add_argument("--output", type=Path, help="Optional local JSON result file")
    args = parser.parse_args()
    root = args.project.resolve()
    sources = fingerprints(root)
    os.environ.update(CHAIN_MODE="demo", RPC_URL="", DATABASE_URL="", PYTHON_DOTENV_DISABLED="1")
    sys.dont_write_bytecode = True
    sys.path.insert(0, str(root))
    from app import app, create_app

    a, b = app, create_app()

    def session(instance):
        with instance.test_client() as client:
            return client.get("/api/config").get_json().get("demoSession")

    session_a, session_b = session(a), session(b)
    distinct = bool(session_a and session_b and session_a != session_b)
    print("Distinct demo sessions", distinct, flush=True)
    seed(a, "Mango")
    seed(b, "Pear")
    logging.getLogger("werkzeug").setLevel(logging.ERROR)
    host = Host(a)
    server = make_server("127.0.0.1", 0, host, threaded=True)
    Thread(target=server.serve_forever, daemon=True).start()
    url = f"http://127.0.0.1:{server.server_port}"
    rows = []
    try:
        with sync_playwright() as pw:
            browser = launch(pw)
            version = browser.version
            context = browser.new_context(service_workers="block", viewport={"width": 1280, "height": 860})
            context.route("**/*", lambda r: r.continue_() if r.request.url.startswith(url + "/") else r.abort())
            for timing in ("before-submit", "after-read", "concurrent"):
                for step in range(4):
                    row = exercise(context, host, url, a, b, timing, step)
                    rows.append(row)
                    print("PASS" if row["passed"] else "FAIL", timing, row["method"],
                          row["http"], row["visible"], row["blocks"], row["events"], flush=True)
            browser.close()
    finally:
        server.shutdown()
        server.server_close()
        for instance in (a, b):
            instance.extensions["projection"].engine.dispose()
    assert fingerprints(root) == sources, "Source changed during the run"
    if args.output:
        args.output.write_text(json.dumps({"chromium": version, "distinctSessions": distinct,
                                           "sha256": sources, "cases": rows},
                                          indent=2) + "\n", encoding="utf-8")
    return int(not distinct or any(not row["passed"] for row in rows))


if __name__ == "__main__":
    raise SystemExit(main())
