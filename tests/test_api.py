"""Integration tests against the compiled contracts on a local EVM. No external requests."""

import time

import pytest
from sqlalchemy import func, select
from web3 import Web3

from app import create_app
from projection import batches, cursors, events


@pytest.fixture(scope="module")
def demo():
    service = create_app({"TESTING": True, "CHAIN_MODE": "demo", "ENABLE_SEPOLIA_SETUP": False})
    yield service
    service.extensions["projection"].engine.dispose()


@pytest.fixture
def client(demo):
    evm = demo.extensions["ledger"].w3.provider.ethereum_tester
    snapshot = evm.take_snapshot()
    yield demo.test_client()
    evm.revert_to_snapshot(snapshot)


def post(client, role, method, *args):
    return client.post("/api/demo/tx", json={"role": role, "method": method, "args": list(args)})


def test_demo_config_and_liveness(client):
    assert client.get("/health").json == {"status": "ok", "mode": "demo"}
    ready = client.get("/ready")
    assert ready.json == {"status": "ready", "mode": "demo"}
    assert ready.headers["Cache-Control"] == "no-store"
    public = client.get("/api/config").json
    assert public["mode"] == "demo" and public["chainId"] != 11155111
    assert set(public["accounts"]) == {"producer", "buyer", "inspector", "admin"}
    assert public["foodAddress"] != public["settlementAddress"]
    assert all(item["gasUsed"] > 0 for item in public["deployments"].values())


def test_classroom_has_read_only_contract_details(client):
    for path in ("/", "/trace", "/manage", "/review"):
        page = client.get(path)
        assert page.status_code == 200 and b'id="contracts"' in page.data
        assert b"/deploy" not in page.data and b"data-local-setup" not in page.data
    assert client.get("/deploy").status_code == 404
    assert client.get("/deploy?view=a").status_code == 404


def test_setup_requires_explicit_local_development(monkeypatch):
    monkeypatch.delenv("RENDER", raising=False)
    service = create_app({"CHAIN_MODE": "demo", "ENABLE_SEPOLIA_SETUP": True, "DATABASE_URL": ""})
    try:
        local = service.test_client()
        page = local.get("/deploy", base_url="http://127.0.0.1:5000")
        assert page.status_code == 200 and b'data-local-setup="sepolia"' in page.data
        assert page.headers["Cache-Control"] == "no-store"
        assert b"data-local-setup" not in local.get("/").data
        assert local.get("/deploy", base_url="https://classroom.example").status_code == 404
        assert local.get("/deploy", headers={"X-Forwarded-For": "192.0.2.8"}).status_code == 404
        assert local.get("/deploy", environ_base={"REMOTE_ADDR": "192.0.2.8"}).status_code == 404
    finally:
        service.extensions["projection"].engine.dispose()


def test_seeded_cases_and_sql_replay(client, demo):
    items = client.get("/api/foods").json["items"]
    assert [item["id"] for item in items] == [4, 3, 2, 1]
    assert [item["status"] for item in items] == ["Pending", "Passed", "Failed", "Received"]
    assert [len(item["history"]) for item in items] == [1, 3, 3, 5]
    assert sum(item["amountCents"] for item in items if item["approved"]) == 50000
    assert client.get("/api/foods").json["items"] == items
    assert client.get("/api/foods?limit=2").json == {"items": items[:2], "nextBefore": 3}
    assert client.get("/api/foods?limit=2&before=3").json == {"items": items[2:], "nextBefore": None}
    assert client.get("/api/foods?limit=100&before=1").json == {"items": [], "nextBefore": None}
    for query in ("before=4", "limit=0", "limit=101", "limit=x", "limit=5&limit=1",
                  "limit=-2", "limit=2&before=9007199254740992", "limit=1&before="):
        assert client.get("/api/foods?" + query).status_code == 400
    with demo.extensions["projection"].engine.connect() as conn:
        assert [conn.scalar(select(func.count()).select_from(table))
                for table in (batches, events, cursors)] == [4, 12, 1]


def test_public_lookup_and_missing_batch(client):
    row = client.get("/api/foods/1")
    assert row.status_code == 200 and row.json["name"] == "Strawberry"
    assert row.headers["Cache-Control"] == "no-store"
    for bad in ("999", "0", "-1", "not-a-batch", "99999999999999999999"):
        response = client.get("/api/foods/" + bad)
        assert response.status_code == 404 and response.json["error"]


def test_five_step_flow_and_receipts(client, demo):
    accounts = client.get("/api/config").json["accounts"]
    order_hash = Web3.to_hex(Web3.keccak(text="FT-API-005"))
    args = ["Pear", "Singapore", int(time.time()) - 60, accounts["buyer"], accounts["inspector"], order_hash]
    register = post(client, "producer", "registerFood", *args)
    assert register.status_code == 200
    batch_id = register.json["id"]
    assert batch_id == 5
    txs = [register]
    for role, method, args in [
        ("buyer", "createOrder", [batch_id, 12995]),
        ("inspector", "inspectFood", [batch_id, True, "Passed"]),
        ("buyer", "confirmReceipt", [batch_id]),
        ("buyer", "approvePayable", [batch_id]),
    ]:
        txs.append(post(client, role, method, *args))
    assert all(tx.status_code == 200 and tx.json["id"] == batch_id for tx in txs)
    item = client.get(f"/api/foods/{batch_id}").json
    assert item["orderHash"] == order_hash
    assert item["approved"] and item["amountCents"] == 12995 and item["status"] == "Received"
    assert [log["event"] for log in item["history"]] == [
        "FoodRegistered", "OrderCreated", "FoodInspected", "ReceiptConfirmed", "PayableApproved",
    ]
    eth = demo.extensions["ledger"].w3.eth
    for log, tx in zip(item["history"], txs):
        receipt = eth.get_transaction_receipt(log["txHash"])
        assert log["txHash"] == tx.json["txHash"]
        assert receipt.status == 1 and receipt.gasUsed == log["gasUsed"]
        assert log["timestamp"] == eth.get_block(log["blockNumber"]).timestamp
        assert receipt["from"] == log["actor"]


