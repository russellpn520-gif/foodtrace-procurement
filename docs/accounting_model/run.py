"""Compare two interleavings of the same purchase histories using local Solidity bytecode."""
import argparse
import csv
import hashlib
import io
import json
from collections import Counter
from dataclasses import dataclass
from pathlib import Path
from random import Random
from time import perf_counter

from eth_tester import EthereumTester, PyEVMBackend
from web3 import EthereumTesterProvider, Web3

if not __debug__:
    raise SystemExit("Run without Python optimisation. The checks require assertions.")
HERE = Path(__file__).resolve().parent
ROOT = next((d for d in (HERE.parents[1], Path.cwd(), Path.cwd() / "FoodTrace")
             if (d / "static" / "abi" / "FoodTrace.json").is_file()), None)
SEEDS = (6106, 20261213)
DATE = 1_704_067_200
# Per-purchase work queues, including early clicks and retries from the actual assignees.
# All six pairs reuse PO-A and PO-B. Only the first accepted order can set the price.
CASES = [
    ("A", 18_250, "order pass receive approve approve"),
    ("A", 18_250, "pass order receive pass approve receive approve"),
    ("A", 31_420, "order revise pass receive approve"),
    ("A", 22_345, "order pass pass receive receive approve"),
    ("A", 9_680, "order pass receive approve revise"),
    ("A", 41_995, "register order pass receive approve"),
    ("B", 18_750, "register approve"),
    ("B", 33_050, "order approve order"),
    ("B", 14_500, "order fail pass receive approve"),
    ("B", 8_888, "order pass approve"),
    ("B", 7_260, "order pass receive receive"),
    ("B", 41_995, "order pass receive approve approve"),
]
# Independent business specification. All other scheduled state/action pairs are denied.
EDGES = {
    ("new", "register"): ("registered", "FoodRegistered"),
    ("registered", "order"): ("ordered", "OrderCreated"),
    ("ordered", "fail"): ("failed", "FoodInspected"),
    ("ordered", "pass"): ("passed", "FoodInspected"),
    ("passed", "receive"): ("received", "ReceiptConfirmed"),
    ("received", "approve"): ("approved", "PayableApproved"),
}
STATUS = {"registered": 0, "ordered": 0, "passed": 1, "failed": 2, "received": 3, "approved": 3}


@dataclass(frozen=True)
class Purchase:
    producer: str
    buyer: str
    inspector: str
    ref: str
    price: int

    @property
    def key(self):
        return f"{self.producer}/{self.buyer}/{self.ref}"

    @property
    def digest(self):
        return Web3.keccak(text=self.ref)


def schedules(seed):
    """Shuffle across purchase queues only. Predict all outcomes before the first EVM write."""
    rng = Random(seed)
    work = {}
    for j, (ref, price, program) in enumerate(CASES):
        p = Purchase(f"P{j % 6 // 3 + 1}", f"B{j % 3 + 1}", f"I{1 + (j + j // 6) % 2}",
                     "PO-" + ref, price)
        assert p.key not in work
        work[p.key] = (p, ("register " + program).split())
    states, ids, plan = {}, {}, []
    while work:
        key = rng.choice(list(work))
        p, queue = work[key]
        task = queue.pop(0)
        old = states.get(key, "new")
        new, event = EDGES.get((old, task), (old, ""))
        if old == "new":
            ids[key] = len(ids) + 1
        plan.append((p, ids[key], task, old, new, event))
        states[key] = new
        if not queue:
            del work[key]
    return plan


