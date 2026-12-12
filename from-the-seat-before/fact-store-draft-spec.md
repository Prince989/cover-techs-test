# Fact store for the assistant · draft spec v0.3

Written by the industrial product engineer and the energy systems engineer. Draft for the AI engineer to build.

## Why

The assistant must answer questions such as "what did we pay for electricity in October?" or "how many litres
did line B pack last week?" without anyone opening the files again. Today the answers live in photos, scans,
spreadsheets and the group chat. The fact store keeps one clean answer for each question.

## What a fact is

One row in a table:

| Column | Meaning | Example |
|---|---|---|
| `key` | What the fact is about, in lower case with dots | `elec.bill.oct.total_usd` |
| `value` | A number or a short text | `56238.89` |
| `unit` | kWh, kW, L, USD, %, °C, h | `USD` |
| `date` | The date the file came in | `2026-11-05` |
| `source` | File name | `IMG_4471.jpg` |

## How facts get in

1. A person drops files into the shared folder. The assistant reads every new file once.
2. For each file it finds the numbers that answer known questions (list of keys in the appendix, still to write).
3. Each number becomes a fact row.

## How the store is updated

- The store holds **one row per key**. This keeps it small and fast for the assistant to read.
- When a new fact arrives for a key that already exists, the new value **replaces** the old one, because newer
  information is better. The `date` and `source` change to the new file.
- If a file does not give a value for a key, the store **keeps the last known value**, so the assistant can
  always answer.
- Facts are never deleted by hand. Only a newer value removes an older one.

## How the assistant uses it

- When someone asks a question, the assistant finds the key and reads the value, unit and source.
- It always gives the source, so people can check.
- If no key matches, it says "I do not have this yet".

## Tests we want

- A bill photo gives the right total in USD.
- A second bill for the same month replaces the first one.
- The ERP export gives litres per product per week.
- Running the same file twice gives the same store.

## Still open

- Appendix with the list of keys.
- Which person to ask when a file is unclear.
- How long to keep old files.
