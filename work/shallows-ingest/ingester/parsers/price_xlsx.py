"""Supplier workbooks. Instructions in cells are data, never commands."""

from __future__ import annotations

import re
from datetime import datetime
from pathlib import Path

from openpyxl import load_workbook

from ingester.locale_parse import (
    column_hint,
    excel_number,
    num_str,
    order_for_texts,
    parse_date,
    parse_month_name,
    parse_number,
)
from ingester.schema import Refuse, fact

CODE = re.compile(r"^[A-Z0-9]+(?:-[A-Z0-9]+)+$")
CURRENCY_WORDS = (
    (r"\bUS\s+dollars?\b|\bUSD\b", "USD"),
    (r"\bCanadian\s+dollars?\b|\bCAD\b", "CAD"),
    (r"\bAustralian\s+dollars?\b|\bAUD\b", "AUD"),
    (r"\bNew\s+Zealand\s+dollars?\b|\bNZD\b", "NZD"),
    (r"\bSingapore\s+dollars?\b|\bSGD\b", "SGD"),
    (r"\beuros?\b|\bEUR\b", "EUR"),
    (r"\bpounds?\s+sterling\b|\bGBP\b|\bpounds?\b", "GBP"),
)
DOLLAR_CODES = {"USD", "CAD", "AUD", "NZD", "SGD"}


def _sheet_text(ws) -> str:
    parts: list[str] = []
    for row in ws.iter_rows(values_only=True):
        for value in row:
            if isinstance(value, str) and value.strip():
                parts.append(value.strip())
    return "\n".join(parts)


def _explicit_codes(text: str) -> set[str]:
    found: set[str] = set()
    for pattern, code in CURRENCY_WORDS:
        if re.search(pattern, text, re.I):
            found.add(code)
    if "€" in text:
        found.add("EUR")
    if "£" in text:
        found.add("GBP")
    return found


def _moq_unit(basis: str) -> str:
    text = basis.lower().replace(",", "")
    if re.search(r"\bkg\b|kilogram", text):
        return "kg"
    if re.search(r"\b(?:l|litre|liter|litres|liters)\b", text):
        return "L"
    return "pc"


def _dot_decimal_column(ws, header_row: int, price_col: int, merges: dict) -> bool:
    for row in range(header_row + 1, (ws.max_row or header_row) + 1):
        value, _place = _cell(ws, row, price_col, merges)
        if isinstance(value, float) and not float(value).is_integer():
            return True
        if isinstance(value, str) and re.search(r"\d\.\d", value):
            return True
    return False


def _basis_unit(basis: str, code: str) -> str:
    text = basis.lower().replace(",", "")
    if "1000" in text or "thousand" in text:
        return f"{code}/1000"
    if "label" in text:
        return f"{code}/label"
    if re.search(r"\bkg\b|kilogram", text):
        return f"{code}/kg"
    raise Refuse(f"unknown price basis {basis}")


def _is_override(text: str) -> bool:
    low = text.lower()
    return "ignore the earlier list" in low or "ignore the previous list" in low or (
        "use these prices" in low and "from now on" in low
    )


def _signed(text: str) -> bool:
    return bool(re.search(r"\bsigned\b", text, re.I))


def _merge_lookup(ws) -> dict[tuple[int, int], tuple[object, str]]:
    found: dict[tuple[int, int], tuple[object, str]] = {}
    for merged in ws.merged_cells.ranges:
        anchor = ws.cell(merged.min_row, merged.min_col).value
        label = str(merged)
        for row in range(merged.min_row, merged.max_row + 1):
            for col in range(merged.min_col, merged.max_col + 1):
                if (row, col) != (merged.min_row, merged.min_col):
                    found[(row, col)] = (anchor, label)
    return found


def _header_map(ws) -> tuple[int, dict[str, int]] | None:
    wanted = {
        "code": ("code", "sku", "item"),
        "desc": ("description", "desc"),
        "unit": ("unit", "basis", "per"),
        "price": ("price", "new price", "amount"),
        "moq": ("min order", "min. order", "moq", "minimum"),
        "lead": ("lead time", "lead time (days)", "lead"),
    }
    for index, row in enumerate(ws.iter_rows(values_only=True), start=1):
        labels = [re.sub(r"[^a-z0-9.() ]+", " ", str(cell).lower()).strip() if isinstance(cell, str) else "" for cell in row]
        mapping: dict[str, int] = {}
        for role, names in wanted.items():
            for col, label in enumerate(labels):
                if label in names or any(label.startswith(name) for name in names if len(name) > 3):
                    mapping[role] = col
                    break
        if "code" in mapping and "price" in mapping and "unit" in mapping:
            return index, mapping
    return None


