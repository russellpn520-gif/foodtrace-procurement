"""Standalone finance checks. Run with python docs/finance_qa/run.py."""

import json
import sys
import unittest
from datetime import datetime
from pathlib import Path
from unittest.mock import patch

from sqlalchemy import delete, insert, select, update
from web3 import Web3

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from finance import ReconciliationError, _totals, statement
from ledger import InvalidRequest, Ledger
from projection import Projection, batches, cursors, events


class Finance(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.ledger = Ledger({"CHAIN_MODE": "demo"})
        cls.chain = cls.ledger.w3.provider.ethereum_tester

    def setUp(self):
        checkpoint = self.chain.take_snapshot()
        self.addCleanup(self.chain.revert_to_snapshot, checkpoint)
        self.p = Projection(self.ledger, "")
        self.addCleanup(self.p.engine.dispose)

    def read(self):
        return statement(self.ledger, self.p)

    def test_seed_and_anchor(self):
        s = self.read()
        self.assertEqual(s["mode"], "demo")
        self.assertEqual(s["currency"], "SGD")
        self.assertEqual(s["chainId"], self.ledger.chain_id)
        self.assertEqual(s["checkedEvents"], 12)
        self.assertEqual(s["blockHash"], Web3.to_hex(self.ledger.w3.eth.get_block(s["blockNumber"]).hash))
        self.assertEqual(s["asOf"], f'{self.p.network}:{s["blockNumber"]}:{s["blockHash"]}')
        self.assertTrue(s["checkedAt"].endswith("Z"))
        datetime.fromisoformat(s["checkedAt"].replace("Z", "+00:00"))
        self.assertEqual(json.loads(json.dumps(s)), s)
        self.assertEqual(s["totals"], {
            "count": 4, "amountCents": "158500",
            "approved": {"count": 1, "amountCents": "50000"},
            "ready": {"count": 0, "amountCents": "0"},
            "waiting": {"count": 2, "amountCents": "76500"},
            "blocked": {"count": 1, "amountCents": "32000"},
        })
        self.assertEqual([(r["id"], r["category"], r["approvalCount"]) for r in s["rows"]],
                         [(4, "waiting", 0), (3, "waiting", 0), (2, "blocked", 0), (1, "approved", 1)])
        for row in s["rows"]:
            for e, role in zip(row["history"], ("producer", "buyer", "inspector", "buyer", "buyer")):
                self.assertEqual(e["actor"], row[role])
                self.assertEqual(self.p.eth.get_transaction_receipt(e["txHash"])["from"], row[role])

    def test_receipt_approval_and_rejected_second_attempt(self):
        self.ledger.submit("buyer", "confirmReceipt", [3])
        ready = self.read()
        self.assertEqual(ready["totals"]["ready"], {"count": 1, "amountCents": "76500"})
        self.assertEqual(ready["checkedEvents"], 13)
        self.ledger.submit("buyer", "approvePayable", [3])
        done = self.read()
        self.assertEqual(done["totals"]["approved"], {"count": 2, "amountCents": "126500"})
        self.assertEqual(done["checkedEvents"], 14)
        with self.assertRaises(InvalidRequest):
            self.ledger.submit("buyer", "approvePayable", [3])
        after = self.read()
        self.assertEqual(after["rows"], done["rows"])
        self.assertEqual(after["totals"], done["totals"])
        self.assertGreater(after["blockNumber"], done["blockNumber"])

    def test_ready_does_not_imply_current_permission(self):
        self.ledger.submit("buyer", "confirmReceipt", [3])
        buyer = self.ledger.accounts["buyer"]
        self.ledger._send(self.ledger.food.functions.setRole(buyer, 0), "admin")
        with self.assertRaises(InvalidRequest):
            self.ledger.submit("buyer", "approvePayable", [3])
        self.assertEqual(self.read()["rows"][1]["category"], "ready")

    def test_rollback_and_same_height_replacement(self):
        base = self.read()
        checkpoint = self.chain.take_snapshot()
        self.ledger.submit("buyer", "createOrder", [4, 100])
        first = self.read()
        self.assertEqual(first["rows"][0]["amountCents"], 100)
        self.chain.revert_to_snapshot(checkpoint)
        self.ledger.submit("buyer", "createOrder", [4, 200])
        other = self.read()
        self.assertEqual(first["blockNumber"], other["blockNumber"])
        self.assertNotEqual(first["blockHash"], other["blockHash"])
        self.assertEqual(other["rows"][0]["amountCents"], 200)
        self.chain.revert_to_snapshot(checkpoint)
        restored = self.read()
        self.assertEqual(restored["asOf"], base["asOf"])
        self.assertEqual(restored["rows"], base["rows"])

    def test_cache_and_incremental_ranges(self):
        self.p.sync()
        with patch.object(self.p.eth, "get_logs", wraps=self.p.eth.get_logs) as fetch:
            first = self.read()
            self.assertEqual(fetch.call_count, 1)
            self.assertEqual(first["asOf"], self.read()["asOf"])
            self.assertEqual(fetch.call_count, 1)
            self.ledger.submit("buyer", "createOrder", [4, 120])
            second = self.read()
            # One increment for Projection.sync and one independent log comparison.
            self.assertEqual(fetch.call_count, 3)
            for call in fetch.call_args_list[1:]:
                self.assertEqual(call.args[0]["fromBlock"], first["blockNumber"] + 1)
                self.assertEqual(call.args[0]["toBlock"], second["blockNumber"])

    def test_modified_cached_sql_is_never_returned(self):
        self.read()
        with self.p.engine.connect() as conn:
            detail = conn.scalar(select(batches.c.details).where(batches.c.id == 1))
        bad = [
            ("different positive amount", update(batches).where(batches.c.id == 1).values(amountCents=50001)),
            ("wrong status", update(batches).where(batches.c.id == 3).values(status="Received")),
            ("wrong inspection outcome", update(batches).where(batches.c.id == 2).values(status="Passed")),
            ("hidden approval", update(batches).where(batches.c.id == 1).values(approved=False)),
            ("approval without receipt", update(batches).where(batches.c.id == 3).values(approved=True)),
            ("wrong batch id", update(batches).where(batches.c.id == 1).values(details={**detail, "id": 7})),
            ("changed note", update(batches).where(batches.c.id == 1).values(details={**detail, "note": "Altered"})),
            ("changed buyer", update(batches).where(batches.c.id == 1).values(
                details={**detail, "buyer": self.ledger.accounts["admin"]})),
            ("missing registration", delete(events).where(events.c.batchId == 4)),
            ("missing approval", delete(events).where(events.c.event == "PayableApproved")),
            ("changed actor", update(events).where(events.c.event == "PayableApproved").values(actor=detail["producer"])),
            ("bad order", update(events).where(events.c.event == "ReceiptConfirmed").values(blockNumber=1)),
            ("fake hash", update(events).where(events.c.event == "PayableApproved").values(txHash="0x" + "01" * 32)),
            ("wrong event", update(events).where(events.c.event == "ReceiptConfirmed").values(event="PayableApproved")),
            ("invalid gas", update(events).where(events.c.event == "PayableApproved").values(gasUsed=0)),
        ]
        with self.p.engine.connect() as conn:
            event = dict(conn.execute(select(events).where(events.c.event == "PayableApproved")).mappings().one())
        bad.append(("duplicate approval", insert(events).values(**{**event, "logIndex": event["logIndex"] + 1})))
        for label, mutation in bad:
            with self.subTest(label=label):
                with self.p.engine.begin() as conn:
                    conn.execute(mutation)
                with self.assertRaises(ReconciliationError):
                    self.read()
                # Rebuild this temporary index from the unchanged local chain.
                with self.p.engine.begin() as conn:
                    for table in (events, batches, cursors):
                        conn.execute(delete(table))
                self.p.sync()

    def test_foreign_rows_are_excluded(self):
        first = self.read()
        with self.p.engine.begin() as conn:
            conn.execute(insert(cursors).values(network="other", height=999, blockHash="unused"))
            conn.execute(insert(batches).values(network="other", id=1, status="Received",
                                                 amountCents=900000, approved=True, details={}))
            ev = dict(conn.execute(select(events).limit(1)).mappings().one())
            conn.execute(insert(events).values(**{**ev, "network": "other", "batchId": 1}))
        self.assertEqual(self.read()["rows"], first["rows"])
        with patch.object(self.p, "network", "other"), self.assertRaises(ReconciliationError):
            self.read()

    def test_evidence_fetch_and_cursor_errors_are_redacted(self):
        self.p.sync()
        with patch.object(self.p.eth, "get_logs", side_effect=RuntimeError("private-placeholder")):
            with self.assertRaises(ReconciliationError) as caught:
                self.read()
            self.assertNotIn("private-placeholder", str(caught.exception))
        with patch.object(self.p.eth, "get_logs", return_value=[]), self.assertRaises(ReconciliationError):
            self.read()
        good = self.read()
        with self.p.engine.begin() as conn:
            conn.execute(update(cursors).values(blockHash="0x" + "00" * 32))
        with patch.object(self.p, "sync"), self.assertRaises(ReconciliationError):
            self.read()
        self.assertEqual(self.read()["asOf"], good["asOf"])

    def test_older_cached_prefix_replaced_by_a_longer_branch(self):
        point = self.chain.take_snapshot()
        self.ledger.submit("buyer", "createOrder", [4, 125])
        old = self.read()
        self.chain.revert_to_snapshot(point)
        self.ledger.submit("buyer", "createOrder", [4, 250])
        self.ledger.submit("inspector", "inspectFood", [4, False, "Failed"])
        self.p.sync()  # A normal page synchronized SQL before the finance read.
        newer = self.read()
        self.assertGreater(newer["blockNumber"], old["blockNumber"])
        self.assertEqual(newer["rows"][0]["amountCents"], 250)
        self.assertEqual(newer["rows"][0]["category"], "blocked")

    def test_empty_deployment(self):
        with patch.object(Ledger, "_seed", return_value=None):
            empty = Ledger({"CHAIN_MODE": "demo"})
        projection = Projection(empty, "")
        self.addCleanup(projection.engine.dispose)
        snapshot = statement(empty, projection)
        self.assertEqual(snapshot["rows"], [])
        self.assertEqual(snapshot["checkedEvents"], 0)
        self.assertEqual(snapshot["totals"]["amountCents"], "0")

    def test_exact_large_total(self):
        rows = [{"category": "approved", "amountCents": 999_999_999_999}] * 10001
        result = _totals(rows)
        exact = 999_999_999_999 * len(rows)
        self.assertGreater(exact, 2**53)
        self.assertEqual(result["amountCents"], str(exact))
        self.assertEqual(result["approved"]["amountCents"], str(exact))


if __name__ == "__main__":
    unittest.main(verbosity=2)
