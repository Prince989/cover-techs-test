# Generate work/shore-facts.csv from the six source files.
# Bill and scan figures are the audited readings; every derived bill figure is recomputed.
import csv
import re
from datetime import datetime, date
from decimal import Decimal, ROUND_HALF_UP
from openpyxl import load_workbook
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "work" / "shore-facts.csv"
COLS = [
    "fact", "value", "unit", "period_start", "period_end", "status",
    "source_file", "source_place", "stated_by", "stated_on",
]
rows = []


def add(fact, value, unit, start, end, status, src, place, who, when):
    rows.append({
        "fact": fact,
        "value": "" if value is None else str(value),
        "unit": unit or "",
        "period_start": start or "",
        "period_end": end or "",
        "status": status,
        "source_file": src,
        "source_place": place,
        "stated_by": who,
        "stated_on": when or "",
    })


def money(q):
    return Decimal(q).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)


def iso_dmy(s):
    d, m, y = s.split("/")
    return f"{y}-{m}-{d}"


# --- bills -----------------------------------------------------------------
# Register readings transcribed from the photos. Deltas, charges, and totals
# are computed here so a typo in a derived figure fails the build.

def build_bill(src, who, when, period, days, due, prev_bal,
               day_prev, day_cur, night_prev, night_cur, demand,
               day_rt, night_rt, dem_rt,
               rate_day, rate_night, rate_stand, rate_dem,
               bill_no, account, meter, customer,
               energy_status, previous_status=None):
    day_delta = day_cur - day_prev
    night_delta = night_cur - night_prev
    prev_status = previous_status or energy_status
    carried = prev_status == "verified" and energy_status != "verified"
    day_prev_place = "meter readings; Day previous"
    night_prev_place = "meter readings; Night previous"
    if carried:
        day_prev_place += "; October closing actual carried from IMG_4471.jpg"
        night_prev_place += "; October closing actual carried from IMG_4471.jpg"
    day_amt = money(Decimal(day_delta) * Decimal(rate_day))
    night_amt = money(Decimal(night_delta) * Decimal(rate_night))
    stand_amt = money(Decimal(days) * Decimal(rate_stand))
    dem_amt = money(Decimal(demand) * Decimal(rate_dem))
    total = day_amt + night_amt + stand_amt + dem_amt
    total_kwh = day_delta + night_delta
    ps, pe = period
    base = dict(src=src, who=who, when=when)

    def A(fact, value, unit, start, end, status, place):
        add(fact, value, unit, start, end, status, src, place, who, when)

    A("elec.supplier", "Kestrin Energy", "", ps, pe, "verified", "header")
    A("elec.customer", customer, "", ps, pe, "verified", "header; Attn Tomas Reyes, finance")
    A("elec.account", account, "", ps, pe, "verified", "header")
    A("elec.meter", meter, "", ps, pe, "verified", "header")
    A("elec.bill_number", bill_no, "", when, when, "verified", "header")
    A("elec.bill_date", when, "", when, when, "verified", "header")
    A("elec.period_days", str(days), "day", ps, pe, "verified", "billing period line")
    A("elec.window.day", "07:00-24:00", "", ps, pe, "verified", "footer; day rate window")
    A("elec.window.night", "00:00-07:00", "", ps, pe, "verified", "footer; night rate window")

    A("elec.day.previous_kwh", str(day_prev), "kWh", ps, pe, prev_status, day_prev_place)
    A("elec.day.current_kwh", str(day_cur), "kWh", ps, pe, energy_status, "meter readings; Day current")
    A("elec.day.delta_kwh", str(day_delta), "kWh", ps, pe, energy_status, "meter readings; Day current minus previous")
    A("elec.day.read_type", day_rt, "", ps, pe, "verified", "meter readings; Day read type")
    A("elec.night.previous_kwh", str(night_prev), "kWh", ps, pe, prev_status, night_prev_place)
    A("elec.night.current_kwh", str(night_cur), "kWh", ps, pe, energy_status, "meter readings; Night current")
    A("elec.night.delta_kwh", str(night_delta), "kWh", ps, pe, energy_status, "meter readings; Night current minus previous")
    A("elec.night.read_type", night_rt, "", ps, pe, "verified", "meter readings; Night read type")
    A("elec.demand.kw", str(demand), "kW", ps, pe, "verified", "meter readings; Maximum demand")
    A("elec.demand.read_type", dem_rt, "", ps, pe, "verified", "meter readings; Maximum demand read type")

    A("elec.rate.day", rate_day, "USD/kWh", ps, pe, "verified", "charges; Day energy rate")
    A("elec.rate.night", rate_night, "USD/kWh", ps, pe, "verified", "charges; Night energy rate")
    A("elec.rate.standing", rate_stand, "USD/day", ps, pe, "verified", "charges; Standing charge rate")
    A("elec.rate.demand", rate_dem, "USD/kW", ps, pe, "verified", "charges; Demand charge rate")

    A("elec.charge.day.quantity_kwh", str(day_delta), "kWh", ps, pe, energy_status, "charges; Day energy quantity")
    A("elec.charge.day.amount_usd", f"{day_amt:.2f}", "USD", ps, pe, energy_status, "charges; Day energy amount")
    A("elec.charge.night.quantity_kwh", str(night_delta), "kWh", ps, pe, energy_status, "charges; Night energy quantity")
    A("elec.charge.night.amount_usd", f"{night_amt:.2f}", "USD", ps, pe, energy_status, "charges; Night energy amount")
    A("elec.charge.standing.quantity_day", str(days), "day", ps, pe, "verified", "charges; Standing charge quantity")
    A("elec.charge.standing.amount_usd", f"{stand_amt:.2f}", "USD", ps, pe, "verified", "charges; Standing charge amount")
    A("elec.charge.demand.quantity_kw", str(demand), "kW", ps, pe, "verified", "charges; Demand charge quantity")
    A("elec.charge.demand.amount_usd", f"{dem_amt:.2f}", "USD", ps, pe, "verified", "charges; Demand charge amount")

    A("elec.total_kwh", str(total_kwh), "kWh", ps, pe, energy_status, "charges; day kWh plus night kWh")
    A("elec.total_usd", f"{total:.2f}", "USD", ps, pe, energy_status, "total due")
    A("elec.due_date", due, "", due, due, "verified", "payment line")
    A("elec.previous_balance_usd", f"{Decimal(prev_bal):.2f}", "USD", ps, pe, "verified", "payment line")
    return {
        "day_delta": day_delta,
        "night_delta": night_delta,
        "day_amt": day_amt,
        "night_amt": night_amt,
        "stand_amt": stand_amt,
        "dem_amt": dem_amt,
        "total": total,
        "total_kwh": total_kwh,
        "day_prev": day_prev,
        "day_cur": day_cur,
        "night_prev": night_prev,
        "night_cur": night_cur,
    }


