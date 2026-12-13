"""Folder walk, document routing, and CSV writing."""

from __future__ import annotations

import csv
import hashlib
import json
import re
import sys
from pathlib import Path

from ingester.parsers.bill_image import looks_like_bill, parse_bill_file
from ingester.parsers.chat_txt import parse_chat
from ingester.parsers.erp_csv import parse_erp
from ingester.parsers.price_xlsx import parse_workbook
from ingester.reconcile import reconcile, sort_key, strip
from ingester.parsers.report_pdf import looks_like_report
from ingester.schema import Refuse, file_row

IMAGE = {".jpg", ".jpeg", ".png", ".tif", ".tiff", ".webp"}


def parse_file(path: Path) -> list[dict]:
    suffix = path.suffix.lower()
    if suffix == ".csv":
        return parse_erp(path)
    if suffix == ".xlsx":
        return parse_workbook(path)
    if suffix == ".txt":
        return parse_chat(path)
    if suffix == ".pdf":
        return _document(path)
    if suffix in IMAGE:
        return _document(path)
    raise Refuse(f"unsupported extension {suffix or '(none)'}")


def _document(path: Path) -> list[dict]:
    from ingester.ocr import ocr_path

    pages = ocr_path(str(path))
    text = "\n".join(page.text for page in pages)
    bill = looks_like_bill(text)
    report = looks_like_report(text)
    if bill and report:
        if "work order" in text.lower() or re.search(r"\bwo-", text, re.I):
            return _from_pages_report(pages, path)
        raise Refuse("ambiguous document type")
    if bill:
        from ingester.parsers.bill_image import parse_bill_pages

        return parse_bill_pages(pages, path.name)
    if report:
        return _from_pages_report(pages, path)
    raise Refuse("unrecognised layout")


def _from_pages_report(pages, path: Path) -> list[dict]:
    from ingester.parsers.report_pdf import parse_report_text

    text = "\n".join(page.text for page in pages)
    return parse_report_text(text, path.name)


def _files(folder: Path) -> list[Path]:
    return sorted((item for item in folder.iterdir() if item.is_file()), key=lambda item: item.name)


def _parse_one(path: Path) -> tuple[list[dict], dict]:
    try:
        rows = parse_file(path)
    except Refuse as exc:
        return [], file_row(path.name, 0, "refused", exc.reason)
    except Exception as exc:  # a corrupt container should refuse, not crash the folder
        return [], file_row(path.name, 0, "refused", f"unreadable file ({type(exc).__name__})")
    for row in rows:
        row["source_file"] = path.name
    return rows, file_row(path.name, 0, "read", "parsed")


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    digest.update(path.read_bytes())
    return digest.hexdigest()


def _write(collected: list[dict], summaries: list[dict], output: Path) -> None:
    collected = reconcile(collected)
    counts: dict[str, int] = {}
    for row in collected:
        counts[row["source_file"]] = counts.get(row["source_file"], 0) + 1
    for summary in summaries:
        if summary["status"] == "read":
            summary["value"] = str(counts.get(summary["source_file"], 0))
            if summary["value"] == "0":
                summary["source_place"] = "parsed; no facts extracted"
    output.parent.mkdir(parents=True, exist_ok=True)
    ordered = sorted(collected + summaries, key=sort_key)
    header = [
        "fact", "value", "unit", "period_start", "period_end", "status",
        "source_file", "source_place", "stated_by", "stated_on",
    ]
    with output.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(
            handle,
            fieldnames=list(strip(ordered[0]).keys()) if ordered else header,
            lineterminator="\n",
        )
        writer.writeheader()
        for row in ordered:
            writer.writerow(strip(row))


def run(folder: Path, output: Path) -> int:
    if not folder.is_dir():
        print(f"not a folder: {folder}", file=sys.stderr)
        return 2
    collected: list[dict] = []
    summaries: list[dict] = []
    for path in _files(folder):
        rows, summary = _parse_one(path)
        collected.extend(rows)
        summaries.append(summary)
    _write(collected, summaries, output)
    return 0


def run_cached(folder: Path, output: Path, cache_dir: Path) -> int:
    """Parse only files whose bytes are not already cached, then reconcile the full set.

    The cache stores pre-reconcile rows keyed by SHA-256. A later call that adds
    one new file reuses the others and still runs reconcile across every file,
    so cross-file statuses match a full parse of the same folder.
    """
    if not folder.is_dir():
        print(f"not a folder: {folder}", file=sys.stderr)
        return 2
    cache_dir.mkdir(parents=True, exist_ok=True)
    collected: list[dict] = []
    summaries: list[dict] = []
    for path in _files(folder):
        slot = cache_dir / f"{_sha256(path)}.json"
        if slot.is_file():
            payload = json.loads(slot.read_text(encoding="utf-8"))
            rows = payload["rows"]
            summary = payload["summary"]
            for row in rows:
                row["source_file"] = path.name
            summary["source_file"] = path.name
        else:
            rows, summary = _parse_one(path)
            slot.write_text(
                json.dumps({"rows": rows, "summary": summary}, ensure_ascii=False),
                encoding="utf-8",
            )
        collected.extend(rows)
        summaries.append(summary)
    _write(collected, summaries, output)
    return 0


def main(argv: list[str] | None = None) -> int:
    args = list(sys.argv[1:] if argv is None else argv)
    if len(args) != 2:
        print("usage: python ingest.py INPUT_FOLDER OUTPUT.csv", file=sys.stderr)
        return 2
    return run(Path(args[0]), Path(args[1]))

