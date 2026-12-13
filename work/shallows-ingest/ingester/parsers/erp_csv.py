"""Packing exports. Headers are matched by role, not by one vendor's spelling."""

from __future__ import annotations

import csv
import re
from pathlib import Path

from ingester.locale_parse import column_hint, num_str, order_for_texts, parse_date, parse_number
from ingester.schema import Refuse, fact

ROLES = {
    "order": ("prod order", "production order", "order number", "order no", "order", "po"),
    "material": ("material", "sku", "product code", "item code"),
    "line": ("line", "packing line", "filler line"),
    "date": ("posting date", "pack date", "production date", "date"),
    "qty": ("qty", "quantity", "volume", "litres", "liters"),
    "uom": ("uom", "unit of measure", "unit"),
    "who": ("entered by", "operator", "user", "created by"),
}


def _norm(header: str) -> str:
    return re.sub(r"[^a-z0-9]+", " ", header.lower()).strip()


def _pick(headers: list[str]) -> dict[str, str]:
    norms = {_norm(header): header for header in headers}
    chosen: dict[str, str] = {}
    used: set[str] = set()
    for role, names in ROLES.items():
        for name in names:
            if name in norms and norms[name] not in used:
                chosen[role] = norms[name]
                used.add(norms[name])
                break
    missing = [role for role in ("order", "material", "line", "date", "qty", "uom") if role not in chosen]
    if missing:
        raise Refuse("missing required columns: " + ", ".join(missing))
    return chosen


def _sniff(sample: str) -> str:
    try:
        dialect = csv.Sniffer().sniff(sample, delimiters=";,\t|")
    except csv.Error as exc:
        raise Refuse("no delimiter found") from exc
    return dialect.delimiter


def parse_erp(path: Path) -> list[dict]:
    raw = path.read_bytes()
    if not raw.strip():
        raise Refuse("empty file")
    try:
        text = raw.decode("utf-8-sig")
    except UnicodeDecodeError as exc:
        raise Refuse("file is not utf-8 text") from exc
    lines = text.splitlines()
    if not lines or not lines[0].strip():
        raise Refuse("empty file")
    delimiter = _sniff("\n".join(lines[:20]))
    rows = list(csv.reader(lines, delimiter=delimiter))
    if len(rows) < 2:
        raise Refuse("no data rows")
    headers = rows[0]
    if len(set(headers)) != len(headers) or any(not cell.strip() for cell in headers):
        raise Refuse("corrupt header row")
    roles = _pick(headers)
    indexes = {role: headers.index(column) for role, column in roles.items()}
    body = rows[1:]
    if any(len(row) != len(headers) for row in body):
        raise Refuse("ragged rows")
    order = order_for_texts([row[indexes["date"]] for row in body])
    hint = column_hint([row[indexes["qty"]] for row in body])
    source = path.name
    seen: dict[tuple, int] = {}
    facts: list[dict] = []
    for offset, row in enumerate(body):
        line_no = offset + 2
        if not any(cell.strip() for cell in row):
            raise Refuse(f"empty data row {line_no}")
        posted = parse_date(row[indexes["date"]].strip(), order)
        qty = parse_number(row[indexes["qty"]].strip(), hint)
        unit_raw = row[indexes["uom"]].strip()
        if not unit_raw:
            raise Refuse(f"empty unit on row {line_no}")
        who = row[indexes["who"]].strip() if "who" in indexes else ""
        order_id = row[indexes["order"]].strip()
        material = row[indexes["material"]].strip()
        line = row[indexes["line"]].strip()
        if not order_id or not material or not line:
            raise Refuse(f"blank key field on row {line_no}")
        if unit_raw.lower() in {"l", "litre", "litres", "liter", "liters"}:
            name = f"packing.batch_litres.{line}.{material}.{order_id}"
            unit = "L"
        else:
            name = f"packing.batch_qty.{line}.{material}.{order_id}"
            unit = unit_raw
        key = tuple(cell.strip() for cell in row)
        if key in seen:
            status = "duplicate"
            place = f"row {line_no}; exact duplicate of row {seen[key]}"
        else:
            seen[key] = line_no
            status = "verified"
            place = f"row {line_no}"
        facts.append(fact(
            name, num_str(qty), unit,
            posted, posted, status, source, place, who, posted,
            authority="erp",
        ))
    if len({row[indexes["order"]].strip() for row in body}) != len(seen):
        # Same order id with two different bodies: not an exact duplicate.
        ids: dict[str, tuple] = {}
        for row in body:
            ident = row[indexes["order"]].strip()
            body_key = tuple(cell.strip() for cell in row)
            if ident in ids and ids[ident] != body_key:
                raise Refuse(f"order {ident} has conflicting rows")
            ids[ident] = body_key
    return facts
