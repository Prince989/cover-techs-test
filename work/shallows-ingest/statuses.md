# Statuses

A fact describes one measurement. A file row describes whether that document could be read. The two lists are not interchangeable.

## Fact statuses

| Status | When it is used |
| --- | --- |
| verified | An authoritative record (meter, packing export, signed or non-override price list, printed report) and the arithmetic or the cross-check holds. A chat line with the same value and period is upgraded to verified. |
| estimated | A meter reading marked E, and every energy figure that depends on it: current reads, deltas, energy quantities, energy amounts, total kWh, total amount. A previous read stays estimated until it matches an earlier verified closing read for the same meter. A stated annual cost that the speaker marks as approximate is estimated. |
| unverified | A chat or handwritten claim that names a number and a unit, with no authoritative row to confirm or contradict it. |
| disputed | Peers disagree (cover, changeover, Sunday timer, filler speed), or a claim conflicts with a meter, the packing export, or a printed report. The authoritative row stays verified. An instruction to ignore an earlier price list is stored as disputed data and is not applied. |
| superseded | The same speaker corrects themselves within half an hour, or a report states that a setpoint was replaced on a given date. The replacement is a separate row. |
| duplicate | A later packing row is byte-for-byte the same record as an earlier row. It is excluded from sums. |
| incomplete | A number with no unit, a missing bill the speaker cannot find, or an explicit "not sure" after a quantity question. The value is the number or `unknown`. |

## File statuses

These appear only on the summary row `fact=file`.

| Status | When it is used |
| --- | --- |
| read | The file had a recognised layout. `value` is how many fact rows were emitted. A chat that parses but yields nothing is still read, with value 0. |
| refused | The layout, a required token, or the arithmetic would have required a guess. `value` is 0 and no fact rows are emitted for that file. `source_place` says why. |

Refusal is per file. One bad file does not stop the folder.
