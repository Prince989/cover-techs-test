"""Shift-lead chat. Only lines with a timestamp grammar are accepted."""

from __future__ import annotations

import re
from datetime import datetime, timedelta
from pathlib import Path

from ingester.locale_parse import num_str, order_for_texts, parse_date, parse_money_token, parse_number
from ingester.schema import Refuse, fact

LINE = re.compile(
    r"^(?P<date>\d{1,2}[./-]\d{1,2}[./-]\d{4}),\s*(?P<time>\d{1,2}:\d{2})\s+-\s+(?P<rest>.+)$"
)
MONTHS = {
    "january": 1, "february": 2, "march": 3, "april": 4, "may": 5, "june": 6,
    "july": 7, "august": 8, "september": 9, "october": 10, "november": 11, "december": 12,
}


def parse_chat(path: Path) -> list[dict]:
    try:
        text = path.read_text(encoding="utf-8")
    except UnicodeDecodeError as exc:
        raise Refuse("file is not utf-8 text") from exc
    raw_lines = text.splitlines()
    if not any(line.strip() for line in raw_lines):
        raise Refuse("empty file")
    messages = []
    for number, line in enumerate(raw_lines, start=1):
        match = LINE.match(line.strip())
        if match:
            messages.append((number, match))
    if len(messages) < 1 or len(messages) * 2 < sum(1 for line in raw_lines if line.strip()):
        raise Refuse("not a chat log")
    order = order_for_texts([item[1].group("date") for item in messages])
    source = path.name
    parsed = []
    for number, match in messages:
        when = parse_date(match.group("date"), order)
        clock = match.group("time")
        rest = match.group("rest")
        if ": " in rest:
            speaker, body = rest.split(": ", 1)
        else:
            speaker, body = "", rest
        parsed.append({
            "line": number,
            "when": when,
            "clock": clock,
            "speaker": speaker.strip(),
            "body": body.strip(),
            "prefix": f"{match.group('date')}, {clock}",
        })
    facts: list[dict] = []
    previous_by_speaker: dict[str, dict] = {}
    for index, message in enumerate(parsed):
        place = f"line {message['line']}; {message['prefix']}"
        body = message["body"]
        low = body.lower()
        stamp = _stamp(message["when"], message["clock"])
        made: list[dict] = []

        def add(name, value, unit, status, start="", end="", **extra):
            row = fact(
                name, value, unit, start or message["when"], end or message["when"],
                status, source, place, message["speaker"], message["when"],
                authority="witness", speaker=message["speaker"], at=stamp.isoformat(),
                **extra,
            )
            made.append(row)

        system = not message["speaker"]
        if system and body.lower().endswith(" left"):
            add("staffing.participant.left", body[:-5].strip(), "", "verified", message["when"], message["when"])
        elif system and re.search(r"\badded\b", low) and not re.search(r"\badded\s+\d+\b", low):
            add("staffing.participant.added", body, "", "verified", message["when"], message["when"])

        money_match = re.search(r"\$\s*[\d,]+(?:\.\d+)?", body)
        money_value = None
        if money_match:
            try:
                money_value = num_str(parse_money_token(money_match.group(0)))
            except Refuse:
                money_value = None
        if money_value and re.search(r"\byear\b", low) and re.search(r"energy|electricity|\bbill", low):
            add("energy.annual_cost", money_value, "USD", "estimated", "", "", topic="annual_cost")
            made[-1]["period_start"] = ""
            made[-1]["period_end"] = ""
        elif money_value and re.search(r"electricity|\bbill\b", low):
            period = _month_in(body, int(message["when"][:4]), anchor=max(low.find("electricity"), low.find("bill")))
            add(
                "elec.total_usd", money_value, "USD",
                "unverified", period[0] if period else message["when"], period[1] if period else message["when"],
            )

        if re.search(r"\b(\d+(?:\.\d+)?)\s*%\s+of\b", low) and re.search(r"energy|cost", low):
            percent = re.search(r"(\d+(?:\.\d+)?)\s*%", body).group(1)
            add("energy.share_of_costs", percent, "%", "unverified", "", "")
            made[-1]["period_start"] = ""
            made[-1]["period_end"] = ""

        if re.search(r"cannot find|can't find", low) and "gas" in low:
            period = _month_in(body, int(message["when"][:4]), anchor=low.find("gas"))
            add(
                "energy.gas.missing_bill", "unknown", "USD", "incomplete",
                period[0] if period else "", period[1] if period else "",
            )

        if re.search(r"\bnot sure\b", low):
            window = " ".join(item["body"] for item in parsed[max(0, index - 3):index + 1]).lower()
            if re.search(r"litre|liter|blend|capacity|how many", window):
                add("water.ro.daily_blend_volume", "unknown", "L", "incomplete", message["when"], message["when"])

        tank = re.search(r"tank at\s+(\d+(?:\.\d+)?)\b", low)
        if tank and not re.search(r"°|degrees|\bc\b|\bf\b", low[tank.end():tank.end() + 12]):
            add("maintenance.hot_water.reading", tank.group(1), "", "incomplete", message["when"], message["when"])

        degrees = re.search(r"(\d+(?:\.\d+)?)\s+degrees\b", low)
        if degrees and re.search(r"cold[\s-]*store", low) and not re.search(r"celsius|fahrenheit|°\s*[cf]", low):
            add("maintenance.cold_store.reading", degrees.group(1), "", "incomplete", message["when"], message["when"])

        if re.search(r"changeover", low):
            minutes = _minutes(body)
            if minutes is not None:
                add("production.changeover.minutes", str(minutes), "min", "unverified", message["when"], message["when"], topic="changeover")
            elif re.search(r"\bnot\b", low):
                add("production.changeover.minutes", "disagrees", "", "unverified", message["when"], message["when"], topic="changeover")
        elif index and "changeover" in parsed[index - 1]["body"].lower() and re.search(r"\bnot\b", low):
            earlier = _stamp(parsed[index - 1]["when"], parsed[index - 1]["clock"])
            if stamp - earlier <= timedelta(minutes=30):
                add("production.changeover.minutes", "disagrees", "", "unverified", message["when"], message["when"], topic="changeover")

        cover = re.search(r"(one|two|three|four|\d+)\s+weeks?\s+of\s+cover\b", low)
        if cover:
            words = {"one": "1", "two": "2", "three": "3", "four": "4"}
            add("planning.cover_weeks", words.get(cover.group(1), cover.group(1)), "week", "unverified", message["when"], "", topic="cover")
            made[-1]["period_end"] = ""
        if re.search(r"\bno\s+cover\b", low):
            add("planning.cover_weeks", "none", "", "unverified", message["when"], "", topic="cover")
            made[-1]["period_end"] = ""

        timer_value = _sunday_timer_value(low)
        if timer_value:
            add("maintenance.hot_water.sunday_timer", timer_value, "", "unverified", message["when"], message["when"], topic="timer")

        if re.search(r"nothing big runs at night|nights only clean", low):
            add("production.night_activity", "clean only", "", "unverified", message["when"], "", topic="night")
            made[-1]["period_end"] = ""

        batches = re.search(r"(\d+)\s+batches", low)
        if batches:
            when_day = message["when"]
            if "yesterday" in low:
                when_day = (datetime.strptime(message["when"], "%Y-%m-%d").date() - timedelta(days=1)).isoformat()
            line = ""
            line_match = re.search(r"line\s+([A-Z])\b", body, re.I)
            if line_match:
                line = line_match.group(1).upper()
            add(
                "production.batches", batches.group(1), "batch", "unverified",
                when_day, when_day, topic="batches", line=line,
            )

        if re.search(r"\bidle\b", low) and not re.search(r"\b(?:not|never)\s+idle\b|n't\s+idle\b", low):
            clause = next(
                (part for part in re.split(r"[.;]", body) if re.search(r"\bidle\b", part, re.I)),
                body,
            )
            line_match = re.search(r"line\s+([A-Z])\b", clause, re.I)
            start, end = _week(message["when"])
            add(
                "production.line_state", "idle", "", "unverified", start, end,
                topic="idle", line=line_match.group(1).upper() if line_match else "",
            )

        flow = re.search(r"(\d+(?:\.\d+)?)\s*m3(?:\s*/\s*h|\s+per\s+hour)", low)
        if flow:
            name = "water.ro.permeate_normal" if "normal" in low else "water.ro.permeate"
            flow_day = message["when"]
            if "yesterday" in low:
                flow_day = (datetime.strptime(message["when"], "%Y-%m-%d").date() - timedelta(days=1)).isoformat()
            add(name, flow.group(1), "m3/h", "unverified", flow_day, flow_day)
        normal = re.search(r"normal is\s+(\d+(?:\.\d+)?)", low)
        if normal:
            add("water.ro.permeate_normal", normal.group(1), "m3/h", "unverified", "", "")
            made[-1]["period_start"] = ""
            made[-1]["period_end"] = ""

        speed = re.search(r"(\d+(?:\.\d+)?)\s*%", body)
        if speed and re.search(r"filler", low):
            scope = "A" if re.search(r"filler\s+a\b", low) and "both" not in low else "A and B" if "both" in low else ""
            value = f"{scope} at {speed.group(1)}%".strip()
            add("maintenance.filler.speed_state", value, "", "unverified", message["when"], message["when"], topic="filler")

        if re.search(r"\bone third\b|\ba third\b", low) and "report" in low:
            add("energy.cooling.cited_saving", "1/3", "fraction", "unverified", "", "")
            made[-1]["period_start"] = ""
            made[-1]["period_end"] = ""

        # Explicit correction of this speaker's previous claim.
        if re.search(r"\bsorry\b|\bcorrection\b", low) and message["speaker"] in previous_by_speaker:
            prior = previous_by_speaker[message["speaker"]]
            if stamp - prior["at"] <= timedelta(minutes=30):
                for old in prior["rows"]:
                    if old.get("_topic") and any(item.get("_topic") == old.get("_topic") for item in made):
                        old["status"] = "superseded"
                        old["source_place"] = f"{old['source_place']}; corrected at {message['prefix']}"

        if message["speaker"]:
            previous_by_speaker[message["speaker"]] = {"at": stamp, "rows": made}
        facts.extend(made)
    return facts


