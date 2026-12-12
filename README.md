# FoodTrace

An educational procurement DApp for fresh produce. An assigned buyer can approve an SGD payable once, after an independent inspection has passed and the buyer has recorded receipt. The contracts neither hold nor move funds. Use only synthetic data.

[Open the classroom demo](https://foodtrace-sc6106.onrender.com/) · [Sign on a disposable local chain with MetaMask](docs/local_wallet.md) · [Read the API guide](docs/backend.md)

## Run locally

Use 64-bit CPython 3.10–3.12 and a clean environment. Precompiled contract artifacts and the ethers browser library are included. No RPC token, extension or database server is needed for the demo.

```sh
python -m venv .venv
# Windows PowerShell
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe app.py
# macOS / Linux
.venv/bin/python -m pip install -r requirements.txt
.venv/bin/python app.py
```

Open http://127.0.0.1:5000. If Python is installed as python3 on your system use that name to create the environment. Use one server process. A restart creates a fresh PyEVM chain and restores four synthetic batches.

## Try the two decisions

1. Trace FT-001 and expand its approved event to inspect the transaction. Its S$500 order has five confirmed events.
2. Open FT-002 in Operations. Select Buyer and test blocked approval. The EVM reverts. There is no new approval event.
3. Register a new batch under Producer with a unique reference. Use fictional data. As Buyer, record an amount. Switch to Inspector, choose Pass, enter a note such as “Sample passed” and submit the inspection. Confirm receipt and approve as Buyer. Demo mode suggests the next role. Check the increased total and try a second approval.
4. A pass alone leaves the order open. A failed inspection is terminal. The approved total represents recorded obligations only. It is neither a bank balance nor proof of payment.

## Architecture and boundaries

- [Solidity source, build and deployment](contracts/README.md). FoodTrace checks the linked order before inspection. Settlement reads the registry before creating orders or approving payables. The reference fingerprint is scoped to the producer/buyer pair. A predictable identifier can be guessed.
- [Flask, SQL indexing and deployment](docs/backend.md). Web3.py verifies events and transaction receipts, then SQLAlchemy maintains a derived read model in SQLite or PostgreSQL.
- [Browser](static/app.js). MetaMask signs in local Anvil and Sepolia modes. Local demo accounts are disposable, shared by visitors, and deliberately selectable. They demonstrate contract transitions, not user authentication. Only use these accounts on this temporary chain.
- For Sepolia, follow the contract guide or use /deploy with a separate test-only wallet. The deployment tool stores public deployment notes in the browser. Set the server variables listed in .env.example and restart. The server signing route does not exist in Sepolia mode. Never commit an RPC key or share a private key.
- The public classroom demo is for synthetic data. Information, amounts and wallet addresses can be read by other users. A signed result is an assertion by an account, not verification of the delivered goods. The buyer sets the amount. There is no supplier price countersignature, invoice matching, dispute handling or off-chain payment integration.

## Reproduce tests

Run `python -m pytest -q` with the virtual environment active. The tests exercise deployed bytecode, order sequence, role isolation and revocation, failure cases, the API and database projection. To check the artifact build run `npm ci --ignore-scripts` followed by `npm run check` inside contracts (Node.js 22). The vendored ethers 6.15.0 library is covered by [its MIT license](static/vendor/ethers-LICENSE.md).

## Free web demo configuration

Deploy the repository root as a Python web service. Use Python 3.12, `python -m pip install -r requirements.txt` and `gunicorn --bind 0.0.0.0:$PORT --workers 1 --threads 4 --timeout 120 app:app`. Set CHAIN_MODE=demo, leave connection secrets unset, and probe /health for liveness. Check /ready to verify EVM and SQL access before a demonstration. See render.yaml. Cold starts may take time. Keep a local copy for class. This configuration is not appropriate for live purchase orders.

Built with AI assistance for implementation, debugging, research and documentation. The repository uses no real invoices or identifiable procurement data.

## Three views, one ledger

Choose **A** for an expandable [field ledger](https://foodtrace-sc6106.onrender.com/?view=a), **B** for a searchable [event console](https://foodtrace-sc6106.onrender.com/?view=b), or **C** for illustrated [batch passports](https://foodtrace-sc6106.onrender.com/?view=c). All support the same read and write workflows. The choice is per browser tab. When a demo service wakes from idle, allow a minute for startup. Other visitors can change these sample records.

## Additional evidence

- [Amounts and histories](docs/amounts/README.md) reconcile 30 priced batches and 102 writes against an independent integer-cent calculation, including the upper limit.
- [Simultaneous requests](docs/concurrent_orders/README.md) test whether eight approvals submitted together create only one payable. The workflow repeats the check on SQLite and a temporary PostgreSQL instance.
- [Policy checks](docs/policy_checks/README.md) vary the caller across six batch states and check what happens after a role is revoked and restored.
- [Control comparison](docs/control_study/README.md) replays seven preselected approval decisions. All six ineligible attempts reverted. The two simplified decision rules are hypothetical.
- [Wallet integration](docs/wallet_qa/README.md) records five MetaMask signatures from three development accounts per order on Anvil 31337, plus 14 separate browser checkpoints using an EIP-1193 test double.
- [User journey](docs/view_qa/README.md) verifies batch selection, rejection handling and switching views at three viewport sizes.
- [Read scaling](docs/scale_study/README.md) compares single-batch and full-list responses on 4, 24 and 64 synthetic batches. The [pagination check](docs/scale_study/pages.md) recovers all 64 batches, 192 events and S$8,000 of approved orders across eight pages.
- [Measurement script](docs/report_src/measure.py) and [archived observations](docs/report_src/observations.json) document 100 paired reads, gas use and six negative writes. Run `python docs/report_src/measure.py` for a fresh replay. The recorded source fingerprints match Git revision `3e11892`, before the optional Anvil adapter. Timings vary by machine.

[GitHub Actions](https://github.com/russellpn520-gif/foodtrace-procurement/actions) compiles both contracts and checks bytecode, Python tests, approval policies and browser workflows on every push to main. The extension exercise uses a separate local network.

## Browser signing on a local network

The [Anvil guide](docs/local_wallet.md) uses development chain 31337 and a dedicated test profile. Anvil and Sepolia modes both disable the demo signing endpoint. For the local mode, start a loopback node and use `python tools/setup_anvil.py --port 8545` with the public addresses of the three development accounts as described in the guide. Use `/deploy` only for Sepolia. The hosted classroom instance stays in demo mode.
