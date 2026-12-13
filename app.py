"""FoodTrace HTTP service. Run as one process per deployment."""

import os
import threading
from uuid import uuid4
from pathlib import Path
from urllib.parse import urlsplit

from dotenv import load_dotenv
from flask import Flask, abort, jsonify, render_template, request, send_file
from werkzeug.exceptions import HTTPException
from web3 import Web3

import finance
from ledger import InvalidRequest, Ledger
from projection import Projection


def create_app(overrides=None):
    load_dotenv(Path(__file__).with_name(".env"))
    service = Flask(__name__)
    service.config.from_mapping(
        CHAIN_MODE=os.getenv("CHAIN_MODE", "demo").strip().lower(),
        RPC_URL=os.getenv("RPC_URL", ""),
        FOOD_ADDRESS=os.getenv("FOOD_ADDRESS"),
        SETTLEMENT_ADDRESS=os.getenv("SETTLEMENT_ADDRESS"),
        DEPLOY_BLOCK=os.getenv("DEPLOY_BLOCK"),
        DATABASE_URL=os.getenv("DATABASE_URL", ""),
        ENABLE_SEPOLIA_SETUP=os.getenv("ENABLE_SEPOLIA_SETUP", "") == "1",
        MAX_CONTENT_LENGTH=8192,
    )
    service.config.update(overrides or {})
    ledger = Ledger(service.config)
    projection = Projection(ledger, service.config["DATABASE_URL"])
    service.extensions.update(ledger=ledger, projection=projection)
    # PyEVM is shared in demo mode. Also serialize overlapping SQL index refreshes.
    lock = threading.RLock()
    # A restarted demo can reissue both a batch number and a transaction hash.
    # A public instance marker separates those ledgers. It is not a credential.
    demo_session = uuid4().hex if ledger.mode == "demo" else None

    @service.get("/")
    @service.get("/manage")
    @service.get("/trace")
    @service.get("/review")
    def page():
        return render_template("index.html")

    # The public service has no deployment route. A developer may explicitly
    # enable the separate setup screen on a direct loopback connection.
    if service.config["ENABLE_SEPOLIA_SETUP"] and ledger.mode == "demo" and not os.getenv("RENDER"):
        @service.get("/deploy")
        def local_setup():
            if (request.remote_addr not in ("127.0.0.1", "::1")
                    or urlsplit(request.host_url).hostname not in ("127.0.0.1", "::1", "localhost")
                    or any(h in request.headers for h in ("Forwarded", "X-Forwarded-For", "X-Forwarded-Host"))):
                abort(404)
            return render_template("index.html", local_setup=True), 200, {
                "Cache-Control": "no-store", "Content-Security-Policy": "frame-ancestors 'none'"
            }

    @service.get("/example")
    def example():
        # A standalone exercise, with no connection to the running ledger.
        return render_template("example.html")

    @service.get("/example/entries.json")
    def example_entries():
        data = Path(__file__).parent / "docs" / "posting_cases" / "posting-cases.json"
        return send_file(data, mimetype="application/json", max_age=0)

    @service.get("/health")
    def health():
        # Liveness only. RPC and SQL readiness are checked on a batch read.
        return jsonify(status="ok", mode=ledger.mode)

    @service.get("/ready")
    def ready():
        # An empty deployment is valid. Exercise chain sync and SQL without a write.
        with lock:
            projection.read(1)
        return jsonify(status="ready", mode=ledger.mode)

    @service.get("/api/config")
    def public_config():
        config = ledger.public_config()
        if demo_session is not None:
            config["demoSession"] = demo_session
        return jsonify(config)

    @service.get("/api/finance")
    def finance_statement():
        # The verified journal and the SQL snapshot share one chain head.
        with lock:
            try:
                return jsonify(finance.statement(ledger, projection))
            except finance.ReconciliationError:
                return jsonify(error="Could not verify the ledger. Refresh to try again."), 503

    @service.get("/api/foods")
    def foods():
        # Preserve the complete classroom ledger unless a page was requested.
        if "limit" not in request.args and "before" not in request.args:
            with lock:
                result = {"items": projection.read()}
                if demo_session is not None:
                    result["demoSession"] = demo_session
                return jsonify(result)

        def number(key, maximum):
            values = request.args.getlist(key)
            if len(values) == 1:
                value = values[0]
                if (len(value) <= len(str(maximum)) and value.isascii()
                        and value.isdecimal() and 1 <= int(value) <= maximum):
                    return int(value)
            raise InvalidRequest(f"Supply one {key} between 1 and {maximum}.")

        limit = number("limit", 100)
        before = number("before", 2**53 - 1) if "before" in request.args else None
        with lock:
            rows = projection.read(limit=limit + 1, before=before)
        cursor = rows[limit - 1]["id"] if len(rows) > limit else None
        return jsonify(items=rows[:limit], nextBefore=cursor)

    @service.get("/api/foods/<int:batch_id>")
    def food(batch_id):
        with lock:
            rows = projection.read(batch_id) if 0 < batch_id <= 2**53 - 1 else []
        if not rows:
            return jsonify(error="Batch not found."), 404
        return jsonify(rows[0])

    if ledger.mode == "demo":
        def still_current(payload):
            expected = payload.get("expected")
            if not isinstance(expected, dict) or expected.get("demoSession") != demo_session:
                return False
            if payload.get("method") == "registerFood":
                return expected.get("lastEvent") is None
            args = payload.get("args")
            if not isinstance(args, list) or not args or type(args[0]) is not int:
                return False
            if not 0 < args[0] <= 2**53 - 1:
                return False
            rows = projection.read(args[0])
            if not rows or not rows[0]["history"]:
                return False
            return expected.get("lastEvent") == rows[0]["history"][-1]["txHash"]

        @service.post("/api/demo/tx")
        def demo_tx():
            payload = request.get_json(silent=True)
            if not isinstance(payload, dict):
                raise InvalidRequest("Send a JSON object containing role, method and args.")
            with lock:
                # Check and submit under the same lock. Direct contract exercises
                # may omit the precondition. The demo browser sends it on every write.
                if ("expected" in payload or request.headers.get("Sec-Fetch-Mode")) and not still_current(payload):
                    return jsonify(
                        stale=True,
                        error="The record changed. Reload the batch and check the details.",
                    ), 409
                # Commit on the EVM first. The next GET catches up from its receipt.
                return jsonify(ledger.submit(payload.get("role"), payload.get("method"), payload.get("args")))

    @service.errorhandler(InvalidRequest)
    def invalid(exc):
        result = {"error": str(exc)}
        if exc.receipt is not None:
            result.update(txHash=Web3.to_hex(exc.receipt.transactionHash),
                          blockNumber=exc.receipt.blockNumber, gasUsed=exc.receipt.gasUsed)
        return jsonify(result), 400

    @service.errorhandler(HTTPException)
    def http_error(exc):
        return jsonify(error=exc.name), exc.code

    @service.errorhandler(Exception)
    def unavailable(exc):
        # Providers can include credential-bearing URLs in their exceptions.
        service.logger.warning("Request failed (%s)", type(exc).__name__)
        return jsonify(error="Ledger or database unavailable. Retry shortly."), 503

    @service.after_request
    def headers(response):
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["Referrer-Policy"] = "no-referrer"
        if request.path.startswith("/api/") or request.path in ("/health", "/ready"):
            response.headers["Cache-Control"] = "no-store"
        return response

    return service


app = create_app()
if __name__ == "__main__":
    app.run(host="127.0.0.1", port=int(os.getenv("PORT", "5000")), debug=False)