def _sunday_timer_value(low: str) -> str | None:
    """Hot-water Sunday timer only. Negated heating is off, not on.

    A compressor or Saturday timer is a different fact and is not stored here.
    A positive heating report in the same line beats "I thought it was off".
    """
    if not re.search(r"hot[\s-]?water|\btank\b|\bsunday\b", low):
        return None
    negation = r"(?:n't\b|\b(?:no|not|without)\b)"
    without_negation = re.sub(
        rf"{negation}(?:\s+\w+){{0,3}}\s+heating\b",
        " ",
        low,
    )
    if re.search(r"\b(?:was heating|heating on|still heating)\b", without_negation):
        return "heating"
    if re.search(r"\b(?:set to off|switched off|turned off)\b|\boff\b", low):
        return "off"
    if re.search(rf"{negation}(?:\s+\w+){{0,3}}\s+heating\b", low):
        return "off"
    return None


def _stamp(day: str, clock: str) -> datetime:
    hour, minute = clock.split(":")
    return datetime.strptime(day, "%Y-%m-%d").replace(hour=int(hour), minute=int(minute))


def _minutes(body: str) -> int | None:
    match = re.search(r"(\d+)\s*h(?:ours?)?\s*(\d+)\s*min", body, re.I)
    if match:
        return int(match.group(1)) * 60 + int(match.group(2))
    match = re.search(r"(\d+)\s*(?:minutes|min)\b", body, re.I)
    if match:
        return int(match.group(1))
    return None


