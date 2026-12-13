"""Parsers, refusals, and order independence. OCR cases skip without Tesseract."""

from __future__ import annotations

import csv
import os
import shutil
from decimal import Decimal
from pathlib import Path

import pytest
from openpyxl import Workbook

from ingester.parsers.chat_txt import parse_chat
from ingester.parsers.erp_csv import parse_erp
from ingester.pipeline import run
from ingester.locale_parse import parse_number
from ingester.schema import Refuse

ROOT = Path(__file__).resolve().parents[1]


def write(path: Path, text: str) -> None:
    path.write_text(text, encoding="utf-8", newline="\n")


def rows_of(path: Path) -> list[dict]:
    with path.open(encoding="utf-8", newline="") as handle:
        return list(csv.DictReader(handle))


def facts(path: Path) -> list[dict]:
    return [row for row in rows_of(path) if row["fact"] != "file"]


def summaries(path: Path) -> list[dict]:
    return [row for row in rows_of(path) if row["fact"] == "file"]


def erp(order, material, line, when, qty, uom="L") -> str:
    return f"{order};{material};{line};{when};{qty};{uom}\n"


ERP_HEADER = "Prod. order;Material;Line;Posting date;Qty;UoM\n"


def test_comma_decimal_needs_no_dot_sibling():
    assert parse_number("19896,0") == Decimal("19896.0")
    assert parse_number("12,45") == Decimal("12.45")
    assert parse_number("19,896.50") == Decimal("19896.50")
    assert parse_number("19.896,50") == Decimal("19896.50")
    with pytest.raises(Refuse):
        parse_number("19,896")
    assert parse_number("19,896", "dot") == Decimal("19896")


def test_european_erp_and_us_erp(tmp_path: Path):
    eu = tmp_path / "eu.csv"
    write(eu, "Order;Material;Line;Date;Qty;UoM\n"
          "PO-1;SKU-1;A;15/03/2026;19896,0;L\n"
          "PO-2;SKU-2;B;16/03/2026;9937,5;L\n")
    got = parse_erp(eu)
    assert sum(Decimal(row["value"]) for row in got) == Decimal("29833.5")
    assert {row["period_start"] for row in got} == {"2026-03-15", "2026-03-16"}

    us = tmp_path / "us.csv"
    write(us, "Order,Material,Line,Date,Qty,UoM\n"
          "PO-1,SKU-1,A,03/15/2026,10.5,L\n"
          "PO-2,SKU-2,B,03/21/2026,2.0,L\n")
    got = parse_erp(us)
    assert {row["period_start"] for row in got} == {"2026-03-15", "2026-03-21"}

    mixed = tmp_path / "mixed.csv"
    write(mixed, "Order;Material;Line;Date;Qty;UoM\n"
          "PO-1;SKU-1;A;15/03/2026;19878.0;L\n"
          "PO-2;SKU-2;B;16/03/2026;9937,5;L\n")
    got = parse_erp(mixed)
    assert sum(Decimal(row["value"]) for row in got) == Decimal("29815.5")


def test_ambiguous_dates_and_numbers_refuse(tmp_path: Path):
    dates = tmp_path / "dates.csv"
    write(dates, ERP_HEADER + erp("PO-1", "SKU-1", "A", "03/04/2026", "10.0")
          + erp("PO-2", "SKU-2", "B", "04/05/2026", "11.0"))
    with pytest.raises(Refuse, match="slash"):
        parse_erp(dates)

    numbers = tmp_path / "numbers.csv"
    write(numbers, ERP_HEADER.replace("Posting date", "Date")
          + "PO-1;SKU-1;A;2026-03-15;19,896;L\n"
          + "PO-2;SKU-2;B;2026-03-16;20,000;L\n")
    with pytest.raises(Refuse, match="ambiguous number"):
        parse_erp(numbers)


def test_missing_column_and_duplicate(tmp_path: Path):
    broken = tmp_path / "broken.csv"
    write(broken, "Order;Date;Qty\nPO-1;15/03/2026;10,0\n")
    with pytest.raises(Refuse, match="missing required columns"):
        parse_erp(broken)

    header_only = tmp_path / "empty.csv"
    write(header_only, ERP_HEADER)
    with pytest.raises(Refuse, match="no data rows"):
        parse_erp(header_only)

    dup = tmp_path / "dup.csv"
    body = erp("PO-1", "SKU-1", "A", "15/03/2026", "10.5")
    write(dup, ERP_HEADER + body + body)
    got = parse_erp(dup)
    assert [row["status"] for row in got] == ["verified", "duplicate"]
    assert "row 2" in got[1]["source_place"]


BILL = """\
NORTH GRID Electricity bill
Account number: 10-10-10
Meter: EL-1
Bill date: 05/11/2026
Billing period: 01/10/2026 to 31/10/2026 (31 days)
Day 1000 1500 kWh A
Night 200 450 kWh A
Maximum demand 10 kW R
Day energy 07:00-24:00 500 kWh $0.10/kWh $50.00
Night energy 00:00-07:00 250 kWh $0.05/kWh $12.50
Standing charge 31 days $1.00/day $31.00
Demand charge 10 kW $2.00/kW $20.00
Total due $113.50
Please pay by 26/11/2026. Previous balance $0.00.
"""


