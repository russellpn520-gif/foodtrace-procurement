# FoodTrace backend and database verification

## Running the service

Use a fresh Python virtual environment at the repository root. The local integration run used Python 3.10.9. The Linux deployment manifest selects Python 3.12.10. The project includes the compiled EVM artifacts.

```sh
python -m pip install -r requirements.txt
python -m pip check
python -m pytest tests/test_api.py -q
python app.py
```

Open [the dashboard](http://127.0.0.1:5000/). In the default classroom mode, the service deploys both contracts, binds them and grants the three roles on an in-process PyEVM chain. Each write executes the Solidity bytecode. The Flask server signs transactions with disposable local accounts. Anyone with access to this demo can select a role. The chain and SQLite database reset together on process restart. Use fictional data only.

| Batch | Order reference | Produce | Price in SGD | State on startup |
| --- | --- | --- | ---: | --- |
| 1 | FT-001 | Strawberry | 500.00 | Received, approved payable |
| 2 | FT-002 | Lettuce | 320.00 | Failed inspection, blocked |
| 3 | FT-003 | Blueberry | 765.00 | Passed, awaiting receipt |
| 4 | FT-004 | Tomato | — | Registered, awaiting order |

The initial approved total is SGD 500.00. A listed price by itself creates no approved liability. Payment execution is outside this application.

## HTTP interface

| Request | Response |
| --- | --- |
| `GET /health` | Process liveness and mode. This endpoint does not probe the chain. |
| `GET /ready` | Synchronise the index and read one batch through SQL. Returns 200 even on a valid empty ledger, or 503 on an unavailable dependency. |
| `GET /api/config` | Mode, chain ID, contract addresses and any demo accounts and deployment receipts. In demo mode, `demoSession` identifies this temporary ledger. |
| `GET /api/finance` | A complete [SGD statement](finance_qa/README.md) at one block. Failed financial checks or an unavailable chain return 503 and no balances. Product names, origins and production dates come from SQL. |
| `GET /example/entries.json` | A saved seven-batch teaching example, independent of the running chain. |
| `GET /api/foods` | An `items` array, newest batch first, with ordered business events. |
| `GET /api/foods?limit=2` | Return up to two rows with full event histories. Continue with `?limit=2&before=3` if `nextBefore` is 3. Stop at null. |
| `GET /api/foods/1` | One batch with the confirmed amount in integer cents, approval flag and receipt history. Unknown IDs return 404. |
| `POST /api/demo/tx` | Local demo only. Accepts a named role, one of five actions and its positional arguments. Returns the batch ID and transaction hash on success. |

For a page, supply one integer limit from 1 to 100 and, optionally, a positive exclusive batch ID as the cursor. The database reads one extra row to detect the last page. The page query restricts history to the selected IDs. Newer registrations do not shift older pages. Separate requests can still see updates to existing batches or chain reorganisations. The classroom UI uses the full list to calculate totals for all batches.

The following JSON records the buyer's order on the fourth seeded batch in a direct, unconditional API exercise.

```json
{"role":"buyer","method":"createOrder","args":[4,18250]}
```

Send this once with the content type `application/json`. A rejected mined transaction returns HTTP 400 with its hash, block and gas cost. A malformed request returns 400 before execution. The server rejects payloads over 8 KiB with 413. Read failures return 503 without exposing provider credentials. Read the batch again after a network interruption before attempting another write.

### A second tab or a restarted demo

The same batch number can refer to another delivery after a demo restart. A buyer leaving an order open must check both the ledger and the batch again. The browser sends an extra `expected` object with its write. These values come from the ledger that the user reviewed.

```js
const expected = {
  demoSession: config.demoSession,
  lastEvent: batch.history.at(-1).txHash
}
```

For registration the last event is null. The server compares the instance marker and the selected batch’s latest event under the same lock used to submit the transaction. Another batch may change independently. An outdated form gets HTTP 409 and no transaction. Reload the batch, check its label and review its history before acting. A failed contract check instead has a mined transaction and returns 400 with a hash.

Direct test clients can omit the condition to exercise the contracts. Requests carrying the browser fetch metadata header `Sec-Fetch-Mode` must include it. The marker is public. This check helps a user avoid a stale submission. It does not authenticate the caller. The shared demo remains open to all, and the wallet path signs directly on the selected network.

Run `python docs/view_qa/conditional_write.py` to exercise the precondition against two independent deployments.

## Sepolia and cloud deployment

Follow the [contract instructions](../contracts/README.md) with a test wallet. The Render manifest starts in classroom mode. For a Sepolia service, set the following in the deployment environment. If deploying by Blueprint, change its `CHAIN_MODE` setting to `sepolia` as well. Keep credentials in the hosting platform's secret settings.

| Setting | Value |
| --- | --- |
| `CHAIN_MODE` | `sepolia` |
| `RPC_URL` | HTTPS Sepolia RPC endpoint that supports event log queries |
| `FOOD_ADDRESS` | Address of the deployed FoodTrace registry |
| `SETTLEMENT_ADDRESS` | Address of the bound Settlement contract |
| `DEPLOY_BLOCK` | Original FoodTrace deployment height in decimal |
| `DATABASE_URL` | PostgreSQL connection URL for a dedicated database, with TLS on remote connections |

The application database role needs permission to create the three tables on first use and read and write their rows. No wallet key belongs in the environment. In Sepolia mode there is no server signing route. The browser signs transactions and the backend only reads the contracts. The deployment command uses one worker with four threads so all index refreshes pass through the same lock.

```sh
gunicorn --bind 0.0.0.0:$PORT --workers 1 --threads 4 --timeout 120 app:app
```

Check `/api/config` for the intended mode and addresses. Load `/api/foods` to verify network, paired contract and database access. After a wallet transaction, compare its transaction hash with the matching history row. For a public testnet run, record the public URL and both creation receipts separately. The classroom deployment hashes refer only to the local chain.

## How the database is used

The Solidity contracts decide which actions are allowed. Flask serves lists and histories from SQL after reconciling them with the current chain. There is no endpoint that writes an approval directly to SQL.

| Table | Key | Purpose |
| --- | --- | --- |
| `ft_batches` | Network and batch ID | Latest status, amount in cents, approval flag and batch details |
| `ft_events` | Network, transaction hash and log index | Successful business events linked to the batch, including actor, timestamp, block and gas used |
| `ft_cursors` | Network | Last indexed block height and hash |

The network key combines chain ID and both deployment addresses. Each read checks the previous block hash, fetches new logs in windows of up to 500 blocks, verifies receipts and reads changed batches at a fixed block. The cursor, histories and snapshots commit in one SQL transaction. A changed checkpoint hash triggers a rebuild for the affected contract pair. An interruption rolls back the SQL transaction. A subsequent request can retry from the last committed checkpoint.

This design targets a small demonstration dataset. It indexes up to the latest observed block and can revise records after a reorganization. It does not wait for economic finality. Large deployments would need asynchronous indexing, a dashboard that uses the paging API and a finality policy. Public testnet data can be read by third parties, including prices and predictable order references.

## Verification record

The 14 API tests ran against locally executed bytecode. They cover successful and reverted transactions, event ordering and deduplication, role and request restrictions, a simulated chain reorganization, credential redaction and the absence of backend signing in Sepolia mode. The Sepolia configuration test uses an offline endpoint and makes no public network call.

A separate local integration run used Windows x64 PostgreSQL 17.12, SQLAlchemy 2.0.59 and psycopg 3.3.10 on 12 December 2026, Singapore time. An isolated PostgreSQL process listened only on loopback port 55419. The test kept the PyEVM chain and Flask routes and replaced the in-memory SQLite engine with the same PostgreSQL engine factory used in Sepolia mode. The process was stopped after verification.

| Checkpoint | Batches | Events | Cursors | Approved SGD |
| --- | ---: | ---: | ---: | ---: |
| Initial query | 4 | 12 | 1 | 500.00 |
| One rejected receipt, four accepted writes, one duplicate approval rejected | 4 | 16 | 1 | 682.50 |
| New database connection and projection | 4 | 16 | 1 | 682.50 |

To reproduce the PostgreSQL check, start an empty disposable PostgreSQL database, set `FT_TEST_DATABASE_URL` for that database and set `CHAIN_MODE=demo`. Run the following Python from the repository root. The database must be fresh because disposable local networks reuse deployment addresses.

```python
import os
from sqlalchemy import func, select
from app import app
from projection import Projection, engine_for, batches, events, cursors

db = os.environ["FT_TEST_DATABASE_URL"]
ledger = app.extensions["ledger"]
assert ledger.mode == "demo"
client = app.test_client()
p = app.extensions["projection"]

def use_postgres(view):
    view.engine.dispose()
    view.engine = engine_for("sepolia", db)

def check(view, n_events, cents):
    with view.engine.connect() as c:
        assert [c.scalar(select(func.count()).select_from(t))
                for t in (batches, events, cursors)] == [4, n_events, 1]
        total = select(func.sum(batches.c.amountCents)).where(batches.c.approved)
        assert c.scalar(total) == cents

def tx(role, method, args, expected=200):
    response = client.post("/api/demo/tx", json=dict(role=role, method=method, args=args))
    assert response.status_code == expected

use_postgres(p)
assert client.get("/api/foods").status_code == 200
check(p, 12, 50000)
tx("buyer", "confirmReceipt", [2], 400)
tx("buyer", "createOrder", [4, 18250])
tx("inspector", "inspectFood", [4, True, "Passed sample"])
tx("buyer", "confirmReceipt", [4])
tx("buyer", "approvePayable", [4])
tx("buyer", "approvePayable", [4], 400)
assert client.get("/api/foods/4").json["approved"]
check(p, 16, 68250)
p.engine.dispose()
reopened = Projection(ledger, "")
use_postgres(reopened)
assert reopened.read() == client.get("/api/foods").json["items"]
check(reopened, 16, 68250)
reopened.engine.dispose()
p.engine.dispose()
```
