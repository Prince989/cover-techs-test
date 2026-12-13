"""Cross-file checks. Nothing here depends on which file was opened first."""

from __future__ import annotations

from collections import defaultdict
from datetime import date
from decimal import Decimal, InvalidOperation

from ingester.schema import COLUMNS

POLICY_FACTS = {
    "planning.cover_weeks",
    "maintenance.hot_water.sunday_timer",
}
PACKING_PREFIXES = ("packing.batch_litres.", "packing.batch_qty.")


def reconcile(rows: list[dict]) -> list[dict]:
    _cross_file_duplicates(rows)
    _link_meters(rows)
    _actual_supersedes_estimated(rows)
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


def _packing_rows(rows: list[dict]) -> list[dict]:
    return [
        row for row in rows
        if row["fact"].startswith(PACKING_PREFIXES) and row["status"] == "verified"
    ]


def _cross_file_duplicates(rows: list[dict]) -> None:
    grouped: dict[tuple, list[dict]] = defaultdict(list)
    for row in rows:
        if row["status"] == "duplicate" or not row["fact"].startswith(PACKING_PREFIXES):
            continue
        grouped[(row["fact"], _norm(row["value"]), row["period_start"])].append(row)
    for group in grouped.values():
        files = sorted({row["source_file"] for row in group})
        if len(files) < 2:
            continue
        keeper = files[0]
        for row in group:
            if row["source_file"] == keeper:
                continue
            row["status"] = "duplicate"
            row["source_place"] = f"{row['source_place']}; exact duplicate of {keeper}"

    bills: dict[str, list[dict]] = defaultdict(list)
    for row in rows:
        if row["fact"].startswith("elec.") and row.get("_meter") and row["status"] != "duplicate":
            bills[row["source_file"]].append(row)
    names = sorted(bills)
    for index, left_name in enumerate(names):
        for right_name in names[index + 1:]:
            if not _same_bill(bills[left_name], bills[right_name]):
                continue
            for row in bills[right_name]:
                if row["status"] == "duplicate":
                    continue
                row["status"] = "duplicate"
                row["source_place"] = f"{row['source_place']}; exact duplicate of {left_name}"


def _bill_id(group: list[dict]) -> str:
    for row in group:
        bill = str(row.get("_bill") or "").strip()
        if bill:
            return bill
    return ""


def _reading(group: list[dict], name: str) -> tuple | None:
    found = [row for row in group if row["fact"] == name]
    if not found:
        return None
    row = found[0]
    return (_norm(row["value"]), row["unit"], row["period_start"], row["period_end"])


def _same_bill(left: list[dict], right: list[dict]) -> bool:
    meter_left = left[0].get("_meter")
    meter_right = right[0].get("_meter")
    if not meter_left or meter_left != meter_right:
        return False
    bill_left, bill_right = _bill_id(left), _bill_id(right)
    if bill_left and bill_right and bill_left == bill_right:
        return True
    keys = (
        "elec.day.current_kwh",
        "elec.night.current_kwh",
        "elec.day.previous_kwh",
        "elec.night.previous_kwh",
        "elec.demand.kw",
        "elec.total_usd",
    )
    finger_left = tuple(_reading(left, name) for name in keys)
    finger_right = tuple(_reading(right, name) for name in keys)
    if any(item is None for item in finger_left):
        return False
    return finger_left == finger_right


def _actual_supersedes_estimated(rows: list[dict]) -> None:
    by_period: dict[tuple, dict[str, list[dict]]] = defaultdict(lambda: defaultdict(list))
    for row in rows:
        if row["status"] == "duplicate" or not row.get("_meter"):
            continue
        if not row["period_start"] or not row["period_end"]:
            continue
        if not row["fact"].startswith("elec."):
            continue
        key = (row["_meter"], row["period_start"], row["period_end"])
        by_period[key][row["source_file"]].append(row)
    for groups in by_period.values():
        actual_files = []
        estimated_files = []
        for name, group in groups.items():
            types = {
                row["value"].strip().upper()
                for row in group
                if row["fact"] in {"elec.day.read_type", "elec.night.read_type"}
            }
            if "A" in types and "E" not in types:
                actual_files.append(name)
            elif any(row["status"] == "estimated" for row in group):
                estimated_files.append(name)
        if not actual_files or not estimated_files:
            continue
        keeper = sorted(actual_files)[0]
        for name in estimated_files:
            for row in groups[name]:
                if row["status"] != "estimated":
                    continue
                row["status"] = "superseded"
                row["source_place"] = f"{row['source_place']}; superseded by actual read on {keeper}"


def _periods_match(left: dict, right: dict) -> bool:
    return bool(
        left["period_start"]
        and right["period_start"]
        and left["period_end"]
        and right["period_end"]
        and left["period_start"] == right["period_start"]
        and left["period_end"] == right["period_end"]
        and (left.get("unit") or "") == (right.get("unit") or "")
    )