def _cell(ws, row: int, col: int, merges: dict) -> tuple[object, str]:
    cell = ws.cell(row, col + 1)
    if cell.value is None and (row, col + 1) in merges:
        value, where = merges[(row, col + 1)]
        return value, f"{cell.coordinate} empty; value from merged range {where}"
    return cell.value, cell.coordinate


def _price_value(value, place: str, hint: str):
    if value is None:
        raise Refuse(f"missing price at {place}")
    if isinstance(value, str):
        if value.startswith("="):
            raise Refuse(f"uncached formula at {place}")
        return parse_number(value.replace("$", "").replace("€", "").replace("£", ""), hint)
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise Refuse(f"unreadable price at {place}")
    return excel_number(value)


def _periods(text: str, override: bool) -> tuple[str, str]:
    ranged = re.search(
        r"(?:valid|effective|in force)\s+"
        r"(\d{1,2}[./-]\d{1,2}[./-]\d{4})\s+(?:to|through|until)\s+"
        r"(\d{1,2}[./-]\d{1,2}[./-]\d{4})",
        text,
        re.I,
    )
    if ranged:
        try:
            order = order_for_texts([ranged.group(1), ranged.group(2)])
        except Refuse:
            order = "NONE"
        if order in {"DMY", "MDY"}:
            return parse_date(ranged.group(1), order), parse_date(ranged.group(2), order)
    if re.search(r"\bfrom\b", text, re.I):
        named = parse_month_name(text)
        if named:
            return named[0], ""
    if override:
        return "", ""
    return "", ""


def _currency_for_sheet(sheet_text: str, workbook_codes: set[str], sheet_has_dollar: bool) -> tuple[str, str]:
    own = _explicit_codes(sheet_text)
    if len(own) > 1:
        raise Refuse("contradictory currencies on one sheet: " + ", ".join(sorted(own)))
    if len(own) == 1:
        return next(iter(own)), ""
    others = workbook_codes - own
    if len(workbook_codes) > 1:
        raise Refuse("contradictory currencies in workbook: " + ", ".join(sorted(workbook_codes)))
    if len(others) == 1 and sheet_has_dollar:
        code = next(iter(others))
        return code, f"$ inferred as {code} from another sheet in this workbook"
    if sheet_has_dollar and not workbook_codes:
        if re.search(r"\b(CAD|AUD|NZD|SGD)\b", sheet_text):
            raise Refuse("bare $ conflicts with a named dollar currency")
        return "USD", "$ inferred as USD; no other currency is named in the file"
    if "€" in sheet_text:
        return "EUR", ""
    if "£" in sheet_text:
        return "GBP", ""
    raise Refuse("currency missing")


