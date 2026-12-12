"""Deploy an empty FoodTrace pair on a loopback-only, disposable Anvil chain."""
import argparse
import json
from pathlib import Path
import re
import sys

import requests
from web3 import Web3


ARTIFACTS = Path(__file__).resolve().parents[1] / "static" / "abi"
CHAIN_ID = 31337
ROLES = ("producer", "inspector", "buyer")
# Public addresses from the standard Anvil development fixture. No signing material.
DEFAULTS = [
    "0xf39fd6e51aad88f6f4ce6ab8827279cfffb92266",
    "0x70997970c51812dc3a010c7d01b50e0d17dc79c8",
    "0x3c44cdddb6a900fa2b585dd299e03d12fa4293bc",
    "0x90f79bf6eb2c4f870365e785982e1f101e93b906",
]


def address(text):
    if not re.fullmatch(r"0x[0-9a-fA-F]{40}", text) or int(text, 16) == 0:
        raise argparse.ArgumentTypeError("Use a nonzero public address (0x and 40 hex digits).")
    return Web3.to_checksum_address(text)


def arguments():
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--port", type=int, default=8545, help="Anvil RPC port on 127.0.0.1")
    for i, role in enumerate(ROLES, 1):
        parser.add_argument("--" + role, type=address, default=DEFAULTS[i],
                            help=f"Public address, defaults to Anvil account {i}")
    parser.add_argument("--fund-roles", action="store_true",
                        help="Give empty role accounts one simulated ETH on this local chain")
    args = parser.parse_args()
    if not 1 <= args.port <= 65535:
        parser.error("Port must be between 1 and 65535.")
    actors = {role: getattr(args, role) for role in ROLES}
    if len({DEFAULTS[0], *(a.lower() for a in actors.values())}) != 4:
        parser.error("Admin, producer, inspector and buyer must be distinct addresses.")
    return f"http://127.0.0.1:{args.port}", actors, args.fund_roles


def require(condition, message):
    if not condition:
        raise SystemExit(message)


def setup():
    url, actors, fund = arguments()
    session = requests.Session()
    session.trust_env = False
    session.max_redirects = 0
    provider = Web3.HTTPProvider(url, session=session, exception_retry_configuration=None,
                                 request_kwargs={"timeout": 5, "allow_redirects": False})
    web3 = Web3(provider)
    require(web3.client_version.lower().startswith("anvil/"), "Expected an Anvil client.")
    require(web3.eth.chain_id == CHAIN_ID, "Expected local chain ID 31337.")
    node = provider.make_request("anvil_nodeInfo", []).get("result", {})
    require("forkConfig" in node and not any(node["forkConfig"].values()),
            "Start a standalone Anvil instance without a fork.")
    accounts = web3.eth.accounts
    require([a.lower() for a in accounts[:4]] == DEFAULTS,
            "Use the default public Anvil development accounts.")
    admin = accounts[0]
    for role, actor in actors.items():
        require(not web3.eth.get_code(actor), f"Choose an ordinary test wallet for {role}.")
        if not web3.eth.get_balance(actor):
            require(fund, f"The {role} account needs local gas. Retry with --fund-roles.")

    if fund:
        for actor in actors.values():
            if not web3.eth.get_balance(actor):
                provider.make_request("anvil_setBalance", [actor, hex(10**18)])
                require(web3.eth.get_balance(actor) == 10**18, "Local gas setup failed.")

    def send(call):
        # Anvil signs with its unlocked fixture account. Python never signs.
        tx = call.transact({"from": admin, "gas": 5_000_000})
        receipt = web3.eth.wait_for_transaction_receipt(tx, timeout=15, poll_latency=0.1)
        require(receipt.status == 1, "Anvil transaction reverted. Check the chain and build.")
        return receipt

    def deploy(name, *constructor_args):
        data = json.loads((ARTIFACTS / f"{name}.json").read_text(encoding="utf-8"))
        factory = web3.eth.contract(abi=data["abi"], bytecode=data["bytecode"])
        receipt = send(factory.constructor(*constructor_args))
        instance = web3.eth.contract(address=receipt.contractAddress, abi=data["abi"])
        return instance, receipt

    food, first = deploy("FoodTrace")
    books, second = deploy("Settlement", food.address)
    send(food.functions.bindSettlement(books.address))
    require(food.functions.admin().call() == admin
            and food.functions.settlement().call() == books.address
            and books.functions.foodTrace().call() == food.address, "Pair verification failed.")
    for number, actor in enumerate(actors.values(), 1):
        send(food.functions.setRole(actor, number))
        require(food.functions.roles(actor).call() == number, "Role verification failed.")

    print("# Local Anvil 31337 only. Empty ledger. Public test addresses")
    for role, actor in {"admin": admin, **actors}.items():
        print(f"# {role:10} {actor}")
    print(f"# FoodTrace deployment  {Web3.to_hex(first.transactionHash)}")
    print(f"# Settlement deployment {Web3.to_hex(second.transactionHash)}")
    print("# Run these lines in PowerShell from the FoodTrace project root")
    print("$env:CHAIN_MODE='anvil'")
    print(f"$env:RPC_URL='{url}'")
    print(f"$env:DEPLOY_BLOCK='{first.blockNumber}'")
    print(f"$env:FOOD_ADDRESS='{food.address}'")
    print(f"$env:SETTLEMENT_ADDRESS='{books.address}'")
    print("$env:DATABASE_URL=''")
    print("python app.py")


if __name__ == "__main__":
    try:
        setup()
    except Exception as exc:
        print(f"Setup stopped ({type(exc).__name__}). Check Anvil, its port, automining "
              "and the JSON artifacts in static/abi.", file=sys.stderr)
        sys.exit(1)
