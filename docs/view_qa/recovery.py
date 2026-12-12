"""Local browser recovery checks. Run beside restart.py with assertions enabled."""

import argparse
import json
import logging
import os
import sys
from pathlib import Path
from threading import Barrier, Thread

from playwright.sync_api import expect, sync_playwright
from werkzeug.serving import make_server

from restart import Host, fingerprints, launch, prepare, read, seed, submit


def new_batch(ctx, url, ref):
    p = ctx.new_page()
    p.goto(url + "/manage?new=1&role=producer")
    for field, value in {"name": "Pear", "origin": "Test orchard", "date": "2024-01-01", "ref": ref}.items():
        p.fill(f"#tx [name={field}]", value)
    return p


def field_error(p, field, message):
    p.click("#tx button")
    element = p.locator(f"#tx [name={field}]")
    expect(element).to_be_focused()
    expect(element).to_have_attribute("aria-invalid", "true")
    expect(element).to_have_attribute("aria-describedby", "field-error")
    expect(p.locator('#field-error[role=alert]')).to_contain_text(message)
    # Keep the text clear of the three-pixel focus outline and its offset.
    assert element.evaluate("""field => {
        const input = field.getBoundingClientRect()
        const hint = document.getElementById('field-error').getBoundingClientRect()
        return hint.top >= input.bottom + 6 && hint.right <= document.documentElement.clientWidth
    }""")


def validation(ctx, url, host, app, log):
    start, _ = read(app, 1)
    p = new_batch(ctx, url, "  ft-001 ")
    host.statuses.clear()
    field_error(p, "ref", "FT-001")
    expect(p.locator("[name=name]")).to_have_value("Pear")
    p.fill("[name=ref]", "QA-NEW-01")
    for field, char in [("name", "果"), ("origin", "地")]:
        p.fill(f"[name={field}]", char * 33)
        field_error(p, field, "99 of 96")
        p.fill(f"[name={field}]", char * 32)
    assert not host.statuses and read(app, 1)[0] == start
    p.click("#tx button")
    p.wait_for_selector("#tx [name=amount]")
    batch = int(p.input_value("#pick"))
    row = read(app, batch)[1]
    assert row["name"] == "果" * 32 and row["origin"] == "地" * 32
    log("Known duplicate and 33-character name/origin blocked locally, corrected 32-character values saved")
    p.fill("[name=amount]", "42.01")
    p.click("#tx button")
    p.select_option("[name=result]", "pass")
    expect(p.locator("#tx")).to_contain_text("public")
    p.fill("[name=note]", "验" * 65)
    field_error(p, "note", "195 of 192")
    assert host.statuses == [200, 200]
    expect(p.locator("[name=result]")).to_have_value("pass")
    p.fill("[name=note]", "验" * 64)
    p.click("#tx button")
    p.wait_for_selector("#tx[data-method=confirmReceipt]")
    height, row = read(app, batch)
    assert host.statuses == [200] * 3 and height == start + 3 and row["note"] == "验" * 64
    log("65-character note blocked locally, choice retained and corrected 64-character note recorded")
    p.close()


def duplicate(ctx, url, host, app, log):
    pages = [new_batch(ctx, url, ref) for ref in ("QA-SAME", " qa-same ")]
    drafts = [p.locator("#tx").evaluate("f => Object.fromEntries(new FormData(f))") for p in pages]
    start = app.extensions["ledger"].food.functions.foodCount().call()
    host.statuses.clear()
    host.gate = Barrier(2)
    try:
        for p in pages:
            p.click("#tx button")
        for p in pages:
            p.wait_for_selector(".result-note")
    finally:
        host.gate = None
    assert not host.timed_out and sorted(host.statuses) == [200, 400]
    assert app.extensions["ledger"].food.functions.foodCount().call() == start + 1
    losers = [(p, draft) for p, draft in zip(pages, drafts) if p.locator(".result-note.bad").count()]
    assert len(losers) == 1
    retry, draft = losers[0]
    assert retry.locator("#tx").evaluate("f => Object.fromEntries(new FormData(f))") == draft
    retry.fill("[name=ref]", "QA-RETRY")
    retry.click("#tx button")
    retry.wait_for_selector(".result-note.good")
    assert app.extensions["ledger"].food.functions.foodCount().call() == start + 2
    log("Concurrent duplicate mined one registration and one rejection, preserved the draft and allowed correction")
    for p in pages:
        p.close()


