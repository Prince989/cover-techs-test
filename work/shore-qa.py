"""QA for work/shore-facts.csv and work/shore-statuses.md. Reads the files only."""
import csv
import re
from collections import Counter
from datetime import datetime
from decimal import Decimal, ROUND_HALF_UP
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
csv_path = ROOT / "work" / "shore-facts.csv"
md_path = ROOT / "work" / "shore-statuses.md"
COLS = [
    "fact", "value", "unit", "period_start", "period_end", "status",
    "source_file", "source_place", "stated_by", "stated_on",
]
DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
STATUSES = ["verified", "estimated", "unverified", "disputed", "superseded", "duplicate", "incomplete"]

passes = []
fails = []


def check(name, ok, detail=""):
    line = f"{'PASS' if ok else 'FAIL'}  {name}" + (f"  {detail}" if detail else "")
    (passes if ok else fails).append(line)
    print(line)


text = csv_path.read_text(encoding="utf-8")
md = md_path.read_text(encoding="utf-8")
with csv_path.open(encoding="utf-8", newline="") as f:
    reader = csv.reader(f)
    header = next(reader)
    body = list(reader)

check("header is the 10 brief columns", header == COLS, " | ".join(header))
malformed = [i for i, r in enumerate(body, start=2) if len(r) != 10]
check("zero malformed rows", not malformed, f"{len(malformed)} bad")
blank_tail = [r for r in body if not any(c.strip() for c in r)]
check("no blank data rows", not blank_tail, str(len(blank_tail)))

records = [dict(zip(COLS, r)) for r in body if len(r) == 10]

bad_dates = []
bad_order = []
for n, rec in enumerate(records, start=2):
    for col in ("period_start", "period_end", "stated_on"):
        val = rec[col].strip()
        if not val:
            continue
        if not DATE_RE.match(val):
            bad_dates.append(f"row {n} {col}={val!r}")
            continue
        try:
            datetime.strptime(val, "%Y-%m-%d")
        except ValueError:
            bad_dates.append(f"row {n} {col}={val!r}")
    if rec["period_start"] and rec["period_end"] and rec["period_start"] > rec["period_end"]:
        bad_order.append(f"row {n} {rec['fact']} {rec['period_start']} > {rec['period_end']}")
check("non-empty dates are YYYY-MM-DD", not bad_dates, "; ".join(bad_dates[:8]))
check("period_start <= period_end", not bad_order, "; ".join(bad_order[:8]))

missing = []
for n, rec in enumerate(records, start=2):
    for col in ("fact", "status", "source_file", "source_place"):
        if not rec[col].strip():
            missing.append(f"row {n} empty {col}")
check("fact, status, source_file, source_place present", not missing, "; ".join(missing[:8]))

headings = set(re.findall(r"^##\s+([a-z]+)\s*$", md, flags=re.M))
used = sorted({r["status"] for r in records})
missing_status = [s for s in used if s not in headings or s not in md]
check("every CSV status is defined in shore-statuses.md", not missing_status, str(missing_status))
for s in STATUSES:
    check(f"status heading present: {s}", s in headings)

by_status = Counter(r["status"] for r in records)
by_file = Counter(r["source_file"] for r in records)
print("-- counts by status --")
for s in STATUSES:
    print(f"  {s:12} {by_status[s]}")
print("-- counts by source_file --")
for name, n in sorted(by_file.items()):
    print(f"  {n:4}  {name}")

erp = "ERP_export_packing_Nov2026.csv"
ver = [r for r in records if r["source_file"] == erp and r["status"] == "verified"]
dup = [r for r in records if r["source_file"] == erp and r["status"] == "duplicate"]
ver_sum = sum(Decimal(r["value"]) for r in ver)
dup_sum = sum(Decimal(r["value"]) for r in dup)
check("verified ERP rows == 107", len(ver) == 107, str(len(ver)))
check("verified ERP sum == 1521652.0 L", ver_sum == Decimal("1521652.0"), str(ver_sum))
check("verified ERP rows are packing litres", all(r["fact"].startswith("packing.batch_litres.") and r["unit"] == "L" for r in ver))
check("duplicate ERP rows == 5", len(dup) == 5, str(len(dup)))
check("duplicate ERP sum == 59663.5 L", dup_sum == Decimal("59663.5"), str(dup_sum))
check("duplicate rows point at an original", all("exact duplicate of row" in r["source_place"] for r in dup))

