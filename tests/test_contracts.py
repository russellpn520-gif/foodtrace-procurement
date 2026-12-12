"""Offline bytecode tests against a fresh EVM, without mocking contract calls.

Run with pytest -q -s tests/test_contracts.py to print measured receipt gas.
"""
import json
from pathlib import Path

import pytest
from eth_tester import EthereumTester, PyEVMBackend
from eth_tester.exceptions import TransactionFailed
from web3 import EthereumTesterProvider, Web3

ABI = Path(__file__).resolve().parents[1] / "static" / "abi"
DATE = 1_704_067_200
REF = Web3.keccak(text="PO-001")
ZERO = "0x" + "00" * 20
PENDING, PASSED, FAILED, RECEIVED = range(4)


class Demo:
    def __init__(self):
        self.chain = EthereumTester(backend=PyEVMBackend())
        self.w3 = Web3(EthereumTesterProvider(self.chain))
        (self.admin, self.producer, self.inspector, self.buyer, self.buyer2,
         self.inspector2, self.outsider) = self.w3.eth.accounts[:7]
        self.gas = {}
        self.food = self.deploy("FoodTrace")
        self.finance = self.deploy("Settlement", self.food.address)
        self.f = self.food.functions
        self.s = self.finance.functions
        self.send(self.f.bindSettlement(self.finance.address), self.admin, "bindSettlement")
        for account, role in [(self.producer, 1), (self.inspector, 2), (self.buyer, 3),
                              (self.buyer2, 3), (self.inspector2, 2)]:
            self.send(self.f.setRole(account, role), self.admin)

    def send(self, fn, account, label=None):
        tx = fn.transact({"from": account, "gas": 5_000_000})
        receipt = self.w3.eth.wait_for_transaction_receipt(tx)
        assert receipt.status == 1, (label, receipt.transactionHash.hex())
        if label:
            self.gas[label] = receipt.gasUsed
        return receipt

    def rejected(self, fn, account, reason):
        # Verify the reason, then mine a transaction to check rollback and logs.
        with pytest.raises(TransactionFailed, match=reason):
            fn.call({"from": account})
        tx = fn.transact({"from": account, "gas": 5_000_000})
        receipt = self.w3.eth.wait_for_transaction_receipt(tx)
        assert receipt.status == 0 and not receipt.logs
        return receipt

    def deploy(self, name, *args):
        artifact = json.loads((ABI / (name + ".json")).read_text(encoding="utf-8"))
        factory = self.w3.eth.contract(abi=artifact["abi"], bytecode=artifact["bytecode"])
        receipt = self.send(factory.constructor(*args), self.admin, "deploy" + name)
        return self.w3.eth.contract(address=receipt.contractAddress, abi=artifact["abi"])

    def registration(self, **overrides):
        data = dict(name="Strawberry", origin="Cameron Highlands", productionDate=DATE,
                    buyer=self.buyer, inspector=self.inspector, orderHash=REF)
        return self.f.registerFood(**{**data, **overrides})

    def register(self, **overrides):
        receipt = self.send(self.registration(**overrides), self.producer, "registerFood")
        return self.food.events.FoodRegistered().process_receipt(receipt)[0].args

    def order(self):
        self.register()
        return self.send(self.s.createOrder(1, 50_000), self.buyer, "createOrder")

    def inspect(self, passed=True):
        return self.send(self.f.inspectFood(1, passed, "QA-verified" if passed else "QA-failed"),
                         self.inspector, "inspectFood")

    def receive(self):
        return self.send(self.f.confirmReceipt(1), self.buyer, "confirmReceipt")


@pytest.fixture(scope="module")
def deployed():
    return Demo()


@pytest.fixture()
def d(deployed):
    mark = deployed.chain.take_snapshot()
    initial_gas = deployed.gas.copy()
    yield deployed
    deployed.chain.revert_to_snapshot(mark)
    deployed.gas = initial_gas


def test_register_inspect_receive_and_approve_once(d):
    event = d.register()
    assert tuple(event.values()) == (1, d.producer, d.buyer, d.inspector, REF)
    assert tuple(d.f.getFood(1).call()) == (
        1, "Strawberry", "Cameron Highlands", DATE, d.producer, d.buyer,
        d.inspector, REF, PENDING, "",
    )
    assert tuple(d.s.getOrder(1).call()) == (0, False)
    order = d.send(d.s.createOrder(1, 50_000), d.buyer, "createOrder")
    assert d.finance.events.OrderCreated().process_receipt(order)[0].args.amountCents == 50_000
    assert d.s.hasOrder(1).call()
    inspection = d.inspect()
    assert d.food.events.FoodInspected().process_receipt(inspection)[0].args.passed
    assert d.f.getFood(1).call()[8] == PASSED
    receipt = d.receive()
    assert d.food.events.ReceiptConfirmed().process_receipt(receipt)[0].args.buyer == d.buyer
    assert d.f.getFood(1).call()[8] == RECEIVED
    assert tuple(d.s.getOrder(1).call()) == (50_000, False)
    approval = d.send(d.s.approvePayable(1), d.buyer, "approvePayable")
    event = d.finance.events.PayableApproved().process_receipt(approval)[0].args
    assert tuple(event.values()) == (1, d.buyer, d.producer, 50_000)
    d.rejected(d.s.approvePayable(1), d.buyer, "Already approved")
    assert tuple(d.s.getOrder(1).call()) == (50_000, True)
    assert d.w3.eth.get_balance(d.finance.address) == 0
    print("GAS_UNITS", json.dumps(d.gas))


