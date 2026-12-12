"""Submit the same FT-004 approval from eight in-process Flask clients."""
import argparse
import os
import re
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from threading import Barrier

if not __debug__:
    raise SystemExit("Run without Python optimisation to enable all checks.")
sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
os.environ.update(CHAIN_MODE="demo", DATABASE_URL="", RPC_URL="", PYTHON_DOTENV_DISABLED="1")

from sqlalchemy import URL, func, select, text
from web3 import EthereumTesterProvider, Web3

from app import app
from projection import Projection, batches, cursors, engine_for, events

N = 8
PRICE = 18_250
ledger = app.extensions["ledger"]
view = app.extensions["projection"]
assert ledger.mode == "demo" and isinstance(ledger.w3.provider, EthereumTesterProvider)
assert str(view.engine.url) == "sqlite://"
eth = ledger.w3.eth


def local_socket(raw):
    """Only a temporary Linux directory containing the default PostgreSQL socket."""
    if sys.platform != "linux" or not raw.startswith("/"):
        raise argparse.ArgumentTypeError("Supply an absolute Linux socket directory.")
    directory = Path(raw).resolve()
    roots = [Path("/tmp"), Path("/var/tmp")]
    for key in ("RUNNER_TEMP", "TMPDIR"):
        value = os.environ.get(key, "")
        if value.startswith("/") and Path(value).resolve() != Path("/"):
            roots.append(Path(value).resolve())
    if not (re.fullmatch(r"/[A-Za-z0-9_./-]+", str(directory))
            and any(root in directory.parents for root in roots)):
        raise argparse.ArgumentTypeError("Use a dedicated directory below a temporary root.")
    socket = directory / ".s.PGSQL.5432"
    if socket.is_symlink() or not socket.is_socket():
        raise argparse.ArgumentTypeError("Expected a local .s.PGSQL.5432 Unix socket.")
    return str(directory)


def use_postgres(projection, socket_dir, fresh):
    # Ignore inherited libpq routing, service and authentication settings.
    for key in tuple(os.environ):
        if key.startswith("PG"):
            del os.environ[key]
    os.environ["PGPASSFILE"] = "/dev/null"
    url = URL.create("postgresql", database="postgres", query={"host": socket_dir})
    projection.engine.dispose()
    projection.engine = engine_for("sepolia", url.render_as_string(hide_password=False))
    with projection.engine.connect() as db:
        assert db.scalar(text("SELECT inet_server_addr() IS NULL AND current_database()='postgres'"))
        if fresh:
            count = db.scalar(text("SELECT count(*) FROM pg_catalog.pg_tables "
                                   "WHERE schemaname NOT LIKE 'pg_%' "
                                   "AND schemaname <> 'information_schema'"))
            if count:
                raise RuntimeError("Use an empty, disposable database. No tables were changed.")


def post(client, role, method, args):
    response = client.post("/api/demo/tx", json=dict(role=role, method=method, args=args))
    return response.status_code, response.get_json()


def get(client, path="/api/foods"):
    response = client.get(path)
    assert response.status_code == 200, path
    return response.get_json()


def submit_together():
    gate = Barrier(N, timeout=30)

    def approve():
        with app.test_client() as client:
            gate.wait()
            return post(client, "buyer", "approvePayable", [4])

    with ThreadPoolExecutor(max_workers=N) as pool:
        jobs = [pool.submit(approve) for _ in range(N)]
        answers = [job.result() for job in jobs]
    assert sorted(code for code, _ in answers) == [200] + [400] * (N - 1)
    assert len({body["txHash"] for _, body in answers}) == N
    for code, body in answers:
        receipt = eth.get_transaction_receipt(body["txHash"])
        assert receipt["from"] == ledger.accounts["buyer"] and receipt.to == ledger.settlement.address
        if code == 200:
            assert body["id"] == 4 and receipt.status == 1 and len(receipt.logs) == 1
            winner = body["txHash"]
        else:
            assert receipt.status == 0 and not receipt.logs
            assert body["blockNumber"] == receipt.blockNumber and body["gasUsed"] == receipt.gasUsed
    return winner