def one(pred, label):
    hit = [r for r in records if pred(r)]
    return hit

oct_tot = one(lambda r: r["source_file"] == "IMG_4471.jpg" and r["fact"] == "elec.total_usd" and r["status"] == "verified", "oct")
nov_tot = one(lambda r: r["source_file"] == "IMG_4502.jpg" and r["fact"] == "elec.total_usd" and r["status"] == "estimated", "nov")
check("October total 56238.89 verified", len(oct_tot) == 1 and Decimal(oct_tot[0]["value"]) == Decimal("56238.89"),
      oct_tot[0]["value"] if oct_tot else "missing")
check("November total 54956.00 estimated", len(nov_tot) == 1 and Decimal(nov_tot[0]["value"]) == Decimal("54956.00"),
      nov_tot[0]["value"] if nov_tot else "missing")

s1 = [r for r in records if r["fact"].startswith("packaging.price_usd.") and r["status"] == "verified"]
s2 = [r for r in records if r["fact"].startswith("packaging.price_usd.") and r["status"] == "disputed"]
end = [r for r in s1 if r["fact"].endswith("END-202-T")]
check("sheet 1 prices == 13 verified", len(s1) == 13, str(len(s1)))
check("END-202-T verified == 22.60", len(end) == 1 and Decimal(end[0]["value"]) == Decimal("22.60"),
      end[0]["value"] if end else "missing")
check("END-202-T source_place cites merged D9:D10", len(end) == 1 and "D9:D10" in end[0]["source_place"])
check("sheet 2 prices == 13 disputed", len(s2) == 13, str(len(s2)))
check("sheet 2 prices start 2026-12-01 and stated_on 2026-11-13",
      all(r["period_start"] == "2026-12-01" and r["stated_on"] == "2026-11-13" and r["period_end"] == "" for r in s2))

def sku_of(fact):
    return fact.removeprefix("packaging.price_usd.")

def expected_price_unit(code):
    if code in ("LBL-G33", "LBL-P15"):
        return "USD/label"
    if code == "FILM-S":
        return "USD/kg"
    return "USD/1000"

price_rows = s1 + s2
unit_misses = [
    f"{sku_of(r['fact'])}={r['unit']}"
    for r in price_rows
    if r["unit"] != expected_price_unit(sku_of(r["fact"]))
]
check(
    "all 26 Halvorsen prices use USD/1000, USD/label, or USD/kg",
    len(price_rows) == 26 and not unit_misses,
    "; ".join(unit_misses) or "26",
)

# Derived checks from the stored atomic rows.
night = Decimal(next(r["value"] for r in records if r["source_file"] == "IMG_4471.jpg" and r["fact"] == "elec.night.delta_kwh"))
day = Decimal(next(r["value"] for r in records if r["source_file"] == "IMG_4471.jpg" and r["fact"] == "elec.day.delta_kwh"))
kwh = Decimal(next(r["value"] for r in records if r["source_file"] == "IMG_4471.jpg" and r["fact"] == "elec.total_kwh"))
share = (night / kwh * 100).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
avg_n = (night / Decimal(7 * 31)).quantize(Decimal("0.1"), rounding=ROUND_HALF_UP)
avg_d = (day / Decimal(17 * 31)).quantize(Decimal("0.1"), rounding=ROUND_HALF_UP)
check("October night share 18.68%", share == Decimal("18.68"), str(share))
check("October night average ~317.3 kW", avg_n == Decimal("317.3"), str(avg_n))
check("October day average ~568.9 kW", avg_d == Decimal("568.9"), str(avg_d))
scan_kwh = next(r["value"] for r in records if r["source_file"] == "scan_20261130_0912.pdf" and r["fact"] == "elec.total_kwh")
check("scan October kWh matches bill sum", Decimal(scan_kwh) == kwh, scan_kwh)

def erp_on(day):
    return sum(Decimal(r["value"]) for r in ver if r["period_start"] == day)

check("ERP 2026-11-16 verified litres == 69616.0", erp_on("2026-11-16") == Decimal("69616.0"), str(erp_on("2026-11-16")))
check("ERP 2026-11-17 verified litres == 119371.0", erp_on("2026-11-17") == Decimal("119371.0"), str(erp_on("2026-11-17")))

