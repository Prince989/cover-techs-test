"""Read a folder of plant documents into one fact table.

    python ingest.py INPUT_FOLDER OUTPUT.csv
"""

from ingester.pipeline import main

if __name__ == "__main__":
    raise SystemExit(main())
