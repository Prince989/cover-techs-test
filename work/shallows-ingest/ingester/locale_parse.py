"""Dates and numbers. Ambiguous tokens refuse; they are not guessed."""

from __future__ import annotations

import calendar
import re
from datetime import date

from ingester.schema import Refuse


def _decimal():
    from decimal import Decimal, ROUND_HALF_UP

    return Decimal, ROUND_HALF_UP

SLASH = re.compile(r"^(\d{1,2})[./-](\d{1,2})[./-](\d{4})$")
ISO = re.compile(r"^(\d{4})[./-](\d{1,2})[./-](\d{1,2})$")
MONTHS = {
    "january": 1, "february": 2, "march": 3, "april": 4, "may": 5, "june": 6,
    "july": 7, "august": 8, "september": 9, "october": 10, "november": 11, "december": 12,
}


def _valid(year: int, month: int, day: int) -> date:
    try:
        return date(year, month, day)
    except ValueError as exc:
        raise Refuse(f"impossible date {year:04d}-{month:02d}-{day:02d}") from exc


def slash_order(samples: list[tuple[int, int]]) -> str | None:
    """Return DMY or MDY from slash-like dates, or None if the file must be refused.

    ISO dates are not evidence. A part above 12 on one side fixes the order.
    Both sides claiming the day, or every date having both parts <= 12, is a refusal.
    """
    dmy = False
    mdy = False
    for part1, part2 in samples:
        if part1 > 12 and part2 <= 12:
            dmy = True
        elif part2 > 12 and part1 <= 12:
            mdy = True
        elif part1 > 12 and part2 > 12:
            return None
    if dmy and mdy:
        return None
    if dmy:
        return "DMY"
    if mdy:
        return "MDY"
    if samples:
        return None
    return "NONE"


def collect_slash_parts(texts: list[str]) -> list[tuple[int, int]]:
    parts: list[tuple[int, int]] = []
    for text in texts:
        for match in re.finditer(r"\b(\d{1,2})[./-](\d{1,2})[./-](\d{4})\b", text):
            parts.append((int(match.group(1)), int(match.group(2))))
    return parts


def order_for_texts(texts: list[str]) -> str:
    samples = collect_slash_parts(texts)
    order = slash_order(samples)
    if order is None:
        raise Refuse(
            "ambiguous or conflicting slash dates; need a day above 12 on one side, "
            "and not on both sides"
        )
    return order


def parse_date(token: str, order: str) -> str:
    token = token.strip()
    iso = ISO.fullmatch(token)
    if iso:
        year, month, day = (int(iso.group(i)) for i in (1, 2, 3))
        return _valid(year, month, day).isoformat()
    slash = SLASH.fullmatch(token)
    if not slash:
        raise Refuse(f"unreadable date {token}")
    a, b, year = (int(slash.group(i)) for i in (1, 2, 3))
    if order == "DMY":
        return _valid(year, b, a).isoformat()
    if order == "MDY":
        return _valid(year, a, b).isoformat()
    raise Refuse(f"ambiguous date {token}")


def parse_month_name(text: str) -> tuple[str, str] | None:
    match = re.search(
        r"\b(\d{1,2})\s+(January|February|March|April|May|June|July|August|"
        r"September|October|November|December)\s+(\d{4})\b",
        text,
        re.I,
    )
    if match:
        day = int(match.group(1))
        month = MONTHS[match.group(2).lower()]
        year = int(match.group(3))
        got = _valid(year, month, day).isoformat()
        return got, got
    match = re.search(
        r"\b(January|February|March|April|May|June|July|August|September|"
        r"October|November|December)\s+(\d{4})\b",
        text,
        re.I,
    )
    if not match:
        return None
    month = MONTHS[match.group(1).lower()]
    year = int(match.group(2))
    last = calendar.monthrange(year, month)[1]
    return date(year, month, 1).isoformat(), date(year, month, last).isoformat()


def _dec(value: str):
    Decimal, _rounding = _decimal()
    return Decimal(value)