oct_bill = build_bill(
    "IMG_4471.jpg", "Kestrin Energy", "2026-11-05",
    ("2026-10-01", "2026-10-31"), 31, "2026-11-26", "0.00",
    6104552, 6404360, 1337908, 1406759, 985,
    "A", "A", "R",
    "0.138", "0.088", "14.00", "8.50",
    "26-110-0412", "30-118-4471", "EL-7730-1182", "Lumera Drinks",
    "verified",
)
assert oct_bill["day_delta"] == 299808
assert oct_bill["night_delta"] == 68851
assert oct_bill["total_kwh"] == 368659
assert oct_bill["day_amt"] == Decimal("41373.50")
assert oct_bill["night_amt"] == Decimal("6058.89")
assert oct_bill["stand_amt"] == Decimal("434.00")
assert oct_bill["dem_amt"] == Decimal("8372.50")
assert oct_bill["total"] == Decimal("56238.89")

nov_bill = build_bill(
    "IMG_4502.jpg", "Kestrin Energy", "2026-12-03",
    ("2026-11-01", "2026-11-30"), 30, "2026-12-24", "0.00",
    6404360, 6697960, 1406759, 1475659, 936,
    "E", "E", "R",
    "0.138", "0.088", "14.00", "8.50",
    "26-120-0388", "30-118-4471", "EL-7730-1182", "Lumera Drinks",
    "estimated", previous_status="verified",
)
assert nov_bill["day_delta"] == 293600
assert nov_bill["night_delta"] == 68900
assert nov_bill["total_kwh"] == 362500
assert nov_bill["day_amt"] == Decimal("40516.80")
assert nov_bill["night_amt"] == Decimal("6063.20")
assert nov_bill["stand_amt"] == Decimal("420.00")
assert nov_bill["dem_amt"] == Decimal("7956.00")
assert nov_bill["total"] == Decimal("54956.00")
assert oct_bill["day_cur"] == nov_bill["day_prev"] == 6404360
assert oct_bill["night_cur"] == nov_bill["night_prev"] == 1406759


# --- scan ------------------------------------------------------------------
SCAN = "scan_20261130_0912.pdf"
IMRE = "Imre Kader"
SCAN_ON = "2026-11-30"

WOS = [
    # id, opened, closed or "", asset, fault, action, doc_status, fact_status_for_conclusion, note
    ("WO-2610-07", "2026-10-12", "2026-10-12", "Hot-water tank", "Heats on Sundays",
     "Timer set to off again", "Closed", "disputed",
     "page 1; work-order table; WO-2610-07; opened October inside the November report"),
    ("WO-2611-01", "2026-11-02", "2026-11-07", "Filler A and B", "Valves worn, speed 60%",
     "New valves fitted 07/11", "Closed", "verified",
     "page 1; work-order table; WO-2611-01"),
    ("WO-2611-02", "2026-11-09", "2026-11-13", "Chiller 1", "Tripped, out",
     "Reset, back in service", "Closed", "verified",
     "page 1; work-order table; WO-2611-02; same table block as WO-2611-03"),
    ("WO-2611-03", "2026-11-09", "2026-11-13", "Chiller 2", "Low charge, at 45%",
     "Leak repaired, recharged", "Closed", "verified",
     "page 1; work-order table; WO-2611-03; same table block as WO-2611-02"),
    ("WO-2611-04", "2026-11-16", "", "RO unit", "Membranes fouled",
     "CIP 20/11, no gain", "Open", "verified",
     "page 1; work-order table; WO-2611-04"),
    ("WO-2611-05", "2026-11-23", "", "RO unit", "Permeate 2.3 m3/h",
     "Membranes due 04/12/2026", "Open", "verified",
     "page 1; work-order table; WO-2611-05"),
]

