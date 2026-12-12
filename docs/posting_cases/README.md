# Can finance post this S$1,182.50 list?

An accounts clerk replaces an approved S$500 strawberry order with a S$500 peach order awaiting receipt. The list still totals S$1,182.50. The reviewer should hold it, restore FT-001 and remove FT-007.

The [New York City Comptroller’s 2024 food reserve audit, pp. 10–11](https://comptroller.nyc.gov/wp-content/uploads/documents/FN22-099A-Reissue.pdf#page=15) found gaps between item and delivery records even though estimated aggregate values were close. This classroom exercise uses invented orders. It does not reproduce the city’s transactions.

## Two checks on one snapshot

The [fixture](posting-cases.json) contains one complete `GET /api/foods` result in `items`. Its seven batches include the four demo examples, approved pear FT-005, approved mango FT-006 and unreceived peach FT-007. The three approved amounts are 50,000, 50,000 and 18,250 SGD cents for FT-001, FT-005 and FT-006.

- **Total check** compares proposed and approved cents.
- **Line check** requires exactly one row per approved batch in any order. It checks the producer, buyer and order hash together, then the batch ID, integer cents and approval transaction hash. An unapproved row has no approval hash. Batch IDs apply only within the recorded chain and contract pair at the frozen block in `scope`. Keep this example separate from live data.

Both methods accepted the two valid lists. Of eight invalid lists, the total check missed five. Substitution, a duplicate replacing an equal order, offsetting amount errors, swapped approval hashes and a changed producer all left the total unchanged. The line check flagged all eight. These ten deliberately selected cases measure rule behaviour. They provide no estimate of real error rates, savings or physical delivery.

## Reproduce

Run `python run.py` beside the JSON to check the archive using only Python’s standard library. Run `python run.py --repo PATH_TO_FOODTRACE` with the project dependencies to recreate the exercise in memory. Add `--write` only to replace the JSON. Fresh block and transaction hashes can vary. No external service, invoice, wallet or financial posting is involved.

## Browser checks

Run `node docs/posting_cases/test_match.cjs` from the repository root to compare the browser function with the recorded Python decisions. Run `python docs/posting_cases/browser.py` with Playwright installed to try all ten lists, the correction and reset in each view and viewport. The saved exercise makes no API request. Its records and outcomes are separate from the running application.
