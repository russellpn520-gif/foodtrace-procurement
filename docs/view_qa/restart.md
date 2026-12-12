# Browser regressions for the shared demo

The published results on this page were captured on [8132e7d](https://github.com/russellpn520-gif/foodtrace-procurement/tree/8132e7d2dd5b17db032cb1744643947879ccb86f). Later code also checks the record when a user prints it from Trace. See the [print check](print.md).

The two checks use disposable in-memory PyEVM and SQLite instances, a loopback Flask server and a fresh headless Chromium context. They never contact the public demonstration, a wallet extension or an external RPC service. They deliberately exercise synthetic writes only on the private fixtures.

Install the application requirements and Playwright with Chromium. From the project root, keep Python assertions enabled and run these commands.

```sh
python docs/view_qa/restart.py
python docs/view_qa/recovery.py
```

Each accepts `--output results.json` to save an optional local summary and `--project PATH` to select another source tree. Use different output files for the two checks. An assertion, an unexpected response or a failing case causes a nonzero exit. The script checks that the five source files named in the JSON remain unchanged during the run.

## Restart and concurrent submissions

The [restart results](restart-results.json) record all twelve cases with source fingerprints.

`restart.py` puts two independent Flask applications behind the same temporary origin. The applications start with separate public demo session identifiers. No production process is restarted. Each row below runs separately for order creation, inspection, receipt and approval.

| Situation | Expected evidence |
| --- | --- |
| A Mango operation is open when a new ledger reuses the ID for a Pear. | The browser shows the changed record and sends no transaction. |
| The application switches after the final read and immediately before Flask handles the POST. The repeated batch IDs, data and event transaction hashes are identical. | HTTP 409, no new block and no business event. The user can reload the current batch. |
| Two tabs reach the same POST concurrently. A barrier holds both requests just outside Flask's transaction lock. | One HTTP 200 and one HTTP 409. Exactly one block and one expected event are added. |

A 409 means the browser’s expectation was stale. The deliberate blocked-action exercises are separate. Those tests intentionally reach the contract and produce a mined rejection.

## Recovery after a write or an input error

The [recovery results](recovery-results.json) identify the eight passing checks.

`recovery.py` uses the adjacent `restart.py` helpers and the repository's existing `docs/wallet_qa/wallet_smoke.py` adapter.

- It interrupts the first batch-list read after a successful write with a new ledger, an identical replay on a different ledger, a 503 or an earlier snapshot. The page must retain the transaction hash, hide the success message and old form, and offer a read-only reload.
- It checks that each error clears the focus outline and stays within the viewport.
- It checks 32 versus 33 three-byte characters in both produce and origin, plus 64 versus 65 in the inspection note. It tests a known duplicate after trimming and uppercasing, then corrects the fields.
- It submits the same reference from two tabs at once. One registration can succeed. The other transaction reverts, retains the original draft and accepts a replacement reference.
- The final case changes only the buyer address after a known duplicate. A second buyer with the assigned role can use the same reference with the same producer. An in-process EIP-1193 test double exercises the wallet branch with local PyEVM accounts. This is separate from real extension evidence.

These are controlled functional scenarios. The count of passing checks does not measure the frequency of restarts, user error or network failures.
