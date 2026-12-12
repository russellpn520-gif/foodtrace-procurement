"""Replay the approval table and a change of signers on two local PyEVM chains."""
import argparse
import csv
import io
import sys
from pathlib import Path

from web3 import Web3

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[1] / "tests"))
from test_contracts import Demo  # Reuse only the offline deployment and transaction helpers.

if not __debug__:
    raise RuntimeError("Run without Python optimisation so the checks execute.")

BUYER, INSPECTOR, NONE = 3, 2, 0
PENDING, PASSED, FAILED, RECEIVED = range(4)
BUYER_ONLY = "Assigned buyer only"
INSPECTOR_ONLY = "Assigned inspector only"
NOTE = "Sample accepted"
PRICE = 50_000

# Reachable preconditions and the first expected rejection for the active assigned buyer.
# An empty reason means the operation should succeed.
STATES = [
    ("registered", PENDING, 0, False, "Order required"),
    ("ordered", PENDING, PRICE, False, "Buyer receipt required"),
    ("failed", FAILED, PRICE, False, "Buyer receipt required"),
    ("passed", PASSED, PRICE, False, "Buyer receipt required"),
    ("received", RECEIVED, PRICE, False, ""),
    ("approved", RECEIVED, PRICE, True, "Already approved"),
]


def snapshot(d):
    """Read both business records for every batch on the current chain."""
    return {i: (tuple(d.f.getFood(i).call()), tuple(d.s.getOrder(i).call()))
            for i in range(1, d.f.foodCount().call() + 1)}


def set_role(d, account, role):
    before = snapshot(d)
    receipt = d.send(d.f.setRole(account, role), d.admin)
    event, = d.food.events.RoleAssigned().process_receipt(receipt)
    assert (event.args.account, event.args.role) == (account, role)
    assert d.f.roles(account).call() == role
    assert snapshot(d) == before, "A role change altered a registered batch or order"


def check(d, group, batch, step, signer, assigned, active, reason):
    """Compare a predeclared decision with a mined transaction and exact post-state."""
    actor = getattr(d, signer)
    before = snapshot(d)
    food, order = before[batch]
    assert food[0] == batch
    producer, buyer, inspector = food[4:7]
    expected_role = INSPECTOR if step == "inspect" else BUYER
    assert (actor == (inspector if step == "inspect" else buyer)) == assigned
    assert d.f.roles(actor).call() == (expected_role if active else NONE)
    if step == "order":
        fn = d.s.createOrder(batch, PRICE)
        event = d.finance.events.OrderCreated()
        payload = (batch, buyer, PRICE)
        after = (food, (PRICE, False))
    elif step == "inspect":
        fn = d.f.inspectFood(batch, True, NOTE)
        event = d.food.events.FoodInspected()
        payload = (batch, inspector, True, NOTE)
        after = (food[:8] + (PASSED, NOTE), order)
    elif step == "receive":
        fn = d.f.confirmReceipt(batch)
        event = d.food.events.ReceiptConfirmed()
        payload = (batch, buyer)
        after = (food[:8] + (RECEIVED, food[9]), order)
    elif step == "approve":
        fn = d.s.approvePayable(batch)
        event = d.finance.events.PayableApproved()
        payload = (batch, buyer, producer, PRICE)
        after = (food, (PRICE, True))
    else:
        raise ValueError(step)

    expected = before.copy()
    if reason:
        # The helper checks the revert reason by eth_call, then mines the same request.
        receipt = d.rejected(fn, actor, reason)
        assert receipt.status == 0 and not receipt.logs
    else:
        receipt = d.send(fn, actor)
        assert receipt.status == 1 and len(receipt.logs) == 1
        log, = event.process_receipt(receipt)
        assert tuple(log.args.values()) == payload
        expected[batch] = after
    assert snapshot(d) == expected, (group, batch, step, signer)
    return dict(scenario=group, batch=batch, step=step, signer=signer,
                assigned=int(assigned), active_role=int(active),
                status_before=("Pending", "Passed", "Failed", "Received")[food[8]],
                order_cents=order[0], approved_before=int(order[1]),
                expected="deny" if reason else "allow", receipt=receipt.status,
                logs=len(receipt.logs), checked_reason=reason)