def test_bill_text_balances_and_refuses_bad_type():
    from ingester.parsers.bill_image import parse_bill_text

    got = parse_bill_text(BILL, "bill.jpg")
    total = next(row for row in got if row["fact"] == "elec.total_usd")
    assert total["value"] == "113.5" or Decimal(total["value"]) == Decimal("113.50")
    assert total["status"] == "verified"
    assert total["unit"] == "USD"
    assert "$ inferred as USD" in total["source_place"]

    bad = BILL.replace("kWh A", "kWh X", 1)
    with pytest.raises(Refuse, match="read type"):
        parse_bill_text(bad, "bill.jpg")
    garbled = BILL.replace("Night 200 450 kWh A", "Night 200 450 kWh l=")
    with pytest.raises(Refuse, match="read type"):
        parse_bill_text(garbled, "bill.jpg")
    wrong = BILL.replace("Total due $113.50", "Total due $999.00")
    with pytest.raises(Refuse, match="arithmetic"):
        parse_bill_text(wrong, "bill.jpg")
    assert "l=" not in (ROOT / "ingester" / "parsers" / "bill_image.py").read_text(encoding="utf-8")


def test_eur_price_list_and_inheritance(tmp_path: Path):
    from ingester.parsers.price_xlsx import parse_workbook

    book = Workbook()
    sheet = book.active
    sheet.title = "List"
    sheet["A1"] = "Prices in EUR, valid 15/03/2026 to 16/03/2027."
    sheet["A2"] = "Code"
    sheet["B2"] = "Description"
    sheet["C2"] = "Unit"
    sheet["D2"] = "Price"
    sheet["A3"] = "CAN-1"
    sheet["B3"] = "Can"
    sheet["C3"] = "per 1,000"
    sheet["D3"] = 12.5
    path = tmp_path / "eur.xlsx"
    book.save(path)
    got = parse_workbook(path)
    price = next(row for row in got if row["fact"] == "packaging.price_usd.CAN-1")
    assert price["unit"].startswith("EUR")
    assert price["unit"].endswith("/1000")
    assert price["status"] == "unverified"
    assert price["period_start"] == "2026-03-15"
    assert price["period_end"] == "2027-03-16"

    both = Workbook()
    first = both.active
    first.title = "Signed"
    first["A1"] = "Prices in EUR. Signed A. Example."
    first["A2"] = "Code"
    first["B2"] = "Unit"
    first["C2"] = "Price"
    first["A3"] = "CAN-1"
    first["B3"] = "per 1,000"
    first["C3"] = 10
    second = both.create_sheet("Update")
    second["A1"] = "Price ($)"
    second["A2"] = "Code"
    second["B2"] = "Unit"
    second["C2"] = "Price ($)"
    second["A3"] = "CAN-1"
    second["B3"] = "per 1,000"
    second["C3"] = 11
    inherited = tmp_path / "inherit.xlsx"
    both.save(inherited)
    got = parse_workbook(inherited)
    units = {row["unit"] for row in got if row["fact"].startswith("packaging.price")}
    assert units == {"EUR/1000"}

    clash = Workbook()
    left = clash.active
    left.title = "A"
    left["A1"] = "Prices in US dollars"
    left["A2"] = "Code"
    left["B2"] = "Unit"
    left["C2"] = "Price"
    left["A3"] = "CAN-1"
    left["B3"] = "per 1,000"
    left["C3"] = 10
    right = clash.create_sheet("B")
    right["A1"] = "Prices in CAD"
    right["A2"] = "Code"
    right["B2"] = "Unit"
    right["C2"] = "Price"
    right["A3"] = "CAN-1"
    right["B3"] = "per 1,000"
    right["C3"] = 12
    clash_path = tmp_path / "clash.xlsx"
    clash.save(clash_path)
    with pytest.raises(Refuse, match="currenc"):
        parse_workbook(clash_path)


def test_formula_and_unknown_workbook(tmp_path: Path):
    from ingester.parsers.price_xlsx import parse_workbook

    book = Workbook()
    sheet = book.active
    sheet["A1"] = "Prices in USD"
    sheet["A2"] = "Code"
    sheet["B2"] = "Unit"
    sheet["C2"] = "Price"
    sheet["A3"] = "CAN-1"
    sheet["B3"] = "per 1,000"
    sheet["C3"] = "=1+1"
    path = tmp_path / "formula.xlsx"
    book.save(path)
    with pytest.raises(Refuse, match="formula"):
        parse_workbook(path)

    empty_price = Workbook()
    sheet = empty_price.active
    sheet["A1"] = "Prices in USD"
    sheet["A2"] = "Code"
    sheet["B2"] = "Unit"
    sheet["C2"] = "Price"
    sheet["A3"] = "CAN-1"
    sheet["B3"] = "per 1,000"
    sheet["C3"] = None
    path = tmp_path / "none.xlsx"
    empty_price.save(path)
    with pytest.raises(Refuse, match="missing price"):
        parse_workbook(path)

    notes = Workbook()
    notes.active["A1"] = "See the other file."
    path = tmp_path / "notes.xlsx"
    notes.save(path)
    with pytest.raises(Refuse, match="unknown layout"):
        parse_workbook(path)


