# Who can approve a batch?

Only the assigned buyer with an active Buyer role could approve a received, previously unapproved order. A different buyer could act on their own batch. Granting a role never transferred an existing assignment.

## Replay locally

From the repository root, use Python 3.10 or later with the packages in `requirements.txt` already installed.

```sh
python docs/policy_checks/run.py
```

The script uses the deployment and transaction helpers from [test_contracts.py](../../tests/test_contracts.py) and packaged contract bytecode on two fresh, in-memory PyEVM chains. It compares the replay with [results.csv](results.csv). Use `--write` only to regenerate the archive. No network, wallet or running application is needed.

## Approval decisions

Each row starts with a registered batch. The script builds these six states through ordinary contract transactions and restores a snapshot between signer columns. Each order is S$500. The table lists the expected decisions. All mined outcomes matched.

| Before approval | Order | Already approved | Assigned buyer, active | Other active buyer | Assigned buyer, revoked |
| --- | --- | --- | --- | --- | --- |
| Pending, just registered | No | No | Deny | Deny | Deny |
| Pending, awaiting inspection | Yes | No | Deny | Deny | Deny |
| Failed | Yes | No | Deny | Deny | Deny |
| Passed, awaiting receipt | Yes | No | Deny | Deny | Deny |
| Received | Yes | No | **Allow** | Deny | Deny |
| Received | Yes | Yes | Deny | Deny | Deny |

`Received` replaces `Passed` in the status field. Under the bound contract pair, inspection requires an order and receipt requires a pass. This explains why a received batch with no order or a failed inspection is absent. Approval checks the order, the receipt state and the prior approval flag. The inspection requirement follows from the earlier transitions.

## When signers change

On a separate chain, batches 1 and 2 name different buyers and inspectors. Before ordering, inspecting and confirming receipt, the administrator revokes the relevant original signer's role. At each step both the revoked signer and the alternate signer are denied on batch 1. The alternate signer succeeds on batch 2. Restoring the original role lets that address continue batch 1. Revoking its inspector again after a pass preserves the recorded inspection. Both buyers then approve their own orders. These steps produced eight successes and six rejections, as expected.

## Evidence and coverage

The CSV records the sender's assignment and current role separately. Each rejection must match the expected reason in a read-only call, then produce a mined receipt with status 0 and no logs. Each success must emit exactly one event with the expected arguments. The script compares every batch and order before and after each decision. Role changes must leave those records intact. Deployment, preparation and role administration are excluded from the decision counts.

| Contract rule | Existing test in `tests/test_contracts.py` | Additional evidence here |
| --- | --- | --- |
| [Settlement](../../contracts/Settlement.sol) checks the assigned buyer and live role in `_buyerBatch` | `test_only_assigned_current_role_can_act` | All six states under each signer condition |
| `approvePayable` requires an order, receipt and no previous approval | `test_enforce_order_of_actions`, `test_register_inspect_receive_and_approve_once` | A repeat denial is distinct from a missing receipt |
| [FoodTrace](../../contracts/FoodTrace.sol) requires an assigned inspector, an order and a pass before receipt | `test_failed_inspection_is_terminal`, `test_enforce_order_of_actions` | A failed or incomplete inspection never leads to approval |
| `setRole` changes signing rights while registered addresses stay fixed | `test_admin_controls_roles_and_excludes_zero`, `test_only_assigned_current_role_can_act` | Revocation, restoration and continued work on two independent batches |

These are finite business examples, separate from the pytest count. They assume a correctly bound pair, a trusted administrator and control of the stated accounts. A lost signing account can leave a batch stalled because there is no reassignment function. The replay cannot verify physical inspection, delivery, wallet ownership or payment. It provides no formal proof, field error rate or production security assessment.