def approval_table():
    d = Demo()
    for i, (name, status, cents, approved, _) in enumerate(STATES, 1):
        d.register(orderHash=Web3.keccak(text="POLICY-" + name))
        if cents:
            d.send(d.s.createOrder(i, cents), d.buyer)
        if status != PENDING:
            d.send(d.f.inspectFood(i, status != FAILED, "Sample inspection"), d.inspector)
        if status == RECEIVED:
            d.send(d.f.confirmReceipt(i), d.buyer)
        if approved:
            d.send(d.s.approvePayable(i), d.buyer)

    baseline = snapshot(d)
    for i, (_, status, cents, approved, _) in enumerate(STATES, 1):
        food, order = baseline[i]
        assert (food[8], *order) == (status, cents, approved)
        assert d.s.hasOrder(i).call() == bool(cents)

    # Restore the same preconditions before each signer column.
    rows = []
    for signer, assigned, active in [("buyer", True, True), ("buyer2", False, True),
                                     ("buyer", True, False)]:
        marker = d.chain.take_snapshot()
        if not active:
            set_role(d, d.buyer, NONE)
        for i, (name, _, _, _, reason) in enumerate(STATES, 1):
            rows.append(check(d, name, i, "approve", signer, assigned, active,
                              reason if assigned and active else BUYER_ONLY))
        d.chain.revert_to_snapshot(marker)
        assert snapshot(d) == baseline
    return rows


def signer_changes():
    d = Demo()
    d.register()
    d.register(buyer=d.buyer2, inspector=d.inspector2, orderHash=Web3.keccak(text="PO-002"))
    rows = []
    for step, original, role, reason in [
        ("order", "buyer", BUYER, BUYER_ONLY),
        ("inspect", "inspector", INSPECTOR, INSPECTOR_ONLY),
        ("receive", "buyer", BUYER, BUYER_ONLY),
    ]:
        alternate = original + "2"
        account = getattr(d, original)
        set_role(d, account, NONE)
        rows.append(check(d, "changes", 1, step, original, True, False, reason))
        rows.append(check(d, "changes", 1, step, alternate, False, True, reason))
        rows.append(check(d, "changes", 2, step, alternate, True, True, ""))
        set_role(d, account, role)
        rows.append(check(d, "changes", 1, step, original, True, True, ""))
        if step == "inspect":
            # A recorded pass survives later removal of the inspector's role.
            set_role(d, d.inspector, NONE)
    for i, signer in [(1, "buyer"), (2, "buyer2")]:
        rows.append(check(d, "changes", i, "approve", signer, True, True, ""))
    assert all(food[8] == RECEIVED and order == (PRICE, True)
               for food, order in snapshot(d).values())
    return rows


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--write", action="store_true", help="Replace the archived CSV")
    args = parser.parse_args()
    table, changes = approval_table(), signer_changes()
    output = io.StringIO()
    writer = csv.DictWriter(output, fieldnames=table[0].keys(), lineterminator="\n")
    writer.writeheader()
    writer.writerows(table + changes)
    target = HERE / "results.csv"
    if args.write:
        target.write_text(output.getvalue(), encoding="utf-8", newline="\n")
    elif output.getvalue() != target.read_text(encoding="utf-8"):
        raise AssertionError("Replay differs from results.csv")
    for title, rows in [("Approval table", table), ("Signer changes", changes)]:
        successes = sum(row["receipt"] for row in rows)
        print(f"{title}: {successes} allowed, {len(rows) - successes} denied, all as expected.")
    print("Wrote results.csv." if args.write else "Replay matched results.csv.")
