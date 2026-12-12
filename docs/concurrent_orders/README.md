# Eight requests for one payable

Eight Flask clients asked the same authorised buyer account to approve FT-004. In each of three fresh SQLite runs, **one request succeeded and seven reverted**. Approved payables rose once, from S$500.00 to S$682.50. No funds moved.

## Replay

Run `python docs/concurrent_orders/run.py` from the project root with the repository dependencies installed. The script forces demo mode, deploys the packaged contracts on in-process PyEVM and uses an in-memory SQLite index. It needs no server, wallet or external RPC endpoint.

| Checkpoint | Business events | Approved total |
| --- | ---: | ---: |
| Four seeded batches | 12 | S$500.00 |
| FT-004 ordered for S$182.50, passed and received | 15 | S$500.00 |
| Eight approval attempts completed | 16 | S$682.50 |

Eight threads each create a separate test client. A barrier releases them to submit the same `approvePayable(4)` request. Each response must identify a distinct mined transaction from the buyer to Settlement. The successful HTTP 200 response must match the sole new approval event. Each HTTP 400 must match a receipt with status 0 and zero logs.

The script sums amounts decoded from approval events and compares them with on-chain orders, API records and the SQL aggregate. It checks that the other three batches stay unchanged, FT-004 gains exactly one history entry, and two pages reconstruct the complete list. SQL must contain four batches, sixteen business events and one cursor matching the latest block hash and height.

## Optional Linux CI check

Use an already running disposable PostgreSQL cluster with an empty `postgres` database. Run the following command as the local database user, substituting its temporary socket directory.

```sh
python docs/concurrent_orders/run.py --pg-socket /tmp/foodtrace-ci
```

The directory must be a dedicated subdirectory of `/tmp`, `/var/tmp`, `RUNNER_TEMP` or `TMPDIR` with a local `.s.PGSQL.5432` socket. Use passwordless local authentication. The script ignores inherited connection settings and password files. It uses the [PostgreSQL engine factory](../backend.md) while keeping the chain on PyEVM. A fresh connection and projection check persisted records before and after synchronisation. CI manages database creation and cleanup.

## Scope

Flask serialises demo writes using one process-local lock. Settlement rejects further approvals after the first committed approval. This checks duplicate handling and accounting consistency for a single process. It does not measure throughput, network latency, multi-worker coordination or public-chain transaction ordering.
