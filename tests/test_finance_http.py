"""Flask boundary checks against disposable contracts. Run pytest tests/test_finance_http.py."""

from datetime import datetime

import pytest
from sqlalchemy import update
from web3 import Web3

from app import create_app
from ledger import Ledger
from projection import batches


@pytest.fixture
def client():
    # A fresh pair also isolates tests that deliberately damage the SQL index.
    service = create_app({"TESTING": True, "CHAIN_MODE": "demo"})
    try:
        yield service.test_client()
    finally:
        service.extensions["projection"].engine.dispose()


def snapshot(client):
    response = client.get("/api/finance")
    assert response.status_code == 200 and response.is_json
    assert response.headers["Cache-Control"] == "no-store"
    return response.get_json()


def unavailable(client):
    response = client.get("/api/finance")
    assert response.status_code == 503 and response.is_json
    assert response.headers["Cache-Control"] == "no-store"
    assert response.get_json() == {"error": "Could not verify the ledger. Refresh to try again."}


def buyer(client, method, *args):
    return client.post("/api/demo/tx", json={"role": "buyer", "method": method, "args": list(args)})


def test_review_page_and_statement_match_the_public_ledger(client):
    page = client.get("/review")
    assert page.status_code == 200 and page.mimetype == "text/html"
    assert page.data == client.get("/").data
    statement = snapshot(client)
    assert statement["currency"] == "SGD"
    assert datetime.fromisoformat(statement["checkedAt"].replace("Z", "+00:00")).utcoffset().total_seconds() == 0
    config = client.get("/api/config").get_json()
    for key in ("chainId", "mode", "foodAddress", "settlementAddress"):
        assert statement[key] == config[key]
    head = client.application.extensions["ledger"].w3.eth.get_block("latest")
    assert statement["blockNumber"] == head.number
    assert statement["blockHash"] == Web3.to_hex(head.hash)
    public = client.get("/api/foods").get_json()["items"]
    assert statement["checkedEvents"] == sum(len(row["history"]) for row in public) == 12
    assert [r["id"] for r in statement["rows"]] == [r["id"] for r in public]
    for row, batch in zip(statement["rows"], public):
        assert row["approvalCount"] == int(batch["approved"])
        assert row["amountCents"] == batch["amountCents"]
        assert [e["txHash"] for e in row["history"]] == [e["txHash"] for e in batch["history"]]


def test_http_reads_and_rejected_writes_never_submit_a_transaction(client, monkeypatch):
    ledger = client.application.extensions["ledger"]
    before = ledger.w3.eth.block_number
    monkeypatch.setattr(ledger, "submit", lambda *args: pytest.fail("Unexpected signing request"))
    first = snapshot(client)
    assert client.head("/api/finance").status_code == 200
    for method in ("POST", "PUT", "PATCH", "DELETE"):
        response = client.open("/api/finance", method=method,
                               json={"role": "buyer", "method": "approvePayable", "args": [3]})
        assert response.status_code == 405 and response.is_json
    assert snapshot(client)["asOf"] == first["asOf"]
    assert ledger.w3.eth.block_number == before


def test_receipt_and_approval_move_one_order_without_double_counting(client):
    start = snapshot(client)
    assert start["totals"]["approved"] == {"count": 1, "amountCents": "50000"}
    assert start["totals"]["blocked"] == {"count": 1, "amountCents": "32000"}
    assert buyer(client, "confirmReceipt", 3).status_code == 200
    ready = snapshot(client)
    assert ready["totals"]["ready"] == {"count": 1, "amountCents": "76500"}
    assert ready["totals"]["approved"] == start["totals"]["approved"]
    approval = buyer(client, "approvePayable", 3)
    assert approval.status_code == 200
    done = snapshot(client)
    row = next(r for r in done["rows"] if r["id"] == 3)
    assert row["category"] == "approved" and row["approvalCount"] == 1
    assert row["history"][-1]["txHash"] == approval.get_json()["txHash"]
    assert done["totals"]["approved"] == {"count": 2, "amountCents": "126500"}
    assert done["totals"]["ready"] == {"count": 0, "amountCents": "0"}
    assert done["totals"]["amountCents"] == start["totals"]["amountCents"] == "158500"
    assert buyer(client, "approvePayable", 3).status_code == 400
    rejected = snapshot(client)
    assert rejected["checkedEvents"] == done["checkedEvents"] == 14
    assert rejected["rows"] == done["rows"] and rejected["totals"] == done["totals"]


def test_changed_positive_amount_withholds_the_complete_response(client):
    snapshot(client)  # Warm the evidence cache before changing only SQL.
    projection = client.application.extensions["projection"]
    with projection.engine.begin() as conn:
        changed = conn.execute(update(batches).where(
            batches.c.network == projection.network, batches.c.id == 1).values(amountCents=50001))
        assert changed.rowcount == 1
    unavailable(client)


def test_refresh_failure_does_not_leak_details_or_return_stale_totals(client, monkeypatch):
    original = snapshot(client)
    projection = client.application.extensions["projection"]

    def offline():
        raise RuntimeError("private provider detail")

    with monkeypatch.context() as patch:
        patch.setattr(projection, "sync", offline)
        unavailable(client)
        assert client.get("/health").status_code == 200
    assert snapshot(client)["rows"] == original["rows"]


def test_same_height_replacement_changes_the_snapshot_and_order_evidence(client):
    chain = client.application.extensions["ledger"].w3.provider.ethereum_tester
    checkpoint = chain.take_snapshot()
    assert buyer(client, "createOrder", 4, 2500).status_code == 200
    old = snapshot(client)
    chain.revert_to_snapshot(checkpoint)
    replacement = buyer(client, "createOrder", 4, 7000)
    assert replacement.status_code == 200
    new = snapshot(client)
    assert old["blockNumber"] == new["blockNumber"]
    assert old["blockHash"] != new["blockHash"] and old["asOf"] != new["asOf"]
    assert new["totals"]["waiting"] == {"count": 2, "amountCents": "83500"}
    assert new["checkedEvents"] == old["checkedEvents"] == 13
    row = next(r for r in new["rows"] if r["id"] == 4)
    assert row["amountCents"] == 7000
    assert row["history"][-1]["txHash"] == replacement.get_json()["txHash"]


def test_empty_deployment_returns_a_verified_zero_snapshot(monkeypatch):
    monkeypatch.setattr(Ledger, "_seed", lambda self: None)
    service = create_app({"TESTING": True, "CHAIN_MODE": "demo"})
    try:
        empty = snapshot(service.test_client())
        assert empty["rows"] == [] and empty["checkedEvents"] == 0
        assert empty["totals"]["count"] == 0 and empty["totals"]["amountCents"] == "0"
        for key in ("approved", "ready", "waiting", "blocked"):
            assert empty["totals"][key] == {"count": 0, "amountCents": "0"}
    finally:
        service.extensions["projection"].engine.dispose()