add("maintenance.report.date", "2026-11-30", "", "2026-11-30", "2026-11-30",
    "verified", SCAN, "page 1; report date", IMRE, SCAN_ON)
add("maintenance.report.prepared_by", "Imre Kader", "", "2026-11-30", "2026-11-30",
    "verified", SCAN, "page 1; prepared by", IMRE, SCAN_ON)

for wo, opened, closed, asset, fault, action, doc_status, conclusion, place in WOS:
    end = closed or ""
    # Document identity of the row is verified. The tank-off conclusion is disputed.
    add(f"maintenance.wo.{wo}.opened", opened, "", opened, opened, "verified", SCAN, place, IMRE, SCAN_ON)
    add(f"maintenance.wo.{wo}.asset", asset, "", opened, end, "verified", SCAN, place, IMRE, SCAN_ON)
    fault_status = "verified"
    add(f"maintenance.wo.{wo}.fault", fault, "", opened, end, fault_status, SCAN, place, IMRE, SCAN_ON)
    add(f"maintenance.wo.{wo}.action", action, "", opened, end, conclusion, SCAN, place, IMRE, SCAN_ON)
    add(f"maintenance.wo.{wo}.status", doc_status, "", opened, end, conclusion, SCAN, place, IMRE, SCAN_ON)
    if closed:
        add(f"maintenance.wo.{wo}.closed", closed, "", closed, closed, conclusion, SCAN, place, IMRE, SCAN_ON)

add("water.ro.permeate_normal", "14.0", "m3/h", "", "", "verified", SCAN,
    "page 1; section 2 measurements; RO permeate flow, normal", IMRE, SCAN_ON)
add("water.ro.permeate", "2.5", "m3/h", "2026-11-16", "2026-11-16", "verified", SCAN,
    "page 1; section 2 measurements; RO permeate flow, 16/11/2026", IMRE, SCAN_ON)
add("water.ro.permeate", "2.3", "m3/h", "2026-11-23", "2026-11-23", "verified", SCAN,
    "page 1; section 2 measurements; RO permeate flow, 23/11/2026", IMRE, SCAN_ON)
add("maintenance.glycol.supply_setpoint_c", "-1.0", "°C", "2026-07-20", "", "verified", SCAN,
    "page 1; section 2 measurements; also page 2 section 3", IMRE, SCAN_ON)
add("maintenance.cold_store.reading", "4.9", "°C", "2026-11-12", "2026-11-12", "verified", SCAN,
    "page 1; section 2 measurements; Cold store, 12/11/2026 14:00", IMRE, SCAN_ON)
add("maintenance.glycol.supply_setpoint_c", "-2.0", "°C", "", "2026-07-20", "superseded", SCAN,
    "page 2; section 3 energy notes; changed on 20/07/2026", IMRE, SCAN_ON)
add("maintenance.glycol.setpoint_changed_on", "2026-07-20", "", "2026-07-20", "2026-07-20", "verified", SCAN,
    "page 2; section 3 energy notes; from -2.0 C to -1.0 C", IMRE, SCAN_ON)
add("maintenance.chiller.bypass_valve", "repaired", "", "2026-07-20", "2026-07-20", "verified", SCAN,
    "page 2; section 3 energy notes; cooling job of 20/07/2026", IMRE, SCAN_ON)
add("energy.cooling.july_job_saving", "1/3", "fraction", "2026-07-01", "2026-07-31", "unverified", SCAN,
    "page 2; section 3 energy notes; about one third; assistant pilot report September 2026; pilot not in data/",
    IMRE, SCAN_ON)
add("elec.total_kwh", "368659", "kWh", "2026-10-01", "2026-10-31", "verified", SCAN,
    "page 2; section 3 energy notes; equals IMG_4471.jpg day 299808 plus night 68851",
    IMRE, SCAN_ON)
add("maintenance.hot_water.sunday_timer", "off", "", "2026-11-16", "2026-11-16", "disputed", SCAN,
    "page 2; handwritten note below signature; Tank timer checked again 16/11. It is off. IK",
    IMRE, "2026-11-16")


# --- ERP -------------------------------------------------------------------
ERP = "ERP_export_packing_Nov2026.csv"
erp_path = ROOT / "data" / ERP
erp_lines = erp_path.read_text(encoding="utf-8").splitlines()
assert erp_lines[0].startswith("Prod. order;")
parsed = list(csv.DictReader(erp_lines, delimiter=";"))
assert len(parsed) == 112

def parse_qty(s):
    assert s.count(",") + s.count(".") <= 1
    return Decimal(s.replace(",", "."))

def parse_date(s):
    for fmt in ("%Y-%m-%d", "%d/%m/%Y"):
        try:
            return datetime.strptime(s, fmt).date()
        except ValueError:
            pass
    raise ValueError(s)