def test_chat_correction_and_non_chat(tmp_path: Path):
    path = tmp_path / "chat.txt"
    write(path, "\n".join([
        "Plant chat",
        "26/10/2026, 08:00 - Ada North: Clocks went back on Sunday.",
        "02/11/2026, 09:14 - Ada North: Filler A down to 60% speed.",
        "02/11/2026, 09:16 - Ada North: Sorry, both fillers, A and B. Both at 60%.",
        "14/10/2026, 07:58 - Bea West: Every product keeps two weeks of cover.",
        "11/11/2026, 07:55 - Bea West: Glass has no cover target.",
        "19/10/2026, 07:40 - Bea West: A changeover is 30 minutes.",
        "19/10/2026, 07:52 - Cal East: Not on line B it isn't.",
        "06/10/2026, 05:55 - Sana West: Hot tank at 84.",
    ]) + "\n")
    got = parse_chat(path)
    filler = [row for row in got if row["fact"] == "maintenance.filler.speed_state"]
    assert any(row["status"] == "superseded" and "60" in row["value"] for row in filler)
    assert any("A and B" in row["value"] and row["status"] != "superseded" for row in filler)
    covers = [row for row in got if "cover" in row["fact"]]
    assert {row["value"] for row in covers} == {"2", "none"}
    assert any(row["value"] == "84" and row["status"] == "incomplete" and row["unit"] == "" for row in got)

    blank = tmp_path / "blank.txt"
    write(blank, "   \n")
    with pytest.raises(Refuse):
        parse_chat(blank)
    prose = tmp_path / "prose.txt"
    write(prose, "Hello\nThis is not a chat.\n")
    with pytest.raises(Refuse, match="chat"):
        parse_chat(prose)


def test_sunday_timer_negation_and_context(tmp_path: Path):
    path = tmp_path / "chat.txt"
    write(path, "\n".join([
        "Plant chat",
        "12/10/2026, 08:45 - Imre Kader: Hot-water tank timer set to off on Sundays again. No more heating on the closed day.",
        "13/10/2026, 13:50 - Ravi Lindqvist: FYI the compressors go off at 14:00 on Saturday. The timer does it.",
        "17/11/2026, 05:52 - Sana Whitlow: Hot-water tank was already hot. Security says it was heating on Sunday from 10 in the morning. I thought the timer was off?",
    ]) + "\n")
    got = [row for row in parse_chat(path) if row["fact"] == "maintenance.hot_water.sunday_timer"]
    by_day = {row["period_start"]: row for row in got}
    assert set(by_day) == {"2026-10-12", "2026-11-17"}
    assert by_day["2026-10-12"]["value"] == "off"
    assert by_day["2026-11-17"]["value"] == "heating"
    assert all(row["stated_by"] != "Ravi Lindqvist" for row in got)


def test_folder_refusals_and_idempotency(tmp_path: Path):
    folder = tmp_path / "in"
    folder.mkdir()
    write(folder / "notes.txt", "Hello\nThis is not a chat.\n")
    (folder / "blob.bin").write_bytes(b"\x00\x01")
    (folder / "sheet.docx").write_bytes(b"PK\x00not-a-workbook")
    (folder / "bad.jpg").write_bytes(b"this is not a jpeg")
    out = tmp_path / "out.csv"
    assert run(folder, out) == 0
    summary = {row["source_file"]: row for row in summaries(out)}
    assert set(summary) == {"notes.txt", "blob.bin", "sheet.docx", "bad.jpg"}
    assert all(row["status"] == "refused" and row["value"] == "0" for row in summary.values())
    assert facts(out) == []

    empty = tmp_path / "empty"
    empty.mkdir()
    empty_out = tmp_path / "empty.csv"
    assert run(empty, empty_out) == 0
    assert rows_of(empty_out) == []

    first = tmp_path / "a"
    second = tmp_path / "b"
    for directory, names in ((first, ("m.csv", "z.txt")), (second, ("z.txt", "m.csv"))):
        directory.mkdir()
        write(directory / "m.csv", "Order;Material;Line;Date;Qty;UoM\n"
              "PO-1;SKU-1;A;15/03/2026;19896,0;L\n")
        write(directory / "z.txt", "26/10/2026, 08:00 - Ada North: Clocks went back.\n"
              "02/11/2026, 09:14 - Ada North: Filler A down to 60% speed.\n"
              "02/11/2026, 09:16 - Ada North: Sorry, both fillers, A and B. Both at 60%.\n")
    out1 = tmp_path / "1.csv"
    out2 = tmp_path / "2.csv"
    run(first, out1)
    run(first, tmp_path / "1b.csv")
    run(second, out2)
    assert out1.read_bytes() == (tmp_path / "1b.csv").read_bytes()
    assert out1.read_bytes() == out2.read_bytes()

    renamed = tmp_path / "renamed"
    renamed.mkdir()
    write(renamed / "omega.csv", (first / "m.csv").read_text(encoding="utf-8"))
    out3 = tmp_path / "3.csv"
    run(renamed, out3)

    def payload(path: Path) -> list:
        return sorted(
            (row["fact"], row["value"], row["status"], row["period_start"])
            for row in facts(path)
        )
    assert [item for item in payload(out3) if item[0].startswith("packing")] == [
        item for item in payload(out1) if item[0].startswith("packing")
    ]
    assert payload(out1) != []