def reconcile(projection, rows, expected_events, expected_cents):
    """Cross-check event amounts, current contract fields, API history and SQL."""
    assert [r["id"] for r in rows] == [4, 3, 2, 1]
    head = eth.get_block("latest")
    for row in rows:
        assert ledger.snapshot(row["id"], head.number) == {
            k: v for k, v in row.items() if k != "history"
        }
    history = [(r["id"], h["event"], h["txHash"]) for r in rows for h in r["history"]]
    assert len(history) == len(set(history)) == expected_events
    approvals = ledger.settlement.events.PayableApproved().get_logs(from_block=0, to_block=head.number)
    amounts = {}
    for log in approvals:
        a = log.args
        assert a.id not in amounts and a.buyer == ledger.accounts["buyer"]
        assert a.producer == ledger.accounts["producer"]
        assert (a.id, "PayableApproved", Web3.to_hex(log.transactionHash)) in history
        amounts[a.id] = a.amountCents
    assert amounts == {r["id"]: r["amountCents"] for r in rows if r["approved"]}
    assert sum(amounts.values()) == expected_cents
    with projection.engine.connect() as db:
        counts = [db.scalar(select(func.count()).select_from(t)) for t in (batches, events, cursors)]
        assert counts == [4, expected_events, 1]
        total = select(func.sum(batches.c.amountCents)).where(batches.c.approved)
        assert db.scalar(total) == expected_cents
        assert set(db.execute(select(events.c.batchId, events.c.event, events.c.txHash))) == set(history)
        cursor = db.execute(select(cursors)).one()
        assert cursor.network == projection.network and cursor.height == head.number
        assert cursor.blockHash == Web3.to_hex(head.hash)


def run(socket_dir):
    if socket_dir:
        use_postgres(view, socket_dir, fresh=True)
    client = app.test_client()
    reconcile(view, get(client)["items"], 12, 50_000)
    for role, method, args in [
        ("buyer", "createOrder", [4, PRICE]),
        ("inspector", "inspectFood", [4, True, "Passed sample"]),
        ("buyer", "confirmReceipt", [4]),
    ]:
        code, response = post(client, role, method, args)
        assert code == 200 and response["id"] == 4
    before = get(client)["items"]
    reconcile(view, before, 15, 50_000)
    assert before[0]["status"] == "Received" and not before[0]["approved"]
    assert before[0]["amountCents"] == PRICE
    winner = submit_together()
    after = get(client)["items"]
    reconcile(view, after, 16, 68_250)
    assert after[1:] == before[1:] and get(client, "/api/foods/4") == after[0]
    history = after[0]["history"]
    assert history[:-1] == before[0]["history"]
    assert history[-1]["event"] == "PayableApproved" and history[-1]["txHash"] == winner
    first = get(client, "/api/foods?limit=2")
    second = get(client, "/api/foods?limit=2&before=3")
    assert first["nextBefore"] == 3 and second["nextBefore"] is None
    assert first["items"] + second["items"] == after
    print("8 requests: 1 approved, 7 reverted without logs. FT-004 approved once.")
    print("4 batches, 16 events, 1 cursor. Approved total: S$500.00 -> S$682.50.")
    print("Contract, approval events, detail, both pages and", view.engine.dialect.name, "agree.")
    if socket_dir:
        view.engine.dispose()
        reopened = Projection(ledger, "")
        use_postgres(reopened, socket_dir, fresh=False)
        try:
            # Inspect persisted records before allowing the new projection to sync.
            reconcile(reopened, after, 16, 68_250)
            assert reopened.read() == after
            reconcile(reopened, after, 16, 68_250)
        finally:
            reopened.engine.dispose()
        print("PostgreSQL reconnect verified before and after sync.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--pg-socket", type=local_socket, help="Linux CI temporary socket directory")
    options = parser.parse_args()
    try:
        run(options.pg_socket)
    finally:
        view.engine.dispose()
