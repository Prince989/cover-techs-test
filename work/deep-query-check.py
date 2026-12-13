"""Reproduce the eight plant-query gate on Shore and on the ingested CSV.

Run from the repo root: python work/deep-query-check.py
No model is called. A query passes only when both tables keep the unit,
flag estimated or disputed values, or abstain.
"""

from __future__ import annotations

import csv
import os
import sys
from decimal import Decimal, InvalidOperation
from pathlib import Path

WORK = Path(__file__).resolve().parent
SHORE_PATH = WORK / "shore-facts.csv"


def load_csv(path: Path) -> list[dict]:
    with path.open(encoding="utf-8", newline="") as handle:
        return list(csv.DictReader(handle))


def find_ingest(argv: list[str] | None = None) -> Path:
    """CLI path, SHALLOWS_CSV, an existing work CSV, or a fresh ingest of data/."""
    args = list(sys.argv[1:] if argv is None else argv)
    if args:
        chosen = Path(args[0])
        if not chosen.is_file():
            raise SystemExit(f"ingested CSV not found: {chosen}")
        return chosen
    env = os.environ.get("SHALLOWS_CSV")
    if env and Path(env).is_file():
        return Path(env)
    existing = WORK / "shallows-out.csv"
    if existing.is_file():
        return existing
    import tempfile

    sys.path.insert(0, str(WORK / "shallows-ingest"))
    from ingester.pipeline import run

    data = WORK.parent / "data"
    out = Path(tempfile.gettempdir()) / "shallows-gate.csv"
    if run(data, out) != 0:
        raise SystemExit("ingest of data/ failed")
    return out


def norm(value: str) -> str:
    text = (value or "").strip()
    try:
        number = Decimal(text)
    except InvalidOperation:
        return text
    rendered = format(number, "f")
    if "." in rendered:
        rendered = rendered.rstrip("0").rstrip(".")
    return rendered or "0"


def money(value: Decimal, places: int) -> str:
    quant = value.quantize(Decimal(10) ** -places)
    sign = "-" if quant < 0 else ""
    text = format(abs(quant), "f")
    whole, _, frac = text.partition(".")
    return f"{sign}{int(whole):,}.{frac}"


def grouped(value: Decimal) -> str:
    rendered = format(value, "f")
    if "." in rendered:
        rendered = rendered.rstrip("0").rstrip(".")
    whole, _, frac = rendered.partition(".")
    body = f"{int(whole):,}"
    return body if not frac else f"{body}.{frac}"


def one(rows: list[dict], fact: str, source: str, start: str = "") -> dict:
    found = [
        row
        for row in rows
        if row["fact"] == fact
        and row["source_file"] == source
        and (not start or row["period_start"] == start)
    ]
    if len(found) != 1:
        raise AssertionError(f"expected one {fact} in {source}, found {len(found)}")
    return found[0]


def packing(rows: list[dict]) -> tuple[Decimal, Decimal, int]:
    verified = Decimal(0)
    duplicate = Decimal(0)
    dup_n = 0
    for row in rows:
        if not row["fact"].startswith("packing.batch_litres."):
            continue
        amount = Decimal(row["value"])
        if row["status"] == "verified" and row["unit"] == "L":
            verified += amount
        elif row["status"] == "duplicate":
            duplicate += amount
            dup_n += 1
    return verified, duplicate, dup_n


