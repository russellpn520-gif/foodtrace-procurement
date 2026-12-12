"""Rebuildable SQL read model for a single pair of EVM contracts."""

from eth_utils import event_abi_to_log_topic
from sqlalchemy import (
    JSON, BigInteger, Boolean, Column, ForeignKeyConstraint, Integer, MetaData,
    String, Table, create_engine, delete, insert, select, update,
)
from sqlalchemy.engine import make_url
from sqlalchemy.pool import StaticPool
from web3 import Web3

from ledger import CALLS


schema = MetaData()
batches = Table(
    "ft_batches", schema,
    Column("network", String(128), primary_key=True),
    Column("id", BigInteger, primary_key=True),
    Column("status", String(16), nullable=False),
    Column("amountCents", BigInteger, nullable=False),
    Column("approved", Boolean, nullable=False),
    Column("details", JSON, nullable=False),
)
events = Table(
    "ft_events", schema,
    Column("network", String(128), primary_key=True),
    Column("txHash", String(66), primary_key=True),
    Column("logIndex", Integer, primary_key=True),
    Column("batchId", BigInteger, nullable=False, index=True),
    Column("event", String(32), nullable=False),
    Column("blockNumber", BigInteger, nullable=False),
    Column("timestamp", BigInteger, nullable=False),
    Column("actor", String(42), nullable=False),
    Column("gasUsed", BigInteger, nullable=False),
    ForeignKeyConstraint(["network", "batchId"], ["ft_batches.network", "ft_batches.id"]),
)
cursors = Table(
    "ft_cursors", schema,
    Column("network", String(128), primary_key=True),
    Column("height", BigInteger, nullable=False),
    Column("blockHash", String(66), nullable=False),
)


def engine_for(mode, url):
    if mode in ("demo", "anvil"):
        # A temporary index. The Anvil adapter rebuilds from local events after restart.
        return create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    parsed = make_url(url)
    if parsed.get_backend_name() not in ("postgres", "postgresql"):
        raise RuntimeError("Configure a persistent PostgreSQL DATABASE_URL for Sepolia.")
    return create_engine(parsed.set(drivername="postgresql+psycopg"), pool_pre_ping=True,
                         connect_args={"prepare_threshold": None, "connect_timeout": 10})


class Projection:
    def __init__(self, ledger, url):
        self.ledger = ledger
        self.eth = ledger.w3.eth
        self.network = f"{ledger.chain_id}:{ledger.food.address}:{ledger.settlement.address}"
        self.addresses = [ledger.food.address, ledger.settlement.address]
        self.engine = engine_for(ledger.mode, url)
        self.handlers = {}
        for contract_name, name, _ in CALLS.values():
            contract = getattr(ledger, contract_name)
            decoder = getattr(contract.events, name)()
            signature = bytes(event_abi_to_log_topic(decoder.abi))
            self.handlers[(contract.address, signature)] = decoder
        self.ready = False

    def _where(self, table):
        return table.c.network == self.network

    def _match(self, height, value):
        return Web3.to_hex(self.eth.get_block(height).hash) == value

    def sync(self):
        if not self.ready:
            self.ledger.verify()
            schema.create_all(self.engine)
            self.ready = True
        head = self.eth.block_number
        if head < self.ledger.start:
            raise RuntimeError("The deployment is beyond the RPC head.")
        with self.engine.begin() as conn:
            cursor = conn.execute(select(cursors).where(self._where(cursors))).first()
            if cursor and (cursor.height > head or not self._match(cursor.height, cursor.blockHash)):
                # The last processed block is no longer canonical. Rebuild only this pair.
                for table in (events, batches, cursors):
                    conn.execute(delete(table).where(self._where(table)))
                cursor = None
            if cursor and cursor.height == head:
                return
            first = self.ledger.start if not cursor else cursor.height + 1
            head_hash = Web3.to_hex(self.eth.get_block(head).hash)
            logs = []
            for low in range(first, head + 1, 500):
                logs.extend(self.eth.get_logs({
                    "address": self.addresses, "fromBlock": low, "toBlock": min(low + 499, head),
                }))
            self._apply(conn, logs, head)
            if not self._match(head, head_hash):
                raise RuntimeError("Head changed during indexing. Retry.")
            if cursor:
                conn.execute(update(cursors).where(self._where(cursors)).values(height=head, blockHash=head_hash))
            else:
                conn.execute(insert(cursors).values(network=self.network, height=head, blockHash=head_hash))

    def _apply(self, conn, raw_logs, head):
        changed = set()
        records = []
        for log in raw_logs:
            decoder = self.handlers.get((log.address, bytes(log.topics[0])))
            if decoder is None:
                continue  # role changes and binding are not batch events
            decoded = decoder.process_log(log)
            batch_id = decoded.args["id"]
            changed.add(batch_id)
            role = {"FoodRegistered": "producer", "FoodInspected": "inspector"}.get(decoded.event, "buyer")
            receipt = self.eth.get_transaction_receipt(log.transactionHash)
            if receipt.status != 1 or receipt.blockHash != log.blockHash:
                raise RuntimeError("Receipt does not match its indexed block.")
            records.append(dict(
                network=self.network, batchId=batch_id, event=decoded.event,
                blockNumber=log.blockNumber, logIndex=log.logIndex, actor=decoded.args[role],
                timestamp=self.eth.get_block(log.blockNumber).timestamp,
                txHash=Web3.to_hex(log.transactionHash), gasUsed=receipt.gasUsed,
            ))
        for batch_id in sorted(changed):
            snapshot = self.ledger.snapshot(batch_id, head)
            values = {k: snapshot.pop(k) for k in ("status", "amountCents", "approved")}
            values["details"] = snapshot
            found = conn.execute(update(batches).where(
                self._where(batches), batches.c.id == batch_id).values(**values))
            if not found.rowcount:
                conn.execute(insert(batches).values(network=self.network, id=batch_id, **values))
        if records:
            conn.execute(insert(events), records)

    def read(self, batch_id=None, *, limit=None, before=None):
        self.sync()
        query = select(batches).where(self._where(batches)).order_by(batches.c.id.desc())
        history = select(events).where(self._where(events)).order_by(events.c.blockNumber, events.c.logIndex)
        if batch_id is not None:
            query = query.where(batches.c.id == batch_id)
            history = history.where(events.c.batchId == batch_id)
        if before is not None:
            query = query.where(batches.c.id < before)
        if limit is not None:
            query = query.limit(limit)
        with self.engine.connect() as conn:
            items = {
                row.id: {**row.details, "amountCents": row.amountCents, "approved": row.approved,
                         "status": row.status, "history": []}
                for row in conn.execute(query)
            }
            if limit is not None:
                history = history.where(events.c.batchId.in_(items.keys()))
            for row in conn.execute(history).mappings():
                items[row["batchId"]]["history"].append({
                    k: v for k, v in row.items() if k not in ("batchId", "network", "logIndex")
                })
        return list(items.values())
