"""Measure warm FoodTrace reads as a local demo ledger grows. No server or RPC required."""
import hashlib
import json
import math
import os
import platform
import sqlite3
import sys
from importlib.metadata import version
from pathlib import Path
from statistics import median
from time import perf_counter_ns

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
SIZES = (4, 24, 64)
WARM = 10
PAIRS = 100
ROUTES = {"list": "/api/foods", "single": "/api/foods/1"}
EVENTS = ("FoodRegistered", "OrderCreated", "FoodInspected",
          "ReceiptConfirmed", "PayableApproved")
EXPECTED = (("Received", 50000, True, 5), ("Failed", 32000, False, 3),
            ("Passed", 76500, False, 3), ("Pending", 0, False, 1))

if not __debug__:
    raise SystemExit("Use standard Python. The study requires assertion checks.")
# Prevent any local .env file or inherited deployment settings selecting an external provider.
os.environ.update(CHAIN_MODE="demo", DATABASE_URL="", RPC_URL="", PYTHON_DOTENV_DISABLED="1")
sys.dont_write_bytecode = True
sys.path.insert(0, str(ROOT))
from app import app
from web3 import Web3, EthereumTesterProvider

ledger = app.extensions["ledger"]
assert ledger.mode == "demo" and isinstance(ledger.w3.provider, EthereumTesterProvider)
assert str(app.extensions["projection"].engine.url) == "sqlite://"
eth = ledger.w3.eth
client = app.test_client()


def digest(file):
    return hashlib.sha256((ROOT / file).read_bytes().replace(b"\r\n", b"\n")).hexdigest()


def send(role, method, args, batch):
    answer = client.post("/api/demo/tx", json={"role": role, "method": method, "args": args})
    assert answer.status_code == 200 and answer.get_json()["id"] == batch


def grow(batch_id, seed):
    """Copy a fixture's business state, with a new PO fingerprint for each batch."""
    ref = Web3.to_hex(Web3.keccak(text=f"FT-{batch_id:03}"))
    send("producer", "registerFood", [seed["name"], seed["origin"], seed["productionDate"],
         seed["buyer"], seed["inspector"], ref], batch_id)
    if seed["amountCents"] > 0:
        send("buyer", "createOrder", [batch_id, seed["amountCents"]], batch_id)
        send("inspector", "inspectFood", [batch_id, seed["status"] != "Failed", seed["note"]], batch_id)
    if seed["approved"]:
        send("buyer", "confirmReceipt", [batch_id], batch_id)
        send("buyer", "approvePayable", [batch_id], batch_id)


def verify(rows, size, head):
    """Compare all business fields to the contracts and each event to its receipt."""
    assert [x["id"] for x in rows] == list(range(size, 0, -1))
    hashes = set()
    for row in rows:
        i = row["id"]
        fields = {k:v for k,v in row.items() if k != "history"}
        assert fields == ledger.snapshot(i, head)
        history = row["history"]
        state = row["status"], row["amountCents"], row["approved"], len(history)
        assert state == EXPECTED[(i-1) % 4]
        assert row["orderHash"] == Web3.to_hex(Web3.keccak(text=f"FT-{i:03}"))
        assert tuple(e["event"] for e in history) == EVENTS[:len(history)]
        blocks = [e["blockNumber"] for e in history]
        assert blocks == sorted(blocks) and max(blocks) <= head
        for e in history:
            tx = e["txHash"]
            assert tx not in hashes
            hashes.add(tx)
            receipt = eth.get_transaction_receipt(tx)
            assert receipt.status == 1 and receipt.blockNumber == e["blockNumber"]
            assert receipt.gasUsed == e["gasUsed"] and receipt["from"] == e["actor"]
            assert eth.get_block(receipt.blockNumber).timestamp == e["timestamp"]
            contract = (ledger.settlement if e["event"] in ("OrderCreated", "PayableApproved")
                        else ledger.food)
            event = getattr(contract.events, e["event"])()
            decoded = event.process_receipt(receipt)
            assert len(decoded) == 1 and decoded[0]["address"] == contract.address
            assert decoded[0]["args"]["id"] == i
    assert len(hashes) == 3 * size
    cents = sum(x["amountCents"] for x in rows if x["approved"])
    assert cents == size // 4 * 50000
    return cents


def get(key):
    before = perf_counter_ns()
    response = client.get(ROUTES[key])
    body = response.get_data()
    elapsed = perf_counter_ns() - before
    assert response.status_code == 200 and response.mimetype == "application/json"
    assert response.headers.get("Content-Encoding", "identity") == "identity"
    return body, elapsed


def measure(size):
    block = eth.get_block("latest")
    assert block.number == 6 + 3 * size
    reference = {k:get(k)[0] for k in ROUTES}  # Initial projection catch-up, outside timings.
    items = json.loads(reference["list"])["items"]
    approved_cents = verify(items, size, block.number)
    assert json.loads(reference["single"]) == items[-1] and items[-1]["id"] == 1
    times = {k:[] for k in ROUTES}
    for pair in range(-WARM, PAIRS):
        order = ("list","single") if pair % 2 == 0 else ("single","list")
        for key in order:
            body, duration = get(key)
            assert body == reference[key]   # Validation excluded from the timer.
            if pair >= 0:
                times[key].append(duration)
    assert eth.block_number == block.number and eth.get_block("latest").hash == block.hash
    result = {"batches":size, "events":3*size, "head":block.number, "approved_cents":approved_cents}
    for k,durations in times.items():
        assert len(durations) == PAIRS
        result[k] = {
            "n":len(durations),
            "median_ms":round(median(durations)/1e6, 6),
            "p95_ms":round(sorted(durations)[math.ceil(.95*len(durations))-1]/1e6, 6),
            "body_bytes":len(reference[k]), "matched":len(durations),
        }
    print(json.dumps(result), flush=True)
    result["paired_ns_list_then_single"] = list(zip(times["list"],times["single"]))
    return result, reference["single"]


def main():
    assert ledger.food.functions.foodCount().call() == 4
    templates = [ledger.snapshot(i, eth.block_number) for i in range(1,5)]
    data = {
        "mode":"in-process PyEVM, SQLite, Flask test client",
        "python":platform.python_version(), "sqlite":sqlite3.sqlite_version,
        "packages":{k:version(k) for k in ("Flask","werkzeug","web3","eth-tester","py-evm","SQLAlchemy")},
        "source_sha256_lf":{f:digest(f) for f in ("app.py","ledger.py","projection.py",
                             "static/abi/FoodTrace.json","static/abi/Settlement.json")},
        "warmup_pairs":WARM,"samples_per_route_per_size":PAIRS,"paths":ROUTES,
        "pairs":"Each pair stores [list_ns, single_ns]. Zero-based even pairs run list first.",
        "results":[],
    }
    target_body = None
    for size in SIZES:
        for i in range(ledger.food.functions.foodCount().call()+1,size+1):
            grow(i, templates[(i-1)%4])
        sample, actual_body = measure(size)
        if target_body is None:
            target_body = actual_body
        assert target_body == actual_body
        data["results"].append(sample)
    # Preserve the submitted sample. Run again to produce a comparison alongside it.
    target = HERE / "replay.json"
    target.write_text(json.dumps(data,indent=2)+"\n",encoding="utf-8")
    print("Verified responses. Wrote", target.name)


if __name__ == "__main__":
    main()
