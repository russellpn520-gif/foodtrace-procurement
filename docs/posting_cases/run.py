"""Compare ten fictional proposed posting lists with a single demo ledger snapshot."""
import argparse
import json
import os
import sys
from collections import Counter
from pathlib import Path

HERE = Path(__file__).resolve().parent
ARCHIVE = HERE / "posting-cases.json"


def key(row):
    """One reference per trading pair, only within this frozen ledger."""
    return tuple(row[field].lower() for field in ("producer", "buyer", "orderHash"))


def line(item):
    approvals = [e for e in item["history"] if e["event"] == "PayableApproved"]
    if item["approved"]:
        assert item["status"] == "Received" and item["amountCents"] > 0
        assert len(approvals) == 1 and approvals[0]["actor"] == item["buyer"]
        assert [e["event"] for e in item["history"]] == [
            "FoodRegistered", "OrderCreated", "FoodInspected", "ReceiptConfirmed", "PayableApproved"]
    else:
        assert not approvals
    return {"producer": item["producer"], "buyer": item["buyer"], "orderHash": item["orderHash"],
            "batch_id": item["id"], "amountCents": item["amountCents"],
            "txHash": approvals[0]["txHash"] if approvals else None}


def review(items, rows):
    """Compare complete lists. Both inputs belong to the same scope and snapshot."""
    all_lines = {item["id"]: line(item) for item in items}
    index = {key(row): batch for batch, row in all_lines.items()}
    assert len(index) == len(all_lines) == len(items)
    expected = {batch: row for batch, row in all_lines.items() if row["txHash"]}
    states = {item["id"]: item["status"] for item in items}
    due = sum(row["amountCents"] for row in expected.values())
    delta = sum(row["amountCents"] for row in rows) - due
    issues, seen = [], Counter()
    for row in rows:
        batch = row["batch_id"]
        label = f"FT-{batch:03d}"
        seen[batch] += 1
        if seen[batch] > 1:
            issues.append(f"{label} appears more than once.")
        if batch not in all_lines:
            issues.append(f"{label} is absent from this snapshot.")
            continue
        if index.get(key(row)) != batch:
            issues.append(f"{label} does not match the producer, buyer and order reference.")
        if batch not in expected:
            why = {"Failed": "failed inspection", "Passed": "awaits receipt",
                   "Received": "awaits approval", "Pending": "has no inspection"}.get(states[batch])
            issues.append(f"{label} {why} and has no approval.")
            continue
        target = expected[batch]
        if type(row["amountCents"]) is not int or row["amountCents"] != target["amountCents"]:
            issues.append(f"{label} has the wrong amount.")
        if (row["txHash"] or "").lower() != target["txHash"].lower():
            issues.append(f"{label} has the wrong approval transaction.")
    for batch in sorted(expected.keys() - seen.keys()):
        issues.append(f"FT-{batch:03d} is missing.")
    return {"totalMatch": delta == 0, "lineMatch": not issues, "deltaCents": delta, "issues": issues}


def scenarios(items, other_producer):
    by_id = {item["id"]: line(item) for item in items}
    a, b, c = [by_id[i] for i in (1, 5, 6)]
    assert a["amountCents"] == b["amountCents"] == by_id[7]["amountCents"] == 50_000
    assert c["amountCents"] == 18_250
    # Prespecified correct decision and net difference in cents for each proposal.
    trials = [
        ("complete", "All approved rows", [a, b, c], True, 0),
        ("reordered", "Same rows in another order", [c, a, b], True, 0),
        ("substitution", "Replace FT-001 with equally priced FT-007", [by_id[7], b, c], False, 0),
        ("duplicate", "Repeat FT-001 in place of FT-005", [a, a, c], False, 0),
        ("unreceived", "Add FT-003 before receipt", [a, b, c, by_id[3]], False, 76_500),
        ("failed", "Add FT-002 after a failed inspection", [a, b, c, by_id[2]], False, 32_000),
        ("offset", "Add S$50 to FT-001 and deduct S$50 from FT-006",
         [dict(a, amountCents=55_000), b, dict(c, amountCents=13_250)], False, 0),
        ("omission", "Omit FT-006", [a, b], False, -18_250),
        ("hashes", "Swap the approval hashes of FT-001 and FT-005",
         [dict(a, txHash=b["txHash"]), dict(b, txHash=a["txHash"]), c], False, 0),
        ("producer", "Change the producer for FT-005", [a, dict(b, producer=other_producer), c], False, 0),
    ]
    cases = []
    for name, title, rows, valid, delta in trials:
        result = review(items, rows)
        assert result["lineMatch"] is valid and result["deltaCents"] == delta, name
        cases.append(dict(id=name, title=title, rows=rows, expectedMatch=valid, **result))
    return cases