def _corroborate(rows: list[dict]) -> None:
    official = [
        row for row in rows
        if row.get("_authority") in {"meter", "erp", "contract", "report"} and row["status"] == "verified"
    ]
    for row in rows:
        if row.get("_authority") not in {"witness", "citation"} or row["status"] in {"superseded", "incomplete", "duplicate"}:
            continue
        matches = [
            item for item in official
            if item["fact"] == row["fact"] and _periods_match(item, row) and _same(item["value"], row["value"])
        ]
        conflicts = [
            item for item in official
            if item["fact"] == row["fact"] and _periods_match(item, row) and not _same(item["value"], row["value"])
        ]
        if matches:
            row["status"] = "verified"
            row["source_place"] = f"{row['source_place']}; agrees with {matches[0]['source_file']}"
        elif conflicts:
            row["status"] = "disputed"
            row["source_place"] = f"{row['source_place']}; conflicts with {conflicts[0]['source_file']}"


def _open_ended(row: dict) -> bool:
    return not row.get("period_end")


def _ranges_overlap(left: dict, right: dict, policy: bool) -> bool:
    if policy or _open_ended(left) or _open_ended(right):
        return True
    if not left.get("period_start") or not right.get("period_start"):
        return False
    return left["period_start"] <= right["period_end"] and right["period_start"] <= left["period_end"]


def _clusters(group: list[dict], policy: bool) -> list[list[dict]]:
    parent = list(range(len(group)))

    def find(index: int) -> int:
        while parent[index] != index:
            parent[index] = parent[parent[index]]
            index = parent[index]
        return index

    for left in range(len(group)):
        for right in range(left + 1, len(group)):
            if _ranges_overlap(group[left], group[right], policy):
                parent[find(left)] = find(right)
    buckets: dict[int, list[dict]] = defaultdict(list)
    for index, row in enumerate(group):
        buckets[find(index)].append(row)
    return list(buckets.values())


def _peer_disputes(rows: list[dict]) -> None:
    watched = POLICY_FACTS | {
        "production.changeover.minutes",
        "maintenance.filler.speed_state",
    }
    grouped: dict[str, list[dict]] = defaultdict(list)
    for row in rows:
        if row["fact"] in watched and row["status"] not in {"superseded", "incomplete", "duplicate"}:
            grouped[row["fact"]].append(row)
    for name, group in grouped.items():
        for cluster in _clusters(group, name in POLICY_FACTS):
            values = {_norm(row["value"]) for row in cluster}
            if len(values) < 2:
                continue
            for row in cluster:
                if row["status"] == "verified":
                    continue
                row["status"] = "disputed"
                row["source_place"] = f"{row['source_place']}; peers disagree"


def _batches(rows: list[dict]) -> None:
    packing = _packing_rows(rows)
    covered = [item["period_start"] for item in packing if item["period_start"]]
    if not covered:
        return
    first, last = min(covered), max(covered)
    for row in rows:
        if row["fact"] != "production.batches" or row["status"] in {"superseded", "incomplete", "duplicate"}:
            continue
        if not row["period_start"] or not (first <= row["period_start"] <= last):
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
    packing = _packing_rows(rows)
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


def _claim_overlaps_bill(claim: dict, bill: dict) -> bool:
    if not bill.get("period_start") or not bill.get("period_end"):
        return False
    start = claim.get("period_start") or bill["period_start"]
    end = claim.get("period_end") or "9999-12-31"
    return start <= bill["period_end"] and bill["period_start"] <= end


def _meaningful_night(night: dict, totals: list[dict]) -> bool:
    try:
        night_kwh = Decimal(night["value"])
    except InvalidOperation:
        return False
    if night_kwh <= 0:
        return False
    total = next(
        (
            row for row in totals
            if row["source_file"] == night["source_file"]
            and row["period_start"] == night["period_start"]
            and row["period_end"] == night["period_end"]
        ),
        None,
    )
    if total:
        try:
            whole = Decimal(total["value"])
        except InvalidOperation:
            whole = Decimal(0)
        if whole > 0 and night_kwh / whole >= Decimal("0.10"):
            return True
    if night.get("period_start") and night.get("period_end"):
        days = (date.fromisoformat(night["period_end"]) - date.fromisoformat(night["period_start"])).days + 1
        if days > 0 and night_kwh / Decimal(days * 7) >= Decimal("50"):
            return True
    return False


def _night(rows: list[dict]) -> None:
    nights = [
        row for row in rows
        if row["fact"] == "elec.night.delta_kwh" and row["status"] in {"verified", "estimated"}
    ]
    totals = [
        row for row in rows
        if row["fact"] == "elec.total_kwh" and row["status"] in {"verified", "estimated"}
    ]
    meaningful = [row for row in nights if _meaningful_night(row, totals)]
    if not meaningful:
        return
    for row in rows:
        if row["fact"] != "production.night_activity" or row["status"] in {"superseded", "duplicate"}:
            continue
        if any(_claim_overlaps_bill(row, night) for night in meaningful):
            row["status"] = "disputed"
            row["source_place"] = f"{row['source_place']}; night load is a material share of that bill"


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
