# Shallows notes

The ingest program lives in `work/shallows-ingest/`. It was run in a clean `ubuntu:24.04` image with Python 3.12.3 and Tesseract 5.3.4, with `--network none`. Nothing was downloaded while the tests or the folder ingest ran.

## What the tests check

`python -m pytest -v` inside image `lumera-shallows-ingest`: **22 passed**, and no warnings.

- Numbers: `19896,0` and `12,45` are decimal commas with no need for a dot somewhere else in the column. `19,896.50` is US and `19.896,50` is European. A bare `19,896` is refused. A column may contain both `19878.0` and `9937,5`, because each of those shapes is unambiguous on its own.
- ERP: an all-European semicolon file (`19896,0`, `9937,5`, dates `15/03/2026`) and a US comma file (`03/15/2026`, `03/21/2026`). Slash order comes only from a part above 12. If every slash date has both parts at most 12, or the two sides disagree, the file is refused. Exact duplicate rows are kept and marked `duplicate`.
- Prices: an EUR list, a `$` sheet that inherits EUR from the other sheet in the same workbook, a workbook that names both USD and CAD (refused), an uncached `=1+1` formula (refused), an empty price cell (refused), and a notes-only workbook (refused).
- Bills, from text: a balancing bill with a bare `$` becomes USD and the inference is written in `source_place`. Read type `X`, a glued garbage token, and a total that does not add up all refuse the bill. The source does not rewrite one token into another.
- A bill drawn in DejaVu, rotated 90 degrees, and read back with Tesseract, including the auto-rotate, deskew, contrast, and upscale pass.
- A PDF that already has a text layer, so Tesseract is not required for that file.
- Chat: a self-correction within half an hour becomes `superseded`, "two weeks of cover" versus "no cover" is kept for the dispute pass, and "tank at 84" stays unitless and `incomplete`. "No more heating" with "set to off" is the Sunday timer `off`, and a Saturday compressor timer is not that fact. An empty file and a `.txt` that is not a timestamped chat are refused.
- Folder behaviour: `.bin`, `.docx`, a corrupt JPEG, and a non-chat `.txt` each get a `fact=file` row with `status=refused` and no fact rows. An empty folder writes the header only. Running twice, and writing the same files in the other order, produces the same bytes. Renaming the file changes `source_file` and leaves the packing fact itself the same.
- The `data/` folder, when `DATA_DIR` points at it: 107 verified packing rows sum to `1521652.0` L, five duplicates sum to `59663.5` L, October `elec.total_usd` is `56238.89` verified, November is `54956` estimated with previous reads `6404360` and `1406759` verified, Halvorsen has 13 verified and 13 disputed prices, `END-202-T` is `22.60` from merged `D9:D10`, the "ignore the earlier list" sentence is disputed and the signed prices are still there, the scan has `WO-2611-01` and an RO reading of `2.5` m3/h, and the chat has a superseded 60% filler line and a disputed cover fact.

## How unknown or unreadable files are refused

Refusal is per file. The process still writes a row for every other file.

| Situation | `source_place` |
| --- | --- |
| Extension other than csv, xlsx, txt, pdf, or a common image | `unsupported extension …` |
| Bytes that are not an image, a workbook, or UTF-8 | `unreadable image`, `unreadable workbook`, or `unreadable file (…)` |
| CSV with no order, material, line, date, and quantity columns, or with no data rows | `missing required columns: …` or `no data rows` |
| Slash dates that never show a day above 12, or that claim both orders | `ambiguous or conflicting slash dates…` |
| A quantity like `19,896` with no decimal mark and no agreeing hint in the column | `ambiguous number …` |
| Workbook with no code, unit, and price header | `unknown layout` |
| Price cell is a formula string or empty with no merge | `uncached formula …` or `missing price …` |
| Two explicit currencies in one workbook, or `$` beside two different dollar codes | `contradictory currencies…` |
| Bill whose lines do not add up to the printed total within two cents | `bill arithmetic does not match` |
| Read-type cell that is not a high-confidence A, E, or R after the cell is cropped and read again | `unreadable read type` |
| Page whose four orientations are all weak, or too close to call | `unreadable page` or `ambiguous page orientation` |
| `.txt` that is empty or is not mostly `date, time - speaker` lines | `empty file` or `not a chat log` |
| Tesseract missing when a page has no text layer | `tesseract is not available` |

