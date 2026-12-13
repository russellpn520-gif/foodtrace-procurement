# Receiving FT-003 without approving it by accident

This is a historical comparison of prototypes. The released application uses Receiving (A) for every visit. The other two layouts have been retired.

A buyer checking **FT-003 Blueberry, S$765.00** must be able to cancel, confirm receipt and leave the approval for later. On revision `c6cab91be3fc3d77fe4fbb1dbb6d2a39659e0405`, the repeated opening gesture left the review open. Only separate, deliberate confirmations produced the two writes. The [selected measurements](receiving.json) keep that result separate from earlier design trials.

## What changed on a small screen

At 390 × 844 CSS pixels, a fresh four-batch demo showed both the inspected blueberries and the blocked lettuce within the first viewport in all three views. The table measures each element from the top of the document before scrolling. The earlier measurements came from a different build.

| View | Earlier FT-003 top | Tested FT-003 top | Check delivery top | FT-002 bottom |
| --- | ---: | ---: | ---: | ---: |
| A · Receiving | 702 | 301 | 376 | 581 |
| B · Activity | 666 | 530 | 605 | 810 |
| C · Passports | 874 | 327 | 484 | 751 |

The delivery control measured 44 CSS pixels high in each view. In Receiving the blueberry row moved up 401 pixels. These measurements describe where a control appeared. They do not measure time saved or task success by users.

## How the failure surfaced during development

- **One button changed function.** In an early 390-pixel layout the receipt button became an approval button in the same place. At the pre-tap check, 291 ms after the first gesture started, the target already said Approve. Tapping again added both `ReceiptConfirmed` and `PayableApproved` across the pair.
- **A dialog alone left an overlap.** In a subsequent layout, two taps at (294, 603) in view A, 293.1 ms apart, opened the review and confirmed receipt. A second pair at that point also approved the order.
- **The revised dialog moved and delayed confirmation.** At the opening point, four touch simulations across A, B and C at 390 pixels and A at 320 pixels left the history at three events. In separate runs, double-tapping the enabled receipt control added only the receipt. A second tab with stale data sent no write. These development measurements have their own source fingerprints in `earlierDevelopmentOnly`.

## What passed on the tested revision

The [consent test](consent.py) used a fresh Flask application, SQLite and PyEVM. Playwright controlled only the browser clock at 390 × 844. The EVM processed the submitted transactions.

1. The review displayed the batch and amount with **Cancel** focused. Enter or Escape dismissed the review without recording a decision.
2. At 291 ms a second tap at the opening point left the review visible and its action disabled. The implementation delays activation for 650 ms. The test checked that it was enabled at 651 ms.
3. A deliberate keyboard confirmation added one receipt. A second tab holding the previous state reported that the record had changed. Approval stayed pending.
4. Cancelling the approval review made no change. Deliberate approval succeeded once. The whole run sent exactly two writes, `confirmReceipt` followed by `approvePayable`.

The separate [browser journey](view_smoke.py) passed the same 49 checkpoints at each of 320 × 844, 390 × 844 and 1440 × 900. It exercised invalid IDs, view switching, inspection results and approval. A fresh read before submission can still race another transaction. The contracts enforce the final transition.

## Read-only layout and accessibility scan

A separate Playwright 1.66.0 scan allowed only local GET requests. The PyEVM chain stayed at block 18. Thirteen sampled application files had identical SHA-256 values before and after the scan.

At 1440 × 900, 768 × 1024 and 390 × 844, each of the three views loaded five pages. The saved example contributed two extra states per view and viewport. The **45 loads and 18 additional states** yielded 63 observations. No document overflow or uncaught page error was recorded.

axe-core 4.14.1 reported zero confirmed violations and **31 incomplete text-contrast observations across 10 states**. Overlapping elements or images can obscure the effective background. The JSON lists counts by state for manual review. A repeated element can occur in several observations. Automated checks cannot establish accessibility conformance. The exercise excluded physical devices, assistive technology and participant studies.

## Reproduce

Use the [browser setup instructions](README.md), keep Python assertions enabled and run from the repository root.

```sh
python docs/view_qa/consent.py
python docs/view_qa/view_smoke.py
```

To repeat the separate layout measurement, start a clean local demo with four batches. Use each viewport above in a fresh context per view. Select the view with `view=a`, `view=b` or `view=c`. Open Batches, Trace for FT-002, Operations for FT-003, Accounts and the saved example. On the example, check the replacement, restore the strawberries and expand the comparison. Wait for fonts and images before measuring. Use the tags in `release.readOnlyScan.tags` for the axe scan. The two Python commands exercise interactions separately.

For the position check, run this in the browser console on the unfiltered Batches page after rendering. Compare the four values with `positionsCssPx` in the JSON.

```js
{
const rect = selector => document.querySelector(selector).getBoundingClientRect()
const receive = rect('tr[data-id="3"] .next')
console.table({
  blueberryTop: Math.round(rect('tr[data-id="3"]').top + scrollY),
  lettuceBottom: Math.round(rect('tr[data-id="2"]').bottom + scrollY),
  receiveTop: Math.round(receive.top + scrollY),
  receiveHeight: Math.round(receive.height)
})
}
```

Check the extract with this Python snippet at the repository root. The digest uses UTF-8 bytes with LF line endings. The `sourceSha256` fields identify selected source files at the tested revision.

```python
from hashlib import sha256
import json
from pathlib import Path

raw = Path("docs/view_qa/receiving.json").read_bytes().replace(b"\r\n", b"\n")
assert sha256(raw).hexdigest() == "cc7ab18732dc5c15dacec08a3f2159128394497c848ca2e0dae3849fbe33d264"
release = json.loads(raw)["release"]
scan = release["readOnlyScan"]
assert scan["observations"] == 63 and sum(scan["incompleteContrastNodes"].values()) == 31
assert scan["positionsCssPx"]["a-390"]["blueberryTop"] == 301
assert [r["passed"] for r in release["separateJourneyRuns"]] == [49, 49, 49]
assert release["separateConsentRun"]["writes"] == ["confirmReceipt", "approvePayable"]
```
