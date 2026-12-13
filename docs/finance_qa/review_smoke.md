# Accounts browser check

Run `python docs/finance_qa/review_smoke.py` from the project root. Use a test environment with the application dependencies, Playwright and PyMuPDF, plus Playwright Chromium or Chrome selected with `QA_BROWSER_CHANNEL=chrome`. The check used Playwright 1.66.0 and PyMuPDF 1.28.2. The script does not download a browser or contact a hosted application.

Add `--views b --widths 320` for one case. Add `--output PATH` to save screenshots and PDFs in a fresh directory. A separate checkout can be selected with `--project PATH`.

The default matrix checks Receiving through the main URL (a) and two legacy links (b and c) at 320, 390 and 1440 CSS pixels. Each case uses a fresh browser context, a temporary loopback server and a disposable PyEVM ledger. The ledger is restored between cases. This is automated browser testing. Phone widths are simulated and no participant feedback is collected.

- Confirm FT-003 receipt and approval through the Operations dialogs. The Accounts tab shows S$765 moving from waiting to ready and the approved subtotal rising from S$500 to S$1,265. A synthetic window focus event triggers each refresh. The old posting list must then fail its block check.
- Check actual JSON downloads and the browser file chooser with a valid list, a one-cent mismatch, a substituted approval hash and malformed input. During comparison the Accounts tab may only fetch the snapshot with a body-free GET and no query parameters. A marker in the malformed file is checked against outgoing requests. Only the two expected buyer operations may write.
- Filter the screen to one batch. Verify that both export and the Chromium A4 PDF still include all four batches. Inspect the PDF text for both contract addresses, chain and block information, order references, amounts and the 14 transaction hashes, each unbroken and associated with the correct batch, actor and UTC time. This exercises browser print rendering without a physical printer.
- Check horizontal fit with evidence expanded. Alter one price in the temporary SQL projection. A 503 response must clear the old statement, comparison and print data. Restore the price and verify recovery through Retry.
