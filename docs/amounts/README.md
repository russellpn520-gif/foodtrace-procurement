# Reconciling purchase orders to approved payables

Of 30 synthetic orders, only six reached approval. The indexed API and the contracts agreed with the expected amounts down to the cent. The other 24 orders included six that had already been received. Recording receipt alone added zero to the approved balance.

## Reproduce locally

Use Python 3.10–3.12 with the repository requirements installed. Run the following command from the project root.

```sh
python docs/amounts/run.py
```

The script runs Flask's test client in demo mode with a fresh in-memory PyEVM chain and SQLite index. It needs no running server, browser, wallet or external service. All orders are fictional. No funds move.

## Design

The six rows of `ROUNDS` in [run.py](run.py) specify prices in integer SGD cents before any transactions run. Each round creates five distinct references. The buyer prices each order, then the workflow stops at one of five stages. The inspector records a failure on the second order and a pass on the last three.

The first 25 orders total **S$44,033.85**. Five approvals total **S$2,942.42**. These include a one-cent order and two separate S$129.95 orders, both of which must count.

The last five orders test integer boundaries. In table order their amounts in cents are 2,147,483,647, 2,147,483,648, 4,294,967,296, 999,999,999,998 and 999,999,999,999. The last amount is the contract maximum. Only that order is approved in this round. These boundary values deliberately dominate the totals below and have no interpretation as typical procurement spending.

## Expected results across all six rounds

| Last action | Orders | Order value in cents | Approved cents | Business events |
| --- | ---: | ---: | ---: | ---: |
| Order recorded | 6 | 2,149,589,723 | 0 | 12 |
| Inspection failed | 6 | 2,147,854,398 | 0 | 18 |
| Inspection passed | 6 | 4,295,642,364 | 0 | 18 |
| Receipt confirmed | 6 | 1,000,000,957,247 | 0 | 24 |
| Payable approved | 6 | 1,000,000,294,241 | 1,000,000,294,241 | 30 |
| **New batches** | **30** | **2,008,594,337,973** | **1,000,000,294,241** | **102** |

The four initial demo batches stay unchanged. Their 158,500 ordered cents and 50,000 approved cents are excluded from the table. Including the opening balance brings the final approved total to **1,000,000,344,241 cents**.

## What is checked

1. Each action goes through `POST /api/demo/tx`. After each of 102 writes, the script reads `GET /api/foods` and checks the batch reference, amount, approval flag, status and complete sequence of events, actors and transaction hashes. Earlier batches must remain unchanged.
2. An independent running book adds the planned amount when the order is recorded and again to the separate approved balance only at approval. Both totals must match the indexed records after every write.
3. At the end, the script compares 30 direct `Settlement.getOrder` calls and the batch IDs and amounts in 30 `OrderCreated` and six `PayableApproved` events against the original table.

This finite sample checks successful business writes and monetary consistency on one local chain. It does not establish correctness for every amount or operation sequence, browser decimal entry, external settlement or field performance. The checks are separate from the pytest suite.
