"""Folder walk, document routing, and CSV writing."""

from __future__ import annotations

import csv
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
        if "work order" in text.lower() or "wo-" in text.lower():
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


def run(folder: Path, output: Path) -> int:
    if not folder.is_dir():
        print(f"not a folder: {folder}", file=sys.stderr)
        return 2
    files = sorted((item for item in folder.iterdir() if item.is_file()), key=lambda item: item.name)
    collected: list[dict] = []
    summaries: list[dict] = []
    for path in files:
        try:
            rows = parse_file(path)
        except Refuse as exc:
            summaries.append(file_row(path.name, 0, "refused", exc.reason))
            continue
        except Exception as exc:  # a corrupt container should refuse, not crash the folder
            summaries.append(file_row(path.name, 0, "refused", f"unreadable file ({type(exc).__name__})"))
            continue
        for row in rows:
            row["source_file"] = path.name
        collected.extend(rows)
        summaries.append(file_row(path.name, 0, "read", "parsed"))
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
    with output.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=list(strip(ordered[0]).keys()) if ordered else [
            "fact", "value", "unit", "period_start", "period_end", "status",
            "source_file", "source_place", "stated_by", "stated_on",
        ], lineterminator="\n")
        writer.writeheader()
        for row in ordered:
            writer.writerow(strip(row))
    return 0


def main(argv: list[str] | None = None) -> int:
    args = list(sys.argv[1:] if argv is None else argv)
    if len(args) != 2:
        print("usage: python ingest.py INPUT_FOLDER OUTPUT.csv", file=sys.stderr)
        return 2
    return run(Path(args[0]), Path(args[1]))

