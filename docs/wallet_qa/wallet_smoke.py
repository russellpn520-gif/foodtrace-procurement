"""Browser integration using a disposable local wallet and the actual compiled contracts.

There is no external RPC endpoint. Flask serves the pages and read API in-process.
The EIP-1193 provider double reports a synthetic test chain ID to exercise the wallet
branch. It submits real ABI-encoded calldata only to this run's PyEVM instance.
"""
from collections import Counter
from collections.abc import Mapping
from importlib.metadata import version
from pathlib import Path
from urllib.parse import urlsplit
import argparse
import json
import os
import sys

from playwright.sync_api import sync_playwright, expect
from web3 import EthereumTesterProvider, Web3

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[1]))
os.environ["CHAIN_MODE"] = "demo"
from app import app

# This URL is an origin label. Every page request is fulfilled in process.
ORIGIN = "http://127.0.0.1"
PRESENTED_ID = 11155111
ledger = app.extensions["ledger"]
assert ledger.mode == "demo" and isinstance(ledger.w3.provider, EthereumTesterProvider)
eth = ledger.w3.eth
accounts = ledger.accounts
client = app.test_client()
pair = {ledger.food.address, ledger.settlement.address}
rpc_counts = Counter()
errors, checks, sent = [], [], []


def passed(label):
    checks.append(label)
    print("PASS", label)


def route(request_route):
    req = request_route.request
    url = urlsplit(req.url)
    if (f"{url.scheme}://{url.netloc}" != ORIGIN or req.method != "GET"
            or url.path == "/api/demo/tx"):
        errors.append("Unexpected browser request")
        request_route.abort()
        return
    with client.get(url.path + ("?" + url.query if url.query else "")) as response:
        if url.path == "/api/config":
            config = {**response.json, "mode": "sepolia", "chainId": PRESENTED_ID,
                      "accounts": {}, "deployments": {}}
            request_route.fulfill(status=200, json=config)
        elif url.path == "/api/finance" and response.status_code == 200:
            # Keep the test double's advertised chain consistent on both reads.
            snapshot = {**response.json, "mode": "sepolia", "chainId": PRESENTED_ID}
            snapshot["asOf"] = str(PRESENTED_ID) + ":" + snapshot["asOf"].split(":", 1)[1]
            request_route.fulfill(status=200, json=snapshot)
        else:
            request_route.fulfill(status=response.status_code, body=response.data,
                                  content_type=response.content_type)


