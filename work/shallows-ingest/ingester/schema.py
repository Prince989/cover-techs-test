"""Fact rows and the per-file summary row."""

from __future__ import annotations

COLUMNS = [
    "fact",
    "value",
    "unit",
    "period_start",
    "period_end",
    "status",
    "source_file",
    "source_place",
    "stated_by",
    "stated_on",
]

FACT_STATUSES = {
    "verified",
    "estimated",
    "unverified",
    "disputed",
    "superseded",
    "duplicate",
    "incomplete",
}
FILE_STATUSES = {"read", "refused"}


class Refuse(Exception):
    """The file's layout or a required token cannot be read without guessing."""

    def __init__(self, reason: str) -> None:
        super().__init__(reason)
        self.reason = reason


def fact(
    name: str,
    value: object,
    unit: str = "",
    start: str = "",
    end: str = "",
    status: str = "unverified",
    source: str = "",
    place: str = "",
    who: str = "",
    when: str = "",
    **internal: object,
) -> dict:
    if status not in FACT_STATUSES:
        raise ValueError(f"bad fact status {status}")
    row = {
        "fact": name,
        "value": "" if value is None else str(value),
        "unit": unit or "",
        "period_start": start or "",
        "period_end": end or "",
        "status": status,
        "source_file": source,
        "source_place": place,
        "stated_by": who or "",
        "stated_on": when or "",
    }
    for key, item in internal.items():
        row["_" + key] = item
    return row


def file_row(name: str, count: int, status: str, place: str) -> dict:
    if status not in FILE_STATUSES:
        raise ValueError(status)
    return {
        "fact": "file",
        "value": str(count),
        "unit": "",
        "period_start": "",
        "period_end": "",
        "status": status,
        "source_file": name,
        "source_place": place,
        "stated_by": "",
        "stated_on": "",
    }


def public_row(row: dict) -> dict:
    return {key: row.get(key, "") for key in COLUMNS}
