"""Check cursor pages, approved totals and one intervening append on local PyEVM."""
import sys

sys.dont_write_bytecode = True
# The adjacent study sets demo mode before importing the app and checks both providers.
from run import client, eth, grow, ledger, verify

LIMIT = 8
URL = "/api/foods"


def read(path):
    response = client.get(path)
    assert response.status_code == 200 and response.mimetype == "application/json", path
    assert response.headers.get("Content-Encoding", "identity") == "identity"
    return response.get_json(), len(response.get_data())


def cents(items):
    return sum(row["amountCents"] for row in items if row["approved"])


def walk(reference, after_first=None):
    """Validate every cursor and every nested field against the original full list."""
    all_rows, sizes, totals = [], [], []
    before = None
    for offset in range(0, len(reference), LIMIT):
        path = f"{URL}?limit={LIMIT}"
        if before is not None:
            path += f"&before={before}"
        body, size = read(path)
        rows = body["items"]
        assert rows == reference[offset:offset + LIMIT], path
        all_rows.extend(rows)
        sizes.append(size)
        totals.append(cents(rows))
        before = body["nextBefore"]
        if len(all_rows) == len(reference):
            assert before is None, path
        else:
            assert type(before) is int and before == min(row["id"] for row in rows), path
        if offset == 0 and after_first:
            after_first()
    assert all_rows == reference and len({row["id"] for row in all_rows}) == len(reference)
    assert sum(totals) == cents(reference)
    return sizes, totals


def main():
    assert ledger.food.functions.foodCount().call() == 4
    templates = [ledger.snapshot(i, eth.block_number) for i in range(1, 5)]
    for i in range(5, 65):
        grow(i, templates[(i - 1) % 4])
    full, full_size = read(URL)
    rows = full["items"]
    assert verify(rows, 64, eth.block_number) == 800_000
    sizes, totals = walk(rows)
    assert len(sizes) == 8 and totals == [100_000] * 8
    empty, empty_size = read(f"{URL}?limit={LIMIT}&before=1")
    assert empty["items"] == [] and empty["nextBefore"] is None
    print("Full list bytes:", full_size)
    print("Page bytes:", sizes, "combined:", sum(sizes))
    print("Approved cents by page:", totals, "combined:", sum(totals))
    print("Empty continuation bytes:", empty_size)

    # Start another traversal. Insert a new approved batch after reading IDs 64..57.
    walk(rows, after_first=lambda: grow(65, templates[0]))
    current = read(URL)[0]["items"]
    assert current[0]["id"] == 65 and current[1:] == rows
    assert cents(current) == 850_000
    new_sizes, new_totals = walk(current)
    assert len(new_sizes) == 9 and new_totals[-1] == 50_000
    print("Append after page one: original 64 retained once each.")
    print("Fresh traversal: 65 unique rows, 9 pages, approved cents:", sum(new_totals))


if __name__ == "__main__":
    main()
