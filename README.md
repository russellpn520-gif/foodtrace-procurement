# FoodTrace

An educational DApp for accounts payable control and reconciliation in fresh produce procurement. An assigned buyer can approve an SGD payable once, after an independent inspection has passed and the buyer has recorded receipt. The contracts neither hold nor move funds. Use only synthetic data.

[Open the classroom demo](https://foodtrace-sc6106.onrender.com/) · [Sign on a disposable local chain with MetaMask](docs/local_wallet.md) · [Read the API guide](docs/backend.md)

The classroom demo uses shared test accounts. Do not connect a wallet there. If a browser or wallet displays a warning, stop and use the offline video or a local copy. Allow about a minute for a cold start. The network dialog shows contract addresses and deployment receipts for inspection only.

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

## Try the buyer’s workflow

- [Receiving](https://foodtrace-sc6106.onrender.com/) shows the next step for each batch. Select **Check delivery** on FT-003. The blueberries passed inspection. Only confirm receipt after checking the label.
- In [Accounts](https://foodtrace-sc6106.onrender.com/review), S$765 moves from Waiting to Ready to approve. Approval needs a separate decision. It records an obligation and moves no money.
- In the [saved posting exercise](https://foodtrace-sc6106.onrender.com/example), compare two lists for S$1,182.50. Can you spot the unreceived peaches? This exercise uses its own seven-batch snapshot and cannot change the live site.

## Reproduce the contract decisions

1. Trace FT-001 and expand its approved event to inspect the transaction. Its S$500 order has five confirmed events.
2. Open FT-002 in Operations. Select Buyer, expand **Test blocked actions** and choose **Test blocked approval**. The EVM reverts. There is no new approval event.
3. Register a new batch under Producer with a unique reference. Use fictional data. As Buyer, record an amount. Switch to Inspector, choose Pass, enter a note such as “Sample passed” and submit the inspection. As Buyer, check delivery and confirm receipt. Select **Review approval**, verify the amount and approve. Demo mode suggests the next role. Check the increased total and try a second approval.
4. A pass alone leaves the order open. A failed inspection is terminal. The approved total represents recorded obligations only. It is neither a bank balance nor proof of payment.

## Architecture and boundaries

On Trace, use **Print batch record** to check the current state before printing. If another user changed the batch, reload and review it first. The browser’s own Print menu can still reproduce an older screen. See the [print checks](docs/view_qa/print.md).

- [Solidity source, build and deployment](contracts/README.md). FoodTrace checks the linked order before inspection. Settlement reads the registry before creating orders or approving payables. The reference fingerprint is scoped to the producer/buyer pair. A predictable identifier can be guessed.
- [Flask, SQL indexing and deployment](docs/backend.md). Web3.py verifies events and transaction receipts, then SQLAlchemy maintains a derived read model in SQLite or PostgreSQL.
- [Browser](static/app.js). MetaMask signs in local Anvil and Sepolia modes. Local demo accounts are disposable, shared by visitors, and deliberately selectable. They demonstrate contract transitions, not user authentication. Only use these accounts on this temporary chain.
- For Sepolia, follow the contract guide. The optional browser setup tool is disabled by default. On a private development machine, run `python app.py` with `CHAIN_MODE=demo` and `ENABLE_SEPOLIA_SETUP=1`, then open `http://127.0.0.1:5000/deploy` directly. Use a separate test-only wallet. Public deployment notes stay in that browser. Disable setup when finished, set the Sepolia variables in `.env.example` and restart. Never commit an RPC key or share a private key.
- The public classroom demo is for synthetic data. Information, amounts and wallet addresses can be read by other users. A signed result is an assertion by an account, not verification of the delivered goods. The buyer sets the amount. There is no supplier price countersignature, invoice matching, dispute handling or off-chain payment integration.

## Reproduce tests

Run `python -m pytest -q` with the virtual environment active. The tests exercise deployed bytecode, order sequence, role isolation and revocation, failure cases, the API and database projection. To check the artifact build run `npm ci --ignore-scripts` followed by `npm run check` inside contracts (Node.js 22). The vendored ethers 6.15.0 library is covered by [its MIT license](static/vendor/ethers-LICENSE.md).

## Free web demo configuration

Deploy the repository root as a Python web service. Use Python 3.12, `python -m pip install -r requirements.txt` and `gunicorn --bind 0.0.0.0:$PORT --workers 1 --threads 4 --timeout 120 app:app`. Set CHAIN_MODE=demo, leave connection secrets unset, and probe /health for liveness. Check /ready to verify EVM and SQL access before a demonstration. See render.yaml. Cold starts may take time. Keep a local copy for class. This configuration is not appropriate for live purchase orders.

## From delivery to accounts payable

Start in [Receiving](https://foodtrace-sc6106.onrender.com/). Open **Operations** to check a delivery and review the amount before approval. **Trace** shows the inspection, receipt and approval history for that batch. In **Accounts**, compare each proposed posting with the approved orders. SGD payments stay with the buyer’s bank.

The shared demo may take a minute to wake up. Other visitors can change the sample records. Use the [saved example](https://foodtrace-sc6106.onrender.com/example) for a repeatable comparison.

## Checking individual entries

In **Accounts**, select **Check a list** and download the approved entries for one block. Compare a JSON file in this format in the same tab. Processing takes place in the browser. Missing, repeated or altered entries are flagged. A different chain, contract pair or block requires a new list. The limit is 1,000 batches and 1 MiB per input file. This is a reconciliation exercise. It does not connect to an accounting system.

[Statement checks](docs/finance_qa/README.md) compare the indexed records with contract logs. [Browser checks](docs/finance_qa/review_smoke.md) test receipt, approval, stale balances, export and the printed evidence. [Ten proposed lists](docs/posting_cases/README.md) test how a wrong batch can leave the overall amount unchanged. The [multi-party replay](docs/accounting_model/README.md) processes 12 purchases in two different orders.

## Additional evidence

- [Amounts and histories](docs/amounts/README.md) reconcile 30 priced batches and 102 writes against an independent integer-cent calculation, including the upper limit.
- [Simultaneous requests](docs/concurrent_orders/README.md) test whether eight approvals submitted together create only one payable. The workflow repeats the check on SQLite and a temporary PostgreSQL instance.
- [Policy checks](docs/policy_checks/README.md) vary the caller across six batch states and check what happens after a role is revoked and restored.
- [Read the evaluation](docs/evaluation/README.md) for the evidence behind the walkthrough, including the two Mango histories and the local timings.
- [Control comparison](docs/control_study/README.md) replays seven preselected approval decisions. All six ineligible attempts reverted. The two simplified decision rules are hypothetical.
- [Follow the S$500 Anvil order](docs/wallet_qa/sprint2/README.md). Three accounts signed five transactions in MetaMask. These local wallet records are separate from the [browser adapter tests](docs/wallet_qa/README.md).
- [Check what a second tap does](docs/view_qa/receiving.md). A buyer can sign for the blueberries and leave the approval for later.
- [Test two tabs and a restarted demo](docs/view_qa/restart.md). If the record changes, reload it and check the batch again before continuing. The [API guide](docs/backend.md) explains when a stale form stops without a transaction.
- [User journey](docs/view_qa/README.md) verifies batch selection, rejection handling and switching views at three viewport sizes.
- [Read scaling](docs/scale_study/README.md) compares single-batch and full-list responses on 4, 24 and 64 synthetic batches. The [pagination check](docs/scale_study/pages.md) recovers all 64 batches, 192 events and S$8,000 of approved orders across eight pages.
- [Measurement script](docs/report_src/measure.py) and [archived observations](docs/report_src/observations.json) document 100 paired reads, gas use and six negative writes. Run `python docs/report_src/measure.py` for a fresh replay. The recorded source fingerprints match Git revision `3e11892`, before the optional Anvil adapter. Timings vary by machine.

[GitHub Actions](https://github.com/russellpn520-gif/foodtrace-procurement/actions) compiles both contracts and checks bytecode, Python tests, approval policies and browser workflows on every push to main. The extension exercise uses a separate local network.

## Browser signing on a local network

The [Anvil guide](docs/local_wallet.md) uses development chain 31337 and a dedicated test profile. Anvil and Sepolia modes both disable the demo signing endpoint and deployment page. For the local mode, start a loopback node and use `python tools/setup_anvil.py --port 8545` with the public addresses of the three development accounts as described in the guide. The hosted classroom instance stays in demo mode with deployment disabled.

## Design credits

The produce drawings come from the [USDA, Millot and other historical collections](static/botany/CREDITS.md). Interface type uses [Public Sans](static/type/publicsans-OFL.txt) and [Newsreader](static/type/newsreader-OFL.txt), both served locally.
