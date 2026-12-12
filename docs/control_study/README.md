# Which approval checks matter?

This local experiment asks how often a deliberately simplified rule would admit a request that violates the specified procurement policy. It uses seven synthetic batches on a fresh PyEVM chain, separate from the four-batch demonstration and the timing experiment.

## Reproduce the result

With the repository requirements installed, run these commands from the project root using Python 3.10 or later.

```sh
python -m pip install -r requirements.txt
python docs/control_study/run.py
```

The script deploys the packaged bytecode, verifies its source hashes, binds the contracts and assigns three roles. It checks the replay against both archived files. Use `--write` only to regenerate those files deliberately. Run without Python optimisation so all assertions execute. No external RPC endpoint, wallet or database is needed.

## Design

The specified policy allows the assigned buyer to approve a priced batch once, after a passing inspection and confirmed receipt. The expected decisions are fixed in `CASES` before execution. All priced orders are S$500. The producer, inspector and buyer use separate addresses. A single batch is prepared for each condition, and each gets one new `approvePayable(id)` attempt.

| Batch | Condition before the attempt | Eligible | Order alone | Pass alone | Mined receipt |
| --- | --- | --- | --- | --- | --- |
| 1 | No order | No | Deny | Deny | Reverted |
| 2 | Order awaiting inspection | No | Allow | Deny | Reverted |
| 3 | Failed inspection | No | Allow | Deny | Reverted |
| 4 | Passed, awaiting receipt | No | Allow | Allow | Reverted |
| 5 | Received, buyer requests first approval | Yes | Allow | Allow | Success |
| 6 | Received, buyer repeats approval | No | Allow | Allow | Reverted |
| 7 | Received, producer attempts approval | No | Allow | Allow | Reverted |

The two comparison rules are fictional Python predicates on the same pre-attempt state. An order exists if its amount is positive. An inspection has passed if the state is `Passed` or `Received`. Both predicates ignore caller identity and prior approval. Neither writes to the ledger.

## Results and limits

Of the six ineligible attempts, the order-only rule would allow five and the pass-only rule three. Both include a duplicate request and a wrong-role request. Adding the assigned-buyer, active-role and no-repeat checks to both leaves three false allowances for the order rule and one for the pass rule. That remaining case is a passing inspection without delivery confirmation. All rules allow the sole eligible request.

Every priced order is S$500. With the same caller and repeat checks, the ineligible requests admitted by each rule therefore represent S$1,500, S$500 and S$0 in order value respectively. These amounts describe deliberately chosen test cases. They do not estimate actual loss, savings or payments.

The contract admitted only batch 5. Its one approval event increased approved payables by S$500, from S$500 to S$1,000. Batch 6 had already been approved during setup. Each rejection produced receipt status 0, zero logs and no state change across the seven orders. No currency moved. The script gets rejection reasons from a separate read-only call and checks the outcomes against actual mined transactions.

`decisions.csv` lists each decision, receipt, transaction hash and total in SGD cents. `results.json` adds build information, deployment transactions and summary counts. Hashes refer to this local chain.

The cases were selected to isolate policy differences. They cannot establish a field error rate, financial loss, staff time saved or an advantage over a database enforcing the same rules. A real pilot would need representative orders, independent participants and an observed comparison process.