def generate(repo):
    """Use one fresh in-process PyEVM demo. No network connections or running web service."""
    os.environ.update(CHAIN_MODE="demo", RPC_URL="", DATABASE_URL="", PYTHON_DOTENV_DISABLED="1")
    sys.path.insert(0, str(repo.resolve()))
    from app import app
    from web3 import EthereumTesterProvider, Web3
    ledger = app.extensions["ledger"]
    assert ledger.mode == "demo" and isinstance(ledger.w3.provider, EthereumTesterProvider)
    client = app.test_client()
    config = client.get("/api/config").get_json()
    accounts = config["accounts"]

    def write(batch, role, method, args):
        res = client.post("/api/demo/tx", json=dict(role=role, method=method, args=args))
        assert res.status_code == 200 and res.get_json()["id"] == batch, (batch, method)

    for batch, name, cents in [(5, "Pear", 50_000), (6, "Mango", 18_250), (7, "Peach", 50_000)]:
        ref = Web3.to_hex(Web3.keccak(text=f"POSTING-{batch:03d}"))
        write(batch, "producer", "registerFood", [
            name, "Sample orchard", 1_704_067_200, accounts["buyer"], accounts["inspector"], ref])
        write(batch, "buyer", "createOrder", [batch, cents])
        write(batch, "inspector", "inspectFood", [batch, True, "Sample passed"])
        if batch in (5, 6):
            write(batch, "buyer", "confirmReceipt", [batch])
            write(batch, "buyer", "approvePayable", [batch])

    head = ledger.w3.eth.get_block("latest")
    response = client.get("/api/foods")
    assert response.status_code == 200
    items = response.get_json()["items"]
    assert ledger.w3.eth.get_block("latest").hash == head.hash
    assert [item["id"] for item in items] == [7, 6, 5, 4, 3, 2, 1]
    assert sorted(item["id"] for item in items if item["approved"]) == [1, 5, 6]
    assert sum(len(item["history"]) for item in items) == 25
    scope = {k: config[k] for k in ("chainId", "foodAddress", "settlementAddress")}
    scope.update(head=head.number, blockHash=Web3.to_hex(head.hash))
    return {"scope": scope, "items": items, "cases": scenarios(items, accounts["admin"])}


def evaluate(data):
    items, trials = data["items"], data["cases"]
    approved = [item for item in items if item["approved"]]
    for case in trials:
        result = review(items, case["rows"])
        assert all(value == case[k] for k, value in result.items()), case["id"]
    bad = [case for case in trials if not case["expectedMatch"]]
    good = [case for case in trials if case["expectedMatch"]]
    summary = dict(approvedRows=len(approved), approvedCents=sum(r["amountCents"] for r in approved),
                   validLists=len(good), invalidLists=len(bad))
    for rule in ("totalMatch", "lineMatch"):
        summary[rule] = {"falseAccepts": sum(c[rule] for c in bad),
                         "falseRejects": sum(not c[rule] for c in good)}
    assert summary == {"approvedRows": 3, "approvedCents": 118250, "validLists": 2, "invalidLists": 8,
                       "totalMatch": {"falseAccepts": 5, "falseRejects": 0},
                       "lineMatch": {"falseAccepts": 0, "falseRejects": 0}}
    return summary


if __name__ == "__main__":
    if not __debug__:
        raise RuntimeError("Use Python without -O for these checks.")
    sys.dont_write_bytecode = True
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repo", type=Path, help="Generate a new snapshot with a local FoodTrace source directory.")
    parser.add_argument("--write", action="store_true", help="Save the newly generated synthetic snapshot here.")
    options = parser.parse_args()
    if options.write and not options.repo:
        parser.error("--write requires --repo")
    if options.repo:
        data = generate(options.repo)
        data["summary"] = evaluate(data)
        if options.write:
            ARCHIVE.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8", newline="\n")
    else:
        data = json.loads(ARCHIVE.read_text(encoding="utf-8"))
        assert evaluate(data) == data["summary"]
    for trial in data["cases"]:
        print(f"{trial['id']:14} {trial['deltaCents']:+7} cents   "
              f"total={trial['totalMatch']!s:5} lines={trial['lineMatch']!s:5}   " + " ".join(trial["issues"]))
    print(json.dumps(data["summary"], indent=2))
