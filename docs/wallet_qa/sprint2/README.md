# A five-signature Mango order on local Anvil

Three disposable MetaMask accounts completed five transactions for **FT-001 Mango, S$500.00**. The assigned buyer confirmed receipt in block 11 and approved the payable in block 12. The approval recorded a liability. The supplier still needs to be paid separately.

The tested revision was `c6cab91be3fc3d77fe4fbb1dbb6d2a39659e0405`. Playwright drove MetaMask 13.61.0 on a fresh Anvil 1.7.1 development chain, ID 31337. The extension's online safety check was unavailable in this isolated run. The public classroom demo, earlier development runs and this local chain each have their own batch numbers.

## Read the receipts

A development administrator deployed FoodTrace and Settlement in blocks 1–2, linked the contracts in block 3 and granted roles to a producer, an inspector and two buyers in blocks 4–7. Only one buyer was assigned to this order.

| Block | Wallet role | Recorded event | State after the transaction | Gas used |
| ---: | --- | --- | --- | ---: |
| 8 | Producer | `FoodRegistered` | Mango registered | 256,534 |
| 9 | Assigned buyer | `OrderCreated` | 50,000 SGD cents fixed | 84,292 |
| 10 | Inspector | `FoodInspected` | Passed | 84,414 |
| 11 | Assigned buyer | `ReceiptConfirmed` | Received, awaiting approval | 34,798 |
| 12 | Assigned buyer | `PayableApproved` | S$500.00 approved once | 87,141 |

The [selected evidence](mango.json) includes the contract addresses, role grants, transaction and block hashes, recovered signers and the corresponding posting row. For each wallet action the verifier hashed the signed payload, compared it with the transaction hash, recovered the sender and matched it to the assigned role. It checked the destination, successful receipt and event against the app history and Accounts export. The five calls used **547,179 gas** in total, excluding setup and negative tests. Each carried zero value. Simulated gas charges account for the balance changes.

Accounts accepted the posting list at block 12 with one approved row. Four transaction hashes after registration also appeared in a prior local run with identical signing inputs. All five block hashes differed. Use the commit, contract pair and block hashes together when identifying this run.

## Cancellations, wrong accounts and stale permissions

| Probe | Observed outcome |
| --- | --- |
| Other buyer at block 8 | The order form was hidden. A read-only call reverted with `Assigned buyer only`. No block was mined. |
| Assigned buyer rejected the order request in MetaMask | The head, batch count, order, nonce and test balance stayed unchanged. Retrying succeeded in block 9. |
| Buyer cancelled the receipt review inside FoodTrace | No wallet prompt was needed and the order remained unchanged at block 10. Receipt and approval each required separate review. |
| Administrator revoked the producer at block 13 | The node already returned role zero. At the last timed poll, 12.016 seconds later, the wallet still reported block 12 and the producer role. The first reconnect also showed the stale role. A later check saw block 13. Reconnecting again showed no role and hid registration. The exact catch-up time was not measured. |
| Revoked producer attempted registration through the local node | Block 14 contained a failed receipt with status 0 and zero logs. A simulation returned `Producer only`. The existing batch and totals stayed unchanged. Accounts rejected the old block-12 list against the newer snapshot despite matching totals. |

A stale form can remain visible. Check the wallet's block height against the node, wait for them to agree and reconnect before acting. The contract rejected the revoked account even while an older view could still show the role. The block-14 probe used an Anvil account directly and is outside the five wallet signatures.

## Reproduce and check

1. Follow the [local wallet walkthrough](../../local_wallet.md) with a fresh disposable chain. Use Mango from Singapore, a past production date, reference `PO-SPRINT-02`, S$500.00 and a passing inspection. Reconnect after each account switch. Cancel the first order prompt, retry and stop after receipt to check that approval is still pending.
2. Complete approval and compare the five event names, assigned accounts, amount and approval count with the evidence. The standard helper sets up three roles. This run added another buyer before registration. Block numbers, addresses and hashes can vary. The standard walkthrough covers the business flow. The extra administrator and revocation probes require a separate local fixture.
3. For automated regression checks, use the [browser test setup](../README.md) and run the commands below from the repository root. On this revision the provider double passed 14 wallet checkpoints and four assignment checks, including wrong-network handling, rejected requests and reconnection. These tests use PyEVM. Real extension prompts and stale provider reads require the wallet exercise above.

```sh
python docs/wallet_qa/wallet_smoke.py
python docs/wallet_qa/assigned_account.py
```

Run this Python snippet from the repository root with assertions enabled. The digest uses UTF-8 bytes with LF line endings.

```python
from hashlib import sha256
import json
from pathlib import Path

raw = Path("docs/wallet_qa/sprint2/mango.json").read_bytes().replace(b"\r\n", b"\n")
assert sha256(raw).hexdigest() == "6a01cc1c5ee2603e40603f6eecaab53d14b603cf8763277fad3652073d0684b0"
data = json.loads(raw)
txs = data["transactions"]
assert [tx["block"] for tx in txs] == list(range(8, 13))
assert sum(tx["gasUsed"] for tx in txs) == data["totalGasUsed"] == 547179
assert all(tx["receiptStatus"] == 1 and int(tx["amountTransferredWei"]) == 0 for tx in txs)
assert all(tx["recoveredSigner"] == data["batch"][tx["role"]] for tx in txs)
assert all(tx["txHashMatchesSignedPayload"] for tx in txs)
assert [tx["approvedAfter"] for tx in txs] == [False] * 4 + [True]
assert data["accounts"]["postedRow"]["txHash"] == txs[-1]["txHash"]
assert data["accounts"]["blockHash"] == txs[-1]["blockHash"]
```

The digest detects changes to this extract. The `sourceSha256` values identify selected file bytes at the tested revision. The extract records verification results and omits raw signed payloads. Independent cryptographic recovery requires the signed transactions from a fresh run. This exercise establishes no public-network finality or real-world delivery.