def parse_number(token: str, hint: str = "") -> Decimal:
    """Parse one numeric token.

    hint is '' or 'dot' or 'comma' or 'us', taken from unambiguous siblings.
    A comma followed by 1 or 2 digits is a decimal comma. Exactly 3 digits
    after a single comma is refused unless a sibling shows the decimal mark.
    """
    text = token.strip().replace(" ", "").replace("\u00a0", "")
    text = text.replace("−", "-").replace("–", "-")
    sign = ""
    if text.startswith(("+", "-")):
        sign, text = text[0], text[1:]
    if not text or not re.fullmatch(r"[\d.,]+", text):
        raise Refuse(f"unreadable number {token}")
    if text.count(",") and text.count(".") and not (
        re.fullmatch(r"\d{1,3}(,\d{3})+(\.\d+)?", text)
        or re.fullmatch(r"\d{1,3}(\.\d{3})+(,\d+)?", text)
    ):
        raise Refuse(f"malformed number {token}")

    if re.fullmatch(r"\d+", text):
        number = _dec(text)
    elif re.fullmatch(r"\d+\.\d{1,2}", text) or re.fullmatch(r"\d+\.\d{4,}", text):
        number = _dec(text)
    elif re.fullmatch(r"\d+,\d{1,2}", text):
        number = _dec(text.replace(",", "."))
    elif re.fullmatch(r"\d{1,3}(,\d{3})+\.\d+", text) or re.fullmatch(r"\d{1,3}(,\d{3}){2,}", text):
        number = _dec(text.replace(",", ""))
    elif re.fullmatch(r"\d{1,3}(\.\d{3})+,\d+", text):
        number = _dec(text.replace(".", "").replace(",", "."))
    elif re.fullmatch(r"\d+,\d{3}", text):
        if hint == "dot":
            number = _dec(text.replace(",", ""))
        elif hint == "comma":
            raise Refuse(f"ambiguous number {token}")
        else:
            raise Refuse(f"ambiguous number {token}")
    elif re.fullmatch(r"\d+\.\d{3}", text):
        if hint == "comma":
            number = _dec(text.replace(".", ""))
        elif hint == "dot":
            number = _dec(text)
        else:
            raise Refuse(f"ambiguous number {token}")
    else:
        raise Refuse(f"malformed number {token}")
    if sign == "-":
        number = -number
    return number


def column_hint(tokens: list[str]) -> str:
    """Hint used only for the ambiguous 'exactly three digits after one comma' case.

    A column may contain both 19878.0 and 19896,0. Each of those is unambiguous
    on its own. The hint is 'dot' or 'comma' only when every marked token agrees.
    """
    dot = False
    comma = False
    for token in tokens:
        text = token.strip().replace(" ", "").lstrip("+-")
        if (
            re.fullmatch(r"\d+\.\d{1,2}", text)
            or re.fullmatch(r"\d+\.\d{4,}", text)
            or re.fullmatch(r"\d{1,3}(,\d{3})+\.\d+", text)
        ):
            dot = True
        elif re.fullmatch(r"\d+,\d{1,2}", text) or re.fullmatch(r"\d{1,3}(\.\d{3})+,\d+", text):
            comma = True
    if dot and not comma:
        return "dot"
    if comma and not dot:
        return "comma"
    return ""


def money(value):
    Decimal, rounding = _decimal()
    if not isinstance(value, Decimal):
        value = Decimal(str(value))
    return value.quantize(Decimal("0.01"), rounding=rounding)


def num_str(value: Decimal) -> str:
    text = format(value, "f")
    if "." in text:
        text = text.rstrip("0").rstrip(".")
    return text or "0"


def excel_number(value: float | int):
    Decimal, _rounding = _decimal()
    if isinstance(value, int) and not isinstance(value, bool):
        return Decimal(value)
    return Decimal(f"{float(value):.6f}")


def parse_money_token(token: str) -> Decimal:
    text = token.strip().replace("$", "").replace("€", "").replace("£", "").replace(" ", "")
    return money(parse_number(text, hint="dot" if "." in text else ""))
