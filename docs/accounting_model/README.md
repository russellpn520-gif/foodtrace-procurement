# Does the same approval book survive a different order of work?

Yes for these two local replays. **All 12 purchases received different batch IDs** in the second run. Matching each purchase by producer, buyer and reference recovered the same final records and business event sequence for every purchase. Each run approved seven orders for **S$1,839.35**.

## Replay

From this study directory, use the Python environment with the repository requirements installed. Supply the path to your FoodTrace checkout.

```sh
python run.py --project "/path/to/FoodTrace"
```

If you launch the script by path from the repository root, you may omit `--project`. Use `--write` only to replace the two local evidence files. The script deploys the repository's compiled bytecode twice on separate in-memory PyEVM chains. It checks the packaged Solidity source fingerprints and needs no external system or wallet.

## Design

Two producers and three buyers form six trading pairs. Each pair uses PO-A and PO-B once, with its two purchases assigned to different inspectors. Thus the same two reference strings occur across all six pairs and all twelve combinations of producer, buyer and inspector are represented. Only the designated parties submit requests.

Each purchase has a short instruction queue in `CASES`. Seeds 6106 and 20261213 choose the next queue while preserving the order within each queue. These are sequential transactions. A Python transition table predicts each decision, event and ID before any transaction executes. Its six valid changes are registration, recording an order, either inspection outcome, receipt after a pass and first approval after receipt. A denied request leaves the expected business record unchanged.

After **every** request the script checks the mined receipt, signer, emitting contract, event arguments and log count. It rereads every registered batch and order and compares them with the predicted records. Independently, it accumulates prices and approved amounts from decoded events. A second price or approval for one purchase fails the check. The two runs led to 682 and 652 paired batch/order comparisons because registration happened at different steps.

## Per-run reconciliation

| Observation | Result |
| --- | ---: |
| Requests from the seven assigned participants | 67 |
| Successful events | 48 |
| Reverts with zero logs | 19 |
| Registered batches | 12 |
| Priced orders | 11 |
| Inspections | 10 |
| Confirmed receipts | 8 |
| Approved payables | 7 |
| Recorded order value | S$2,476.33 |
| Approved amount | S$1,839.35 |

All six model transitions occurred. Fifteen distinct denied state/action combinations include early actions, retries, duplicate registration and a second price one cent higher. Each run rejected both attempts to revise an existing price and both repeated approvals. Seven batches closed as approved. The other five ended at registration, order, failed inspection, passed inspection and receipt respectively.

| Approved by buyer | B1 | B2 | B3 |
| --- | ---: | ---: | ---: |
| Producer P1 | S$182.50 | S$182.50 | S$314.20 |
| Producer P2 | S$223.45 | S$96.80 | S$839.90 |

P1's two S$182.50 approvals share a reference across buyers. P2 and B3 have two S$419.95 approvals under different references. Both examples retain both obligations. Retries add nothing.

[summary.json](summary.json) contains the counts and pair balances in integer cents. [trace.csv](trace.csv) records each decision, resulting state, actual receipt status, event and cumulative balance. Batch IDs, block placement and transaction hashes need not agree between runs. Comparisons use the business identity and the event sequence local to each purchase.

## Limits

These are the same twelve fictional purchases replayed twice. Do not add the two balances or treat the traces as independent field observations. The exercise addresses interleaving and reference scope across trading pairs. It does not cover every schedule, role revocation, concurrent access, SQL indexing, human inspection quality, real payment or production performance. No funds moved.
