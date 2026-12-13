"""Electricity bills from OCR text. Read types must be A, E, or R after a cell re-read."""

from __future__ import annotations

import re
from pathlib import Path

from ingester.locale_parse import money, num_str, order_for_texts, parse_date, parse_number
from ingester.ocr import Page, Word, ocr_path, reread_crop
from ingester.schema import Refuse, fact

ROW_GAP = 18


def _currency(text: str) -> tuple[str, str]:
    if "€" in text or re.search(r"\bEUR\b", text):
        return "EUR", ""
    if "£" in text or re.search(r"\bGBP\b", text):
        return "GBP", ""
    named = set(re.findall(r"\b(USD|CAD|AUD|NZD|SGD)\b", text))
    if len(named) > 1:
        raise Refuse("contradictory currencies: " + ", ".join(sorted(named)))
    if named and "$" in text and named != {"USD"}:
        raise Refuse("bare $ conflicts with a named dollar currency")
    if named:
        return next(iter(named)), ""
    if "$" in text:
        return "USD", "$ inferred as USD; no other currency is named in the file"
    raise Refuse("currency missing")


def looks_like_bill(text: str) -> bool:
    low = text.lower()
    has_energy = "kwh" in low or re.search(r"\bkw\b", low)
    has_total = "total" in low
    has_bill = "bill" in low or "meter" in low or "charge" in low
    return bool(has_energy and has_total and has_bill)