def replay(root, seed):
    plan = schedules(seed)
    record_checks = 0
    w3 = Web3(EthereumTesterProvider(EthereumTester(backend=PyEVMBackend())))
    addr = dict(zip(("admin", "P1", "P2", "B1", "B2", "B3", "I1", "I2"), w3.eth.accounts))

    def send(fn, actor, ok=True):
        tx = fn.transact({"from": addr[actor], "gas": 5_000_000})
        receipt = w3.eth.wait_for_transaction_receipt(tx)
        assert receipt.status == int(ok) and receipt["from"] == addr[actor], (seed, receipt.blockNumber)
        return receipt

    def deploy(name, *args):
        build = json.loads((root / "static" / "abi" / f"{name}.json").read_text("utf-8"))
        for file, expected in build["sourceSHA256"].items():
            source = (root / "contracts" / file).read_text("utf-8")
            assert hashlib.sha256(source.encode()).hexdigest() == expected
        factory = w3.eth.contract(abi=build["abi"], bytecode=build["bytecode"])
        receipt = send(factory.constructor(*args), "admin")
        return w3.eth.contract(address=receipt.contractAddress, abi=build["abi"])

    food = deploy("FoodTrace")
    books = deploy("Settlement", food.address)
    f, s = food.functions, books.functions
    send(f.bindSettlement(books.address), "admin")
    for signer in list(addr)[1:]:
        send(f.setRole(addr[signer], {"P": 1, "I": 2, "B": 3}[signer[0]]), "admin")

    # Keep the expected state and the amounts decoded from actual logs in separate books.
    model, prices, approvals, histories, trace = {}, {}, {}, {}, []
    for step, (p, i, task, old, new, event) in enumerate(plan, 1):
        producer, buyer, inspector = addr[p.producer], addr[p.buyer], addr[p.inspector]
        target = books if task in ("order", "revise", "approve") else food
        if task == "register":
            actor = p.producer
            fn = f.registerFood("Pear", "Sample farm", DATE, buyer, inspector, p.digest)
            payload = (i, producer, buyer, inspector, p.digest)
        elif task in ("order", "revise"):
            actor = p.buyer
            fn = s.createOrder(i, p.price + int(task == "revise"))
            payload = (i, buyer, p.price)
        elif task in ("pass", "fail"):
            actor = p.inspector
            fn = f.inspectFood(i, task == "pass", task)
            payload = (i, inspector, task == "pass", task)
        elif task == "receive":
            actor, fn, payload = p.buyer, f.confirmReceipt(i), (i, buyer)
        else:
            assert task == "approve"
            actor, fn, payload = p.buyer, s.approvePayable(i), (i, buyer, producer, p.price)

        receipt = send(fn, actor, bool(event))
        assert receipt.to == target.address and len(receipt.logs) == int(bool(event))
        observed = ""
        if event:
            log, = getattr(target.events, event)().process_receipt(receipt)
            assert log.address == target.address and tuple(log.args.values()) == payload
            observed = log.event
            histories.setdefault(p.key, []).append(observed)
            if observed == "OrderCreated":
                assert p.key not in prices
                prices[p.key] = log.args.amountCents
            elif observed == "PayableApproved":
                assert p.key not in approvals and log.args.amountCents == prices[p.key]
                approvals[p.key] = log.args.amountCents
        model[i] = (p, new)
        assert f.foodCount().call() == len(model)
        actual = {}
        for batch_id, (order, state) in model.items():
            record_checks += 1
            batch = tuple(f.getFood(batch_id).call())
            amount, approved = s.getOrder(batch_id).call()
            note = {1: "pass", 2: "fail", 3: "pass"}.get(STATUS[state], "")
            assert batch == (batch_id, "Pear", "Sample farm", DATE, addr[order.producer],
                             addr[order.buyer], addr[order.inspector], order.digest, STATUS[state], note)
            assert amount == (0 if state == "registered" else order.price)
            assert approved == (state == "approved")
            actual[order.key] = (batch[8], batch[9], amount, approved)
        assert prices == {k: v[2] for k, v in actual.items() if v[2]}
        assert approvals == {k: v[2] for k, v in actual.items() if v[3]}
        trace.append(dict(seed=seed, step=step, purchase=p.key, batch=i, actor=actor, action=task,
                          before=old, after=new, receipt=receipt.status, event=observed,
                          approved_cents=sum(approvals.values())))

    ids = {p.key: i for i, (p, state) in model.items()}
    assert {(t["before"], t["action"]) for t in trace if t["receipt"]} == set(EDGES)
    assert set(state for _, state in model.values()) == set(STATUS)
    assert len({(p.producer, p.buyer, p.inspector) for p, _ in model.values()}) == 12
    return trace, ids, actual, histories, record_checks


def main(root, write):
    start = perf_counter()
    first, second = (replay(root, seed) for seed in SEEDS)
    assert first[2:4] == second[2:4]  # Actual records and per-purchase event histories.
    trace, ids, actual, histories, _ = first
    assert sorted((r["purchase"], r["action"], r["before"], r["after"]) for r in first[0]) == sorted(
        (r["purchase"], r["action"], r["before"], r["after"]) for r in second[0])
    moved = sum(ids[k] != second[1][k] for k in ids)
    assert moved > 0
    pairs = Counter()
    for key, (_, _, cents, approved) in actual.items():
        if approved:
            pairs[key.rsplit("/", 1)[0]] += cents
    assert len(pairs) == 6
    summary = {
        "paired_record_checks_by_run": [first[4], second[4]],
        "distinct_accepted_edges": len({(r["before"], r["action"]) for r in trace if r["receipt"]}),
        "distinct_denied_combinations": len({(r["before"], r["action"]) for r in trace if not r["receipt"]}),
        "seeds": SEEDS, "same_purchases_per_run": len(ids), "changed_batch_ids": moved,
        "requests_per_run": len(trace), "success_events": Counter(r["event"] for r in trace if r["event"]),
        "reverted_by_action": Counter(r["action"] for r in trace if not r["receipt"]),
        "final_states": Counter(next(r["after"] for r in reversed(trace) if r["purchase"] == key) for key in ids),
        "ordered_cents": sum(row[2] for row in actual.values()),
        "approved_cents": sum(pairs.values()), "approved_by_pair_cents": dict(sorted(pairs.items())),
        "identical_per_purchase_records_and_event_sequences": True,
    }
    print(json.dumps(summary, indent=2))
    table = io.StringIO()
    writer = csv.DictWriter(table, fieldnames=trace[0].keys(), lineterminator="\n")
    writer.writeheader()
    writer.writerows(trace + second[0])
    for filename, body in [("summary.json", json.dumps(summary, indent=2) + "\n"), ("trace.csv", table.getvalue())]:
        target = HERE / filename
        if write:
            target.write_text(body, encoding="utf-8", newline="\n")
        else:
            assert target.read_text(encoding="utf-8") == body, filename
    print(f"{'Recorded' if write else 'Reproduced'} both schedules in {perf_counter()-start:.2f} seconds.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--project", type=Path, default=ROOT, help="Root of the FoodTrace repository")
    parser.add_argument("--write", action="store_true", help="Replace this study's archived results")
    args = parser.parse_args()
    if not args.project:
        parser.error("Run from the FoodTrace root or provide its path using --project.")
    main(args.project.resolve(), args.write)
