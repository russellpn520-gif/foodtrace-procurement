"""Read-only SGD reconciliation for one indexed FoodTrace / Settlement pair."""

from datetime import datetime, timezone
from itertools import zip_longest

from sqlalchemy import select
from web3 import Web3

from projection import batches, cursors, events


class ReconciliationError(RuntimeError):
    """Safe for the HTTP layer. A partial statement must never be returned."""


_STEPS = ("FoodRegistered", "OrderCreated", "FoodInspected", "ReceiptConfirmed", "PayableApproved")
_ROLES = ("producer", "buyer", "inspector", "buyer", "buyer")
_CATEGORIES = ("approved", "ready", "waiting", "blocked")
_DETAILS = {"id", "producer", "buyer", "inspector", "name", "origin", "productionDate", "note", "orderHash"}


def _require(condition):
    if not condition:
        raise ReconciliationError("Finance snapshot unavailable. Retry shortly.")


def _proof(projection, cursor):
    """Cache one canonical prefix per projection. Fetch only newly indexed blocks."""
    eth = projection.eth
    network, height, block_hash = cursor.network, cursor.height, cursor.blockHash
    _require(height >= projection.ledger.start and len(block_hash) == 66)
    anchor = (network, height, block_hash)
    cached = getattr(projection, "_finance_proof", None)
    if cached and cached[0] == anchor:
        # sync() already checked this SQL cursor against the RPC head.
        return cached

    first, logs = projection.ledger.start, []
    if cached:
        (old_network, old_height, old_hash), previous = cached
        if (network == old_network and old_height < height
                and Web3.to_hex(eth.get_block(old_height).hash) == old_hash):
            first = old_height + 1
            logs.extend(previous)

    for low in range(first, height + 1, 500):
        high = min(low + 499, height)
        for log in eth.get_logs({"address": projection.addresses, "fromBlock": low, "toBlock": high}):
            decoder = projection.handlers.get((log.address, bytes(log.topics[0])))
            if decoder is None:
                continue  # Administrative events are outside the batch ledger.
            _require(not log.get("removed", False) and low <= log.blockNumber <= high)
            decoded = decoder.process_log(log)
            logs.append((log.blockNumber, log.logIndex, Web3.to_hex(log.transactionHash),
                         decoded.event, decoded.args))
    _require(Web3.to_hex(eth.get_block(height).hash) == block_hash)
    logs.sort(key=lambda log: log[:2])
    return anchor, logs


def _batches(conn, network):
    rows = {}
    refs = set()
    query = select(batches).where(batches.c.network == network).order_by(batches.c.id)
    for b in conn.execute(query):
        d = b.details
        _require(isinstance(d, dict) and set(d) == _DETAILS)
        _require(type(d["id"]) is int and d["id"] == b.id == len(rows) + 1)
        _require(type(b.amountCents) is int and 0 <= b.amountCents <= 999_999_999_999)
        _require(type(d["productionDate"]) is int and d["productionDate"] > 0)
        _require(all(0 < len(d[k].encode("utf-8")) <= 96 for k in ("name", "origin")))
        _require(len(d["note"].encode("utf-8")) <= 192)
        _require(len({d["producer"], d["inspector"], d["buyer"]}) == 3)
        key = (d["producer"], d["buyer"], d["orderHash"])
        _require(key not in refs)
        refs.add(key)
        rows[b.id] = dict(d, status=b.status, approved=b.approved, amountCents=b.amountCents,
                          history=[], approvalCount=0)
    return rows


