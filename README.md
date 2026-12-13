Stopped after completing all four depths, through Open sea.

## How to run it

From `work/shallows-ingest/`:

```bash
python ingest.py INPUT_FOLDER OUTPUT.csv
python -m pytest -v
```

`python` here is Python 3.12. The offline run on `data/` used image `lumera-shallows-ingest` with `--network none`.

That run: 22/22 pytest, 50/50 Shore QA, 8/8 query gate. Week 49 emitted 279 facts. The checked table has 396. 250 match exactly: 250/279 = 89.6% of what was emitted, and 250/396 = 63.1% of the checked table. The other emitted rows are 9 that differ and 20 with no partner in the checked table (8 from the scan, 12 from the chat). 250 + 9 + 20 = 279, and 250 + 9 + 137 = 396. The fact table is 44,545 bytes.

## What is in each place

- `work/` — Shore through Open sea. The first line of `work/README.md` is the ingest command above. Shore is `shore-facts.csv`, `shore-statuses.md`, and `shore-spec-review.md`. Shallows is `shallows-notes.md` and `shallows-ingest/`. Deep water is `deep-design.pdf`. Open sea is `open-memory.md` and `open-replay-log.csv`.
- `hand-over/README.md` — for the interaction designer. The first line is where we stopped, then what the assistant may say, what it must not say, and the test results.
- `owner-note.md` — a note to Dario in plain language, under 200 words.
- `ai-record/` — full AI chat logs (`chat-01-antigravity.md`, `chat-02-claude-audit.md`) and `how-i-used-ai.md`.
- `your-ideas.md` — the two unscored questions in the brief (what else to do for this plant, and how to improve this pack).
- `data/` — the six plant files, as received. `from-the-seat-before/` — the draft fact-store spec, as received.
