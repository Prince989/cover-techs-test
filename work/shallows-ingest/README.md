# Shallows ingest

Reads one folder of plant documents and writes one CSV. Nothing in this folder is fetched at runtime. Tesseract, its English data, and the Python packages are installed when the image is built.

`ingest.py` is the command. The library is the `ingester` package: `pipeline.py` walks the folder and writes the CSV, `locale_parse.py` reads dates and numbers, and `ingester/parsers/` has one module per document kind.

## Command

From this directory:

```bash
python ingest.py INPUT_FOLDER OUTPUT.csv
```

`python` is Python 3.12. The output has the ten Shore columns plus one summary row per file in the folder (`fact=file`, `status=read` or `refused`). Subfolders are not walked.

## Tests

```bash
python -m pytest -v
```

OCR tests run when `tesseract` is on `PATH`. The end-to-end test reads `DATA_DIR`, or a `data/` directory next to this project.

## Docker

```bash
docker build -t lumera-shallows-ingest .
docker run --rm --network none --entrypoint python -e DATA_DIR=/data -v /path/to/data:/data:ro lumera-shallows-ingest -m pytest -v
docker run --rm --network none -v /path/to/data:/data:ro -v /path/to/out:/out lumera-shallows-ingest /data /out/shallows-out.csv
```

`apt.txt` is the system package list. `requirements.txt` is the Python package list.
