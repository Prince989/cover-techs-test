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

Inside `shallows-ingest/`, `ingest.py` is the command. The package is `ingester/` (`pipeline.py` walks the folder and writes the CSV; `locale_parse.py` reads dates and numbers; `parsers/` holds one module per document kind). `python -m pytest -v` runs the tests. `Dockerfile`, `requirements.txt`, and `apt.txt` are the Ubuntu 24.04 install. The image name is `lumera-shallows-ingest`.

## Depth 3 (Deep water)

- `deep-design.pdf` — the assistant on one page: memory, where code decides and where a model decides, and the test for each stage
- `deep-build-design.py` — rebuilds that page from `shore-facts.csv` and the ingested CSV

From the repo root, run `python work/deep-build-design.py`. The eight plant queries are `python work/deep-query-check.py`.

## Depth 4 (Open sea)

- `open-memory.md` — what the assistant keeps, compacts, forgets, and asks again, and the measured year cost
- `open-replay-log.csv` — one row per ISO week from the replay
- `open-replay.py` — replays `data/` through the offline ingest container

From the repo root, run `python work/open-replay.py`.
