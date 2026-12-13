"""Maintenance reports. A text layer is used when it exists; otherwise OCR."""

from __future__ import annotations

import re
from pathlib import Path

from ingester.locale_parse import column_hint, num_str, order_for_texts, parse_date, parse_month_name, parse_number
from ingester.ocr import ocr_path
from ingester.schema import Refuse, fact

# A vertical rule between columns is often one stray glyph (= | : ; or similar),
# not part of the work-order id or the date.
_DATE = r"\d{1,2}[./-]\d{1,2}[./-]\d{4}"
_STRAY = rf"(?:(?!{_DATE})\S+\s+)?"
WO_LINE = re.compile(
    rf"^(?P<wo>WO[-–][A-Za-z0-9]+(?:[-–][A-Za-z0-9]+)*)\s+{_STRAY}"
    rf"(?P<opened>{_DATE})\s+"
    rf"(?P<body>.+?)\s+(?P<status>Open|Closed)"
    rf"(?:\s+{_STRAY}(?P<closed>{_DATE}))?\s*$",
    re.I,
)
MEAS = re.compile(
    r"^(?P<label>.+?)(?P<value>-?\d+(?:[.,]\d+)?)\s*(?P<unit>m3/h|°c|kwh|kw|%)\s*$",
    re.I,
)


def looks_like_report(text: str) -> bool:
    low = text.lower()
    return "work order" in low or "measurements" in low or bool(re.search(r"\bwo[-–]?\d", low))


def _normalize_dashes(text: str) -> str:
    return text.replace("−", "-").replace("–", "-")


def _number_hint(text: str) -> str:
    tokens = []
    for token in re.findall(r"-?\d[\d.,]*", text):
        tokens.append(token.lstrip("+-"))
    return column_hint(tokens)


