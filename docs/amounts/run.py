"""Reconcile synthetic purchase orders against Settlement and the indexed Flask API."""
import os
import sys
from pathlib import Path

from eth_tester import PyEVMBackend
from web3 import EthereumTesterProvider, Web3


# Each row is one round. Columns specify the intended stopping point, in order.
# The two 12,995-cent approvals have distinct purchase references.
OUTCOMES = ("Ordered", "Failed", "Passed", "Received", "Approved")
ROUNDS = (
    (14_500, 24_099, 8_481, 7_432, 1),
    (50_200, 36_789, 11_999, 88_050, 12_995),
    (121_236, 42_333, 10_899, 34_976, 12_995),
    (386_041, 67_509, 43_590, 71_999, 18_250),
    (1_534_099, 200_020, 600_099, 754_792, 250_001),
    (2_147_483_647, 2_147_483_648, 4_294_967_296, 999_999_999_998, 999_999_999_999),
)
STEPS = (
    ("producer", "registerFood", "FoodRegistered"),
    ("buyer", "createOrder", "OrderCreated"),
    ("inspector", "inspectFood", "FoodInspected"),
    ("buyer", "confirmReceipt", "ReceiptConfirmed"),
    ("buyer", "approvePayable", "PayableApproved"),
)
LENGTHS = {"Ordered": 2, "Failed": 3, "Passed": 3, "Received": 4, "Approved": 5}


def indexed(client):
    response = client.get("/api/foods")
    assert response.status_code == 200, response.status_code
    return response.get_json()["items"]


def totals(rows):
    return (sum(row["amountCents"] for row in rows),
            sum(row["amountCents"] for row in rows if row["approved"]))


def main():
    if not __debug__:
        raise RuntimeError("Run without -O so all checks are active.")
    sys.dont_write_bytecode = True
    sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
    os.environ.update(CHAIN_MODE="demo", DATABASE_URL="", RPC_URL="")
    from app import app

    ledger = app.extensions["ledger"]
    assert ledger.mode == "demo" and isinstance(ledger.w3.provider, EthereumTesterProvider)
    assert isinstance(ledger.w3.provider.ethereum_tester.backend, PyEVMBackend)
    assert app.extensions["projection"].engine.dialect.name == "sqlite"
    client = app.test_client()
    accounts = ledger.accounts
    contract = ledger.settlement
    first_block = ledger.w3.eth.block_number + 1
    previous = indexed(client)
    assert [row["id"] for row in previous] == [4, 3, 2, 1]
    assert totals(previous) == (158_500, 50_000)
    plan = [pair for amounts in ROUNDS for pair in zip(OUTCOMES, amounts, strict=True)]
    expected_orders = [(i, cents) for i, (_, cents) in enumerate(plan, 5)]
    expected_approvals = [(i, cents) for i, (state, cents) in enumerate(plan, 5)
                          if state == "Approved"]
    orders, approvals = [], []
    checks = 0

    for batch, (outcome, cents) in enumerate(plan, 5):
        reference = Web3.to_hex(Web3.keccak(text=f"AMOUNT-{batch}"))
        passed = outcome != "Failed"
        args = (
            ["Pear", "Sample orchard", 1_704_067_200, accounts["buyer"],
             accounts["inspector"], reference],
            [batch, cents],
            [batch, passed, "Passed" if passed else "Failed"],
            [batch],
            [batch],
        )
        states = ("Pending", "Pending", "Passed" if passed else "Failed", "Received", "Received")
        history = []
        for step, (role, method, event) in enumerate(STEPS[:LENGTHS[outcome]]):
            response = client.post("/api/demo/tx", json={
                "role": role, "method": method, "args": args[step],
            })
            result = response.get_json()
            assert response.status_code == 200 and result["id"] == batch, (batch, method, result)
            history.append((event, accounts[role], result["txHash"]))
            rows = indexed(client)
            assert rows[1:] == previous, (batch, "earlier batches changed")
            current = rows[0]
            assert current["id"] == batch and current["orderHash"] == reference
            assert current["status"] == states[step], (batch, method)
            assert [(h["event"], h["actor"], h["txHash"]) for h in current["history"]] == history

            # The independent book uses the input table and step only, never a returned amount.
            if step == 1:
                orders.append((batch, cents))
            if step == 4:
                approvals.append((batch, cents))
            assert type(current["amountCents"]) is int
            assert current["amountCents"] == (cents if step >= 1 else 0)
            assert current["approved"] is (step == 4)
            assert totals(rows) == (158_500 + sum(v for _, v in orders),
                                    50_000 + sum(v for _, v in approvals)), (batch, method)
            checks += 1
        previous = rows

    # Recheck all final balances and both financial event streams directly on the EVM.
    assert orders == expected_orders and approvals == expected_approvals
    approved_ids = {i for i, _ in expected_approvals}
    for batch, cents in expected_orders:
        order = contract.functions.getOrder(batch).call()
        assert tuple(order) == (cents, batch in approved_ids), batch
    for event, expected in [(contract.events.OrderCreated, expected_orders),
                            (contract.events.PayableApproved, expected_approvals)]:
        logs = event().get_logs(from_block=first_block, to_block="latest")
        assert [(log.args.id, log.args.amountCents) for log in logs] == expected
    assert sum(len(row["history"]) for row in previous[:-4]) == checks == 102
    for i, name in enumerate(OUTCOMES):
        print(f"{name:8} {len(ROUNDS)} orders, {sum(row[i] for row in ROUNDS):,} cents")
    print(f"Before the last round: {sum(v for _, v in orders[:25]):,} cents ordered, "
          f"{sum(v for _, v in approvals[:5]):,} cents approved")
    print(f"New orders: {len(orders)}, {sum(v for _, v in orders):,} cents")
    print(f"New approvals: {len(approvals)}, {sum(v for _, v in approvals):,} cents")
    print(f"Approved including seeded orders: {totals(previous)[1]:,} cents")
    print(f"Matched {checks} post-write histories and running totals, "
          f"{len(orders)} contract orders and {len(orders) + len(approvals)} financial events.")


if __name__ == "__main__":
    main()