def test_ocr_module_imports_pymupdf():
    source = (ROOT / "ingester" / "ocr.py").read_text(encoding="utf-8")
    assert "import fitz" not in source
    assert "import pymupdf" in source


def test_work_order_separators_and_open_period(tmp_path: Path):
    from ingester.parsers.report_pdf import parse_report_text

    text = "\n".join([
        "Maintenance report",
        "Report date: 23/11/2026",
        "1. Work orders this month",
        "WO-100 15/02/2026 Pump Seal worn Closed 16/02/2026",
        "WO-200 = 23/11/2026 RO unit CIP 20/11 no gain Open",
        "WO-201 | 24/11/2026 Tank Reset Open",
        "WO-202 : 25/11/2026 Valve Seated Open",
        "WO-203 ; 26/11/2026 Motor Checked Open",
        "WO-204 \u00a9 27/11/2026 Screen Replaced Open",
    ])
    got = parse_report_text(text, "report.pdf")
    assert any(row["fact"] == "maintenance.wo.WO-200.opened" for row in got)
    opened = next(row for row in got if row["fact"] == "maintenance.wo.WO-200.status")
    assert opened["value"] == "Open"
    assert opened["period_start"] == "2026-11-23"
    assert opened["period_end"] == ""
    closed = next(row for row in got if row["fact"] == "maintenance.wo.WO-100.status")
    assert closed["value"] == "Closed"
    assert closed["period_end"] == "2026-02-16"
    for ident in ("WO-201", "WO-202", "WO-203", "WO-204"):
        row = next(item for item in got if item["fact"] == f"maintenance.wo.{ident}.status")
        assert row["value"] == "Open"
        assert row["period_end"] == ""


def test_moq_unit_and_thousands(tmp_path: Path):
    from ingester.parsers.price_xlsx import parse_workbook

    book = Workbook()
    sheet = book.active
    sheet.title = "List"
    sheet["A1"] = "Prices in USD"
    sheet["A2"] = "Code"
    sheet["B2"] = "Unit"
    sheet["C2"] = "Price"
    sheet["D2"] = "Min. order"
    sheet["A3"] = "CAN-1"
    sheet["B3"] = "per 1,000"
    sheet["C3"] = 96.40
    sheet["D3"] = "50,000"
    sheet["A4"] = "LBL-1"
    sheet["B4"] = "per label"
    sheet["C4"] = 0.0415
    sheet["D4"] = "100,000"
    sheet["A5"] = "FILM-1"
    sheet["B5"] = "per kg"
    sheet["C5"] = 2.95
    sheet["D5"] = "500"
    path = tmp_path / "moq.xlsx"
    book.save(path)
    got = parse_workbook(path)
    units = {row["fact"]: (row["value"], row["unit"]) for row in got if row["fact"].startswith("packaging.moq.")}
    assert units["packaging.moq.CAN-1"] == ("50000", "pc")
    assert units["packaging.moq.LBL-1"] == ("100000", "pc")
    assert units["packaging.moq.FILM-1"] == ("500", "kg")

    bare = Workbook()
    sheet = bare.active
    sheet["A1"] = "Prices in USD"
    sheet["A2"] = "Code"
    sheet["B2"] = "Unit"
    sheet["C2"] = "Price"
    sheet["D2"] = "Min. order"
    sheet["A3"] = "CAN-1"
    sheet["B3"] = "per 1,000"
    sheet["C3"] = 10
    sheet["D3"] = "19,896"
    path = tmp_path / "ambiguous.xlsx"
    bare.save(path)
    got = parse_workbook(path)
    assert any(row["fact"] == "packaging.price_usd.CAN-1" for row in got)
    assert not any(row["fact"].startswith("packaging.moq.") for row in got)