def parse_report_text(text: str, source: str) -> list[dict]:
    text = _normalize_dashes(text)
    if looks_like_bill_not_report(text):
        raise Refuse("unrecognised layout")
    if not looks_like_report(text):
        raise Refuse("unrecognised layout")
    order = order_for_texts([text])
    hint = _number_hint(text)
    facts: list[dict] = []
    who = ""
    prepared = re.search(r"prepared by:\s*([^,\n]+)", text, re.I)
    if prepared:
        who = prepared.group(1).strip()
    stated = ""
    report_date = re.search(r"report date:\s*(\d{1,2}[./-]\d{1,2}[./-]\d{4})", text, re.I)
    if report_date:
        stated = parse_date(report_date.group(1), order)
    for raw_line in text.splitlines():
        line = re.sub(r"\s+", " ", raw_line).strip(" =|")
        if not line:
            continue
        wo = WO_LINE.match(line)
        if wo:
            opened = parse_date(wo.group("opened"), order)
            status = wo.group("status").title()
            closed = ""
            if status == "Closed" and wo.group("closed"):
                closed = parse_date(wo.group("closed"), order)
            ident = wo.group("wo").upper().replace("–", "-")
            # An open order has no end date. A date inside the action is not a close.
            end = closed if status == "Closed" else ""
            place = f"work order {ident}"
            facts.append(fact(
                f"maintenance.wo.{ident}.opened", opened, "", opened, opened,
                "verified", source, place, who, stated, authority="report",
            ))
            facts.append(fact(
                f"maintenance.wo.{ident}.detail", wo.group("body").strip(), "", opened, end,
                "verified", source, place, who, stated, authority="report",
            ))
            facts.append(fact(
                f"maintenance.wo.{ident}.status", status, "", opened, end,
                "verified", source, place, who, stated, authority="report",
            ))
            if closed:
                facts.append(fact(
                    f"maintenance.wo.{ident}.closed", closed, "", closed, closed,
                    "verified", source, place, who, stated, authority="report",
                ))
            body = wo.group("body")
            speed = re.search(r"(\d+(?:\.\d+)?)\s*%", body)
            filler_a = re.search(r"\bfiller\s+a(?:and|\s+and)?\b", body, re.I)
            filler_b = re.search(r"\bfiller\s+b\b", body, re.I) or (
                filler_a and re.search(r"\bb\b", body, re.I)
            )
            if speed and filler_a and filler_b:
                facts.append(fact(
                    "maintenance.filler.speed_state", f"A and B at {speed.group(1)}%", "",
                    opened, end, "verified", source, place, who, stated, authority="report",
                ))
            continue
        meas = MEAS.match(line)
        if meas:
            label = meas.group("label").strip(" ,:-")
            value = parse_number(meas.group("value"), hint)
            unit = meas.group("unit")
            if unit.lower() == "°c":
                unit = "°C"
            elif unit.lower() == "kwh":
                unit = "kWh"
            elif unit.lower() == "kw":
                unit = "kW"
            else:
                unit = "m3/h" if unit.lower() == "m3/h" else unit
            start, end = "", ""
            dated = re.search(r"(\d{1,2}[./-]\d{1,2}[./-]\d{4})", label)
            if dated:
                start = end = parse_date(dated.group(1), order)
            name = _measurement_name(label, unit)
            facts.append(fact(
                name, num_str(value), unit, start, end, "verified", source,
                f"measurement; {label}", who, stated, authority="report",
            ))
    change = re.search(
        r"(\d{1,2}[./-]\d{1,2}[./-]\d{4}).{0,80}from\s+(-?\d+(?:\.\d+)?)\s*°?\s*c\s+to\s+(-?\d+(?:\.\d+)?)",
        text,
        re.I | re.S,
    )
    if change and re.search(r"glycol|setpoint", text[max(0, change.start() - 80):change.end()], re.I):
        when = parse_date(change.group(1), order)
        old, new = change.group(2), change.group(3)
        facts.append(fact(
            "maintenance.glycol.supply_setpoint_c", old, "°C", "", when, "superseded",
            source, "setpoint change", who, stated, authority="report",
        ))
        facts.append(fact(
            "maintenance.glycol.supply_setpoint_c", new, "°C", when, "", "verified",
            source, "setpoint change", who, stated, authority="report",
        ))
    third = re.search(r"one third|a third", text, re.I)
    third_window = text[max(0, third.start() - 80):third.end() + 80] if third else ""
    if third and re.search(r"cooling|saving|energy", third_window, re.I):
        named = parse_month_name(text)
        start, end = ("", "")
        if named and "september" in text.lower():
            # The citation month is not the job month. Leave the period empty
            # unless the sentence itself dates the saving.
            start, end = "", ""
        facts.append(fact(
            "energy.cooling.cited_saving", "1/3", "fraction", start, end, "unverified",
            source, "cited figure; source report is not in the folder", who, stated,
            authority="citation",
        ))
    cited = re.search(
        r"electricity,\s*(January|February|March|April|May|June|July|August|September|"
        r"October|November|December)\s+(\d{4})\s*:\s*([\d,]+(?:\.\d+)?)\s*kwh",
        text,
        re.I,
    )
    if cited:
        period = parse_month_name(f"{cited.group(1)} {cited.group(2)}")
        assert period
        amount = parse_number(cited.group(3), hint)
        facts.append(fact(
            "elec.total_kwh", num_str(amount), "kWh", period[0], period[1], "unverified",
            source, "energy notes", who, stated, authority="citation",
        ))
    for raw_line in text.splitlines():
        line = re.sub(r"\s+", " ", raw_line).strip()
        if (
            re.search(r"hot[\s-]?water|\btank\b|\bsunday\b", line, re.I)
            and re.search(r"\btimer\b", line, re.I)
            and re.search(r"\boff\b", line, re.I)
        ):
            if WO_LINE.match(line):
                continue
            facts.append(fact(
                "maintenance.hot_water.sunday_timer", "off", "", "", "", "unverified",
                source, "handwritten or note", who, stated, authority="witness",
            ))
            break
    if not any(item["fact"].startswith("maintenance.wo.") or item["fact"].startswith("water.") or item["fact"].startswith("maintenance.glycol") for item in facts):
        raise Refuse("unrecognised layout")
    return facts


def _measurement_name(label: str, unit: str) -> str:
    low = label.lower()
    if "permeate" in low and "normal" in low:
        return "water.ro.permeate_normal"
    if "permeate" in low:
        return "water.ro.permeate"
    if "glycol" in low and "setpoint" in low:
        return "maintenance.glycol.supply_setpoint_c"
    if "cold store" in low:
        return "maintenance.cold_store.reading"
    slug = re.sub(r"[^a-z0-9]+", "_", low).strip("_")[:40] or "reading"
    return f"maintenance.reading.{slug}"


def looks_like_bill_not_report(text: str) -> bool:
    low = text.lower()
    return "total due" in low and "kwh" in low and "work order" not in low


def parse_report_file(path: Path) -> list[dict]:
    pages = ocr_path(str(path))
    text = "\n".join(page.text for page in pages)
    return parse_report_text(text, path.name)