def _reconcile(conn, network, rows, logs):
    query = (select(events).where(events.c.network == network)
             .order_by(events.c.blockNumber, events.c.logIndex))
    last_time, last_position, registrations = 0, (-1, -1), 0
    for sql, proof in zip_longest(conn.execute(query).mappings(), logs):
        _require(sql is not None and proof is not None)
        block, index, tx_hash, event, args = proof
        _require((block, index) > last_position)
        _require((sql["blockNumber"], sql["logIndex"], sql["txHash"], sql["event"]) == proof[:4])
        _require(sql["batchId"] == args.id and sql["gasUsed"] > 0)
        _require(sql["timestamp"] >= last_time and
                 (block != last_position[0] or sql["timestamp"] == last_time))
        last_time, last_position = sql["timestamp"], (block, index)
        row = rows[args.id]
        step = len(row["history"])
        _require(step < len(_STEPS) and event == _STEPS[step])
        role = _ROLES[step]
        _require(sql["actor"] == args[role] == row[role])
        if event == "FoodRegistered":
            registrations += 1
            _require(args.id == registrations and row["productionDate"] <= sql["timestamp"])
            _require(args.buyer == row["buyer"] and args.inspector == row["inspector"])
            _require(Web3.to_hex(args.orderHash) == row["orderHash"])
        elif event == "FoodInspected":
            _require(row["note"] == args.note)
            row["_inspection"] = "Passed" if args.passed else "Failed"
        elif event in ("OrderCreated", "PayableApproved"):
            _require(0 < args.amountCents == row["amountCents"])
            if event == "PayableApproved":
                _require(args.producer == row["producer"])
                row["approvalCount"] += 1
        row["history"].append({k: v for k, v in sql.items() if k not in ("network", "batchId")})

    for row in rows.values():
        count = len(row["history"])
        _require(1 <= count <= 5 and (row["amountCents"] > 0) == (count >= 2))
        _require(count >= 3 or row["note"] == "")
        inspection = row.pop("_inspection", "Pending")
        _require(count < 4 or inspection == "Passed")
        _require(row["status"] == ("Received" if count >= 4 else inspection))
        _require(row["approvalCount"] == int(row["approved"]) == int(count == 5))
        row["category"] = ("approved" if count == 5 else "ready" if count == 4 else
                           "blocked" if row["status"] == "Failed" else "waiting")


def _totals(rows):
    categories = {key: {"count": 0, "amountCents": 0} for key in _CATEGORIES}
    for row in rows:
        bucket = categories[row["category"]]
        bucket["count"] += 1
        bucket["amountCents"] += row["amountCents"]
    amount = sum(bucket["amountCents"] for bucket in categories.values())
    for bucket in categories.values():
        bucket["amountCents"] = str(bucket["amountCents"])
    return {"count": len(rows), "amountCents": str(amount), **categories}


def statement(ledger, projection):
    """Call inside the app's existing lock. Never sign, submit or retry a write."""
    try:
        network = f"{ledger.chain_id}:{ledger.food.address}:{ledger.settlement.address}"
        _require(projection.ledger is ledger and projection.network == network)
        projection.sync()
        with projection.engine.connect() as conn:
            if conn.dialect.name == "postgresql":
                conn = conn.execution_options(isolation_level="REPEATABLE READ")
            with conn.begin():
                # sqlite3 legacy mode defers BEGIN on a SELECT.
                if conn.dialect.name == "sqlite" and not conn.connection.driver_connection.in_transaction:
                    conn.exec_driver_sql("BEGIN")
                cursor = conn.execute(select(cursors).where(cursors.c.network == network)).one()
                proof = _proof(projection, cursor)
                rows = _batches(conn, network)
                _reconcile(conn, network, rows, proof[1])
        projection._finance_proof = proof
        items = list(reversed(rows.values()))
        return dict(
            checkedAt=datetime.now(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z"),
            asOf=f"{network}:{cursor.height}:{cursor.blockHash}", currency="SGD",
            chainId=ledger.chain_id, mode=ledger.mode, foodAddress=ledger.food.address,
            settlementAddress=ledger.settlement.address, blockNumber=cursor.height,
            blockHash=cursor.blockHash, checkedEvents=len(proof[1]), totals=_totals(items), rows=items,
        )
    except Exception:
        # RPC and SQL exceptions may contain connection strings or raw transaction data.
        raise ReconciliationError("Finance snapshot unavailable. Retry shortly.") from None