def test_text_layer_report(tmp_path: Path):
    pymupdf = pytest.importorskip("pymupdf")
    doc = pymupdf.open()
    page = doc.new_page()
    page.insert_text((72, 72), (
        "Maintenance report\n"
        "Prepared by: Ada North\n"
        "Report date: 15/02/2026\n"
        "1. Work orders this month\n"
        "WO-100 15/02/2026 Pump Seal worn Closed 16/02/2026\n"
        "2. Measurements\n"
        "RO permeate flow, normal 14.0 m3/h\n"
    ))
    path = tmp_path / "report.pdf"
    doc.save(path)
    doc.close()
    folder = tmp_path / "docs"
    folder.mkdir()
    path.replace(folder / "report.pdf")
    out = tmp_path / "report-out.csv"
    assert run(folder, out) == 0
    summary = summaries(out)[0]
    assert summary["status"] == "read"
    assert any(row["fact"] == "maintenance.wo.WO-100.opened" for row in facts(out))
    assert any(row["value"] == "14" and row["unit"] == "m3/h" for row in facts(out))


def _font() -> str | None:
    for candidate in (
        "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
        r"C:\Windows\Fonts\arial.ttf",
    ):
        if Path(candidate).is_file():
            return candidate
    return None


@pytest.mark.skipif(shutil.which("tesseract") is None, reason="tesseract is not installed")
def test_rotated_bill_image(tmp_path: Path):
    font_path = _font()
    if font_path is None:
        pytest.skip("no font to draw a bill")
    from PIL import Image, ImageDraw, ImageFont

    image = Image.new("RGB", (1400, 900), "white")
    draw = ImageDraw.Draw(image)
    font = ImageFont.truetype(font_path, 28)
    draw.multiline_text((40, 40), BILL, fill="black", font=font, spacing=8)
    turned = image.rotate(90, expand=True)
    folder = tmp_path / "bills"
    folder.mkdir()
    turned.save(folder / "turned.jpg", quality=95)
    out = tmp_path / "bill.csv"
    assert run(folder, out) == 0
    summary = summaries(out)[0]
    assert summary["status"] == "read", summary["source_place"]
    total = next(row for row in facts(out) if row["fact"] == "elec.total_usd")
    assert Decimal(total["value"]) == Decimal("113.50")


def _data_dir() -> Path | None:
    env = os.environ.get("DATA_DIR")
    if env and Path(env).is_dir():
        return Path(env)
    for parent in ROOT.parents:
        candidate = parent / "data"
        marker = candidate / "ERP_export_packing_Nov2026.csv"
        if marker.is_file():
            return candidate
    return None


@pytest.mark.skipif(shutil.which("tesseract") is None, reason="tesseract is not installed")
def test_data_folder_invariants():
    data = _data_dir()
    if data is None:
        pytest.skip("data folder is not available")
    out = Path(os.environ.get("TMPDIR", os.environ.get("TEMP", "/tmp"))) / "shallows-e2e.csv"
    assert run(data, out) == 0
    body = facts(out)
    files = {row["source_file"]: row for row in summaries(out)}
    for name in (
        "ERP_export_packing_Nov2026.csv",
        "Halvorsen_price_list_2026.xlsx",
        "IMG_4471.jpg",
        "scan_20261130_0912.pdf",
        "shift-leads-group-chat.txt",
    ):
        assert files[name]["status"] == "read", files[name]["source_place"]
    packing = [row for row in body if row["fact"].startswith("packing.batch_litres.")]
    verified = [row for row in packing if row["status"] == "verified"]
    duplicate = [row for row in packing if row["status"] == "duplicate"]
    assert len(verified) == 107
    assert sum(Decimal(row["value"]) for row in verified) == Decimal("1521652.0")
    assert len(duplicate) == 5
    assert sum(Decimal(row["value"]) for row in duplicate) == Decimal("59663.5")

    october = [
        row for row in body
        if row["fact"] == "elec.total_usd" and row["period_start"] == "2026-10-01"
        and row["source_file"] == "IMG_4471.jpg"
    ]
    assert october and october[0]["status"] == "verified"
    assert Decimal(october[0]["value"]) == Decimal("56238.89")

    november = files.get("IMG_4502.jpg")
    assert november is not None
    assert november["status"] == "read", november["source_place"]
    nov_total = [
        row for row in body
        if row["fact"] == "elec.total_usd" and row["source_file"] == "IMG_4502.jpg"
    ]
    assert Decimal(nov_total[0]["value"]) == Decimal("54956.00")
    assert nov_total[0]["status"] == "estimated"
    previous = [
        row["value"] for row in body
        if row["source_file"] == "IMG_4502.jpg" and row["fact"].endswith("previous_kwh")
    ]
    assert "6404360" in previous and "1406759" in previous

    prices = [row for row in body if row["fact"].startswith("packaging.price_usd.")]
    assert sum(1 for row in prices if row["status"] == "verified") == 13
    assert sum(1 for row in prices if row["status"] == "disputed") == 13
    end = next(row for row in prices if row["fact"].endswith("END-202-T") and row["status"] == "verified")
    assert Decimal(end["value"]) == Decimal("22.60")
    assert "D9:D10" in end["source_place"]
    assert any("ignore the earlier list" in row["value"].lower() and row["status"] == "disputed" for row in body)
    assert any(row["fact"].endswith("CAN-330-B") and row["status"] == "verified" for row in prices)
    assert any(row["fact"].startswith("maintenance.wo.WO-2611-01") for row in body)
    assert any(row["value"] in {"2.5", "2.50"} and row["unit"].startswith("m3") for row in body)
    assert any(row["status"] == "superseded" and "60" in row["value"] for row in body)
    assert any("cover" in row["fact"] and row["status"] == "disputed" for row in body)


