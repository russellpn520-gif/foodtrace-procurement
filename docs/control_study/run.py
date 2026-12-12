"""Replay seven synthetic approval decisions on the packaged Solidity bytecode."""
import argparse
import csv
import hashlib
import io
import json
from importlib.metadata import version
from pathlib import Path

from eth_tester import EthereumTester, PyEVMBackend
from eth_tester.exceptions import TransactionFailed
from web3 import EthereumTesterProvider, Web3


HERE = Path(__file__).resolve().parent
PROJECT = HERE.parents[1]
AMOUNT = 50_000
# Expected decision is specified before execution, independently of the contract.
# The final field is the expected error for a rejected request.
CASES = [
    ("No order", "Pending", False, False, "buyer", False, "Order required"),
    ("Uninspected", "Pending", True, False, "buyer", False, "Buyer receipt required"),
    ("Failed inspection", "Failed", True, False, "buyer", False, "Buyer receipt required"),
    ("Passed, no receipt", "Passed", True, False, "buyer", False, "Buyer receipt required"),
    ("Received, first approval", "Received", True, False, "buyer", True, ""),
    ("Already approved", "Received", True, True, "buyer", False, "Already approved"),
    ("Wrong role", "Received", True, False, "producer", False, "Assigned buyer only"),
]
STATES = ["Pending", "Passed", "Failed", "Received"]


