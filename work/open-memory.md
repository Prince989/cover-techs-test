# Open sea — memory over the nine measured weeks

The assistant keeps the raw files, an append-only fact log, and a short list of open questions. It does not keep a second copy of a fact just because a new week arrived. The numbers below are from `python work/open-replay.py`, which ran `ingester.pipeline.run` inside `lumera-shallows-ingest` with `--network none`. No model was called.

## What it keeps

The raw archive keeps every file byte and its SHA-256. `IMG_4502.jpg` arrives in week 49 and stays. The incremental run reuses parsed rows for an unchanged hash, including scanned pages, then reconciles every file already in that week. The store matches the full run. Later weeks do not OCR an unchanged page again.

The fact log is append-only and uses the ten Shore columns. A correction does not delete the earlier line. Imre's 02/11/2026 09:14 message, filler A at 60%, stays `superseded` after the 09:16 correction that both fillers are at 60%.

A file the program cannot read is kept as a `file` row with status `refused`. In week 41 the chat slice is only 05/10 through 09/10. Every slash date has both parts at most 12, so ingest refuses the file instead of guessing the order. The refusal is the memory of that week.

## What it compacts

The active view is a reading of the log, not a new store. `END-202-T` stays 22.60 USD/1000 from the signed sheet. The December price 25.31 USD/1000 is kept beside it as `disputed` and does not replace the signed row. That pair appears in week 46, when `Halvorsen_price_list_2026.xlsx` arrives, and it is still the pair in week 49.

Duplicate packing rows stay in the log and drop out of the sum. From week 48, when the ERP file is present, five `duplicate` rows sum to 59,663.5 L and the verified packing total is 1,521,652.0 L.

Intermediate OCR bitmaps are not part of the store. `store_csv_bytes` is the fact CSV only. The JPEG and the PDF remain in the raw archive.

## What it forgets

It forgets the preprocessed page image once the fact rows are written. It does not forget a dispute, a refusal, or a superseded correction. Week 41's refused chat is not deleted when week 42 rereads the longer slice and the date order becomes known: the new run replaces that week's working store, and the old refusal remains in the replay log so we can see it.

The plant keeps one cumulative store, not nine. The replay measured nine stores so each week has a number. A year of operation would keep the latest store and the raw files.

One-off shift chatter leaves the active view 30 days after its period. The row stays in the append-only log. Sana's hot tank at 84 on 2026-10-06 is still an incomplete fact in the log in December, and it is no longer something the assistant brings up in the week's plan. Verified ERP packing rows older than the current month roll up to one litres total per line and material. The five November duplicate rows stay in the archive and stay out of that rollup. The monthly view is computed. It does not delete the batch rows.

## What it asks again

`ask_again` counts fact rows that are `disputed` or `incomplete`, plus any `refused` file row. `unverified` claims stay on the record and are not asked again every week. `superseded` lines are not asked again.

September gas is `incomplete` from the week Tomas says he cannot find the bill (week 43, message 20/10/2026). No gas bill arrives. The question stays open through week 49 and is routed to Tomas.

The RO daily blend volume is `incomplete` from week 47 (Imre on 17/11/2026: not sure yet). The 2.5 m3/h permeate rate is a different fact and is not multiplied into a daily litre total. Ask Imre again.

Glass cover is one unverified claim (two weeks, Nell on 14/10/2026) until Nell says glass has no cover target on 11/11/2026. From week 46 both values are `disputed`. Ask Nell. The Sunday timer is Imre's `off` from week 42: "set to off" wins, and "no more heating" is not heating. It stays one claim until week 47, when Sana reports the tank was heating on Sunday. From then both are `disputed`. Ask Imre. Ravi's 13/10 compressor line is not this fact.

Hot tank at 84, Sana on 06/10/2026, is `incomplete` with an empty unit. Ask Sana what the 84 was. Do not store it as °C.

## How the weeks were cut

ISO weeks 41 through 49, Monday 2026-10-05 through Sunday 2026-12-06. The chat is cumulative: a week includes every message dated on or before that Sunday. Dates in the slice use day/month/year because the full log contains 13/10/2026 and 13/11/2026. The program still decides the order itself, which is why week 41 is refused.

Other files join in the week of their arrival date. `IMG_4471.jpg` on 2026-11-05 (week 45, the bill date). `Halvorsen_price_list_2026.xlsx` on 2026-11-13 (week 46, the workbook created date). `scan_20261130_0912.pdf` on 2026-11-30 and `IMG_4502.jpg` on 2026-12-03 (week 49).