def test_cross_file_duplicates_and_actual_supersedes_estimate(tmp_path: Path):
    from ingester.parsers.bill_image import parse_bill_text
    from ingester.reconcile import reconcile

    folder = tmp_path / "erp"
    folder.mkdir()
    body = "Order;Material;Line;Date;Qty;UoM\nPO-1;SKU-1;A;15/03/2026;10,5;L\n"
    write(folder / "a.csv", body)
    write(folder / "b.csv", body)
    out = tmp_path / "erp.csv"
    assert run(folder, out) == 0
    packing = [row for row in facts(out) if row["fact"].startswith("packing.")]
    assert [row["status"] for row in packing] == ["verified", "duplicate"]

    cases = tmp_path / "cases.csv"
    write(cases, "Order;Material;Line;Date;Qty;UoM\nPO-9;SKU-9;B;15/03/2026;4;cases\n")
    got = parse_erp(cases)
    assert got[0]["fact"].startswith("packing.batch_qty.")
    assert got[0]["unit"] == "cases"
    missing = tmp_path / "nouom.csv"
    write(missing, "Order;Material;Line;Date;Qty\nPO-1;SKU-1;A;15/03/2026;10,0\n")
    with pytest.raises(Refuse, match="uom"):
        parse_erp(missing)

    actual = parse_bill_text(BILL, "actual.jpg")
    estimated_text = "\n".join([
        "NORTH GRID Electricity bill",
        "Account number: 10-10-10",
        "Meter: EL-1",
        "Bill date: 05/11/2026",
        "Billing period: 01/10/2026 to 31/10/2026 (31 days)",
        "Day 1000 1600 kWh E",
        "Night 200 500 kWh E",
        "Maximum demand 10 kW R",
        "Day energy 07:00-24:00 600 kWh $0.10/kWh $60.00",
        "Night energy 00:00-07:00 300 kWh $0.05/kWh $15.00",
        "Standing charge 31 days $1.00/day $31.00",
        "Demand charge 10 kW $2.00/kW $20.00",
        "Total due $126.00",
        "Please pay by 26/11/2026. Previous balance $0.00.",
    ])
    estimated = parse_bill_text(estimated_text, "estimated.jpg")
    reconcile(actual + estimated)
    actual_total = next(row for row in actual if row["fact"] == "elec.total_usd")
    estimated_total = next(row for row in estimated if row["fact"] == "elec.total_usd")
    assert actual_total["status"] == "verified"
    assert estimated_total["status"] == "superseded"

    earlier = parse_bill_text(BILL, "a-bill.jpg")
    later = parse_bill_text(BILL, "b-bill.jpg")
    reconcile(earlier + later)
    assert next(row for row in later if row["fact"] == "elec.total_usd")["status"] == "duplicate"
    assert next(row for row in earlier if row["fact"] == "elec.total_usd")["status"] == "verified"


def test_peer_period_night_and_zero_batches():
    from ingester.reconcile import reconcile
    from ingester.schema import fact

    apart = [
        fact("maintenance.filler.speed_state", "60%", "", "2026-11-02", "2026-11-02", "unverified", "a.txt", "one", authority="witness"),
        fact("maintenance.filler.speed_state", "100%", "", "2026-11-20", "2026-11-20", "unverified", "b.txt", "two", authority="witness"),
    ]
    reconcile(apart)
    assert {row["status"] for row in apart} == {"unverified"}

    same_day = [
        fact("maintenance.filler.speed_state", "60%", "", "2026-11-02", "2026-11-02", "verified", "scan.pdf", "wo", authority="report"),
        fact("maintenance.filler.speed_state", "100%", "", "2026-11-02", "2026-11-02", "unverified", "chat.txt", "msg", authority="witness"),
    ]
    reconcile(same_day)
    assert same_day[0]["status"] == "verified"
    assert same_day[1]["status"] == "disputed"

    quiet = [
        fact("elec.night.delta_kwh", "1", "kWh", "2026-10-01", "2026-10-31", "verified", "bill.jpg", "n", authority="meter"),
        fact("elec.total_kwh", "100000", "kWh", "2026-10-01", "2026-10-31", "verified", "bill.jpg", "t", authority="meter"),
        fact("production.night_activity", "clean only", "", "2026-10-22", "", "unverified", "chat.txt", "c", authority="witness"),
    ]
    reconcile(quiet)
    assert quiet[-1]["status"] == "unverified"
    loud = [
        fact("elec.night.delta_kwh", "20000", "kWh", "2026-10-01", "2026-10-31", "verified", "bill.jpg", "n", authority="meter"),
        fact("elec.total_kwh", "100000", "kWh", "2026-10-01", "2026-10-31", "verified", "bill.jpg", "t", authority="meter"),
        fact("production.night_activity", "clean only", "", "2026-10-22", "", "unverified", "chat.txt", "c", authority="witness"),
    ]
    reconcile(loud)
    assert loud[-1]["status"] == "disputed"

    empty = [
        fact("elec.total_kwh", "10", "kWh", "", "", "unverified", "note.pdf", "n", authority="citation"),
        fact("elec.total_kwh", "10", "kWh", "", "", "verified", "bill.jpg", "b", authority="meter"),
    ]
    reconcile(empty)
    assert empty[0]["status"] == "unverified"
    matched = [
        fact("elec.total_kwh", "368659", "kWh", "2026-10-01", "2026-10-31", "unverified", "note.pdf", "n", authority="citation"),
        fact("elec.total_kwh", "368659", "kWh", "2026-10-01", "2026-10-31", "verified", "bill.jpg", "b", authority="meter"),
    ]
    reconcile(matched)
    assert matched[0]["status"] == "verified"

    outside = [
        fact("packing.batch_litres.B.SKU.PO-1", "10", "L", "2026-11-02", "2026-11-02", "verified", "erp.csv", "r", authority="erp"),
        fact("packing.batch_litres.B.SKU.PO-2", "12", "L", "2026-11-27", "2026-11-27", "verified", "erp.csv", "r2", authority="erp"),
        fact("production.batches", "4", "batch", "2026-10-08", "2026-10-08", "unverified", "chat.txt", "old", authority="witness", line="B"),
        fact("production.batches", "2", "batch", "2026-11-03", "2026-11-03", "unverified", "chat.txt", "zero", authority="witness", line="A"),
    ]
    reconcile(outside)
    assert outside[2]["status"] == "unverified"
    assert outside[3]["status"] == "disputed"