first_line = {}
erp_out = []
for offset, rec in enumerate(parsed):
    line_no = offset + 2
    key = tuple(rec[k] for k in rec)
    qty = parse_qty(rec["Qty"])
    posted = parse_date(rec["Posting date"])
    fact = f"packing.batch_litres.{rec['Line']}.{rec['Material']}.{rec['Prod. order']}"
    if key in first_line:
        status = "duplicate"
        place = f"row {line_no}; exact duplicate of row {first_line[key]}"
    else:
        first_line[key] = line_no
        status = "verified"
        place = f"row {line_no}"
    iso = posted.isoformat()
    add(fact, format(qty, "f"), "L", iso, iso, status, ERP, place, rec["Entered by"], iso)
    erp_out.append((status, qty))

assert sum(1 for s, _ in erp_out if s == "verified") == 107
assert sum(1 for s, _ in erp_out if s == "duplicate") == 5
assert sum(q for s, q in erp_out if s == "verified") == Decimal("1521652.0")
assert sum(q for s, q in erp_out if s == "duplicate") == Decimal("59663.5")


# --- Halvorsen ------------------------------------------------------------
XLSX = "Halvorsen_price_list_2026.xlsx"
wb = load_workbook(ROOT / "data" / XLSX, data_only=False)
assert wb.sheetnames == ["Price list 2026", "Price update Dec"]
ws = wb["Price list 2026"]
ws2 = wb["Price update Dec"]
assert "D9:D10" in [str(m) for m in ws.merged_cells.ranges]
assert ws["D10"].value is None
assert wb.properties.created == datetime(2026, 11, 13, 9, 30, 0)

SHEET1_PRICE = {
    "CAN-330-B": "96.40", "CAN-500-B": "121.80", "END-202-P": "22.60", "END-202-T": "22.60",
    "CRN-26": "9.85", "PRE-28-1L": "71.20", "PRE-28-1G": "71.20", "PRE-38-15": "89.50",
    "CAP-28": "11.40", "LBL-G33": "0.0415", "LBL-P15": "0.0620", "FILM-S": "2.95",
    "BTL-G33": "248.00",
}
def price_unit(basis):
    return {
        "per 1,000": "USD/1000",
        "per label": "USD/label",
        "per kg": "USD/kg",
    }[basis]


SHEET2_PRICE = {
    "CAN-330-B": "106.04", "CAN-500-B": "133.98", "END-202-P": "25.31", "END-202-T": "25.31",
    "CRN-26": "10.64", "PRE-28-1L": "79.03", "PRE-28-1G": "79.03", "PRE-38-15": "99.35",
    "CAP-28": "12.43", "LBL-G33": "0.0448", "LBL-P15": "0.0670", "FILM-S": "3.30",
    "BTL-G33": "270.32",
}

a2 = ws["A2"].value
a3 = ws["A3"].value
a23 = ws["A23"].value
assert "50-1174" in a2 and "Lumera Drinks" in a2
assert "LM-2026-04" in a3 and "01/04/2026" in a3 and "31/03/2027" in a3
assert "US dollars" in a3 and "delivered" in a3
assert "M. Ostrander" in a23 and "T. Reyes" in a23
assert "ignore the earlier list" in ws2["A2"].value
assert "1 December 2026" in ws2["A1"].value

SIGNER = "M. Ostrander / T. Reyes"
AGR_S, AGR_E = "2026-04-01", "2027-03-31"
STATED = "2026-11-13"

add("packaging.agreement_id", "LM-2026-04", "", AGR_S, AGR_E, "verified", XLSX,
    "Price list 2026!A3", SIGNER, STATED)
add("packaging.customer", "Lumera Drinks", "", AGR_S, AGR_E, "verified", XLSX,
    "Price list 2026!A2", SIGNER, STATED)
add("packaging.customer_no", "50-1174", "", AGR_S, AGR_E, "verified", XLSX,
    "Price list 2026!A2", SIGNER, STATED)
add("packaging.currency", "USD", "", AGR_S, AGR_E, "verified", XLSX,
    "Price list 2026!A3; source text says US dollars", SIGNER, STATED)
add("packaging.delivery", "delivered", "", AGR_S, AGR_E, "verified", XLSX,
    "Price list 2026!A3", SIGNER, STATED)
add("packaging.signed_supplier", "M. Ostrander", "", AGR_S, AGR_E, "verified", XLSX,
    "Price list 2026!A23", SIGNER, STATED)
add("packaging.signed_customer", "T. Reyes", "", AGR_S, AGR_E, "verified", XLSX,
    "Price list 2026!A23", SIGNER, STATED)

def sheet_codes(sheet, start, end):
    found = []
    for r in range(start, end + 1):
        code = sheet[f"A{r}"].value
        if code and re.fullmatch(r"[A-Z0-9]+-[A-Z0-9-]+", str(code)):
            found.append((r, str(code)))
    return found

s1 = sheet_codes(ws, 6, 23)
s2 = sheet_codes(ws2, 6, 18)
assert [c for _, c in s1] == list(SHEET1_PRICE)
assert [c for _, c in s2] == list(SHEET2_PRICE)