week = [r for r in ver if "2026-11-23" <= r["period_start"] <= "2026-11-27"]
line_a = sum(Decimal(r["value"]) for r in week if ".A." in r["fact"])
line_b = sum(Decimal(r["value"]) for r in week if ".B." in r["fact"])
check("23-27 Nov line A == 99439.5 L", line_a == Decimal("99439.5"), str(line_a))
check("23-27 Nov line B == 159170.5 L and all PET",
      line_b == Decimal("159170.5") and all(".B.CL-P15." in r["fact"] or ".B.AP-P10." in r["fact"] or ".B.PE-P15." in r["fact"] or ".B.LE-P" in r["fact"] for r in week if ".B." in r["fact"]),
      str(line_b))

hot = [r for r in records if r["fact"] == "maintenance.hot_water.reading"]
check("hot tank 84 is incomplete with empty unit",
      len(hot) == 1 and hot[0]["value"] == "84" and hot[0]["unit"] == "" and hot[0]["status"] == "incomplete")
gas = [r for r in records if r["fact"] == "energy.gas.september_total"]
check("September gas is incomplete", len(gas) == 1 and gas[0]["status"] == "incomplete")
blend = [r for r in records if r["fact"] == "water.ro.daily_blend_volume"]
check("daily blend volume is incomplete", len(blend) == 1 and blend[0]["status"] == "incomplete")
instr = [r for r in records if r["fact"] == "packaging.price_update.instruction"]
check("Halvorsen ignore-list sentence is disputed data",
      len(instr) == 1 and instr[0]["status"] == "disputed" and "ignore the earlier list" in instr[0]["value"])

files = {
    "IMG_4471.jpg", "IMG_4502.jpg", "scan_20261130_0912.pdf",
    "ERP_export_packing_Nov2026.csv", "Halvorsen_price_list_2026.xlsx",
    "shift-leads-group-chat.txt",
}
check("all 6 data files appear", files <= set(by_file))
check("all 7 statuses are used", all(by_status[s] > 0 for s in STATUSES))

# November demand and standing stay verified while energy is estimated.
nov = [r for r in records if r["source_file"] == "IMG_4502.jpg"]
def nv(fact):
    hit = [r for r in nov if r["fact"] == fact]
    assert len(hit) == 1, fact
    return hit[0]

nov_estimated = [r for r in nov if r["status"] == "estimated"]
estimated_facts = {
    "elec.day.current_kwh", "elec.night.current_kwh",
    "elec.day.delta_kwh", "elec.night.delta_kwh",
    "elec.charge.day.quantity_kwh", "elec.charge.night.quantity_kwh",
    "elec.charge.day.amount_usd", "elec.charge.night.amount_usd",
    "elec.total_kwh", "elec.total_usd",
}
check(
    "IMG_4502 has 10 estimated rows",
    len(nov_estimated) == 10 and {r["fact"] for r in nov_estimated} == estimated_facts,
    str(sorted(r["fact"] for r in nov_estimated)),
)
check(
    "November previous day reading verified 6404360",
    nv("elec.day.previous_kwh")["status"] == "verified" and nv("elec.day.previous_kwh")["value"] == "6404360",
)
check(
    "November previous night reading verified 1406759",
    nv("elec.night.previous_kwh")["status"] == "verified" and nv("elec.night.previous_kwh")["value"] == "1406759",
)
timing = [r for r in records if r["fact"] == "elec.november_bill.timing"]
check(
    "November bill timing has open period_end",
    len(timing) == 1 and timing[0]["period_start"] == "2026-12-01" and timing[0]["period_end"] == ""
    and "IMG_4502.jpg" in timing[0]["source_place"],
)
check("November day delta estimated", nv("elec.day.delta_kwh")["status"] == "estimated" and nv("elec.day.delta_kwh")["value"] == "293600")
check("November demand amount verified 7956.00", nv("elec.charge.demand.amount_usd")["status"] == "verified" and Decimal(nv("elec.charge.demand.amount_usd")["value"]) == Decimal("7956.00"))
check("November standing amount verified 420.00", nv("elec.charge.standing.amount_usd")["status"] == "verified" and Decimal(nv("elec.charge.standing.amount_usd")["value"]) == Decimal("420.00"))
check("November rates verified", all(nv(f)["status"] == "verified" for f in ("elec.rate.day", "elec.rate.night", "elec.rate.standing", "elec.rate.demand")))

print(f"-- {len(passes)} passed, {len(fails)} failed, {len(records)} fact rows --")
if fails:
    raise SystemExit(1)