def wire(value):
    """Encode Web3.py results as standard JSON-RPC quantities and byte strings."""
    if isinstance(value, Mapping):
        return {k: wire(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [wire(x) for x in value]
    if isinstance(value, bytes):
        return Web3.to_hex(value)
    if type(value) is int:
        return hex(value)
    return value


def handle_rpc(method, params):
    rpc_counts[method] += 1
    if method == "eth_blockNumber":
        return hex(eth.block_number)
    if method in ("eth_call", "eth_sendTransaction", "eth_estimateGas"):
        tx = dict(params[0])
        for key in ("from", "to"):
            if key in tx:
                tx[key] = Web3.to_checksum_address(tx[key])
        for key in ("gas", "value", "nonce"):
            if key in tx:
                tx[key] = int(tx[key], 16)
        assert tx['to'] in pair and tx.get("value", 0) == 0
        assert tx["from"] in accounts.values()
        if method == "eth_call":
            return wire(eth.call(tx))
        if method == "eth_estimateGas":
            return wire(eth.estimate_gas(tx))
        tx_hash = wire(eth.send_transaction(tx))
        sent.append(tx_hash)
        return tx_hash
    if method == "eth_getTransactionByHash":
        tx = dict(eth.get_transaction(params[0]))
        tx['chainId'] = PRESENTED_ID
        return wire(tx)
    if method == "eth_getTransactionReceipt":
        r = dict(eth.get_transaction_receipt(params[0]))
        block = eth.get_block(r["blockNumber"])
        assert len(block.transactions) == 1
        r["logsBloom"] = bytes(block.logsBloom).rjust(256, b"\0")
        return wire(r)
    raise AssertionError("Unexpected RPC method " + method)


def rpc(method, params):
    try:
        return handle_rpc(method, params)
    except Exception as exc:
        errors.append(f"{method}: {type(exc).__name__} {exc}")
        raise


PROVIDER = r"""
(() => {
  const listeners = new Map();
  const send = (event,value) => (listeners.get(event)||[]).forEach(fn=>fn(value));
  let account = '__ACCOUNT__', chain = '0x1', deny = null;
  const mock = {
    on(event,fn) { listeners.set(event, [...(listeners.get(event)||[]),fn]); },
    async request({method,params=[]}) {
      if (method === deny) {
        deny = null;
        throw Object.assign(new Error('User rejected the request.'),{code:4001});
      }
      if (method === 'eth_chainId') return chain;
      if (['eth_accounts','eth_requestAccounts'].includes(method)) return [account];
      if (method === 'eth_sendTransaction') {
        if (params[0].from?.toLowerCase() !== account.toLowerCase())
          throw new Error('Unexpected signer');
        if (chain !== '__CHAIN__') throw new Error('Unexpected test network');
      }
      return await window.local_rpc(method,params);
    }
  };
  window.walletTest = {
    account(v) { account = v; send('accountsChanged',[v]); },
    chain(v) { chain = v; send('chainChanged',v); },
    denyOnce(method) { deny = method; }
  };
  Object.defineProperty(window,'ethereum',{value:mock});
})();
""".replace("__ACCOUNT__", accounts["producer"]).replace("__CHAIN__", hex(PRESENTED_ID))


def exercise(page):
    start = eth.block_number
    page.goto(ORIGIN + "/manage?new=1&role=producer")
    connect = page.locator("#connect")
    notice = page.locator("#notice")
    connect.click()
    expect(notice).to_contain_text("Install or enable MetaMask")
    assert eth.block_number == start
    passed("Missing wallet is reported before any write")
    page.add_init_script(PROVIDER)
    page.reload()
    connect.click()
    expect(notice).to_contain_text("Choose Sepolia")
    expect(connect).to_be_visible()
    assert eth.block_number == start
    passed("Wrong reported network blocks connection")

    page.evaluate("n => walletTest.chain(n)", hex(PRESENTED_ID))
    page.evaluate("walletTest.denyOnce('eth_requestAccounts')")
    connect.click()
    expect(notice).to_contain_text("Wallet request cancelled")
    expect(connect).to_be_visible()
    passed("Account permission refusal leaves connection available")
    connect.click()
    expect(page.locator('#tx[data-method="registerFood"]')).to_be_visible()
    page.evaluate("walletTest.chain('0x1')")
    expect(connect).to_be_visible()
    expect(page.locator('#tx')).to_have_count(0)
    page.evaluate("n => walletTest.chain(n)", hex(PRESENTED_ID))
    connect.click()
    expect(page.locator('#tx[data-method="registerFood"]')).to_be_visible()
    passed("chainChanged clears the active signer and requires reconnection")
    for field, value in {"name":"Pear","origin":"Singapore","date":"2026-01-04","ref":" qa-005 ",
                         "buyer":accounts["buyer"],"inspector":accounts["inspector"]}.items():
        page.locator(f"#tx [name={field}]").fill(value)
    page.evaluate("walletTest.denyOnce('eth_sendTransaction')")
    page.locator("#tx button").click()
    expect(notice).to_contain_text("Wallet request cancelled")
    expect(page.locator("#tx button")).to_have_text("Retry")
    assert not sent and eth.block_number == start
    passed("Rejected signing request produces no transaction and allows retry")

    def submit(method, expected_count):
        previous = sent[-1] if sent else None
        page.locator(f'#tx[data-method="{method}"] button').click()
        if method in ("confirmReceipt", "approvePayable"):
            page.locator("#confirm-action").click()
        if previous:
            expect(page.locator("#main .note.good a.hash")).not_to_contain_text(previous)
        expect(page.locator("#main .note.good a.hash")).to_be_visible()
        # A mined success must never appear next to a pending wallet message.
        assert not notice.is_visible() or "Waiting for confirmation" not in notice.inner_text()
        assert len(sent) == expected_count
        assert sent[-1] in page.locator('#main .note.good a.hash').inner_text()
        assert eth.get_transaction_receipt(sent[-1]).status == 1
        rows = client.get("/api/foods/5").json["history"]
        assert [x["txHash"] for x in rows] == sent
        passed(f"{method} mined, receipt displayed and event read back through Flask")

    def switch(name, method):
        page.evaluate("address => walletTest.account(address)", accounts[name])
        expect(connect).to_be_visible()
        expect(page.locator("#tx")).to_have_count(0)
        connect.click()
        expect(page.locator(f'#tx[data-method="{method}"]')).to_be_visible()
        passed(f"accountsChanged clears prior signer and reconnects as {name}")

    submit("registerFood", 1)
    expect(page.locator("#pick")).to_have_value("5")
    switch("buyer", "createOrder")
    page.locator('#tx [name=amount]').fill('129.95')
    submit("createOrder", 2)
    switch("inspector", "inspectFood")
    page.locator('#tx [name=result]').select_option("pass")
    page.locator('#tx [name=note]').fill("Sample passed")
    submit("inspectFood", 3)
    switch("buyer", "confirmReceipt")
    submit("confirmReceipt", 4)
    submit("approvePayable", 5)
    expect(page.locator("#main")).to_contain_text("Approval is final")
    expect(page.locator("#tx")).to_have_count(0)
    assert eth.block_number == start + 5
    batch = client.get("/api/foods/5").json
    assert batch['orderHash'] == Web3.to_hex(Web3.keccak(text="QA-005"))
    assert batch['approved'] and batch['status'] == 'Received' and batch['amountCents'] == 12995
    assert [e['event'] for e in batch['history']] == [
        'FoodRegistered', 'OrderCreated', 'FoodInspected', 'ReceiptConfirmed', 'PayableApproved']
    assert [e['actor'] for e in batch['history']] == [
        accounts[k] for k in ('producer','buyer','inspector','buyer','buyer')]
    page.goto(ORIGIN + "/trace?id=5")
    expect(page.locator(".event")).to_have_count(5)
    expect(page.locator("main")).to_contain_text("S$129.95")
    passed("Correct roles, reference digest, exact cents and all five events verified")
    return batch


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--record", action="store_true", help="Write a fresh replay.json beside this script")
    args = parser.parse_args()
    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True, channel=os.environ.get('QA_BROWSER_CHANNEL'))
        context = browser.new_context(service_workers="block")
        context.route("**/*", route)
        page = context.new_page()
        page.set_default_timeout(8000)
        page.on("pageerror", lambda exc: errors.append(str(exc)))
        page.expose_function("local_rpc", rpc)
        try:
            batch = exercise(page)
            assert not errors, errors
        except Exception:
            print("Browser diagnostics", errors, rpc_counts)
            raise
        finally:
            context.close()
            browser.close()
    summary = {
        "scope":"Local EIP-1193 provider double, Flask test client and PyEVM. No live wallet or public RPC.",
        "playwright":version("playwright"), "chromium":browser.version,
        "actual_local_chain_id":eth.chain_id,"simulated_browser_chain_id":PRESENTED_ID,
        "checks":checks,"forwarded_rpc_counts":dict(rpc_counts),
        "browser_errors":errors,"outcome":batch,
    }
    if args.record:
        (HERE / 'replay.json').write_text(json.dumps(summary,indent=2)+"\n",encoding='utf-8')
    print(f"Passed {len(checks)} browser checkpoints. Separate from the pytest suite.")


if __name__ == "__main__":
    main()
