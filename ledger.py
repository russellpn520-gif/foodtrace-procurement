"""Web3 adapter. Only the throwaway, in-process EVM exposes a signer."""

import json
import re
from pathlib import Path

from eth_tester.exceptions import TransactionFailed
from web3 import EthereumTesterProvider, Web3
from web3.exceptions import ContractLogicError


ABI_DIR = Path(__file__).resolve().parent / "static" / "abi"
SEPOLIA = 11155111
STATUS = ("Pending", "Passed", "Failed", "Received")
CALLS = {
    "registerFood": ("food", "FoodRegistered", ("str", "str", "int", "addr", "addr", "hash")),
    "createOrder": ("settlement", "OrderCreated", ("int", "int")),
    "inspectFood": ("food", "FoodInspected", ("int", "bool", "str")),
    "confirmReceipt": ("food", "ReceiptConfirmed", ("int",)),
    "approvePayable": ("settlement", "PayableApproved", ("int",)),
}


class InvalidRequest(Exception):
    """A message safe to return to the client."""

    def __init__(self, message, receipt=None):
        super().__init__(message)
        self.receipt = receipt


def checked(kind, value):
    if kind == "str" and isinstance(value, str) and not re.search(r"[\ud800-\udfff]", value) and len(value.encode("utf-8")) <= 192:
        return value
    if kind == "bool" and type(value) is bool:
        return value
    if kind == "int" and type(value) is int and 0 <= value <= 2**53 - 1:
        return value
    if kind == "addr" and isinstance(value, str) and Web3.is_address(value):
        return Web3.to_checksum_address(value)
    if kind == "hash" and isinstance(value, str) and re.fullmatch(r"0x[0-9a-fA-F]{64}", value):
        return value
    raise InvalidRequest("Check the batch ID, text, order reference, amount and addresses.")


def artifact(name):
    return json.loads((ABI_DIR / f"{name}.json").read_text(encoding="utf-8"))