`ERP_export_packing_Nov2026.csv` has no received timestamp. Its posting dates run from 2026-11-02 to 2026-11-27. The replay places the file on Friday 2026-11-27, the last posting day and the end of week 48. That is an assumption about arrival, not a date written on the file.

## What the nine weeks did

W42: `shift-leads-group-chat.txt` goes from refused to read.
W42: `planning.cover_weeks` is now unverified 2 (shift-leads-group-chat.txt).
W42: `maintenance.hot_water.sunday_timer` is now unverified off (shift-leads-group-chat.txt).
W42: `maintenance.hot_water.reading` is now incomplete 84 (shift-leads-group-chat.txt).
W43: `production.night_activity` is now unverified clean only (shift-leads-group-chat.txt).
W43: `energy.gas.missing_bill` is now incomplete unknown (shift-leads-group-chat.txt).
W45: `IMG_4471.jpg` goes from absent to read.
W45: `production.night_activity` is now disputed clean only (shift-leads-group-chat.txt).
W45: `maintenance.filler.speed_state` is now superseded A at 60% (shift-leads-group-chat.txt), unverified A and B at 60% (shift-leads-group-chat.txt).
W46: `Halvorsen_price_list_2026.xlsx` goes from absent to read.
W46: `planning.cover_weeks` is now disputed 2 (shift-leads-group-chat.txt), disputed none (shift-leads-group-chat.txt).
W47: `maintenance.hot_water.sunday_timer` is now disputed heating (shift-leads-group-chat.txt), disputed off (shift-leads-group-chat.txt).
W47: `water.ro.daily_blend_volume` is now incomplete unknown (shift-leads-group-chat.txt).
W48: `ERP_export_packing_Nov2026.csv` goes from absent to read.
W48: verified packing sum is 1521652.0 L.
W49: `IMG_4502.jpg` goes from absent to read.
W49: `scan_20261130_0912.pdf` goes from absent to read.
W49: `maintenance.hot_water.sunday_timer` is now disputed heating (shift-leads-group-chat.txt), disputed off (scan_20261130_0912.pdf), disputed off (shift-leads-group-chat.txt).
W49: `maintenance.filler.speed_state` is now superseded A at 60% (shift-leads-group-chat.txt), unverified A and B at 60% (shift-leads-group-chat.txt), verified A and B at 60% (scan_20261130_0912.pdf).
W48, once the ERP file is in the folder: verified packing is 1,521,652.0 L. Kasia's 4 batches and Greta's 5 batches become disputed because the export has 2 and 4 rows those days. Nell's idle claim for that week becomes disputed. The October batch claims stay unverified.

Week 49 is the full pack: 279 fact rows and 6 file rows, the same folder ingest.py reads from `data/`.

## What a year would cost

Nine weeks were measured. A year is 52 weeks, so each measured total is multiplied by 52/9. That assumes later weeks arrive like the average of these nine, including the quiet chat weeks and the three OCR documents. It is not a second measurement.

Full-folder ingest, re-reading every file each week: 114.280 s over 9 weeks, 660.3 s over 52 weeks (11.0 min), 55.0 s per month.

Incremental ingest, skipping a file whose SHA-256 has not changed: 56.737 s over 9 weeks, 327.8 s over 52 weeks (5.5 min), 27.3 s per month. This is the operating cost. The full-folder number is what it costs if the hash skip is turned off.

Storage after 9 weeks: raw archive 1,646,129 bytes, fact CSV 44,545 bytes. At the same average growth, 52 weeks would hold about 9,510,967 raw bytes and 257,371 bytes of fact CSV. One archive, not a copy per week.

Tokens are counted from the chat, which is the text a proposal model would read. New chat lines over the 9 weeks are 4,944 UTF-8 bytes. At the assumed 4 bytes per token that is 1236 input tokens. Output was not measured, because no model ran. The dollar line assumes output tokens are 0.15 of input tokens.

Scaled to 52 weeks: 7141 input tokens and 1071 output tokens.

Small hosted model, assumed price $0.15 per 1M input tokens and $0.60 per 1M output tokens (GPT-4o mini list price of July 2024, used as the assumption): $0.0017 for the year, $0.0001 per month.

Local open model: $0 per token. No API price is added. Electricity and GPU time were not measured in this run. The measured cost of the local path is the incremental CPU time above.