def test_failed_inspection_is_terminal(d):
    d.order()
    d.inspect(False)
    assert tuple(d.f.getFood(1).call()[8:]) == (FAILED, "QA-failed")
    d.rejected(d.f.confirmReceipt(1), d.buyer, "Passed inspection required")
    d.rejected(d.s.approvePayable(1), d.buyer, "Buyer receipt required")
    d.rejected(d.f.inspectFood(1, True, ""), d.inspector, "Already inspected")
    assert tuple(d.s.getOrder(1).call()) == (50_000, False)
    print("FAILED_BRANCH_GAS_UNITS", json.dumps(d.gas))


def test_enforce_order_of_actions(d):
    d.register()
    d.rejected(d.f.inspectFood(1, True, ""), d.inspector, "Order required")
    d.rejected(d.s.approvePayable(1), d.buyer, "Order required")
    d.send(d.s.createOrder(1, 1), d.buyer)
    d.rejected(d.f.confirmReceipt(1), d.buyer, "Passed inspection required")
    d.rejected(d.s.approvePayable(1), d.buyer, "Buyer receipt required")
    d.inspect()
    d.rejected(d.s.approvePayable(1), d.buyer, "Buyer receipt required")
    d.receive()
    d.rejected(d.f.confirmReceipt(1), d.buyer, "Passed inspection required")


def test_only_assigned_current_role_can_act(d):
    d.register()
    d.rejected(d.s.createOrder(1, 100), d.buyer2, "Assigned buyer only")
    d.send(d.s.createOrder(1, 100), d.buyer)
    d.rejected(d.f.inspectFood(1, True, ""), d.inspector2, "Assigned inspector only")
    d.send(d.f.setRole(d.inspector, 0), d.admin)
    d.rejected(d.f.inspectFood(1, False, ""), d.inspector, "Assigned inspector only")
    d.send(d.f.setRole(d.inspector, 2), d.admin)
    d.inspect()
    d.rejected(d.f.confirmReceipt(1), d.buyer2, "Assigned buyer only")
    d.receive()
    d.rejected(d.s.approvePayable(1), d.buyer2, "Assigned buyer only")
    d.send(d.f.setRole(d.buyer, 0), d.admin)
    d.rejected(d.s.approvePayable(1), d.buyer, "Assigned buyer only")
    assert not d.s.getOrder(1).call()[1]


def test_immutable_amount_and_unique_reference_per_pair(d):
    d.order()
    d.rejected(d.s.createOrder(1, 99), d.buyer, "Order already exists")
    d.rejected(d.registration(), d.producer, "Duplicate reference")
    assert d.register(buyer=d.buyer2).id == 2
    assert tuple(d.s.getOrder(1).call()) == (50_000, False)
    assert tuple(d.s.getOrder(2).call()) == (0, False)
    assert d.f.foodCount().call() == 2


def test_order_bounds(d):
    d.register()
    for amount in (0, 1_000_000_000_000):
        d.rejected(d.s.createOrder(1, amount), d.buyer, "Invalid amount")
    d.send(d.s.createOrder(1, 999_999_999_999), d.buyer)
    assert d.s.getOrder(1).call()[0] == 999_999_999_999


def test_admin_controls_roles_and_excludes_zero(d):
    assert d.f.admin().call() == d.admin
    d.rejected(d.f.setRole(d.outsider, 1), d.outsider, "Admin only")
    d.rejected(d.f.setRole(ZERO, 2), d.admin, "Zero account")
    d.rejected(d.registration(), d.outsider, "Producer only")
    d.rejected(d.registration(buyer=d.producer), d.producer, "Invalid buyer")
    d.rejected(d.registration(inspector=d.buyer), d.producer, "Invalid inspector")
    assert d.f.roles(d.outsider).call() == 0


def test_contract_pairing_is_exclusive(d):
    assert d.s.foodTrace().call() == d.food.address
    assert d.f.settlement().call() == d.finance.address
    d.rejected(d.f.bindSettlement(d.finance.address), d.admin, "Already bound")
    new_food = d.deploy("FoodTrace")
    d.rejected(new_food.functions.bindSettlement(d.finance.address), d.admin, "Wrong registry")
    d.rejected(new_food.functions.bindSettlement(d.buyer), d.admin, "must be a contract")
    d.rejected(new_food.functions.bindSettlement(d.finance.address), d.buyer, "Admin only")
    other = d.deploy("Settlement", d.food.address)
    d.register()
    d.rejected(other.functions.createOrder(1, 1), d.buyer, "Unbound settlement")


@pytest.mark.parametrize("invalid_id", [0, 2])
def test_unknown_batch(d, invalid_id):
    d.register()
    for query in (d.f.getFood(invalid_id), d.s.getOrder(invalid_id)):
        with pytest.raises(TransactionFailed, match="Unknown batch"):
            query.call()
    d.rejected(d.s.createOrder(invalid_id, 1), d.buyer, "Unknown batch")
    d.rejected(d.f.confirmReceipt(invalid_id), d.buyer, "Unknown batch")


@pytest.mark.parametrize(("fields", "reason"), [
    ({"name": ""}, "Invalid name"),
    ({"name": "a" * 97}, "Invalid name"),
    ({"origin": ""}, "Invalid origin"),
    ({"origin": "果" * 33}, "Invalid origin"),
    ({"orderHash": bytes(32)}, "Empty reference"),
    ({"productionDate": 0}, "Invalid date"),
    ({"productionDate": 2 ** 63}, "Invalid date"),
])
def test_reject_invalid_metadata(d, fields, reason):
    d.rejected(d.registration(**fields), d.producer, reason)
    assert d.f.foodCount().call() == 0


def test_inspection_note_limit_counts_utf8_bytes(d):
    d.order()
    d.rejected(d.f.inspectFood(1, True, "果" * 65), d.inspector, "Note too long")
    d.send(d.f.inspectFood(1, True, "果" * 64), d.inspector)
    assert d.f.getFood(1).call()[9] == "果" * 64