class Ledger:
    """A demo chain or a read-only connection to a linked Anvil or Sepolia pair."""

    def __init__(self, config):
        self.mode = config["CHAIN_MODE"]
        self.accounts = {}
        self.deployments = {}
        if self.mode == "demo":
            self.w3 = Web3(EthereumTesterProvider())
            self.chain_id = self.w3.eth.chain_id
            self.start = 0
            self.accounts = dict(zip(("admin", "producer", "inspector", "buyer"), self.w3.eth.accounts))
            self.food = self._deploy("FoodTrace")
            self.settlement = self._deploy("Settlement", self.food.address)
            self._send(self.food.functions.bindSettlement(self.settlement.address), "admin")
            for number, name in enumerate(("producer", "inspector", "buyer"), 1):
                self._send(self.food.functions.setRole(self.accounts[name], number), "admin")
            self._seed()
        elif self.mode in ("anvil", "sepolia"):
            if self.mode == "anvil":
                match = re.fullmatch(r"http://127\.0\.0\.1:([0-9]{1,5})/?", config["RPC_URL"])
                if not match or not 1 <= int(match[1]) <= 65535:
                    raise RuntimeError("Anvil requires http://127.0.0.1:PORT on this machine.")
            elif not config["RPC_URL"].startswith("https://"):
                raise RuntimeError("Configure an HTTPS Sepolia RPC_URL.")
            self.w3 = Web3(Web3.HTTPProvider(config["RPC_URL"], request_kwargs={"timeout": 12}))
            self.chain_id = 31337 if self.mode == "anvil" else SEPOLIA
            self.start = int(config["DEPLOY_BLOCK"])
            if self.start <= 0:
                raise RuntimeError("Set DEPLOY_BLOCK to the FoodTrace deployment block.")
            self.food = self._at("FoodTrace", config["FOOD_ADDRESS"])
            self.settlement = self._at("Settlement", config["SETTLEMENT_ADDRESS"])
        else:
            raise RuntimeError("CHAIN_MODE must be demo, anvil or sepolia.")

    def _at(self, name, address):
        return self.w3.eth.contract(address=Web3.to_checksum_address(address), abi=artifact(name)["abi"])

    def _deploy(self, name, *args):
        data = artifact(name)
        factory = self.w3.eth.contract(abi=data["abi"], bytecode=data["bytecode"])
        receipt = self._send(factory.constructor(*args), "admin")
        self.deployments[name] = {
            "txHash": Web3.to_hex(receipt.transactionHash),
            "blockNumber": receipt.blockNumber,
            "gasUsed": receipt.gasUsed,
        }
        return self._at(name, receipt.contractAddress)

    def _send(self, call, role):
        if self.mode != "demo" or not isinstance(self.w3.provider, EthereumTesterProvider):
            raise RuntimeError("Only the local demo EVM can sign through this adapter.")
        tx = call.transact({"from": self.accounts[role], "gas": 5_000_000})
        receipt = self.w3.eth.wait_for_transaction_receipt(tx, timeout=10)
        if receipt.status != 1:
            raise InvalidRequest("Contract rejected this operation. Check the role, order and batch state.", receipt)
        return receipt

    def _seed(self):
        # Synthetic produce, fictional commercial terms. Use the current chain's clock.
        now = self.w3.eth.get_block("latest").timestamp
        samples = (
            ("Strawberry", "Shandong, China", 50000, True, "Seal intact. No soft spots."),
            ("Lettuce", "Lim Chu Kang, Singapore", 32000, False, "Outer leaves wilted and bruised."),
            ("Blueberry", "Victoria, Australia", 76500, True, "Firm berries. No crushed cartons."),
            ("Tomato", "Cameron Highlands, Malaysia", 0, None, ""),
        )
        for i, (name, origin, amount, passed, note) in enumerate(samples, 1):
            ref = Web3.to_hex(Web3.keccak(text=f"FT-{i:03}"))
            self.submit("producer", "registerFood", [name, origin, now - (5 - i) * 86400,
                        self.accounts["buyer"], self.accounts["inspector"], ref])
            if amount:
                self.submit("buyer", "createOrder", [i, amount])
                self.submit("inspector", "inspectFood", [i, passed, note])
            if i == 1:
                self.submit("buyer", "confirmReceipt", [i])
                self.submit("buyer", "approvePayable", [i])

    def submit(self, role, method, args):
        if self.mode != "demo" or role not in ("producer", "inspector", "buyer"):
            raise InvalidRequest("Choose a demo producer, inspector or buyer.")
        if not isinstance(method, str) or method not in CALLS:
            raise InvalidRequest("Unsupported operation.")
        contract_name, event_name, types = CALLS[method]
        if not isinstance(args, list) or len(args) != len(types):
            raise InvalidRequest("Incorrect arguments.")
        clean = [checked(kind, value) for kind, value in zip(types, args)]
        contract = getattr(self, contract_name)
        call = getattr(contract.functions, method)(*clean)
        try:
            receipt = self._send(call, role)
        except (ContractLogicError, TransactionFailed):
            raise InvalidRequest("The contract rejected the supplied data or role.") from None
        event = getattr(contract.events, event_name)().process_receipt(receipt)[0]
        return {"id": event.args["id"], "txHash": Web3.to_hex(receipt.transactionHash)}

    def public_config(self):
        return {
            "mode": self.mode,
            "chainId": self.chain_id,
            "foodAddress": self.food.address,
            "settlementAddress": self.settlement.address,
            "accounts": self.accounts,
            "deployments": self.deployments,
        }

    def verify(self):
        if self.w3.eth.chain_id != self.chain_id:
            raise RuntimeError("RPC network mismatch.")
        if (self.food.functions.settlement().call() != self.settlement.address or
                self.settlement.functions.foodTrace().call() != self.food.address):
            raise RuntimeError("Contracts are not bound to each other.")

    def snapshot(self, batch_id, block):
        raw = self.food.functions.getFood(batch_id).call(block_identifier=block)
        amount, approved = self.settlement.functions.getOrder(batch_id).call(block_identifier=block)
        return {
            "id": raw[0], "name": raw[1], "origin": raw[2], "productionDate": raw[3],
            "producer": raw[4], "buyer": raw[5], "inspector": raw[6],
            "orderHash": Web3.to_hex(raw[7]), "status": STATUS[raw[8]], "note": raw[9],
            "amountCents": amount, "approved": approved,
        }