def experiment():
    web3 = Web3(EthereumTesterProvider(EthereumTester(backend=PyEVMBackend())))
    admin, producer, inspector, buyer = web3.eth.accounts[:4]
    addresses = {"buyer": buyer, "producer": producer}
    deployment = {}

    def submit(fn, actor, success=True):
        # Explicit gas allows the tester to mine even deliberately invalid calls.
        tx = fn.transact({"from": actor, "gas": 5_000_000})
        receipt = web3.eth.wait_for_transaction_receipt(tx)
        assert receipt.status == int(success), (receipt.transactionHash.hex(), receipt.status)
        return receipt

    def deploy(name, *args):
        path = PROJECT / "static" / "abi" / f"{name}.json"
        artifact = json.loads(path.read_text(encoding="utf-8"))
        source = (PROJECT / "contracts" / f"{name}.sol").read_text(encoding="utf-8")
        checksum = hashlib.sha256(source.encode("utf-8")).hexdigest()
        assert checksum == artifact["sourceSHA256"][name + ".sol"]
        factory = web3.eth.contract(abi=artifact["abi"], bytecode=artifact["bytecode"])
        receipt = submit(factory.constructor(*args), admin)
        deployment[name] = {
            "address": receipt.contractAddress,
            "tx": Web3.to_hex(receipt.transactionHash),
            "solc": artifact["compiler"],
            "source_sha256_lf": checksum,
        }
        return web3.eth.contract(address=receipt.contractAddress, abi=artifact["abi"])

    registry = deploy("FoodTrace")
    settlement = deploy("Settlement", registry.address)
    food, books = registry.functions, settlement.functions
    submit(food.bindSettlement(settlement.address), admin)
    for account, role in [(producer, 1), (inspector, 2), (buyer, 3)]:
        submit(food.setRole(account, role), admin)

    # Prepare the complete population before probing it. Only #6 has prior approval.
    for i, (_, state, priced, approved, _, _, _) in enumerate(CASES, 1):
        ref = Web3.keccak(text=f"CONTROL-{i:02d}")
        submit(food.registerFood("Strawberry", "Sample farm", 1_704_067_200,
                                 buyer, inspector, ref), producer)
        if priced:
            submit(books.createOrder(i, AMOUNT), buyer)
        if state != "Pending":
            submit(food.inspectFood(i, state != "Failed", "Synthetic QA"), inspector)
        if state == "Received":
            submit(food.confirmReceipt(i), buyer)
        if approved:
            submit(books.approvePayable(i), buyer)

    def snapshot():
        return [tuple(books.getOrder(i).call()) for i in range(1, len(CASES) + 1)]

    def total(orders):
        return sum(cents for cents, approved in orders if approved)

    initial = total(snapshot())
    assert initial == AMOUNT
    rows = []
    for i, (case, expected_state, priced, prior, role, eligible, reason) in enumerate(CASES, 1):
        actor = addresses[role]
        batch = food.getFood(i).call()
        state = STATES[batch[8]]
        before = snapshot()
        cents, approved = before[i - 1]
        assert (state, cents, approved) == (expected_state, AMOUNT if priced else 0, prior)

        # These two predicates are fictional counterfactual decisions, never writes.
        has_order = cents > 0
        passed = state in ("Passed", "Received")
        identity_and_repeat = actor == batch[5] and food.roles(actor).call() == 3 and not approved
        fn = books.approvePayable(i)
        if not eligible:
            # A call supplies the revert reason. Only the mined receipt counts below.
            try:
                fn.call({"from": actor})
            except TransactionFailed as exc:
                assert reason in str(exc)
            else:
                raise AssertionError(f"Expected a revert for {case}")
        receipt = submit(fn, actor, success=eligible)
        after = snapshot()
        events = settlement.events.PayableApproved().process_receipt(receipt)
        assert len(receipt.logs) == len(events) == int(eligible)
        assert food.getFood(i).call() == batch
        if eligible:
            event = events[0].args
            assert (event.id, event.buyer, event.producer, event.amountCents) == (
                i, buyer, producer, AMOUNT)
            assert after == before[:i - 1] + [(AMOUNT, True)] + before[i:]
        else:
            assert after == before
        assert total(after) - total(before) == (AMOUNT if eligible else 0)
        rows.append({
            "batch": i, "case": case, "state": state, "actor": role,
            "order_cents": cents, "approved_before": int(approved),
            "expected_allow": int(eligible), "order_only": int(has_order),
            "pass_only": int(passed),
            "order_with_role_and_repeat_checks": int(has_order and identity_and_repeat),
            "pass_with_role_and_repeat_checks": int(passed and identity_and_repeat),
            "receipt_status": receipt.status, "approval_events": len(events),
            "approved_after": int(after[i - 1][1]),
            "ledger_before_cents": total(before), "ledger_after_cents": total(after),
            "delta_cents": total(after) - total(before), "revert_reason": reason,
            "block": receipt.blockNumber, "tx": Web3.to_hex(receipt.transactionHash),
        })

    decisions = {}
    for method in ["order_only", "pass_only", "order_with_role_and_repeat_checks",
                   "pass_with_role_and_repeat_checks", "receipt_status"]:
        errors = [r for r in rows if r[method] and not r["expected_allow"]]
        decisions[method] = {
            "false_allows": len(errors),
            "false_allow_batches": [r["batch"] for r in errors],
            "duplicate_allowed": any(r["approved_before"] for r in errors),
            "wrong_role_allowed": any(r["actor"] != "buyer" for r in errors),
            "false_denials": sum(r["expected_allow"] and not r[method] for r in rows),
        }
    assert [v["false_allows"] for v in decisions.values()] == [5, 3, 3, 1, 0]
    assert all(v["false_denials"] == 0 for v in decisions.values())
    final = total(snapshot())
    assert final == 2 * AMOUNT
    return {
        "environment": {k: version(k) for k in ("web3", "py-evm", "eth-tester")},
        "scope": "Synthetic decision probes on local PyEVM. No currency transferred.",
        "contracts": deployment, "ledger_initial_cents": initial, "ledger_final_cents": final,
        "conditions": {"eligible": 1, "ineligible": 6},
        "decisions": decisions, "probes": rows,
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--write", action="store_true", help="Replace both archived outputs")
    args = parser.parse_args()
    result = experiment()
    table = io.StringIO()
    writer = csv.DictWriter(table, fieldnames=result["probes"][0].keys(), lineterminator="\n")
    writer.writeheader()
    writer.writerows(result["probes"])
    for name, text in [("results.json", json.dumps(result, indent=2) + "\n"),
                       ("decisions.csv", table.getvalue())]:
        target = HERE / name
        if args.write:
            target.write_text(text, encoding="utf-8", newline="\n")
        else:
            assert text == target.read_text(encoding="utf-8"), f"Mismatch with {name}"
    print(json.dumps(result["decisions"], indent=2))
    print("Archived results written." if args.write else "Replay matched both archived outputs.")
