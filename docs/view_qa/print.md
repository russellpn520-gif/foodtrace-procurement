# Can I print the record I reviewed?

Open FT-003 in Trace, then confirm delivery from another tab. The first tab still shows the old state. Printing it could send the accounts team the wrong evidence.

**Print batch record** now reads the ledger again. A matching record opens the print dialog. If anything on the batch changed, the page asks the user to reload and check it first. If the network is unavailable, it offers a retry. Checking or retrying sends no transaction.

In the classroom demo, the full list and the current session are read together. This catches a restarted demonstration even if the batch number and event hashes repeat. In wallet mode the app checks the individual batch. The read is a point-in-time check. It cannot prevent later activity. Browser shortcuts and the browser's own Print menu print the displayed page directly.

The [original study](print-results.json) compared three prototypes. The current script repeats all seven cases on the main route and two old bookmarks, each of which opens the same interface. The print button opens once for a valid record. The test interrupts a read, reconnects, checks a repeated click while the first read is still pending, then changes the session or adds a receipt. Both changes stop printing until the operator reloads. Six one-page PDFs show the correct status, and all three or four transaction hashes match the ledger in order.

## Reproduce the check

Install the [browser test dependencies](README.md) and PyMuPDF in a clean environment. Run from the repository root.

~~~sh
python -m pip install pymupdf==1.28.2
python docs/view_qa/print_snapshot.py --output print-check.json
~~~

The test uses synthetic orders on loopback Flask instances with in-memory PyEVM. It counts requests to the browser's print function and verifies that the current PDF contains the receipt. No physical printer is needed.

## Wallet confirmation

In a separate wallet check, the browser displays a waiting message while the transaction is pending. When the wallet returns a receipt or a rejection, the waiting message is dismissed. An unrelated newer notification stays visible. The [wallet regression](../wallet_qa/wallet_smoke.py) verifies the confirmed screen after each of five operations.