def _rows(words: list[Word]) -> list[list[Word]]:
    heights = sorted(word.height for word in words if word.height)
    tolerance = ROW_GAP if not heights else max(ROW_GAP, int(heights[len(heights) // 2] * 0.8))
    ordered = sorted(words, key=lambda word: (word.top, word.left))
    rows: list[list[Word]] = []
    for word in ordered:
        if rows and abs(word.top - rows[-1][0].top) <= tolerance:
            rows[-1].append(word)
        else:
            rows.append([word])
    for row in rows:
        row.sort(key=lambda word: word.left)
    return rows


def _line(row: list[Word]) -> str:
    return " ".join(word.text for word in row)


def _fix_read_types(page: Page) -> str:
    if page.image is None or not page.words:
        return page.text
    lines: list[str] = []
    for row in _rows(page.words):
        line = _line(row)
        if re.search(r"\b(day|night)\s+[\d,]+\s+[\d,]+\s*kwh\s*[AER]\b", line, re.I):
            line = re.sub(r"(?i)(kwh)\s*([AER])\b", r"\1 \2", line)
        elif re.search(r"\b(day|night)\s+[\d,]+\s+[\d,]+\s*kwh\b", line, re.I):
            letter = _read_type(page, row)
            if letter is None:
                raise Refuse("unreadable read type")
            if re.search(r"kwh\s+\S+\s*$", line, re.I):
                line = re.sub(r"(kwh)\s+\S+\s*$", rf"\1 {letter}", line, count=1, flags=re.I)
            else:
                line = f"{line} {letter}"
        elif re.search(r"maximum demand\s+[\d,]+(?:\.\d+)?\s*k[wW]\s*[AER]\b", line, re.I):
            line = re.sub(r"(?i)(k[wW])\s*([AER])\b", r"\1 \2", line)
        elif re.search(r"maximum demand\s+[\d,]+(?:\.\d+)?\s*k[wW]\b", line, re.I):
            letter = _read_type(page, row, allow_existing=True)
            if letter and not re.search(r"\b[AER]\s*$", line):
                line = re.sub(r"(\bk[wW]\b)\s+\S+\s*$", rf"\1 {letter}", line, count=1)
        lines.append(line)
    return "\n".join(lines)


def _read_type(page: Page, row: list[Word], allow_existing: bool = True) -> str | None:
    tail = [word for word in row if word.left > row[0].left]
    candidates = []
    for word in tail:
        token = word.text.strip().upper().strip(".,;:|")
        if token in {"A", "E", "R"} and word.conf >= 75:
            candidates.append((word.conf, token, word))
    if allow_existing and candidates:
        candidates.sort(reverse=True)
        return candidates[0][1]
    # Re-read the right-hand cell. No substitution table: only A/E/R from the engine.
    if page.image is None:
        return None
    target = row[-1]
    box = (target.left, target.top, target.left + max(target.width, 24), target.top + max(target.height, 16))
    return reread_crop(page.image, box)


def _clean(token: str) -> str:
    return token.replace("$", "").replace("€", "").replace("£", "").replace(" ", "")


def _hint(text: str) -> str:
    from ingester.locale_parse import column_hint

    tokens = re.findall(r"\d[\d.,]*\d|\d", text)
    return column_hint(tokens)


def parse_bill_text(text: str, source: str, place_prefix: str = "bill") -> list[dict]:
    if not looks_like_bill(text):
        raise Refuse("unrecognised layout")
    order = order_for_texts([text])
    flat = re.sub(r"[ \t]+", " ", text)
    hint = _hint(flat)
    currency, currency_note = _currency(flat)

    def quantity(token: str):
        return parse_number(_clean(token), hint)

    def amount(token: str):
        return money(quantity(token))
    period = re.search(
        r"(\d{1,2}[./-]\d{1,2}[./-]\d{4})\s+to\s+(\d{1,2}[./-]\d{1,2}[./-]\d{4})",
        flat,
        re.I,
    )
    if not period:
        raise Refuse("billing period missing")
    start = parse_date(period.group(1), order)
    end = parse_date(period.group(2), order)
    bill_date = re.search(r"bill date:\s*(\d{1,2}[./-]\d{1,2}[./-]\d{4})", flat, re.I)
    stated = parse_date(bill_date.group(1), order) if bill_date else ""
    due = re.search(r"pay by\s+(\d{1,2}[./-]\d{1,2}[./-]\d{4})", flat, re.I)
    issuer = ""
    head = re.search(r"^([A-Za-z][A-Za-z &]+?)\s+electricity bill", text.strip(), re.I)
    if head:
        issuer = re.sub(r"\s+", " ", head.group(1)).title()
    meter = re.search(r"meter:\s*([A-Z0-9-]+)", flat, re.I)
    account = re.search(r"account number:\s*([A-Z0-9-]+)", flat, re.I)
    bill_no = re.search(
        r"\bbill\s*(?:number|no\.?|#)\s*[:#]?\s*([A-Z0-9]+(?:-[A-Z0-9]+)+)",
        flat,
        re.I,
    )

    registers = {}
    for kind in ("day", "night"):
        match = re.search(
            rf"\b{kind}\b\s+([\d,]+(?:\.\d+)?)\s+([\d,]+(?:\.\d+)?)\s*kwh\s*([AER])\b",
            flat,
            re.I,
        )
        if not match:
            raise Refuse("unreadable read type" if kind in flat.lower() else f"missing {kind} register")
        previous = quantity(match.group(1))
        current = quantity(match.group(2))
        letter = match.group(3).upper()
        if current < previous:
            raise Refuse("meter register went backwards")
        registers[kind] = {
            "previous": previous,
            "current": current,
            "delta": current - previous,
            "type": letter,
        }
    demand = re.search(r"maximum demand\s+([\d,]+(?:\.\d+)?)\s*k[wW]\s*([AER])\b", flat, re.I)
    if not demand:
        raise Refuse("missing demand register")
    demand_kw = quantity(demand.group(1))
    demand_type = demand.group(2).upper()

    def charge(label: str) -> tuple:
        match = None
        for line in text.splitlines():
            if not re.search(label, line, re.I):
                continue
            match = re.search(
                r"([\d,]+(?:\.\d+)?)\s*(kwh|days|k[wW])\s+[$€£]?\s*([\d.]+)\s*/\s*[A-Za-z]+\s+[$€£]?\s*([\d,]+(?:\.\d+)?)",
                line,
                re.I,
            )
            if match:
                break
        if not match:
            raise Refuse(f"missing charge {label}")
        return quantity(match.group(1)), match.group(2).lower(), quantity(match.group(3)), amount(match.group(4))

    day_q, _, day_rate, day_amt = charge(r"day energy")
    night_q, _, night_rate, night_amt = charge(r"night energy")
    stand_q, _, stand_rate, stand_amt = charge(r"standing charge")
    dem_q, _, dem_rate, dem_amt = charge(r"demand charge")
    total_match = re.search(r"total due\s+[$€£]?\s*([\d,]+(?:\.\d+)?)", flat, re.I)
    if not total_match:
        raise Refuse("missing total")
    total = amount(total_match.group(1))
    balance_match = re.search(r"previous balance\s+[$€£]?\s*([\d,]+(?:\.\d+)?)", flat, re.I)
    balance = amount(balance_match.group(1)) if balance_match else None

    if day_q != registers["day"]["delta"] or night_q != registers["night"]["delta"]:
        raise Refuse("bill arithmetic does not match")
    if dem_q != demand_kw:
        raise Refuse("bill arithmetic does not match")
    for qty, rate, amount in (
        (day_q, day_rate, day_amt),
        (night_q, night_rate, night_amt),
        (stand_q, stand_rate, stand_amt),
        (dem_q, dem_rate, dem_amt),
    ):
        if abs(money(qty * rate) - amount) > money("0.02"):
            raise Refuse("bill arithmetic does not match")
    if abs((day_amt + night_amt + stand_amt + dem_amt) - total) > money("0.02"):
        raise Refuse("bill arithmetic does not match")

    energy_estimated = registers["day"]["type"] == "E" or registers["night"]["type"] == "E"
    energy_status = "estimated" if energy_estimated else "verified"
    demand_estimated = demand_type == "E"
    demand_status = "estimated" if demand_estimated else "verified"
    total_status = "estimated" if energy_estimated or demand_estimated else "verified"
    # A previous read printed on an estimated bill stays estimated until meter
    # continuity with an earlier actual close promotes it.
    previous_status = energy_status
    facts = []
    meter_id = meter.group(1) if meter else ""
    bill_id = bill_no.group(1) if bill_no else ""

    def add(name, value, unit, status, place, pstart=start, pend=end):
        facts.append(fact(
            name, num_str(value) if not isinstance(value, str) else value, unit,
            pstart, pend, status, source, f"{place_prefix}; {place}", issuer, stated,
            authority="meter", meter=meter_id, **{"bill": bill_id},
        ))

    if meter:
        add("elec.meter", meter.group(1), "", "verified", "meter")
    if account:
        add("elec.account", account.group(1), "", "verified", "account")
    add("elec.day.previous_kwh", registers["day"]["previous"], "kWh", previous_status, "day previous")
    add("elec.day.current_kwh", registers["day"]["current"], "kWh", energy_status, "day current")
    add("elec.day.delta_kwh", registers["day"]["delta"], "kWh", energy_status, "day delta")
    add("elec.day.read_type", registers["day"]["type"], "", "verified", "day read type")
    add("elec.night.previous_kwh", registers["night"]["previous"], "kWh", previous_status, "night previous")
    add("elec.night.current_kwh", registers["night"]["current"], "kWh", energy_status, "night current")
    add("elec.night.delta_kwh", registers["night"]["delta"], "kWh", energy_status, "night delta")
    add("elec.night.read_type", registers["night"]["type"], "", "verified", "night read type")
    add("elec.demand.kw", demand_kw, "kW", demand_status, "maximum demand")
    add("elec.demand.read_type", demand_type, "", "verified", "demand read type")
    money_place = currency_note or "amount"
    add("elec.rate.day", day_rate, f"{currency}/kWh", "verified", "day rate")
    add("elec.rate.night", night_rate, f"{currency}/kWh", "verified", "night rate")
    add("elec.rate.standing", stand_rate, f"{currency}/day", "verified", "standing rate")
    add("elec.rate.demand", dem_rate, f"{currency}/kW", "verified", "demand rate")
    add("elec.charge.day.quantity_kwh", day_q, "kWh", energy_status, "day energy quantity")
    add("elec.charge.day.amount_usd", day_amt, currency, energy_status, f"day energy amount; {money_place}")
    add("elec.charge.night.quantity_kwh", night_q, "kWh", energy_status, "night energy quantity")
    add("elec.charge.night.amount_usd", night_amt, currency, energy_status, f"night energy amount; {money_place}")
    add("elec.charge.standing.quantity_day", stand_q, "day", "verified", "standing quantity")
    add("elec.charge.standing.amount_usd", stand_amt, currency, "verified", f"standing amount; {money_place}")
    add("elec.charge.demand.quantity_kw", dem_q, "kW", demand_status, "demand quantity")
    add("elec.charge.demand.amount_usd", dem_amt, currency, demand_status, f"demand amount; {money_place}")
    add("elec.total_kwh", registers["day"]["delta"] + registers["night"]["delta"], "kWh", energy_status, "day plus night")
    facts.append(fact(
        "elec.total_usd", num_str(total), currency, start, end, total_status, source,
        f"{place_prefix}; total due; {money_place}", issuer, stated, authority="meter",
        meter=meter_id, **{"bill": bill_id},
    ))
    if due:
        due_iso = parse_date(due.group(1), order)
        add("elec.due_date", due_iso, "", "verified", "payment line", due_iso, due_iso)
    if balance is not None:
        add("elec.previous_balance_usd", balance, currency, "verified", "previous balance")
    return facts


def parse_bill_pages(pages: list, source: str) -> list[dict]:
    chunks = []
    for index, page in enumerate(pages, start=1):
        if not isinstance(page, Page):
            chunks.append(str(page))
            continue
        try:
            chunks.append(_fix_read_types(page))
        except Refuse:
            if looks_like_bill(page.text):
                raise
            chunks.append(page.text)
    text = "\n".join(chunks)
    if not looks_like_bill(text):
        raise Refuse("unrecognised layout")
    return parse_bill_text(text, source)


def parse_bill_file(path: Path) -> list[dict]:
    pages = ocr_path(str(path))
    return parse_bill_pages(pages, path.name)
