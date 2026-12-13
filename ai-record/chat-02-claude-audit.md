# Lumera Drinks take-home — read-only audit

**Tool / environment:** Claude (source label `claude`), read-only. The reply notes scratch output under `%TEMP%` only. It opens with a third-party usage-limit error, then the finished audit.

**Model:** Not named beyond this Claude session. The error text says to switch to Gemini or wait for the limit to reset.

**Scope:** Independent read-only review of Depths 1–4 in `work/` before the Come ashore files (`README.md`, `owner-note.md`, `hand-over/`, `your-ideas.md`) were written.

---

## Turn 1 — User

I'm working on the Lumera Drinks AI Engineer take-home in this repo and want a fresh, independent review before I write the final hand-over docs.

Project state:
- Depths 1 through 4 are complete inside `work/`.
- The final "Come ashore" files (`README.md`, `owner-note.md`, `hand-over/`, `your-ideas.md`) are NOT written yet, so don't flag them as missing.
- Strict rule: READ-ONLY audit. Do not edit, create, or delete any files. Running existing read-only check scripts or offline tests to verify things is fine.

Where to start (read in this order):
1. `01-your-brief.pdf` and `from-the-seat-before/fact-store-draft-spec.md` to get the exact requirements and baseline flaws.
2. `work/README.md` and inspect `data/` to see the 6 raw plant files.
3. Depth 1 (Shore): `work/shore-statuses.md`, `work/shore-spec-review.md`, `work/shore-facts.csv`, `work/shore-build-facts.py`, `work/shore-qa.py`.
4. Depth 2 (Shallows): `work/shallows-notes.md` and the full code in `work/shallows-ingest/` (`ingest.py`, `ingester/`, `tests/test_ingest.py`, `Dockerfile`, `requirements.txt`, `apt.txt`).
5. Depth 3 (Deep water): `work/deep-design.pdf`, `work/deep-build-design.py`, `work/deep-query-check.py`.
6. Depth 4 (Open sea): `work/open-memory.md`, `work/open-replay-log.csv`, `work/open-replay.py`.

What I want you to check closely:
1. Unseen-dataset traps in `work/shallows-ingest/ingester/`: any hardcoded filenames, supplier names, or data values outside `tests/`; any place the parser silently guesses instead of emitting `refused`; fragile regexes (negation, wrong context, OCR noise); edge cases in dates, decimals, currencies, merged Excel cells, or PDF/image OCR.
2. Logic bugs in `ingester/reconcile.py`: folder-order dependence, wrong status transitions (`verified` vs `disputed` vs `superseded` vs `estimated`), verified records getting overwritten, duplicate handling, or idempotency gaps.
3. Brief compliance: exact CLI (`python ingest.py INPUT_FOLDER OUTPUT.csv`), 10-column schema plus per-file `read`/`refused` summary rows, and fully offline Ubuntu 24.04 / Python 3.12 packaging.
4. Cross-depth consistency across `work/`: check whether fact counts, byte sizes, test scores, and claims actually match across Shore, Shallows, Deep, and Open (and verify `work/shore-qa.py` and `work/deep-query-check.py` really pass).

Report format:
Split findings into "Must-fix bugs" and "Minor nice-to-haves". Cite exact file paths and line numbers for every finding, and skip stylistic refactors unless they cause a real bug.

---

## Turn 1 — Assistant


I've finished the audit. Nothing in the repo was edited. The only files I wrote are scratch outputs in `%TEMP%` (`audit-out\`, `audit-shore\`, plus a few test temp folders). One thing I can't fully account for: `work/__pycache__/deep-build-design.cpython-315.pyc` shows a recent timestamp. I never ran or imported that script, so it was most likely your own earlier run.

### What I checked

