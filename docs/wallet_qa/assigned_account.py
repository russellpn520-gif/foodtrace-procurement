"""A valid role alone must not present a write form for another party's batch."""
import os

from playwright.sync_api import expect, sync_playwright
from wallet_smoke import (
    ORIGIN, PRESENTED_ID, PROVIDER, accounts, errors, eth, ledger, route, rpc,
    rpc_counts, sent,
)


def main():
    # Both substitute signers have a genuine role on the local PyEVM contracts.
    accounts["other_buyer"], accounts["other_inspector"] = eth.accounts[4:6]
    for name, role in [("other_buyer", 3), ("other_inspector", 2)]:
        ledger._send(ledger.food.functions.setRole(accounts[name], role), "admin")
    start = eth.block_number
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(headless=True, channel=os.getenv("QA_BROWSER_CHANNEL"))
        context = browser.new_context(service_workers="block")
        context.route("**/*", route)
        page = context.new_page()
        page.on("pageerror", lambda exc: errors.append(str(exc)))
        page.expose_function("local_rpc", rpc)
        page.add_init_script(PROVIDER)

        def check(role, method):
            for name in ("other_" + role, role):
                page.evaluate("address => walletTest.account(address)", accounts[name])
                page.locator("#connect").click()
                if name == role:
                    expect(page.locator(f'#tx[data-method="{method}"]')).to_be_visible()
                else:
                    expect(page.locator("main")).to_contain_text("not assigned to this batch")
                    expect(page.locator("#tx")).to_have_count(0)
                print("PASS", method, name)

        page.goto(ORIGIN + "/manage?id=4")
        page.evaluate("id => walletTest.chain(id)", hex(PRESENTED_ID))
        check("buyer", "createOrder")
        ledger.submit("buyer", "createOrder", [4, 50000])
        page.reload()
        page.evaluate("id => walletTest.chain(id)", hex(PRESENTED_ID))
        check("inspector", "inspectFood")
        browser.close()
    assert not errors and not sent and not rpc_counts["eth_sendTransaction"]
    assert eth.block_number == start + 1
    print("Only the fixture's order was written. No browser transaction was requested.")


if __name__ == "__main__":
    main()
