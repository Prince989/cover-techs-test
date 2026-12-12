"""Cross-file checks. Nothing here depends on which file was opened first."""

from __future__ import annotations

from collections import defaultdict
from decimal import Decimal, InvalidOperation

from ingester.schema import COLUMNS


def reconcile(rows: list[dict]) -> list[dict]:
    _link_meters(rows)
    _corroborate(rows)
    _peer_disputes(rows)
    _batches(rows)
    _idle(rows)
    _night(rows)
    return rows


def _link_meters(rows: list[dict]) -> None:
    for register in ("day", "night"):
        currents = [
            row for row in rows
            if row["fact"] == f"elec.{register}.current_kwh" and row.get("_meter")
        ]
        currents.sort(key=lambda row: (row.get("_meter"), row["period_start"], row["source_file"]))
        by_meter: dict[str, list[dict]] = defaultdict(list)
        for row in currents:
            by_meter[row["_meter"]].append(row)
        for meter, series in by_meter.items():
            for earlier, later in zip(series, series[1:]):
                if earlier["status"] != "verified":
                    continue
                previous = _one(
                    rows,
                    f"elec.{register}.previous_kwh",
                    later["source_file"],
                    meter,
                )
                if previous and _same(previous["value"], earlier["value"]):
                    previous["status"] = "verified"
                    previous["source_place"] = (
                        f"{previous['source_place']}; matches closing read on {earlier['source_file']}"
                    )


def _one(rows: list[dict], name: str, source: str, meter: str) -> dict | None:
    found = [
        row for row in rows
        if row["fact"] == name and row["source_file"] == source and row.get("_meter") == meter
    ]
    return found[0] if found else None


def _same(left: str, right: str) -> bool:
    try:
        return Decimal(left) == Decimal(right)
    except InvalidOperation:
        return left.strip() == right.strip()


def _corroborate(rows: list[dict]) -> None:
    official = [
        row for row in rows
        if row.get("_authority") in {"meter", "erp", "contract", "report"} and row["status"] == "verified"
    ]
    for row in rows:
        if row.get("_authority") not in {"witness", "citation"} or row["status"] in {"superseded", "incomplete"}:
            continue
        matches = [
            item for item in official
            if item["fact"] == row["fact"] and item["period_start"] == row["period_start"] and _same(item["value"], row["value"])
        ]
        conflicts = [
            item for item in official
            if item["fact"] == row["fact"] and item["period_start"] == row["period_start"] and not _same(item["value"], row["value"])
        ]
        if matches:
            row["status"] = "verified"
            row["source_place"] = f"{row['source_place']}; agrees with {matches[0]['source_file']}"
        elif conflicts:
            row["status"] = "disputed"
            row["source_place"] = f"{row['source_place']}; conflicts with {conflicts[0]['source_file']}"


def _peer_disputes(rows: list[dict]) -> None:
    watched = {
        "planning.cover_weeks",
        "production.changeover.minutes",
        "maintenance.hot_water.sunday_timer",
        "maintenance.filler.speed_state",
    }
    grouped: dict[str, list[dict]] = defaultdict(list)
    for row in rows:
        if row["fact"] in watched and row["status"] not in {"superseded", "incomplete"}:
            grouped[row["fact"]].append(row)
    for group in grouped.values():
        values = {_norm(row["value"]) for row in group}
        if len(values) > 1:
            for row in group:
                if row.get("_authority") in {"report", "meter", "erp", "contract"} and row["status"] == "verified":
                    continue
                row["status"] = "disputed"
                row["source_place"] = f"{row['source_place']}; peers disagree"


def _batches(rows: list[dict]) -> None:
    packing = [
        row for row in rows
        if row["fact"].startswith("packing.batch_litres.") and row["status"] == "verified"
    ]
    for row in rows:
        if row["fact"] != "production.batches" or row["status"] in {"superseded", "incomplete"}:
            continue
        line = row.get("_line") or ""
        same_day = []
        for item in packing:
            if item["period_start"] != row["period_start"]:
                continue
            parts = item["fact"].split(".")
            if line and len(parts) > 2 and parts[2] != line:
                continue
            same_day.append(item)
        if not same_day:
            continue
        try:
            claimed = int(Decimal(row["value"]))
        except InvalidOperation:
            continue
        if claimed != len(same_day):
            row["status"] = "disputed"
            row["source_place"] = (
                f"{row['source_place']}; packing export has {len(same_day)} batches that day"
            )


def _idle(rows: list[dict]) -> None:
    packing = [
        row for row in rows
        if row["fact"].startswith("packing.batch_litres.") and row["status"] == "verified"
    ]
    for row in rows:
        if row["fact"] != "production.line_state" or row["value"].lower() != "idle":
            continue
        line = row.get("_line") or ""
        if not line or not row["period_start"] or not row["period_end"]:
            continue
        hits = []
        for item in packing:
            parts = item["fact"].split(".")
            if len(parts) < 3 or parts[2] != line:
                continue
            if row["period_start"] <= item["period_start"] <= row["period_end"]:
                hits.append(item)
        if hits:
            row["status"] = "disputed"
            row["source_place"] = f"{row['source_place']}; packing export has batches in this week"


def _night(rows: list[dict]) -> None:
    night = [
        row for row in rows
        if row["fact"] == "elec.night.delta_kwh" and row["status"] in {"verified", "estimated"}
    ]
    active = False
    for row in night:
        try:
            active = active or Decimal(row["value"]) > 0
        except InvalidOperation:
            continue
    if not active:
        return
    for row in rows:
        if row["fact"] == "production.night_activity" and row["status"] not in {"superseded"}:
            row["status"] = "disputed"
            row["source_place"] = f"{row['source_place']}; night register is not zero"


def _norm(value: str) -> str:
    try:
        return format(Decimal(value), "f")
    except InvalidOperation:
        return value.strip().lower()


def sort_key(row: dict) -> tuple:
    return (
        row.get("source_file", ""),
        0 if row.get("fact") == "file" else 1,
        row.get("source_place", ""),
        row.get("fact", ""),
        row.get("period_start", ""),
        row.get("period_end", ""),
        row.get("value", ""),
        row.get("status", ""),
    )


def strip(row: dict) -> dict:
    return {key: row.get(key, "") for key in COLUMNS}
