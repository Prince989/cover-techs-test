From `work/shallows-ingest/`, run `python ingest.py INPUT_FOLDER OUTPUT.csv`.

## Depth 1 (Shore)

- `shore-statuses.md` — the seven fact statuses and when each is used
- `shore-facts.csv` — the checked fact table for `data/`
- `shore-spec-review.md` — what the draft fact-store spec gets wrong
- `shore-build-facts.py` — regenerates the fact table
- `shore-qa.py` — checks the fact table

## Depth 2 (Shallows)

- `shallows-notes.md` — what the ingest tests cover, how files are refused, and the offline result on `data/`
- `shallows-ingest/` — the ingestion program

Inside `shallows-ingest/`, `ingest.py` is the command. The package is `ingester/` (`pipeline.py` walks the folder and writes the CSV; `locale_parse.py` reads dates and numbers; `parsers/` holds one module per document kind). `python -m pytest -v` runs the tests. `Dockerfile`, `requirements.txt`, and `apt.txt` are the Ubuntu 24.04 install.