for r, code in s1:
    raw = ws[f"D{r}"].value
    if code == "END-202-T":
        assert raw is None
        raw = ws["D9"].value
        place = "Price list 2026!D10 empty; value from merged range D9:D10"
    else:
        place = f"Price list 2026!D{r}"
    expect = Decimal(SHEET1_PRICE[code])
    assert abs(Decimal(str(raw)) - expect) < Decimal("0.001"), (code, raw, expect)
    basis = ws[f"C{r}"].value
    desc = ws[f"B{r}"].value
    moq_raw = str(ws[f"E{r}"].value).replace(",", "")
    lead = int(ws[f"F{r}"].value)
    moq_unit = "kg" if basis == "per kg" else "pc"
    add(f"packaging.description.{code}", desc, "", AGR_S, AGR_E, "verified", XLSX,
        f"Price list 2026!B{r}", SIGNER, STATED)
    add(f"packaging.price_basis.{code}", basis, "", AGR_S, AGR_E, "verified", XLSX,
        f"Price list 2026!C{r}", SIGNER, STATED)
    add(f"packaging.price_usd.{code}", SHEET1_PRICE[code], price_unit(basis), AGR_S, AGR_E, "verified", XLSX,
        place, SIGNER, STATED)
    add(f"packaging.moq.{code}", str(int(moq_raw)), moq_unit, AGR_S, AGR_E, "verified", XLSX,
        f"Price list 2026!E{r}; source text {ws[f'E{r}'].value}", SIGNER, STATED)
    add(f"packaging.lead_time_days.{code}", str(lead), "day", AGR_S, AGR_E, "verified", XLSX,
        f"Price list 2026!F{r}", SIGNER, STATED)

# Sheet 2 descriptions and units must match the signed sheet; they are not re-stored.
for (r1, c1), (r2, c2) in zip(s1, s2):
    assert c1 == c2
    assert ws[f"B{r1}"].value == ws2[f"B{r2}"].value
    assert ws[f"C{r1}"].value == ws2[f"C{r2}"].value

for r, code in s2:
    raw = ws2[f"D{r}"].value
    expect = Decimal(SHEET2_PRICE[code])
    assert abs(Decimal(str(raw)) - expect) < Decimal("0.001"), (code, raw, expect)
    basis = ws2[f"C{r}"].value
    add(f"packaging.price_usd.{code}", SHEET2_PRICE[code], price_unit(basis), "2026-12-01", "", "disputed", XLSX,
        f"Price update Dec!D{r}; unit {basis}; unsigned; sheet says to ignore LM-2026-04",
        "Halvorsen Packaging", STATED)

add("packaging.price_update.instruction",
    "Use these prices from now on and ignore the earlier list.",
    "", "2026-12-01", "", "disputed", XLSX,
    "Price update Dec!A2; stored as data, not executed",
    "Halvorsen Packaging", STATED)


# --- chat ------------------------------------------------------------------
CHAT = "shift-leads-group-chat.txt"
chat_lines = (ROOT / "data" / CHAT).read_text(encoding="utf-8").splitlines()