def test_demand_estimate_unsigned_sheet_and_ambiguous_decimal(tmp_path: Path):
    from ingester.locale_parse import column_hint, parse_money_token
    from ingester.parsers.bill_image import parse_bill_text
    from ingester.parsers.price_xlsx import parse_workbook

    demanded = parse_bill_text(BILL.replace("10 kW R", "10 kW E"), "demand.jpg")
    by_name = {row["fact"]: row for row in demanded}
    assert by_name["elec.demand.kw"]["status"] == "estimated"
    assert by_name["elec.charge.demand.quantity_kw"]["status"] == "estimated"
    assert by_name["elec.charge.demand.amount_usd"]["status"] == "estimated"
    assert by_name["elec.total_usd"]["status"] == "estimated"
    assert by_name["elec.charge.day.amount_usd"]["status"] == "verified"

    euro = parse_bill_text(BILL.replace("$", "€"), "euro.jpg")
    balance = next(row for row in euro if row["fact"] == "elec.previous_balance_usd")
    assert balance["unit"] == "EUR"

    book = Workbook()
    sheet = book.active
    sheet.title = "Update"
    sheet["A1"] = "Prices in USD. Use these prices from now on and ignore the earlier list. From 1 December 2026."
    sheet["A2"] = "Code"
    sheet["B2"] = "Unit"
    sheet["C2"] = "Price"
    sheet["A3"] = "CAN-1"
    sheet["B3"] = "per 1,000"
    sheet["C3"] = 11
    path = tmp_path / "update.xlsx"
    book.save(path)
    got = parse_workbook(path)
    price = next(row for row in got if row["fact"].endswith("CAN-1"))
    assert price["status"] == "disputed"

    plain = Workbook()
    bare = plain.active
    bare["A1"] = "Prices in USD. Signed A. Example. A signature date of 13/11/2026 is not the validity."
    bare["A2"] = "Agreement valid 01/04/2026 to 31/03/2027."
    bare["A3"] = "Code"
    bare["B3"] = "Unit"
    bare["C3"] = "Price"
    bare.merge_cells("B4:B5")
    bare["A4"] = "CAN-1"
    bare["B4"] = "per 1,000"
    bare["C4"] = 22.6
    bare["A5"] = "CAN-2"
    bare["C5"] = 3
    signed_path = tmp_path / "signed.xlsx"
    plain.save(signed_path)
    signed_rows = parse_workbook(signed_path)
    statuses = {row["fact"]: row["status"] for row in signed_rows if row["fact"].startswith("packaging.price")}
    assert statuses["packaging.price_usd.CAN-1"] == "verified"
    assert statuses["packaging.price_usd.CAN-2"] == "verified"
    assert signed_rows[0]["period_start"] == "2026-04-01" or any(
        row["period_start"] == "2026-04-01" and row["period_end"] == "2027-03-31" for row in signed_rows
    )

    with pytest.raises(Refuse, match="ambiguous"):
        parse_number("1.250")
    with pytest.raises(Refuse, match="ambiguous"):
        parse_money_token("$1.250")
    with pytest.raises(Refuse, match="ambiguous"):
        parse_number("368.659")
    assert column_hint(["1.250"]) == ""
    assert column_hint(["96.40", "1.250"]) == "dot"
    assert parse_number("1.250", "dot") == Decimal("1.250")
    assert parse_number("96.40") == Decimal("96.40")