A refused file has `value` 0 and contributes no fact rows. A chat that parses but yields nothing is `read` with value 0.

## Offline run on `data/`

`python ingest.py /data /tmp/shallows-out.csv` in the same image, `--network none`. All six files were `read`.

| File | Shore | Ingest | Exact | Differed | Missed |
| --- | --- | --- | --- | --- | --- |
| `ERP_export_packing_Nov2026.csv` | 112 | 112 | 112 | 0 | 0 |
| `Halvorsen_price_list_2026.xlsx` | 86 | 53 | 53 | 0 | 33 |
| `IMG_4471.jpg` | 35 | 28 | 28 | 0 | 7 |
| `IMG_4502.jpg` | 35 | 28 | 28 | 0 | 7 |
| `scan_20261130_0912.pdf` | 47 | 31 | 19 | 4 | 24 |
| `shift-leads-group-chat.txt` | 81 | 27 | 10 | 5 | 66 |
| **Total** | **396** | **279** | **250** | **9** | **137** |

A Shore row is exact when an ingest row matches the fact, the numeric value, the unit, both period columns, the status, and the file. A row differs when the same file has that fact and the same period start or the same value, but another of those fields does not match. The other 137 Shore rows have no such partner. Ingest also has 20 rows Shore does not.

`IMG_4502.jpg` was **read**, not refused. After the page is rotated by word confidence, deskewed, converted to grayscale, contrast-stretched, and upscaled, both read types are `E` and the demand type is `R`. The night letter is the character Tesseract returned. There is no substitution of `l=` into `E`. The previous day and night registers match October's verified closings, so they are `verified`. The November total is `54956` USD, `estimated`, because the reads are estimates. `$` is recorded as USD in `source_place` because the file names no other currency. October's `$56,238.89` is `verified` the same way.

The seven Shore bill fields not emitted, on both bills, are supplier, customer, bill number, bill date, period length in days, and the two clock windows. Every register, rate, charge, and total that Shore stored was matched.

On the price workbook, all 13 signed prices and all 13 December prices match, including `END-202-T` at `22.60` from `D9:D10`. The December sheet is `disputed` and does not replace the signed sheet. Lead times match. MOQ units follow the price basis, so film is `kg` and counted items are `pc`. Because the sheet already has dot-decimal prices, `50,000` and `100,000` are read as thousands. A bare `19,896` in a file with no dot-decimal evidence is still skipped. The 33 Shore price rows with no twin are agreement metadata and descriptions.

## Limitations

Chat is a set of patterns, not a reading of the prose. 10 of the 81 Shore chat rows match on the strict key. The run does keep the correction (filler A at 60% `superseded`). The later “both fillers at 60%” line stays `unverified`: the maintenance report agrees on the words, and its period is the work-order span, so the one-day chat line is not promoted. A 100-minute changeover on 8 October stays `unverified` beside a 30-minute claim on a different day. An undated “normal is 14” stays `unverified` rather than matching an empty period. The cover disagreement stays `disputed` on both sides, the unitless tank reading stays `incomplete`, the missing gas bill stays open, the batch counts that disagree with the packing export stay `disputed`, and the idle-line claim that the export contradicts stays `disputed`. Most of the rest of the conversation is skipped because the sentence is not one of those patterns. A lone `$600,000` is the same ambiguous thousands shape as `19,896`, so that annual estimate is not stored.

Handwriting is kept only when the page OCR already produced a line that parses. On this scan the timer note did. A fainter note would be dropped, and the printed report would still be `read`.

Work-order columns are not split into asset, fault, and action. Shore's separate columns therefore do not match, even when the work-order id, the dates, and the status do. A stray glyph between the id and the date is ignored, so `WO-2611-05` is kept, and an open order has an empty `period_end`. The Sunday-timer note was read as `off` and marked `disputed`, with the date left empty.

A bare `$` becomes USD only when the file never names another dollar currency. A file that says CAD, or that names two currencies, is refused. An unseen bill printed only with `$` and meaning CAD would be wrong if it never says CAD.

If the cropped read-type cell is still not a high-confidence A, E, or R, the whole bill is refused. That did not happen on these two photographs. It will happen on a worse scan, and that is the intended failure.
