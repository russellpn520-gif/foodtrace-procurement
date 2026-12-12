"""Compare two fresh demo instances without a network listener or browser."""
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
os.environ.update(CHAIN_MODE="demo", DATABASE_URL="", RPC_URL="")
from app import app, create_app


def check():
    # An old tab may see the same seed numbers in a freshly deployed demo.
    previous = app.test_client()
    current_app = create_app()
    current = current_app.test_client()
    get = lambda client, url: client.get(url).get_json()
    earlier = get(previous, "/api/config")["demoSession"]
    now = get(current, "/api/config")["demoSession"]
    assert earlier != now
    ledger = current_app.extensions["ledger"]
    before = ledger.w3.eth.block_number
    row = get(current, "/api/foods/4")
    latest = row["history"][-1]["txHash"]
    expected = {"demoSession": now, "lastEvent": latest}
    request = {"role": "buyer", "method": "createOrder", "args": [4, 4201]}

    def post(data):
        return current.post("/api/demo/tx", json=data, headers={"Sec-Fetch-Mode": "cors"})

    def denied(data, height):
        response = post(data)
        assert response.status_code == 409
        assert response.get_json()["stale"] is True
        assert "txHash" not in response.get_json()
        assert ledger.w3.eth.block_number == height

    denied(request, before)
    for stale in (None, {}, {"demoSession": earlier, "lastEvent": latest},
                  {"demoSession": now, "lastEvent": "old"}):
        denied(dict(request, expected=stale), before)
    assert get(current, "/api/foods/4") == row

    valid = dict(request, expected=expected)
    assert post(valid).status_code == 200
    assert ledger.w3.eth.block_number == before + 1
    denied(valid, before + 1)
    priced = get(current, "/api/foods/4")
    assert priced["amountCents"] == 4201 and len(priced["history"]) == 2
    assert get(previous, "/api/foods/4")["amountCents"] == 0
    print("PASS | Six stale or incomplete submissions stopped before mining. One current order recorded.")


if __name__ == "__main__":
    check()