@pytest.mark.parametrize("role,method,args", [
    ("producer", "createOrder", [4, 300]),
    ("inspector", "inspectFood", [4, True, "No order yet"]),
    ("buyer", "confirmReceipt", [2]),
    ("buyer", "approvePayable", [2]),
    ("buyer", "approvePayable", [3]),
    ("buyer", "approvePayable", [1]),
])
def test_rejected_transactions_leave_no_business_event(client, demo, role, method, args):
    before = client.get("/api/foods").json
    result = post(client, role, method, *args)
    assert result.status_code == 400 and result.json["error"]
    receipt = demo.extensions["ledger"].w3.eth.get_transaction_receipt(result.json["txHash"])
    assert receipt.status == 0 and receipt.gasUsed == result.json["gasUsed"]
    assert client.get("/api/foods").json == before


def test_cannot_call_admin_methods_or_forge_events(client):
    for payload in [
        [], {}, {"role": "admin", "method": "setRole", "args": []},
        {"role": "buyer", "method": "setRole", "args": []},
        {"role": "buyer", "method": "createOrder", "args": [4, 1.5]},
        {"role": "buyer", "method": "createOrder", "args": [True, 1000]},
        {"role": "buyer", "method": "approvePayable", "args": ["1"]},
        {"event": "PayableApproved", "id": 2},
    ]:
        result = client.post("/api/demo/tx", json=payload)
        assert result.status_code == 400 and "txHash" not in result.json
    assert client.post("/api/demo/tx", json={"extra": "x" * 8192}).status_code == 413


def test_reorg_rebuilds_the_projection(client, demo):
    evm = demo.extensions["ledger"].w3.provider.ethereum_tester
    snapshot = evm.take_snapshot()
    assert post(client, "buyer", "createOrder", 4, 100).status_code == 200
    assert client.get("/api/foods/4").json["amountCents"] == 100
    evm.revert_to_snapshot(snapshot)
    assert post(client, "buyer", "createOrder", 4, 200).status_code == 200
    canonical = client.get("/api/foods/4").json
    assert canonical["amountCents"] == 200 and len(canonical["history"]) == 2


def test_rpc_failure_is_redacted(client, demo, monkeypatch):
    def fail():
        raise RuntimeError("https://example.invalid/private-RPC-credential")
    monkeypatch.setattr(demo.extensions["projection"], "sync", fail)
    assert client.get("/health").status_code == 200
    down = client.get("/ready")
    assert down.status_code == 503 and b"credential" not in down.data
    failed = client.get("/api/foods/1")
    assert failed.status_code == 503 and "credential" not in failed.json["error"]


def test_wallet_modes_never_expose_credentials_or_server_signing(client):
    settings = client.get("/api/config").json
    remote = create_app({
        "CHAIN_MODE": "sepolia", "DEPLOY_BLOCK": "10",
        "FOOD_ADDRESS": settings["foodAddress"],
        "SETTLEMENT_ADDRESS": settings["settlementAddress"],
        "RPC_URL": "https://example.invalid/private-test-token",
        "DATABASE_URL": "postgresql://buyer:private-test-password@example.invalid/shop",
    })
    test = remote.test_client()
    config = test.get("/api/config")
    assert config.json["mode"] == "sepolia" and config.json["chainId"] == 11155111
    assert not config.json["accounts"] and b"private-test" not in config.data
    assert post(test, "buyer", "confirmReceipt", 3).status_code == 404
    remote.extensions["projection"].engine.dispose()

    # A separately configured development network must use loopback RPC only.
    local = {
        "CHAIN_MODE": "anvil", "DEPLOY_BLOCK": "1",
        "FOOD_ADDRESS": settings["foodAddress"],
        "SETTLEMENT_ADDRESS": settings["settlementAddress"],
        "RPC_URL": "http://127.0.0.1:8545", "DATABASE_URL": "",
    }
    isolated = create_app(local)
    test = isolated.test_client()
    config = test.get("/api/config")
    assert config.json["mode"] == "anvil" and config.json["chainId"] == 31337
    assert not config.json["accounts"] and b"127.0.0.1" not in config.data
    assert post(test, "buyer", "confirmReceipt", 3).status_code == 404
    isolated.extensions["projection"].engine.dispose()
    for invalid in ("http://example.invalid:8545", "http://127.0.0.1:65536", "http://127.0.0.1:0"):
        with pytest.raises(RuntimeError, match="Anvil requires"):
            create_app({**local, "RPC_URL": invalid})