def _week(day: str) -> tuple[str, str]:
    current = datetime.strptime(day, "%Y-%m-%d").date()
    start = current - timedelta(days=current.weekday())
    end = start + timedelta(days=6)
    return start.isoformat(), end.isoformat()


def _month_in(body: str, fallback_year: int | None = None, anchor: int | None = None) -> tuple[str, str] | None:
    from calendar import monthrange

    found: list[tuple[int, int, int]] = []
    for name, number in MONTHS.items():
        if name == "may":
            pattern = r"(?:\d{1,2}\s+may\b|(?:in|of|for|during)\s+may\b|\bmay\s+20\d{2}\b)"
        else:
            pattern = rf"\b{name}\b"
        for match in re.finditer(pattern, body, re.I):
            year = re.search(r"\b(20\d{2})\b", body)
            yr = int(year.group(1)) if year else fallback_year
            if not yr:
                continue
            found.append((match.start(), number, yr))
    if not found:
        return None
    if anchor is None or anchor < 0:
        _start, number, yr = found[0]
    else:
        _start, number, yr = min(found, key=lambda item: abs(item[0] - anchor))
    last = monthrange(yr, number)[1]
    return f"{yr:04d}-{number:02d}-01", f"{yr:04d}-{number:02d}-{last:02d}"
