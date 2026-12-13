# FoodTrace browser walkthrough

The [receiving study](receiving.md) shows the mobile layout and the actions recorded after a second tap. To test concurrent writes and restarted instances, run `python docs/view_qa/restart.py` with the same browser dependencies. The test opens two temporary in-memory chains and a loopback HTTP listener. It does not contact a public deployment.

[Recorded result](replay.json) shows **49 of 49 checkpoints passed at each viewport**. The same journey runs at 320 × 844 and 390 × 844 with emulated touch, then at 1440 × 900 with a mouse. These are repeated UI checks, separate from the pytest suite and the wallet integration test.

## Reproduce

In a clean Python environment, run from the repository root.

```sh
python -m pip install -r requirements.txt
python -m pip install playwright==1.66.0
python -m playwright install chromium
python docs/view_qa/view_smoke.py
```

To use an installed Chrome browser instead, skip the Chromium download and run the following in PowerShell.

```powershell
$env:QA_BROWSER_CHANNEL = "chrome"
python docs/view_qa/view_smoke.py
```

The script prints JSON on success and exits with a nonzero status on the first failure. It writes no screenshots or result files. Each width gets a fresh browser context, a local PyEVM chain and a SQLite index. Playwright routes page requests to the Flask test client. No running server, wallet, cloud instance or existing browser profile is needed.

## What the 49 checkpoints cover

| Checks | Expected outcome |
| --- | --- |
| 1–33 | On the main route and both legacy bookmarks, shared demo links open the approved and blocked examples. Filters preserve the global total and show the match count. Clearing filters restores all four batches. Missing, duplicate or invalid IDs keep the transaction form closed. |
| 34–37 | Selecting FT-004 updates the URL. The selected batch survives opening older bookmarks and reloading. |
| 38–43 | The inspector must choose a result and enter a nonblank note in the browser. A failed tomato inspection blocks approval. Attempting approval adds no event. |
| 44–49 | A new kiwi batch keeps its ID across bookmarked routes. A passing inspection leaves approval pending until receipt. One S$182.50 approval brings the total to S$682.50. No uncaught page error occurs. |

Each checkpoint also checks for horizontal page overflow. The results describe browser behaviour on synthetic examples. They do not establish usability on physical phones, extension signing or performance on a public network.

## Confirming the right action

Run `python docs/view_qa/consent.py` in the same environment. This additional test uses a controlled browser clock to repeat the opening gesture at 291 ms, then verifies that the confirmation becomes available after 650 ms. It checks cancellation, a stale record and separate receipt and approval decisions. The EVM and Flask service run locally.

In an earlier mobile design the receipt button could turn into an approval under a second tap. A separate review now names the batch and amount, starts with Cancel focused and reads the verified record before submitting. The preflight check can still race another write. The contracts remain responsible for enforcing the state transition.