def verify_after_post(ctx, url, host, a, b, log):
    # The two chains can even replay the same signed payload. On FT-009 both
    # the order creation and every prior transaction for this batch are identical.
    replay = b.extensions["ledger"].submit("buyer", "createOrder", [9, 4201])
    for batch, step, mode in [(9, 0, "replay"), (8, 3, "restart"), (7, 2, "503"), (5, 0, "old snapshot")]:
        host.live = a
        host.statuses.clear()
        height, _ = read(a, batch)
        other = read(b, batch)
        page = prepare(ctx, url, batch, step)
        with a.test_client() as client:
            saved = client.get("/api/foods").get_json()

        def next_read(route):
            if mode == "503":
                route.fulfill(status=503, json={"error": "Simulated interruption"})
            elif mode == "old snapshot":
                route.fulfill(status=200, json=saved)
            else:
                host.live = b
                route.continue_()

        page.route(url + "/api/foods", next_read, times=1)
        with page.expect_response(url + "/api/demo/tx") as response:
            submit(page, step)
        tx_hash = response.value.json()["txHash"]
        alert = page.locator("#main [role=alert]")
        expect(alert).to_contain_text("Check the transaction before retrying")
        expect(alert).to_contain_text(tx_hash)
        expect(page.locator(".result-note.good,#tx")).to_have_count(0)
        height2, row = read(a, batch)
        assert height2 == height + 1 and row["history"][-1]["txHash"] == tx_hash
        if mode == "replay":
            assert tx_hash == replay["txHash"]
        assert other == read(b, batch)
        alert.get_by_text("Reload the batch", exact=True).click()
        expect(page.locator(".dossier h2")).to_have_text("Pear" if mode == "restart" else "Mango")
        expect(page.locator("#main [role=alert],.result-note.good")).to_have_count(0)
        assert host.statuses == [200]
        log("Mined transaction requires review after " + mode + ", hash retained and reload sends no write")
        page.close()


def change_buyer(browser, log):
    # Reuse the repository's local EIP-1193 double. No real extension or RPC.
    import wallet_smoke as wallet

    second = wallet.eth.accounts[4]
    wallet.ledger._send(wallet.ledger.food.functions.setRole(second, 3), "admin")
    start = wallet.eth.block_number
    ctx = browser.new_context(service_workers="block")
    ctx.route("**/*", wallet.route)
    p = ctx.new_page()
    p.expose_function("local_rpc", wallet.rpc)
    p.add_init_script(wallet.PROVIDER)
    p.goto(wallet.ORIGIN + "/manage?new=1&role=producer")
    p.evaluate("id => walletTest.chain(id)", hex(wallet.PRESENTED_ID))
    p.click("#connect")
    values = dict(name="Pear", origin="Orchard", ref="  ft-001 ", buyer=wallet.accounts["buyer"],
                  inspector=wallet.accounts["inspector"])
    for key, value in values.items():
        p.fill(f"#tx [name={key}]", value)
    field_error(p, "ref", "FT-001")
    assert not wallet.sent and wallet.eth.block_number == start
    p.fill("[name=buyer]", second)
    p.click("#tx button")
    expect(p.locator(".result-note.good")).to_be_visible()
    row = read(wallet.app, 5)[1]
    assert row["buyer"] == second and row["orderHash"] == read(wallet.app, 1)[1]["orderHash"]
    assert len(wallet.sent) == 1 and wallet.eth.block_number == start + 1 and not wallet.errors
    log("Same normalized order reference accepted after changing only the assigned buyer, local adapter")
    ctx.close()


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--project", type=Path, default=Path(__file__).resolve().parents[2])
    parser.add_argument("--output", type=Path, help="Optional JSON result file")
    args = parser.parse_args()
    root = args.project.resolve()
    sources = fingerprints(root)
    os.environ.update(CHAIN_MODE="demo", RPC_URL="", DATABASE_URL="", PYTHON_DOTENV_DISABLED="1")
    sys.dont_write_bytecode = True
    sys.path[:0] = [str(root), str(root / "docs" / "wallet_qa")]
    from app import create_app

    results = []

    def log(label):
        results.append(label)
        print("PASS", label, flush=True)

    a, b = create_app(), create_app()
    seed(a, "Mango")
    seed(b, "Pear")
    logging.getLogger("werkzeug").setLevel(logging.ERROR)
    host = Host(a)
    server = make_server("127.0.0.1", 0, host, threaded=True)
    Thread(target=server.serve_forever, daemon=True).start()
    url = f"http://127.0.0.1:{server.server_port}"
    try:
        with sync_playwright() as pw:
            browser = launch(pw)
            version = browser.version
            ctx = browser.new_context(service_workers="block", viewport={"width": 390, "height": 844})
            ctx.route("**/*", lambda r: r.continue_() if r.request.url.startswith(url + "/") else r.abort())
            verify_after_post(ctx, url, host, a, b, log)
            validation(ctx, url, host, a, log)
            duplicate(ctx, url, host, a, log)
            change_buyer(browser, log)
            browser.close()
    finally:
        server.shutdown()
        server.server_close()
        for instance in (a, b):
            instance.extensions["projection"].engine.dispose()
    assert fingerprints(root) == sources, "Source changed during the run"
    if args.output:
        args.output.write_text(json.dumps({"chromium": version, "sha256": sources, "passed": results},
                                          indent=2) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