| Check | Result |
|---|---|
| `work/shore-qa.py` | **50 passed, 0 failed**, 396 rows |
| `shore-build-facts.py` re-run on a temp copy | Byte-identical to `shore-facts.csv` |
| `pytest` inside `lumera-shallows-ingest`, `--network none`, current source mounted read-only | **16/16 passed** (Python 3.12.3, Tesseract 5.3.4) |
| Docker image vs repo source | Every file's SHA-256 matches, so the image is not stale |
| `ingest.py data/` (offline, fresh run) | 44,584 bytes, **byte-identical** to `%TEMP%\shallows-baseline.csv` |
| `deep-query-check.py` against the fresh output | **8/8** |
| Cross-depth numbers | All consistent: 396/279/252/7/137/20, 44,584 bytes, 16/16, 50/50, 8/8, every column total in the replay log, 52/9 scaling, raw bytes 1,646,129, token cost |

Every behaviour flagged "Confirmed" below was reproduced with a small inline test against your code.

### Must-fix bugs

**Brief compliance and reproducibility**
1. **Date format.** The brief says "Write dates as YYYYMMDD", but every output uses `YYYY-MM-DD` ([locale_parse.py#L82-L90](work/shallows-ingest/ingester/locale_parse.py)), and [shore-qa.py#L16](work/shore-qa.py) enforces the dashes. Either switch to `YYYYMMDD` or write the assumption down. Right now no doc mentions it.
2. **Deep checks fail on a clean checkout.** [deep-query-check.py#L25-L40](work/deep-query-check.py) and [deep-build-design.py#L57-L73](work/deep-build-design.py) only find the ingested CSV in `%TEMP%`. No `work/shallows-out.csv` is committed, so the command in `work/README.md` exits with "ingested CSV not found". [deep-build-design.py#L917](work/deep-build-design.py) also hard-fails unless the CSV is exactly 44,584 bytes.
3. **Image name mismatch.** [shallows-ingest/README.md#L28](work/shallows-ingest/README.md) builds `shallows-ingest`, but [open-replay.py#L27](work/open-replay.py) needs `lumera-shallows-ingest`.
4. **Untracked deliverables.** `git status` shows `work/deep-query-check.py`, `open-memory.md`, `open-replay-log.csv` and `open-replay.py` are untracked, and four other `work/` files are modified but not committed. If you hand in via git, Depth 4 is missing.

**Reconcile logic ([reconcile.py](work/shallows-ingest/ingester/reconcile.py))**

5. **No duplicate check across files.** ERP duplicate detection is per file only ([erp_csv.py#L77-L102](work/shallows-ingest/ingester/parsers/erp_csv.py)), and `reconcile()` ([L11-L18](work/shallows-ingest/ingester/reconcile.py)) has no step for it. Confirmed: the same export saved under two names gives 4 verified rows and a doubled sum. A re-photographed bill would likewise give two verified totals.
6. **An actual bill never supersedes an estimated one.** A corrected November bill would sit beside the estimated bill as a second total, with neither marked `superseded`.
7. **`_peer_disputes` ignores period** ([L87-L105](work/shallows-ingest/ingester/reconcile.py)). Confirmed: "60%" on 2 Nov plus "back at 100%" on 20 Nov makes both `disputed`. The same happens to cover statements about different products. It also overwrites a chat row that `_corroborate` already made `verified` because it agreed with the report. Your statuses.md rule says a claim that agrees with the record stays verified.
8. **`_night` ignores both period and value** ([L161-L177](work/shallows-ingest/ingester/reconcile.py)). Any night register above 0 on any bill disputes every night-activity claim. Cleaning itself uses energy, so "above 0" does not contradict "only clean".
9. **`_batches`** ([L125-L126](work/shallows-ingest/ingester/reconcile.py)) skips a claim when the named line has 0 ERP orders that day, even if the export covers that day.
10. **`_corroborate`** ([L71-L78](work/shallows-ingest/ingester/reconcile.py)) matches on fact and `period_start` only. It ignores unit and `period_end`, and an empty start matches any other empty start.

**Parser guesses on unseen data (should be `refused` or `incomplete`)**

11. **ERP units.** [erp_csv.py#L85-L87, L104](work/shallows-ingest/ingester/parsers/erp_csv.py): the unit ternary does nothing, and with no UoM column the parser assumes `L`. Confirmed: `1200 cases` is stored as verified `packing.batch_litres` with unit `cases`.
12. **Decimal hint taken from the number itself.** [locale_parse.py#L225](work/shallows-ingest/ingester/locale_parse.py), [price_xlsx.py#L137](work/shallows-ingest/ingester/parsers/price_xlsx.py), [report_pdf.py#L92](work/shallows-ingest/ingester/parsers/report_pdf.py) and [L148](work/shallows-ingest/ingester/parsers/report_pdf.py) all decide the decimal mark from the token being parsed. Confirmed: `$1.250` becomes `1.25`, and `368.659 kWh` is stored as 368.659. This defeats the ambiguity guard in `parse_number`.
13. **Unsigned price sheets come out verified.** [price_xlsx.py#L251-L252](work/shallows-ingest/ingester/parsers/price_xlsx.py) marks any sheet without the hard-coded "ignore the earlier list" wording as `verified` with contract authority. `_signed()` ([L85](work/shallows-ingest/ingester/parsers/price_xlsx.py)) is never called. Confirmed: a sheet titled "Not signed" was stored as verified.
14. **Validity period guessed from every date on the sheet.** `_periods` ([L153-L162](work/shallows-ingest/ingester/parsers/price_xlsx.py)) takes the earliest and latest dates anywhere. Confirmed: the signature date 15/03 became the start instead of 01/04.
15. **Demand read type ignored.** In the bill parser ([bill_image.py#L214-L215, L240, L253-L254](work/shallows-ingest/ingester/parsers/bill_image.py)), a demand read type `E` still gives a `verified` demand charge and total. Confirmed.
16. **Report regexes fire in the wrong context ([report_pdf.py](work/shallows-ingest/ingester/parsers/report_pdf.py)).** All confirmed:
    - [L83](work/shallows-ingest/ingester/parsers/report_pdf.py): the article "a" matches filler A, so "Filler B … after a jam" becomes `A and B at 70%`.
    - [L111-L126](work/shallows-ingest/ingester/parsers/report_pdf.py): any "from X C to Y" becomes the glycol setpoint, dated from the line above.
    - [L127](work/shallows-ingest/ingester/parsers/report_pdf.py): "a third chiller" becomes the 1/3 saving.
    - [L153-L162](work/shallows-ingest/ingester/parsers/report_pdf.py): a compressor timer "off" becomes the Sunday hot-water timer.
    - [L24](work/shallows-ingest/ingester/parsers/report_pdf.py): a Unicode minus or en-dash is dropped, so `−1.0 °C` is stored as `1.0`.
    - [L139-L152](work/shallows-ingest/ingester/parsers/report_pdf.py): the cited kWh is `verified` without checking it against a bill. That breaks your own rule that the report "does not count for a number it only cites".
17. **Chat regexes fire in the wrong context ([chat_txt.py](work/shallows-ingest/ingester/parsers/chat_txt.py)).** All confirmed:
    - [L220/L228](work/shallows-ingest/ingester/parsers/chat_txt.py): `\bn't` can never match inside "isn't" or "wasn't", so "isn't heating on Sunday" becomes **heating**.
    - [L259](work/shallows-ingest/ingester/parsers/chat_txt.py): the verb "may" is read as May, and the month comes from list order rather than position in the message.
    - [L96](work/shallows-ingest/ingester/parsers/chat_txt.py): "95% of rated speed" becomes `energy.share_of_costs`.
    - [L85](work/shallows-ingest/ingester/parsers/chat_txt.py): a can price mentioning "next year" becomes `energy.annual_cost`.
    - [L118](work/shallows-ingest/ingester/parsers/chat_txt.py): "hot tank 84 degrees" becomes `cold_store.reading`.
    - [L138](work/shallows-ingest/ingester/parsers/chat_txt.py): "no coverage" becomes cover = none.
    - [L75](work/shallows-ingest/ingester/parsers/chat_txt.py): an operator-precedence bug turns "Added 2 pallets…" into a **verified** staffing fact.
    - [L164](work/shallows-ingest/ingester/parsers/chat_txt.py): "was not idle" is stored as idle.
    - [L165](work/shallows-ingest/ingester/parsers/chat_txt.py): the first "line X" in the message is used. Nell's "Line B on PET only… Line A mostly idle" is checked as **line B**. It comes out `disputed`, but for the wrong reason.
18. **Incremental cost claim.** [open-memory.md#L80](work/open-memory.md) calls the incremental timing "the operating cost". But [open-replay.py#L393](work/open-replay.py) ingests the changed files on their own with no merge, so cross-file statuses are never applied. That run would not produce the same store.

### Minor nice-to-haves

- **Currency naming.** [bill_image.py#L265](work/shallows-ingest/ingester/parsers/bill_image.py) hard-codes `USD` for the previous balance. Keys like `*_usd` and `packaging.price_usd.*` ([price_xlsx.py#L274](work/shallows-ingest/ingester/parsers/price_xlsx.py)) can hold EUR values.
- **Merged unit cells.** A merged unit/basis column refuses the whole workbook, because [price_xlsx.py#L262](work/shallows-ingest/ingester/parsers/price_xlsx.py) doesn't use `_cell`.
- **Rows dropped silently while the file still reports `read`:**
  - codes that don't fit the code pattern ([price_xlsx.py#L259](work/shallows-ingest/ingester/parsers/price_xlsx.py));
  - MOQ or lead time written as text ([L284](work/shallows-ingest/ingester/parsers/price_xlsx.py), [L296](work/shallows-ingest/ingester/parsers/price_xlsx.py));
  - work orders that are neither Open nor Closed ([report_pdf.py#L19](work/shallows-ingest/ingester/parsers/report_pdf.py));
  - chat continuation lines;
  - subfolders ([pipeline.py#L66](work/shallows-ingest/ingester/pipeline.py)).
- **Routing.** `"wo-" in text` at [pipeline.py#L43](work/shallows-ingest/ingester/pipeline.py) also matches "two-rate". The catch-all `except Exception` at [L75](work/shallows-ingest/ingester/pipeline.py) hides code bugs as refusals.
- **Mixed date order in ERP files.** Date order is decided once per column ([erp_csv.py#L74](work/shallows-ingest/ingester/parsers/erp_csv.py)), so a subset of month/day rows with no day above 12 would be silently read as day/month.
- **Packaging.** `requirements.txt` is unpinned: `pymupdf>=1.24` resolved to 2.2 and pulled in onnxruntime and numpy. On Ubuntu 24.04, plain `pip install` without a venv hits the PEP 668 error; the README could say so.
- **Tests.** [test_ingest.py#L557](work/shallows-ingest/tests/test_ingest.py) passes silently if `IMG_4502.jpg` is refused. There are no synthetic tests for `_night`, `_idle`, `_batches`, `_link_meters` or the cross-file cases.
- **Replay script.**
  - [open-replay.py#L328](work/open-replay.py) overwrites `open-memory.md`, so any hand edits are lost if you re-run it.
  - Dead code at [L345](work/open-replay.py) and [L431-L432](work/open-replay.py).
  - The 30-day and monthly compaction rules in `open-memory.md` are not implemented or measured.
  - The token count covers chat only, not OCR text.
- **Hard-coded PDF numbers.** [deep-build-design.py#L639, L649](work/deep-build-design.py) hard-code "16/16" and "12/27" instead of measuring them. They are correct today.

The quickest wins before the hand-over docs are items 1–4. Items 5–17 are what the unseen dataset is most likely to hit.
