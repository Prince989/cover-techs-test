Stopped after completing all four depths, through Open sea.

For the interaction designer. Speak only from a stored fact, and say its status in the same breath as the number. Seven fact statuses, plus two file statuses.

## What it can say

- **verified.** State the value, the unit, the period, and the source. It may go into a total. November packing is 1,521,652.0 L from verified rows only. October electricity is 56,238.89 USD. The signed price for END-202-T is 22.60 USD/1000. Both fillers at 60% is verified on the maintenance report. Imre’s one-day chat line stays unverified, because that period is not the work-order span.
- **estimated.** State the number and say it is an estimate. November electricity is 54,956.00 USD, estimated. The earlier meter readings 6,404,360 and 1,406,759 stay verified.
- **unverified.** Name the person and say nothing else in the folder confirms it. Leave it out of official totals. “About 2% of costs” is Dario’s claim only.
- **disputed, peer against peer.** No meter, packing record, or signed contract decides. State both sides. Do not pick a winner. Glass cover is 2 weeks and none; ask Nell. The Sunday hot-water timer is off and heating; ask Imre. The same rule covers changeover time, QC sign-off, and the 5 October filler diagnosis.
- **disputed, against a record.** The verified record stays the working answer. Flag the conflicting claim beside it. Agreement LM-2026-04 stays the signed Halvorsen list; all 13 unsigned December prices are flagged, including END-202-T at 25.31 USD/1000 beside 22.60. Sana’s “nights only clean” is flagged beside verified October night energy, 68,851 kWh. Kasia’s 4 batches and Greta’s 5 are flagged beside the verified packing counts.
- **superseded.** Leave it out of the current answer. It may be mentioned as what was corrected. Imre at 09:14, filler A only, is replaced by both fillers at 09:16.
- **duplicate.** Do not report it as another batch. Five copies, 59,663.5 L, stay out of every sum.
- **incomplete.** Say the unit or the record is missing. Do not fill it from a neighbour value. The hot tank at 84 has no unit. The September gas bill is missing. The daily blend volume was never given.
- **read / refused.** These label the file, not a fact. `read` means the file was taken in, and the value is how many facts came out. `refused` means it was not understood: say that, give the reason, and add no facts from it.

## What it must not say yet

- A mix of units, or an estimate folded into a total that is not labelled as an estimate. October’s 56,238.89 USD and its 368,659 kWh are different measures. November’s 54,956.00 USD stays estimated beside October’s verified bill.
- That a refused file was understood. Say it was not read, and why. Invent nothing from it.
- A September gas figure. The bill is missing. Ask Tomas.
- A daily blend volume. Imre has not answered. The 2.5 m3/h rate is not a daily litre total.
- That 84 is a temperature, or any other unit. Ask Sana what the hot-tank reading was.
- That an unsigned December price is the active price. The signed list stays the working answer.
- That the pilot saved about one third of cooling. That claim is unverified. The September pilot report is not in the folder, so it is not a measured saving.
- A sentence written by a language model. Chat extraction and answer phrasing are not deployed. The program only matches a few sentence patterns, and it missed 66 of the 81 chat claims in the checked table.

## Test results

Offline, Ubuntu 24.04, Python 3.12, no network: 22/22 pytest, no warnings.

50/50 Shore QA on the checked fact table. 8/8 query gate on that table and on the ingested table.

Week 49, the full folder: 279 facts emitted and 6 file rows, all six files read. The checked table has 396 facts. The fact table is 44,545 bytes.

Of the 279 emitted: 250 match a checked row on value, unit, period, status, and file (250/279 = 89.6%). 9 match the same fact but differ in another field. The other 20 were emitted with no partner in the checked table: 8 from the scan and 12 from the chat. 250 + 9 + 20 = 279.

Of the 396 checked rows: those same 250 are exact (250/396 = 63.1%), the 9 differ, and 137 were not emitted. 250 + 9 + 137 = 396.

By file: packing 112/112 exact; supplier prices 53/53 exact (33 metadata/description rows missed); each electricity photo 28/28 exact (7 header/schedule rows missed each); the scan 19 exact, 4 differed, 8 only in the ingest, 24 checked rows missed; the chat 10 exact, 5 differed, 12 only in the ingest, 66 checked rows missed.