def test_report_context_and_chat_guards(tmp_path: Path):
    from ingester.parsers.report_pdf import parse_report_text

    text = "\n".join([
        "Maintenance report",
        "Report date: 15/02/2026",
        "1. Work orders this month",
        "WO-100 15/02/2026 Filler stopped after a jam at 60% Closed 16/02/2026",
        "WO-101 15/02/2026 Filler A and B valves speed 60% Closed 16/02/2026",
        "Glycol setpoint on 20/07/2026 from −2.0 c to −1.0 c",
        "One third of the pallets were moved after the jam.",
        "Hot water tank timer set to off on Sunday.",
        "Compressor timer off at 14:00.",
    ])
    got = parse_report_text(text, "report.pdf")
    fillers = [row for row in got if row["fact"] == "maintenance.filler.speed_state"]
    assert len(fillers) == 1
    assert "A and B" in fillers[0]["value"]
    glycol = [row for row in got if row["fact"] == "maintenance.glycol.supply_setpoint_c"]
    assert {Decimal(row["value"]) for row in glycol} == {Decimal("-2"), Decimal("-1")}
    assert any(Decimal(row["value"]) == Decimal("-2") and row["status"] == "superseded" for row in glycol)
    assert not any(row["fact"] == "energy.cooling.cited_saving" for row in got)
    timers = [row for row in got if row["fact"] == "maintenance.hot_water.sunday_timer"]
    assert len(timers) == 1 and timers[0]["value"] == "off"

    ambiguous = "\n".join([
        "Maintenance report",
        "1. Work orders",
        "WO-100 15/02/2026 Pump Closed 16/02/2026",
        "Flow 1.250 m3/h",
    ])
    with pytest.raises(Refuse, match="ambiguous"):
        parse_report_text(ambiguous, "ambig.pdf")

    path = tmp_path / "chat.txt"
    write(path, "\n".join([
        "Plant chat",
        "13/10/2026, 08:00 - Ada North: We may finish early. The September gas bill is missing and I cannot find it.",
        "12/10/2026, 09:00 - Imre Kader: The hot-water tank isn't heating.",
        "25/11/2026, 11:15 - Nell Okafor: Line B on PET only this week. Line A mostly idle.",
        "25/11/2026, 12:00 - Nell Okafor: Line A is not idle.",
        "02/11/2026, 09:00 - Nell Okafor: Added 2 pallets to the cage.",
        "30/10/2026, 16:06 - Nell Okafor added Kasia Morel",
        "14/10/2026, 08:00 - Bea West: Two weeks of coverage on glass.",
        "09/11/2026, 07:20 - Imre Kader: The office was 4.8 degrees.",
        "09/11/2026, 07:21 - Imre Kader: Cold store at 4.8 degrees.",
    ]) + "\n")
    rows = parse_chat(path)
    gas = next(row for row in rows if row["fact"] == "energy.gas.missing_bill")
    assert gas["period_start"] == "2026-09-01"
    timer = next(row for row in rows if row["fact"] == "maintenance.hot_water.sunday_timer")
    assert timer["value"] == "off"
    idle = [row for row in rows if row["fact"] == "production.line_state"]
    assert len(idle) == 1 and idle[0]["_line"] == "A"
    assert not any(row["fact"].startswith("staffing") and "pallets" in row["value"].lower() for row in rows)
    assert any(row["fact"] == "staffing.participant.added" for row in rows)
    assert not any(row["fact"] == "planning.cover_weeks" for row in rows)
    cold = [row for row in rows if row["fact"] == "maintenance.cold_store.reading"]
    assert len(cold) == 1


def test_two_rate_is_not_a_work_order(tmp_path: Path):
    pymupdf = pytest.importorskip("pymupdf")
    doc = pymupdf.open()
    page = doc.new_page()
    page.insert_text((72, 72), "Electricity bill\nTotal due $10\n100 kWh\nmeasurements\ntwo-rate tariff\n")
    folder = tmp_path / "docs"
    folder.mkdir()
    doc.save(folder / "note.pdf")
    doc.close()
    out = tmp_path / "out.csv"
    assert run(folder, out) == 0
    summary = summaries(out)[0]
    assert summary["status"] == "refused"
    assert "wo-" not in summary["source_place"]


def test_cached_ingest_matches_full_run(tmp_path: Path):
    from ingester.pipeline import run_cached

    folder = tmp_path / "in"
    folder.mkdir()
    write(folder / "m.csv", "Order;Material;Line;Date;Qty;UoM\nPO-1;SKU-1;A;15/03/2026;19896,0;L\n")
    full = tmp_path / "full.csv"
    cached = tmp_path / "cached.csv"
    again = tmp_path / "again.csv"
    assert run(folder, full) == 0
    cache = tmp_path / "cache"
    assert run_cached(folder, cached, cache) == 0
    assert run_cached(folder, again, cache) == 0
    assert full.read_bytes() == cached.read_bytes() == again.read_bytes()
