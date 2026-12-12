# Can eight pages reproduce the full ledger?

Yes. At 64 batches, the eight pages reproduced every item and its complete event history in descending ID order. Each page contributed S$1,000 in approved payables. Summing approved orders across all eight recovered the S$8,000 ledger total.

| Page | IDs | `nextBefore` | JSON bytes |
| ---: | ---: | ---: | ---: |
| 1 | 64–57 | 57 | 8,672 |
| 2 | 56–49 | 49 | 8,672 |
| 3 | 48–41 | 41 | 8,672 |
| 4 | 40–33 | 33 | 8,672 |
| 5 | 32–25 | 25 | 8,651 |
| 6 | 24–17 | 17 | 8,648 |
| 7 | 16–9 | 9 | 8,646 |
| 8 | 8–1 | null | 8,639 |

`GET /api/foods` returned 69,059 bytes. The first page used 8,672 bytes. Fetching all pages used 69,272 bytes, an extra 213 bytes for repeated JSON wrappers and cursors. Sizes exclude compression and HTTP headers.

The first request used `/api/foods?limit=8`. Each subsequent request added `&before=` followed by the previous page's smallest ID, supplied as an integer in `nextBefore`. Page eight returned null. A separate boundary request with `before=1` returned an empty list and a null cursor in 31 bytes.

On a second traversal, the script added approved batch FT-065 after page one. Continuing with `before=57` returned the remaining original batches exactly once. Starting again included FT-065 and yielded 65 distinct batches across nine pages, totalling S$8,500. This checks one higher-ID insertion. Updates to existing records during a traversal could still change totals.

## Replay

With the repository dependencies installed, run `python docs/scale_study/pages.py` from the project root. The script reuses [run.py](run.py) to grow the standard fixtures on local PyEVM and verify 192 business events. It uses in-memory SQLite and Flask's test client. It prints the observed sizes and totals without writing files. This is a response-size and correctness check. It measures neither latency nor concurrent load.