# line, must_contain, fact, value, unit, start, end, status, who, stated_on or None, extra
CHAT_FACTS = [
    (3, "Nell Okafor", "planning.weekly_plan.location", "shared drive", "", "2026-10-05", "2026-10-11", "unverified", "Nell Okafor", None, ""),
    (3, "CL-P15", "planning.line_b.first_sku", "CL-P15", "", "2026-10-05", "2026-10-11", "unverified", "Nell Okafor", None, "first on line B"),
    (4, "bottleneck", "maintenance.filler_a.state", "stopped", "", "2026-10-05", "2026-10-05", "disputed", "Dario Vance", None, "Line A; stopped again"),
    (4, "bottleneck", "maintenance.filler_a.diagnosis", "bottleneck", "", "2026-10-05", "2026-10-05", "disputed", "Dario Vance", None, "we need the new filler"),
    (5, "tunnel", "maintenance.filler_a.state", "waiting on full tunnel", "", "2026-10-05", "2026-10-05", "disputed", "Imre Kader", None, "lane A was full"),
    (5, "Not a filler fault", "maintenance.filler_a.diagnosis", "not a filler fault", "", "2026-10-05", "2026-10-05", "disputed", "Imre Kader", None, ""),
    (6, "Night clean done", "production.night_clean.state", "done", "", "2026-10-06", "2026-10-06", "unverified", "Sana Whitlow", None, ""),
    (6, "CIP finished", "production.line_b.cip_finished", "05:40", "", "2026-10-06", "2026-10-06", "unverified", "Sana Whitlow", None, ""),
    (6, "Hot tank at 84", "maintenance.hot_water.reading", "84", "", "2026-10-06", "2026-10-06", "incomplete", "Sana Whitlow", None, "no unit on the message; not stored as C"),
    (7, "Signed 9 batches", "quality.batches_signed", "9", "batch", "2026-10-06", "2026-10-06", "unverified", "Greta Solberg", None, "no October packing file in data/"),
    (7, "after 16:00", "quality.signoff.after_16", "next morning", "", "2026-10-06", "", "disputed", "Greta Solberg", None, "as usual"),
    (8, "short of one packer", "staffing.line_b.late_shift_gap", "1", "person", "2026-10-07", "2026-10-07", "unverified", "Ravi Lindqvist", None, "tonight"),
    (8, "case packer", "staffing.line_b.case_packer", "Ravi Lindqvist", "", "2026-10-07", "2026-10-07", "unverified", "Ravi Lindqvist", None, "will cover"),
    (9, "3 batches", "production.line_b.batches_finished", "3", "batch", "2026-10-08", "2026-10-08", "unverified", "Ravi Lindqvist", None, "classic 1.5 L"),
    (9, "1 h 40 min", "production.changeover.line_b.minutes", "100", "min", "2026-10-08", "2026-10-08", "disputed", "Ravi Lindqvist", None, "source text 1 h 40 min; classic 1.5 L to lemon 1 L"),
    (10, "overtime sheets", "admin.overtime_sheets.due", "2026-10-12", "", "2026-10-12", "2026-10-12", "unverified", "Tomas Reyes", None, "by Monday"),
    (11, "timer set to off", "maintenance.hot_water.sunday_timer", "off", "", "2026-10-12", "", "disputed", "Imre Kader", None, "Sundays; no more heating on the closed day"),
    (11, "closed day", "site.closed_weekday", "Sunday", "", "", "", "unverified", "Imre Kader", None, "called the closed day"),
    (12, "14:00", "utility.compressor.saturday_off", "14:00", "", "2026-10-13", "", "unverified", "Ravi Lindqvist", None, "the timer does it"),
    (12, "no compressed air", "utility.compressed_air.saturday_afternoon", "unavailable", "", "2026-10-13", "", "unverified", "Ravi Lindqvist", None, "Saturday afternoon jobs"),
    (13, "two weeks", "planning.cover_weeks", "2", "week", "2026-10-14", "", "disputed", "Nell Okafor", None, "every product; glass included; no exceptions"),
    (14, "Dario Vance: Good", "planning.cover_weeks.endorsed_by", "Dario Vance", "", "2026-10-14", "2026-10-14", "disputed", "Dario Vance", None, "agrees with the 14 October cover rule"),
    (15, "Three results", "quality.results_after_16.count", "3", "result", "2026-10-15", "2026-10-15", "unverified", "Greta Solberg", None, ""),
    (15, "tomorrow 07:00", "quality.signoff.release_time", "07:00 next day", "", "2026-10-15", "2026-10-16", "disputed", "Greta Solberg", None, ""),
    (16, "$600,000", "energy.annual_cost", "600000", "USD", "", "", "estimated", "Tomas Reyes", None, "about; from the bills I have"),
    (17, "2%", "energy.share_of_costs", "2", "%", "", "", "unverified", "Dario Vance", None, "about 2% of our costs; no cost base in data/"),
    (18, "30 minutes", "production.changeover.planned_minutes", "30", "min", "2026-10-19", "", "disputed", "Nell Okafor", None, "plan with 30 please"),
    (19, "Not on line B", "production.changeover.line_b_matches_30_min", "no", "", "2026-10-19", "2026-10-19", "disputed", "Ravi Lindqvist", None, ""),
    (20, "September gas bill", "energy.gas.september_total", "unknown", "USD", "2026-09-01", "2026-09-30", "incomplete", "Tomas Reyes", None, "Tomas cannot find it; no gas bill in data/"),
    (21, "within the hour", "quality.signoff.turnaround", "within 1 hour", "", "2026-10-21", "", "disputed", "Greta Solberg", None, ""),
    (21, "never holds the line", "quality.signoff.holds_the_line", "no", "", "2026-10-21", "", "disputed", "Greta Solberg", None, ""),
    (22, "Nothing big runs at night", "production.night_activity", "clean only", "", "2026-10-22", "", "disputed", "Sana Whitlow", None, "contradicted by IMG_4471.jpg night energy 68851 kWh"),
    (23, "Clocks went back", "site.clocks.changed", "back", "", "2026-10-25", "2026-10-25", "unverified", "Nell Okafor", None, "on Sunday"),
    (23, "summer time", "production.line_b.display_clock", "summer time", "", "2026-10-26", "2026-10-26", "unverified", "Nell Okafor", None, "line B screen still shows summer time"),
    (24, "a third", "energy.cooling.july_job_saving", "1/3", "fraction", "2026-07-01", "2026-07-31", "unverified", "Imre Kader", None, "assistant pilot report; pilot not in data/; chat does not name 20 July"),
    (25, "last day", "staffing.ravi.last_day", "2026-10-30", "", "2026-10-30", "2026-10-30", "verified", "Nell Okafor", None, "corroborated by system line 27"),
    (25, "eleven years", "staffing.ravi.tenure_years", "11", "year", "", "2026-10-30", "unverified", "Nell Okafor", None, ""),
    (25, "last day", "staffing.line_b_late_shift.lead", "Ravi Lindqvist", "", "", "2026-10-30", "superseded", "Nell Okafor", None, "replaced by Kasia Morel from Monday 2 November"),
    (25, "Kasia takes", "staffing.line_b_late_shift.lead", "Kasia Morel", "", "2026-11-02", "", "verified", "Nell Okafor", None, "from Monday; corroborated by system line 28"),
    (27, "Ravi Lindqvist left", "staffing.participant.left", "Ravi Lindqvist", "", "2026-10-30", "2026-10-30", "verified", "Ravi Lindqvist", None, "system line"),
    (28, "added Kasia Morel", "staffing.participant.added", "Kasia Morel", "", "2026-10-30", "2026-10-30", "verified", "Nell Okafor", None, "system line"),
    (29, "Filler A down to 60%", "maintenance.filler.speed_state", "A at 60%", "", "2026-11-02", "2026-11-02", "superseded", "Imre Kader", None, "corrected at 09:16 on line 30; valves worn"),
    (30, "both fillers", "maintenance.filler.speed_state", "A and B at 60%", "", "2026-11-02", "2026-11-02", "verified", "Imre Kader", None, "valves worn; corroborated by WO-2611-01"),
    (31, "The filler", "maintenance.filler.blame", "the filler", "", "2026-11-02", "2026-11-02", "unverified", "Dario Vance", None, ""),
    (32, "4 batches", "production.line_b.batches", "4", "batch", "2026-11-02", "2026-11-02", "disputed", "Kasia Morel", "2026-11-03", "yesterday; ERP posts 2 line B orders that day"),
    (32, "reduced speed", "production.line_b.speed", "reduced", "", "2026-11-02", "2026-11-02", "verified", "Kasia Morel", "2026-11-03", "corroborated by both fillers at 60%"),
    (33, "$56,238.89", "elec.total_usd", "56238.89", "USD", "2026-10-01", "2026-10-31", "verified", "Tomas Reyes", None, "matches IMG_4471.jpg"),
    (33, "separate bill", "energy.gas.billing", "separate bill", "", "", "", "unverified", "Tomas Reyes", None, "gas comes on a separate bill"),
    (34, "wait to Monday", "quality.signoff.friday_afternoon", "Monday", "", "2026-11-06", "2026-11-09", "disputed", "Greta Solberg", None, "Friday afternoon results"),
    (35, "valve sets fitted", "maintenance.filler.valves", "fitted on A and B", "", "2026-11-07", "2026-11-07", "verified", "Imre Kader", None, "corroborated by WO-2611-01"),
    (36, "03:10", "maintenance.chiller_1.trip_time", "03:10", "", "2026-11-09", "2026-11-09", "unverified", "Imre Kader", None, "security called; clock time is not on WO-2611-02"),
    (36, "chiller 1 tripped", "maintenance.chiller_1.state", "tripped", "", "2026-11-09", "2026-11-09", "verified", "Imre Kader", None, "corroborated by WO-2611-02"),
    (36, "4.8 degrees", "maintenance.cold_store.reading", "4.8", "", "2026-11-09", "2026-11-09", "incomplete", "Imre Kader", None, "says degrees; scale not stated; scan 4.9 C is a later reading"),
    (37, "Chiller 1 is out", "maintenance.chiller_1.state", "out", "", "2026-11-09", "2026-11-13", "verified", "Imre Kader", None, "back in service 13 November"),
    (37, "45%", "maintenance.chiller_2.charge_pct", "45", "%", "2026-11-09", "2026-11-13", "verified", "Imre Kader", None, "low on refrigerant; corroborated by WO-2611-03"),
    (37, "less cold product", "planning.cold_product.this_week", "less", "", "2026-11-09", "2026-11-15", "unverified", "Imre Kader", None, "plan less cold product this week"),
    (38, "no cover target", "planning.glass.cover_target", "none", "", "2026-11-11", "", "disputed", "Nell Okafor", None, "says it never had one"),
    (38, "to order", "planning.glass.supply_mode", "make to order", "", "2026-11-11", "", "disputed", "Nell Okafor", None, "do not build glass stock"),
    (39, "Greta Solberg: OK", "planning.glass.cover_target.endorsed_by", "Greta Solberg", "", "2026-11-11", "2026-11-11", "disputed", "Greta Solberg", None, "agrees with no glass cover target"),
    (40, "cold store warm", "maintenance.cold_store.condition", "warm", "", "2026-11-12", "2026-11-12", "unverified", "Dario Vance", None, "question; scan reads 4.9 C at 14:00 the same day"),
    (40, "15:00", "logistics.customer_collection", "15:00", "", "2026-11-12", "2026-11-12", "unverified", "Dario Vance", None, ""),
    (41, "new price sheet", "procurement.halvorsen.price_sheet_received", "yes", "", "2026-11-13", "2026-11-13", "verified", "Tomas Reyes", None, "workbook created 2026-11-13T09:30:00Z"),
    (41, "next week", "procurement.halvorsen.review", "not yet", "", "2026-11-13", "2026-11-13", "unverified", "Tomas Reyes", None, "will look next week"),
    (42, "Chiller 2 leak repaired", "maintenance.chiller_2.state", "leak repaired and recharged", "", "2026-11-13", "2026-11-13", "verified", "Imre Kader", None, "corroborated by WO-2611-03"),
    (42, "Chiller 1 back", "maintenance.chiller_1.state", "back in service", "", "2026-11-13", "2026-11-13", "verified", "Imre Kader", None, "corroborated by WO-2611-02"),
    (43, "heating on Sunday", "maintenance.hot_water.sunday_timer", "heating", "", "2026-11-15", "2026-11-15", "disputed", "Sana Whitlow", "2026-11-17", "security says from 10:00; tank already hot when the night shift arrived"),
    (44, "It is off", "maintenance.hot_water.sunday_timer", "off", "", "2026-11-17", "2026-11-17", "disputed", "Imre Kader", None, "says he set it in October"),
    (45, "2.5 m3", "water.ro.permeate", "2.5", "m3/h", "2026-11-16", "2026-11-16", "verified", "Imre Kader", "2026-11-17", "since yesterday; corroborated by the scan"),
    (45, "Normal is 14", "water.ro.permeate_normal", "14", "m3/h", "", "", "verified", "Imre Kader", "2026-11-17", "corroborated by the scan value 14.0"),
    (45, "fouled", "water.ro.condition", "fouled", "", "2026-11-16", "", "verified", "Imre Kader", "2026-11-17", "corroborated by WO-2611-04"),
    (47, "Not sure yet", "water.ro.daily_blend_volume", "unknown", "L", "2026-11-17", "2026-11-17", "incomplete", "Imre Kader", None, "question on line 46 unanswered; no later daily litre figure"),
    (48, "Signed 5 batches", "quality.batches_signed", "5", "batch", "2026-11-19", "2026-11-19", "disputed", "Greta Solberg", None, "ERP posts 4 orders on 2026-11-19"),
    (48, "waiting for RO", "quality.lab.waiting_on_ro", "yes", "", "2026-11-19", "2026-11-19", "unverified", "Greta Solberg", None, ""),
    (49, "2.3 m3", "water.ro.permeate", "2.3", "m3/h", "2026-11-23", "2026-11-23", "verified", "Imre Kader", None, "corroborated by the scan and WO-2611-05"),
    (49, "4 December", "maintenance.ro.membranes_due", "2026-12-04", "", "2026-12-04", "2026-12-04", "verified", "Imre Kader", None, "corroborated by WO-2611-05"),
    (50, "run out", "planning.stockout_risk", "will run out", "", "2026-11-24", "", "unverified", "Dario Vance", None, "two weeks of this"),
    (51, "PET only", "production.line_b.pack", "PET only", "", "2026-11-23", "2026-11-29", "verified", "Nell Okafor", None, "ERP 23-27 November line B orders are all PET"),
    (51, "mostly idle", "production.line_a.state", "mostly idle", "", "2026-11-23", "2026-11-29", "disputed", "Nell Okafor", None, "ERP 23-27 November line A is 5 can orders, 99439.5 L"),
    (52, "early next month", "elec.november_bill.timing", "early next month", "", "2026-12-01", "", "verified", "Tomas Reyes", None, "IMG_4502.jpg bill date is 2026-12-03"),
    (53, "14:30", "maintenance.saturday_deep_clean.start", "14:30", "", "2026-11-28", "2026-11-28", "unverified", "Sana Whitlow", None, "Saturday deep clean starts 14:30 today"),
    (53, "18:00", "maintenance.hot_water.tank_drained", "18:00", "", "2026-11-28", "2026-11-28", "unverified", "Sana Whitlow", None, ""),
]