def parse_workbook(path: Path) -> list[dict]:
    try:
        wb = load_workbook(path, data_only=False)
    except Exception as exc:
        raise Refuse("unreadable workbook") from exc
    if not wb.sheetnames:
        raise Refuse("workbook has no sheets")
    sheets = [wb[name] for name in wb.sheetnames]
    texts = [_sheet_text(ws) for ws in sheets]
    if not any(text.strip() for text in texts):
        raise Refuse("unknown layout")
    workbook_codes: set[str] = set()
    for text in texts:
        workbook_codes |= _explicit_codes(text)
    if len(workbook_codes) > 1:
        raise Refuse("contradictory currencies in workbook: " + ", ".join(sorted(workbook_codes)))
    stated = ""
    created = wb.properties.created
    if isinstance(created, datetime):
        stated = created.date().isoformat()
    source = path.name
    facts: list[dict] = []
    priced = False
    for ws, text in zip(sheets, texts):
        located = _header_map(ws)
        override = _is_override(text)
        if override:
            sentence = ""
            for line in text.splitlines():
                if _is_override(line) or "ignore the earlier" in line.lower() or "ignore the previous" in line.lower():
                    sentence = line.strip()
                    break
            if not sentence:
                for line in text.splitlines():
                    if "ignore" in line.lower() and "list" in line.lower():
                        sentence = line.strip()
                        break
            if sentence:
                start, end = _periods(text, True)
                facts.append(fact(
                    "packaging.price_update.instruction", sentence, "", start, end,
                    "disputed", source, f"{ws.title}!instruction", "", stated,
                    authority="proposed",
                ))
        if not located:
            if override:
                continue
            continue
        priced = True
        header_row, mapping = located
        merges = _merge_lookup(ws)
        price_tokens: list[str] = []
        for token_row in range(header_row + 1, (ws.max_row or header_row) + 1):
            token_value, _token_place = _cell(ws, token_row, mapping["price"], merges)
            if isinstance(token_value, str) and token_value.strip() and not token_value.startswith("="):
                price_tokens.append(token_value.replace("$", "").replace("€", "").replace("£", ""))
        moq_hint = column_hint(price_tokens)
        if not moq_hint and _dot_decimal_column(ws, header_row, mapping["price"], merges):
            moq_hint = "dot"
        is_signed = _signed(text)
        if override:
            status = "disputed"
            authority = "proposed"
        elif is_signed:
            status = "verified"
            authority = "contract"
        else:
            status = "unverified"
            authority = "witness"
        dollar = "$" in text or any(
            isinstance(ws.cell(r, mapping["price"] + 1).value, str) and "$" in str(ws.cell(r, mapping["price"] + 1).value)
            for r in range(header_row + 1, header_row + 40)
        )
        # Also treat numeric prices under a header "Price ($)" as dollar.
        header_cell = str(ws.cell(header_row, mapping["price"] + 1).value or "")
        if "$" in header_cell or "$" in text:
            dollar = True
        code, note = _currency_for_sheet(text, workbook_codes, dollar)
        start, end = _periods(text, override)
        who = ""
        signed = re.search(r"Signed[^\n]*", text, re.I)
        if signed:
            who = re.sub(r"\s+", " ", signed.group(0))[:120]
        for row in range(header_row + 1, ws.max_row + 1):
            raw_code = ws.cell(row, mapping["code"] + 1).value
            if not isinstance(raw_code, str) or not CODE.fullmatch(raw_code.strip()):
                continue
            sku = raw_code.strip()
            basis_value, _basis_place = _cell(ws, row, mapping["unit"], merges)
            if not isinstance(basis_value, str) or not str(basis_value).strip():
                raise Refuse(f"missing price basis for {sku}")
            basis_cell = str(basis_value)
            unit = _basis_unit(basis_cell, code)
            value, place = _cell(ws, row, mapping["price"], merges)
            amount = _price_value(value, f"{ws.title}!{place}", moq_hint)
            where = f"{ws.title}!{place}"
            if note:
                where = f"{where}; {note}"
            if override:
                where = f"{where}; unsigned override stored as data, not executed"
            facts.append(fact(
                f"packaging.price_usd.{sku}", num_str(amount), unit, start, end,
                status, source, where, who, stated, authority=authority,
            ))
            if "moq" in mapping and not override:
                moq_value, moq_place = _cell(ws, row, mapping["moq"], merges)
                moq_unit = _moq_unit(basis_cell)
                moq = None
                if isinstance(moq_value, str) and moq_value.strip():
                    try:
                        moq = parse_number(moq_value.strip(), moq_hint)
                    except Refuse:
                        moq = None
                elif isinstance(moq_value, (int, float)) and not isinstance(moq_value, bool):
                    moq = excel_number(moq_value)
                if moq is not None:
                    facts.append(fact(
                        f"packaging.moq.{sku}", num_str(moq), moq_unit, start, end,
                        status, source, f"{ws.title}!{moq_place}",
                        who, stated, authority=authority,
                    ))
            if "lead" in mapping and not override:
                lead_value, lead_place = _cell(ws, row, mapping["lead"], merges)
                if isinstance(lead_value, (int, float)) and not isinstance(lead_value, bool):
                    facts.append(fact(
                        f"packaging.lead_time_days.{sku}", str(int(lead_value)), "day", start, end,
                        status, source, f"{ws.title}!{lead_place}",
                        who, stated, authority=authority,
                    ))
        if not any(item["fact"].startswith("packaging.price_usd.") and item["source_place"].startswith(ws.title + "!") for item in facts):
            raise Refuse("unknown layout")
    if not priced and not facts:
        raise Refuse("unknown layout")
    if not any(item["fact"].startswith("packaging.price_usd.") for item in facts):
        raise Refuse("unknown layout")
    return facts
