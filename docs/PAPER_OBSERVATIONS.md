# Compare two saved paper observations

Use this to answer one question. How did reported cash, non-marginable
buying power and BTC inventory change between two reads?

1. Keep two earlier **Accounts → Download Observation** JSON exports for
   the same paper account on a private local drive outside the app folder.
   Treat them as sensitive. Avoid linked files and synchronized folders.
2. Open **Compare Paper Observations.cmd** in the extracted Windows package.
   Enter the expected paper account UUID from a trusted record. Never enter
   an API key, secret or password.
3. Choose the earlier file, then the later one. Cancel either picker to exit.
   Review both UTC read windows, source label, open order counts and checks.
   A negative change means the closing value was lower. A missing amount on
   either side stays unknown. Close the result when finished.

Each file must be a plain portable JSON export up to 16 KiB. The viewer
checks schema and digests, account agreement, consistent source labels,
supported BTC/USD scope and strictly separate completed read windows.
It rechecks file identities and bytes before showing results. These checks
sample the files. Keep them unchanged. Reversed, overlapping or touching
windows require different exports. Check your clock for a future timestamp.

The viewer never requests a new read or writes a report. INJECTED_UNATTESTED
means simulated input. Even PAPER_HTTPS_READS is a label supplied by the
file. REVIEW_REQUIRED and any open orders need independent investigation.
Changes may include transfers, holds, fees or activity during either read.
No source, profit, spendable funds or coverage is verified here. The separate
retained activity review still needs the expected history head. No orders,
release approval or Governor changes follow from this screen.
