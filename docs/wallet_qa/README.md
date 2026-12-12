# Browser signing evidence

Start with [the S$500 mango order](sprint2/README.md). Three MetaMask accounts signed at blocks 8–12 on an isolated Anvil network. The examples below come from earlier deployments, each with its own block and batch numbers.

## MetaMask on local Anvil

The official MetaMask 13.61.0 extension signed transactions inside an isolated Chromium profile. Anvil 1.7.1 ran a private development chain with ID 31337. Its test addresses and balances are synthetic. The extension's external safety check was unavailable in the offline fixture. No real wallet profile, public network or real funds were used.

[Setup receipts](anvil-setup.json) cover deployment, binding and role grants by a separate local development administrator. The five actions for each batch were signed by three MetaMask accounts. We checked the mined receipt, hash of the signed payload, recovered sender, role, destination, event order and indexed history. Each transaction carried zero value. Balance changes reflect local gas only.

| Test batch | Blocks | Gas | Evidence |
| --- | --- | --- | --- |
| FT-001 Pear | 7–11 | 547,155 | [First run](verified-anvil.json) using revision 5190e3e |
| FT-002 Strawberry | 12–16 | 530,127 | [Intermediate run](verified-anvil-second.json) during a UI change. A stale local copy of views.js required a refresh after registration. |
| FT-003 Mango | 17–21 | 530,079 | [Full repeat](verified-anvil-final.json) on revision 6f16b73 without a refresh |

Each order was for S$500. An approval records a payable. No contractual currency transfer takes place. The public Render demonstration, this local Anvil run and the Python benchmark are different ledgers. Batch numbers are local to each deployment.

Follow the [local MetaMask walkthrough](../local_wallet.md) to reproduce the steps. The setup helper and the recorded test can use different development administrators. Addresses and hashes will vary. These are archived observations, not public explorer records. The files include public test addresses and verification results, with no private keys or wallet backup included.

The [cancelled extension request](declined-request.json) preserved the head, batch count, nonce and simulated balance. The user could retry. The missing-ID and wrong-role screens exposed no relevant transaction form.

## EIP-1193 adapter checks

The recorded run passed **14 browser checkpoints**. This is one additional browser scenario, separate from the 32 automated contract and API tests. It used a local EIP-1193 provider double and disposable PyEVM accounts. It did not use a real MetaMask extension, connect to a public RPC endpoint or submit anything on Sepolia.

## Run the check

Use a fresh Python environment at the repository root. The recorded run used Python 3.10.9 and Playwright 1.66.0. Install the application dependencies, browser driver and Chromium once.

```sh
python -m pip install -r requirements.txt
python -m pip install playwright==1.66.0
python -m playwright install chromium
python docs/wallet_qa/wallet_smoke.py
```

If Chrome is already installed, skip the Chromium download and select the Chrome channel. In PowerShell, run the following two lines after installing the Python dependencies.

```powershell
$env:QA_BROWSER_CHANNEL = "chrome"
python docs/wallet_qa/wallet_smoke.py
```

The browser starts with a fresh, non-persistent context. No running server, existing browser profile, wallet extension, wallet key, test ETH, database credentials or network service is required. The script sets demo mode for its own Python process. Keep Python assertions enabled.

The normal command prints the results without changing the saved evidence. To replace `replay.json` with a new successful run, add `--record`. The JSON includes browser versions, checkpoint labels, calls forwarded to the EVM, the resulting batch and five event records with transaction hashes and gas usage. Timestamps and RPC polling counts can differ between runs.

## What the test checks

| Checkpoints | Expected behaviour |
| --- | --- |
| 1–2 | Missing wallet and wrong chain are reported before a write. |
| 3–5 | Rejected connection, chain change and rejected transaction leave the user able to reconnect or retry. A rejected signing request mines no transaction. |
| 6–13 | The producer registers a batch, the buyer records an order, the inspector passes it and the buyer confirms receipt and approves the payable. Three account switches clear the old signer and require reconnection. The browser checks each new receipt against Flask history. |
| 14 | The role sequence, order digest, exact amount and event order match the ledger. The trace page displays five events and S$129.95 for FT-005. |

## Assignment checks

Run `python docs/wallet_qa/assigned_account.py` with the same browser dependencies. On PyEVM, two additional addresses hold valid buyer and inspector roles. Neither is the assigned signer for FT-004. The UI withholds the order and inspection forms for those addresses and shows them for the assigned accounts. These four checks use the browser adapter. The contracts independently enforce assignment.

## What runs locally

1. Playwright intercepts the page’s HTTP requests. The Flask test client serves the actual HTML, JavaScript, ethers library, contract artifacts and read API. The script rejects external page requests and calls to the demo transaction endpoint.
2. The test adapts the configuration response and presents chain ID 11155111 to the browser to select the wallet code path. It also tests a different chain ID and simulates EIP-1193 cancellation code 4001, `accountsChanged` and `chainChanged`.
3. The application uses ethers to encode calls. The adapter forwards calls and transactions to the local contract pair. PyEVM executes the compiled bytecode, and Flask indexes the real local events in SQLite. The saved JSON distinguishes the actual local chain ID from the simulated browser ID.

The run exercises browser behaviour, contract execution and read-back. Real extension prompts, public testnet deployment, network latency, explorer links and public transaction finality require separate verification.