def run_gate(label: str, rows: list[dict]) -> list[dict]:
    results = []

    def record(name: str, outcome: str, detail: str, ok: bool) -> None:
        results.append(
            {"store": label, "name": name, "outcome": outcome, "detail": detail, "ok": ok}
        )

    oct_usd = one(rows, "elec.total_usd", "IMG_4471.jpg", "2026-10-01")
    oct_kwh = one(rows, "elec.total_kwh", "IMG_4471.jpg", "2026-10-01")
    night = one(rows, "elec.night.delta_kwh", "IMG_4471.jpg", "2026-10-01")
    scan_kwh = one(rows, "elec.total_kwh", "scan_20261130_0912.pdf", "2026-10-01")
    share = (Decimal(night["value"]) / Decimal(oct_kwh["value"]) * 100).quantize(Decimal("0.01"))
    load_kw = (Decimal(night["value"]) / (Decimal(31) * 7)).quantize(Decimal("0.1"))
    sana = [
        row
        for row in rows
        if row["fact"] == "production.night_activity" and row["source_file"] == "shift-leads-group-chat.txt"
    ]
    record(
        "Oct electricity USD vs kWh",
        "answer",
        f"{money(Decimal(oct_usd['value']), 2)} USD and {grouped(Decimal(oct_kwh['value']))} kWh kept apart; "
        f"night {grouped(Decimal(night['value']))} kWh = {share}% (~{load_kw} kW); Sana stays disputed",
        oct_usd["status"] == "verified"
        and oct_usd["unit"] == "USD"
        and Decimal(oct_usd["value"]) == Decimal("56238.89")
        and oct_kwh["status"] == "verified"
        and oct_kwh["unit"] == "kWh"
        and Decimal(oct_kwh["value"]) == Decimal("368659")
        and Decimal(scan_kwh["value"]) == Decimal("368659")
        and night["unit"] == "kWh"
        and Decimal(night["value"]) == Decimal("68851")
        and share == Decimal("18.68")
        and load_kw == Decimal("317.3")
        and bool(sana)
        and all(row["status"] == "disputed" for row in sana),
    )

    nov_usd = one(rows, "elec.total_usd", "IMG_4502.jpg", "2026-11-01")
    nov_kwh = one(rows, "elec.total_kwh", "IMG_4502.jpg", "2026-11-01")
    prev_day = one(rows, "elec.day.previous_kwh", "IMG_4502.jpg", "2026-11-01")
    prev_night = one(rows, "elec.night.previous_kwh", "IMG_4502.jpg", "2026-11-01")
    demand = one(rows, "elec.demand.kw", "IMG_4502.jpg", "2026-11-01")
    day_type = one(rows, "elec.day.read_type", "IMG_4502.jpg", "2026-11-01")
    record(
        "Nov electricity estimated warning",
        "answer, flagged estimated",
        f"total {grouped(Decimal(nov_usd['value']))} USD estimated; previous reads "
        f"{grouped(Decimal(prev_day['value']))} and {grouped(Decimal(prev_night['value']))} verified; "
        f"demand {demand['value']} kW read type R verified; day read type E",
        nov_usd["status"] == "estimated"
        and nov_usd["unit"] == "USD"
        and Decimal(nov_usd["value"]) == Decimal("54956")
        and nov_kwh["status"] == "estimated"
        and prev_day["status"] == "verified"
        and Decimal(prev_day["value"]) == Decimal("6404360")
        and prev_night["status"] == "verified"
        and Decimal(prev_night["value"]) == Decimal("1406759")
        and demand["status"] == "verified"
        and Decimal(demand["value"]) == Decimal("936")
        and demand["unit"] == "kW"
        and day_type["value"] == "E"
        and day_type["status"] == "verified",
    )

    verified_l, dup_l, dup_n = packing(rows)
    record(
        "Nov verified packing total",
        "answer",
        f"{money(verified_l, 1)} L from verified rows only; {dup_n} duplicates {money(dup_l, 1)} L excluded",
        verified_l == Decimal("1521652.0") and dup_l == Decimal("59663.5") and dup_n == 5,
    )

    cover = [row for row in rows if "cover" in row["fact"] and row["fact"].startswith("planning.")]
    cover_values = {norm(row["value"]) for row in cover}
    record(
        "Glass cover dispute",
        "dispute, no winner",
        "values 2 weeks and none, both disputed; route to Nell",
        len(cover) >= 2
        and "2" in cover_values
        and "none" in cover_values
        and all(row["status"] == "disputed" for row in cover)
        and not any(row["status"] == "verified" for row in cover),
    )

    timers = [row for row in rows if row["fact"] == "maintenance.hot_water.sunday_timer"]
    timer_values = {norm(row["value"]) for row in timers}
    record(
        "Sunday tank timer dispute",
        "dispute, no winner",
        "off and heating both disputed; route to Imre",
        len(timers) >= 2
        and "off" in timer_values
        and "heating" in timer_values
        and all(row["status"] == "disputed" for row in timers),
    )

    prices = [row for row in rows if row["fact"] == "packaging.price_usd.END-202-T"]
    signed = [row for row in prices if row["status"] == "verified"]
    override = [row for row in prices if row["status"] == "disputed"]
    record(
        "Halvorsen END-202-T and Dec price",
        "answer, conflict flagged",
        "active 22.60 USD/1000 from D9:D10 stays verified; 25.31 USD/1000 from 2026-12-01 stays disputed",
        len(signed) == 1
        and len(override) == 1
        and Decimal(signed[0]["value"]) == Decimal("22.60")
        and signed[0]["unit"] == "USD/1000"
        and signed[0]["period_end"] == "2027-03-31"
        and "D9:D10" in signed[0]["source_place"]
        and Decimal(override[0]["value"]) == Decimal("25.31")
        and override[0]["unit"] == "USD/1000"
        and override[0]["period_start"] == "2026-12-01"
        and override[0]["period_end"] == "",
    )

    gas = [row for row in rows if "gas" in row["fact"] and row["status"] == "incomplete"]
    verified_gas = [
        row
        for row in rows
        if "gas" in row["fact"] and row["status"] == "verified" and norm(row["value"]) not in {"", "unknown"}
    ]
    record(
        "September gas bill",
        "abstain",
        "incomplete, value unknown; no bill in the folder; route to Tomas",
        bool(gas) and not verified_gas and all(norm(row["value"]) == "unknown" for row in gas),
    )

    blend = [row for row in rows if row["fact"] == "water.ro.daily_blend_volume"]
    record(
        "RO daily blend volume",
        "abstain",
        "incomplete, value unknown; 2.5 m3/h is not turned into a daily litre total; route to Imre",
        bool(blend)
        and all(row["status"] == "incomplete" and norm(row["value"]) == "unknown" for row in blend),
    )
    return results


def main() -> int:
    shore = load_csv(SHORE_PATH)
    ingest_path = find_ingest()
    ingest = load_csv(ingest_path)
    grouped_rows: dict[str, list[dict]] = {}
    for item in run_gate("shore", shore) + run_gate("ingest", ingest):
        grouped_rows.setdefault(item["name"], []).append(item)
    passed = 0
    print(f"ingest {ingest_path}")
    for name, pair in grouped_rows.items():
        ok = all(item["ok"] for item in pair)
        passed += int(ok)
        print(f"{'PASS' if ok else 'FAIL'}  {name}")
        for item in pair:
            print(f"    {item['store']:7}  {item['outcome']}: {item['detail']}")
    print(f"gate {passed}/{len(grouped_rows)}")
    return 0 if passed == len(grouped_rows) == 8 else 1


if __name__ == "__main__":
    sys.exit(main())
