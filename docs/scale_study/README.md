# How batch history changes read cost

When a reviewer needs only FT-001, the single-batch endpoint avoids loading unrelated histories. On a fresh local instance, increasing the book from 4 to 64 batches grew the uncompressed list body from 4,315 to 69,059 bytes. Its median response time went from 2.33 to 4.47 ms. The FT-001 response stayed at 1,504 bytes throughout. Its median ranged from 2.01 to 2.21 ms.

## Observations

Each row covers **100 timed GETs per endpoint** after warming both endpoints. Times are milliseconds. Body sizes refer to JSON bytes before compression and exclude HTTP headers. Every response in each cell had the reported size.

| Batches | Business events | Chain head | List median | List p95 | List bytes | FT-001 median | FT-001 p95 | FT-001 bytes |
|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| 4 | 12 | 18 | 2.33 | 3.36 | 4,315 | 2.21 | 3.60 | 1,504 |
| 24 | 72 | 78 | 2.83 | 3.81 | 25,860 | 2.01 | 2.99 | 1,504 |
| 64 | 192 | 198 | 4.47 | 5.65 | 69,059 | 2.09 | 2.98 | 1,504 |

Across the observed 16-fold increase in batch count, the list grew **16.00 times in bytes** and **1.92 times in median response time**, using the unrounded sample medians. At 64 batches the detail response used 97.8% fewer bytes than the complete list. They answer different questions. A single batch cannot substitute for the list when computing a book-wide total. At four batches the list even had a slightly lower p95 than the detail endpoint.

## Method

1. Create a fresh in-process demo chain with the two compiled contracts and an in-memory SQLite index. Start from the four standard fixtures and extend the same chain to 24, then 64 batches. Use the Flask demo route to submit real local EVM transactions. Every group of four repeats the same business mix with distinct order references. One approved, one failed, one passed but unreceived and one unordered batch yield five, three, three and one events respectively.
2. At each size let the index catch up. Compare each row to its on-chain snapshot and the intended fixture state. For each business event check its order, emitting contract, decoded batch ID, signer, success, block, timestamp, transaction uniqueness and gas. The approved totals were S$500, S$3,000 and S$8,000 across the three synthetic books. No funds moved.
3. Verify that `GET /api/foods/1` matches the FT-001 row in `GET /api/foods`. Keep that same five-event batch as the target at every size. Both endpoints use the same Flask test client. Issue ten untimed pairs after reference validation, then 100 measured pairs at a fixed chain head. Alternate which endpoint goes first, with 50 list-first and 50 detail-first pairs.
4. Start the high-resolution timer immediately before each test-client request and stop after reading its complete response body. This includes Flask routing, the chain checkpoint check, SQL reads and JSON serialisation. Outside the timer, verify HTTP 200, uncompressed JSON and byte-for-byte equality with that stage’s validated reference. The script also checks an unchanged block number and hash at each stage and an identical FT-001 body across stages. **All 600 timed responses passed.**
5. Compute the median of 100 values as the mean of the 50th and 51st sorted samples. Use the 95th sorted observation for p95. Preserve the paired nanosecond values in `results.json` to make the summaries checkable.

## Interpretation and limits

The list includes complete histories for all rows. A practical next step is to paginate the overview, return only the fields required by each row, and retrieve event details when the user opens a batch. Keep approved totals independent of the visible page, for example with a separate SQL aggregate. Repeat the experiment on the revised endpoints before claiming any improvement.

The experiment used one sequential client and three ascending data sizes on one machine. It excludes initial indexing, setup writes, network transport, wallet confirmation, browser rendering and concurrency. The sizes ran in a fixed order. Cache effects, background build activity and scheduler noise may affect timing, especially p95. The figures do not determine production throughput, maximum capacity or an asymptotic complexity bound. This run is independent of the four-batch API-versus-direct-contract experiment in the technical report, which used a rotating set of IDs and a different comparator.

## Follow-up

The API now accepts a page limit and exclusive cursor. An [eight-page check](pages.md) compares records, event histories and totals with the full ledger. The original timing sample above covers the complete list and a single batch.

## Replay

Use the application’s Python environment with its pinned dependencies already installed. From the repository root run the following command.

```sh
python docs/scale_study/run.py
```

The script forces demo mode before importing Flask, checks the in-process provider and the SQLite engine, and makes no network requests. It uses only synthetic records and disposable test accounts. It writes `replay.json` alongside the original `results.json`. Both files contain package versions, source fingerprints, aggregate checks and timing pairs without machine identifiers, account addresses, transaction hashes or credentials. Compare counts and payload sizes first. Timing varies between runs.
