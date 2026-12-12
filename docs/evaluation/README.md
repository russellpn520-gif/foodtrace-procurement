# Checks behind the FoodTrace demonstration

A missing receipt matters even when the totals match. In the [saved example](../posting_cases/README.md), substituting unreceived peaches for approved strawberries leaves S$1,182.50 unchanged. Matching the batch, order and approval evidence catches the substitution.

## Reading the evidence

[Selected results](findings.json) record a baseline at [c6cab91](https://github.com/russellpn520-gif/foodtrace-procurement/tree/c6cab91be3fc3d77fe4fbb1dbb6d2a39659e0405). The 16 local check groups passed, including a group of 39 pytest cases. The point-in-time public check covered 54 page, width and layout combinations and compared 14 static assets. This does not measure service availability. The complete test report accompanies the course submission.

| Question | Evidence | Result |
| --- | --- | --- |
| Could an incomplete order qualify for approval? | [Seven requests](../control_study/README.md) | Requiring a signed receipt as well as a positive inspection excluded all six ineligible test requests. |
| Will the accounts team notice an altered list? | [Ten proposals](../posting_cases/README.md) | Both valid lists passed. Entry checks rejected all eight altered lists. Comparing only the total missed five. |
| What happens on a second tap? | [Receiving checks](../view_qa/receiving.md) | Repeating the opening gesture left the review open. Receipt and approval needed separate confirmations. |
| Did a wallet sign the steps? | [Anvil receipts](../wallet_qa/sprint2/README.md) | Three local accounts signed five transactions. No payment was sent. |

In the baseline accessibility scan, axe-core found no confirmed violations across 63 states. We reviewed 31 inconclusive contrast results against screenshots. This check cannot certify conformance.

## Interpreting batch numbers and time

The [Mango history](b-steps.png) shows the direct classroom route for FT-005 at S$182.50. Registration starts in block 19 and approval ends in block 23. Trying two prohibited actions on the lettuce first uses two blocks. On that route, the five steps occupy blocks 21–25. Neither rejection creates a business event. The MetaMask exercise starts on an independent development chain with FT-001 Mango at S$500.00.

The [paired readings](timings.json) include individual measurements and the scale experiment. A local Flask test client queried one batch through the SQL projection or read the corresponding fields through two EVM calls. The baseline replay yielded medians of 2.10 and 14.58 ms. These are local observations, not internet response times. Earlier measurements in the same project used a separate run and are not a before-and-after comparison.

## Later checks

After adding stale-form checks, all 19 local groups passed. The original 16 groups ran alongside the conditional write test and two suites for [restart and recovery](../view_qa/restart.md). Chrome 158 and Chromium 160 produced identical outcomes on all twelve restart and concurrency cases and eight recovery checks. The linked results record the Chrome 158 run. The checks cover a local simulation of the shared demo. An old browser form can be refused before a block is produced. A request that reaches the contract can instead be mined and fail. Check for a transaction hash before retrying an interrupted write.
