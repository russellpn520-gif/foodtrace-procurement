# Finance statement checks

Run `python docs/finance_qa/run.py` from the project root after installing the existing requirements. The 11 standalone tests use an isolated PyEVM chain, both compiled contracts and in-memory SQLite. They exercise `finance.statement` directly. They require no wallet or external RPC.

## Reading a statement

`GET /api/finance` returns all batches in descending ID order. Each row carries its ordered business events, category and approval count. The block number and hash identify the indexed state. The `asOf` key also includes chain ID and both contract addresses. `checkedAt` is the UTC check time. `checkedEvents` counts verified business logs, excluding administrative operations and reverted transactions.

| Category | Meaning |
| --- | --- |
| approved | Receipt confirmed and exactly one approval recorded |
| ready | Receipt confirmed with no approval yet. The contract checks current authority at submission |
| waiting | An order, inspection or receipt is outstanding |
| blocked | Inspection failed |

Single-batch amounts are integer SGD cents. Aggregate `amountCents` fields are decimal strings to preserve precision. The overall total includes every category. Only `totals.approved` represents approved obligations. Approval moves no funds.

## What the checks cover

The server synchronizes the projection under its existing lock and reads one SQL snapshot. It matches business logs to event positions, transaction hashes, assigned actors, amounts, inspection results, notes and lifecycle state. The actor comes from the contract event. This check does not independently recover signatures. Name, origin, production date, timestamp and gas come from the index and receive consistency checks. A valid-looking change to a product name, origin or production date in SQL can pass because the statement does not reread these fields from contract storage.

The first read decodes logs from the configured deployment block in windows of up to 500 blocks. An unchanged cursor reuses those logs and still checks SQL. A newer cursor extends the cache only if the old block hash remains canonical. A rollback or replacement rebuilds the evidence. Failed checks withhold all totals.

Tests include changed positive prices, missing or duplicate evidence, role revocation, repeated approval, same-height replacement, a longer replacement branch, rollback, an empty deployment and totals beyond JavaScript's safe integer range. A separate local PostgreSQL 17.12 smoke check exercised initial totals, receipt, approval, a modified price and rollback using PyEVM. This smoke check is outside the 11-test count.