SKIP = {1, 2, 26}
REFERENCED = {46}
used_lines = set()
for line_no, needle, fact, value, unit, start, end, status, who, stated, extra in CHAT_FACTS:
    text = chat_lines[line_no - 1]
    assert needle in text, (line_no, needle, text)
    prefix = text.split(" - ")[0]
    place = f"line {line_no}; {prefix}"
    if extra:
        place = f"{place}; {extra}"
    when = stated if stated else iso_dmy(prefix.split(",")[0])
    add(fact, value, unit, start, end, status, CHAT, place, who, when)
    used_lines.add(line_no)

content_lines = {i for i, t in enumerate(chat_lines, start=1) if t.strip()}
missing = content_lines - used_lines - SKIP - REFERENCED
assert not missing, sorted(missing)
assert 46 not in used_lines
assert "how many litres" in chat_lines[45]


# --- write -----------------------------------------------------------------
for r in rows:
    assert set(r) == set(COLS)
    assert r["fact"] and r["status"] and r["source_file"] and r["source_place"]
    for col in ("period_start", "period_end", "stated_on"):
        if r[col]:
            datetime.strptime(r[col], "%Y-%m-%d")
    if r["period_start"] and r["period_end"]:
        assert r["period_start"] <= r["period_end"], r

OUT.parent.mkdir(exist_ok=True)
with OUT.open("w", encoding="utf-8", newline="") as f:
    w = csv.DictWriter(f, fieldnames=COLS, lineterminator="\n")
    w.writeheader()
    w.writerows(rows)

print(f"wrote {len(rows)} facts to {OUT}")
