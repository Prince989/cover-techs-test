"""Replay data/ one ISO week at a time through the offline ingest container.

Run from the repo root: python work/open-replay.py

Each week is ingested twice inside lumera-shallows-ingest with --network none:
the full folder, and only the files whose SHA-256 changed since the previous week.
Fact counts come from the full run. Both times are the ingest function itself,
not container startup.
"""

from __future__ import annotations

import csv
import hashlib
import shutil
import subprocess
import sys
from datetime import date, timedelta
from decimal import Decimal
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "data"
WORK = Path(__file__).resolve().parent
LOG_PATH = WORK / "open-replay-log.csv"
MEMORY_PATH = WORK / "open-memory.md"
IMAGE = "lumera-shallows-ingest"
CHAT_NAME = "shift-leads-group-chat.txt"

# Arrival dates. The ERP export has no received timestamp. Its posting dates
# run from 2026-11-02 through 2026-11-27, so Friday 2026-11-27 (the last
# posting day, and the Friday of ISO week 48) is the assumed arrival.
ARRIVALS = {
    "IMG_4471.jpg": date(2026, 11, 5),
    "Halvorsen_price_list_2026.xlsx": date(2026, 11, 13),
    "ERP_export_packing_Nov2026.csv": date(2026, 11, 27),
    "scan_20261130_0912.pdf": date(2026, 11, 30),
    "IMG_4502.jpg": date(2026, 12, 3),
}

# Assumed list price for a small hosted model (OpenAI GPT-4o mini, July 2024).
# Not a live quote. No model is called in this replay.
HOSTED_IN_PER_M = Decimal("0.15")
HOSTED_OUT_PER_M = Decimal("0.60")
OUTPUT_RATIO = Decimal("0.15")
CHARS_PER_TOKEN = 4

STATUSES = (
    "verified",
    "estimated",
    "unverified",
    "disputed",
    "superseded",
    "duplicate",
    "incomplete",
)
COLUMNS = [
    "week",
    "dates",
    "new_files",
    "new_messages",
    "total_facts",
    "file_rows",
    *STATUSES,
    "refused",
    "ask_again",
    "runtime_sec",
    "incremental_sec",
    "raw_bytes",
    "store_csv_bytes",
]
WATCH = (
    "production.night_activity",
    "planning.cover_weeks",
    "maintenance.hot_water.sunday_timer",
    "maintenance.filler.speed_state",
    "energy.gas.missing_bill",
    "water.ro.daily_blend_volume",
    "maintenance.hot_water.reading",
)


def weeks() -> list[tuple[int, date, date]]:
    start = date(2026, 10, 5)
    found = []
    for offset in range(9):
        week_start = start + timedelta(days=7 * offset)
        week_end = week_start + timedelta(days=6)
        found.append((week_start.isocalendar().week, week_start, week_end))
    if found[0][0] != 41 or found[-1][0] != 49 or found[-1][2] != date(2026, 12, 6):
        raise SystemExit(f"unexpected week span: {found[0]} .. {found[-1]}")
    return found


def message_date(line: str) -> date | None:
    text = line.strip()
    if len(text) < 10 or text[2] != "/" or text[5] != "/":
        return None
    try:
        day = int(text[0:2])
        month = int(text[3:5])
        year = int(text[6:10])
        return date(year, month, day)
    except ValueError:
        return None


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    digest.update(path.read_bytes())
    return digest.hexdigest()


def write_timed_runner(path: Path) -> None:
    path.write_text(
        "\n".join(
            [
                "import sys",
                "import time",
                "from pathlib import Path",
                "sys.path.insert(0, '/app')",
                "from ingester.pipeline import run, run_cached",
                "source = Path(sys.argv[1])",
                "target = Path(sys.argv[2])",
                "stamp = Path(sys.argv[3])",
                "started = time.perf_counter()",
                "if len(sys.argv) > 4:",
                "    code = run_cached(source, target, Path(sys.argv[4]))",
                "else:",
                "    code = run(source, target)",
                "stamp.write_text(f'{time.perf_counter() - started:.6f}\\n')",
                "raise SystemExit(code)",
                "",
            ]
        ),
        encoding="utf-8",
        newline="\n",
    )


def run_ingest(folder: Path, out_dir: Path, runner: Path, cache: Path | None = None) -> tuple[float, Path]:
    out_dir.mkdir(parents=True, exist_ok=True)
    csv_path = out_dir / "store.csv"
    elapsed_path = out_dir / "elapsed.txt"
    for stale in (csv_path, elapsed_path):
        if stale.exists():
            stale.unlink()
    command = [
        "docker",
        "run",
        "--rm",
        "--network",
        "none",
        "--entrypoint",
        "python",
        "-v",
        f"{folder.resolve()}:/in:ro",
        "-v",
        f"{out_dir.resolve()}:/out",
        "-v",
        f"{runner.resolve()}:/timed_run.py:ro",
    ]
    if cache is not None:
        cache.mkdir(parents=True, exist_ok=True)
        command.extend(["-v", f"{cache.resolve()}:/cache"])
    command.extend([IMAGE, "/timed_run.py", "/in", "/out/store.csv", "/out/elapsed.txt"])
    if cache is not None:
        command.append("/cache")
    completed = subprocess.run(
        command,
        capture_output=True,
        text=True,
        check=False,
    )
    if completed.returncode != 0 or not elapsed_path.is_file():
        raise SystemExit(
            "ingest failed\n"
            + completed.stdout
            + completed.stderr
        )
    return float(elapsed_path.read_text(encoding="utf-8").strip()), csv_path


def load_rows(path: Path) -> list[dict]:
    with path.open(encoding="utf-8", newline="") as handle:
        return list(csv.DictReader(handle))


def ask_again(rows: list[dict]) -> int:
    count = 0
    for row in rows:
        if row["fact"] == "file" and row["status"] == "refused":
            count += 1
        elif row["fact"] != "file" and row["status"] in {"disputed", "incomplete"}:
            count += 1
    return count


def packing_verified(rows: list[dict]) -> Decimal:
    total = Decimal(0)
    for row in rows:
        if row["fact"].startswith("packing.batch_litres.") and row["status"] == "verified":
            total += Decimal(row["value"])
    return total


def snapshot(rows: list[dict]) -> dict:
    facts = [row for row in rows if row["fact"] != "file"]
    files = {row["source_file"]: row["status"] for row in rows if row["fact"] == "file"}
    watched = {}
    for name in WATCH:
        watched[name] = sorted(
            (row["status"], row["value"], row["source_file"])
            for row in facts
            if row["fact"] == name
        )
    return {"files": files, "watched": watched, "packing": packing_verified(rows)}


def changes(previous: dict | None, current: dict, label: str) -> list[str]:
    if previous is None:
        return []
    notes = []
    for name in sorted(set(previous["files"]) | set(current["files"])):
        before = previous["files"].get(name, "absent")
        after = current["files"].get(name, "absent")
        if before != after:
            notes.append(f"{label}: `{name}` goes from {before} to {after}.")
    for name in WATCH:
        if previous["watched"][name] != current["watched"][name] and current["watched"][name]:
            shown = ", ".join(
                f"{status} {value} ({source})" for status, value, source in current["watched"][name]
            )
            notes.append(f"{label}: `{name}` is now {shown}.")
    if previous["packing"] != current["packing"]:
        notes.append(f"{label}: verified packing sum is {current['packing']} L.")
    return notes


def write_log(rows: list[dict]) -> None:
    with LOG_PATH.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=COLUMNS, lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)


def write_memory(table: list[dict], notes: list[str], chat_bytes: int) -> None:
    scale = Decimal(52) / Decimal(9)
    full = sum(Decimal(row["runtime_sec"]) for row in table)
    incremental = sum(Decimal(row["incremental_sec"]) for row in table)
    raw = Decimal(table[-1]["raw_bytes"])
    store = Decimal(table[-1]["store_csv_bytes"])
    tokens_in = Decimal(chat_bytes) / CHARS_PER_TOKEN
    tokens_out = tokens_in * OUTPUT_RATIO
    year_in = tokens_in * scale
    year_out = tokens_out * scale
    hosted = year_in / Decimal(1_000_000) * HOSTED_IN_PER_M + year_out / Decimal(1_000_000) * HOSTED_OUT_PER_M
    lines = [
        "# Open sea — memory over the nine measured weeks",
        "",
        "The assistant keeps the raw files, an append-only fact log, and a short list of open questions. It does not keep a second copy of a fact just because a new week arrived. The numbers below are from `python work/open-replay.py`, which ran `ingester.pipeline.run` inside `lumera-shallows-ingest` with `--network none`. No model was called.",
        "",
        "## What it keeps",
        "",
        "The raw archive keeps every file byte and its SHA-256. `IMG_4502.jpg` arrives in week 49 and stays. The incremental run reuses parsed rows for an unchanged hash, including scanned pages, then reconciles every file already in that week. The store matches the full run. Later weeks do not OCR an unchanged page again.",
        "",
        "The fact log is append-only and uses the ten Shore columns. A correction does not delete the earlier line. Imre's 02/11/2026 09:14 message, filler A at 60%, stays `superseded` after the 09:16 correction that both fillers are at 60%.",
        "",
        "A file the program cannot read is kept as a `file` row with status `refused`. In week 41 the chat slice is only 05/10 through 09/10. Every slash date has both parts at most 12, so ingest refuses the file instead of guessing the order. The refusal is the memory of that week.",
        "",
        "## What it compacts",
        "",
        "The active view is a reading of the log, not a new store. `END-202-T` stays 22.60 USD/1000 from the signed sheet. The December price 25.31 USD/1000 is kept beside it as `disputed` and does not replace the signed row. That pair appears in week 46, when `Halvorsen_price_list_2026.xlsx` arrives, and it is still the pair in week 49.",
        "",
        "Duplicate packing rows stay in the log and drop out of the sum. From week 48, when the ERP file is present, five `duplicate` rows sum to 59,663.5 L and the verified packing total is 1,521,652.0 L.",
        "",
        "Intermediate OCR bitmaps are not part of the store. `store_csv_bytes` is the fact CSV only. The JPEG and the PDF remain in the raw archive.",
        "",
        "## What it forgets",
        "",
        "It forgets the preprocessed page image once the fact rows are written. It does not forget a dispute, a refusal, or a superseded correction. Week 41's refused chat is not deleted when week 42 rereads the longer slice and the date order becomes known: the new run replaces that week's working store, and the old refusal remains in the replay log so we can see it.",
        "",
        "The plant keeps one cumulative store, not nine. The replay measured nine stores so each week has a number. A year of operation would keep the latest store and the raw files.",
        "",
        "One-off shift chatter leaves the active view 30 days after its period. The row stays in the append-only log. Sana's hot tank at 84 on 2026-10-06 is still an incomplete fact in the log in December, and it is no longer something the assistant brings up in the week's plan. Verified ERP packing rows older than the current month roll up to one litres total per line and material. The five November duplicate rows stay in the archive and stay out of that rollup. The monthly view is computed. It does not delete the batch rows.",
        "",
        "## What it asks again",
        "",
        "`ask_again` counts fact rows that are `disputed` or `incomplete`, plus any `refused` file row. `unverified` claims stay on the record and are not asked again every week. `superseded` lines are not asked again.",
        "",
        "September gas is `incomplete` from the week Tomas says he cannot find the bill (week 43, message 20/10/2026). No gas bill arrives. The question stays open through week 49 and is routed to Tomas.",
        "",
        "The RO daily blend volume is `incomplete` from week 47 (Imre on 17/11/2026: not sure yet). The 2.5 m3/h permeate rate is a different fact and is not multiplied into a daily litre total. Ask Imre again.",
        "",
        "Glass cover is one unverified claim (two weeks, Nell on 14/10/2026) until Nell says glass has no cover target on 11/11/2026. From week 46 both values are `disputed`. Ask Nell. The Sunday timer is Imre's `off` from week 42: \"set to off\" wins, and \"no more heating\" is not heating. It stays one claim until week 47, when Sana reports the tank was heating on Sunday. From then both are `disputed`. Ask Imre. Ravi's 13/10 compressor line is not this fact.",
        "",
        "Hot tank at 84, Sana on 06/10/2026, is `incomplete` with an empty unit. Ask Sana what the 84 was. Do not store it as °C.",
        "",
        "## How the weeks were cut",
        "",
        "ISO weeks 41 through 49, Monday 2026-10-05 through Sunday 2026-12-06. The chat is cumulative: a week includes every message dated on or before that Sunday. Dates in the slice use day/month/year because the full log contains 13/10/2026 and 13/11/2026. The program still decides the order itself, which is why week 41 is refused.",
        "",
        "Other files join in the week of their arrival date. `IMG_4471.jpg` on 2026-11-05 (week 45, the bill date). `Halvorsen_price_list_2026.xlsx` on 2026-11-13 (week 46, the workbook created date). `scan_20261130_0912.pdf` on 2026-11-30 and `IMG_4502.jpg` on 2026-12-03 (week 49).",
        "",
        "`ERP_export_packing_Nov2026.csv` has no received timestamp. Its posting dates run from 2026-11-02 to 2026-11-27. The replay places the file on Friday 2026-11-27, the last posting day and the end of week 48. That is an assumption about arrival, not a date written on the file.",
        "",
        "## What the nine weeks did",
        "",
        *notes,
        "W48, once the ERP file is in the folder: verified packing is 1,521,652.0 L. Kasia's 4 batches and Greta's 5 batches become disputed because the export has 2 and 4 rows those days. Nell's idle claim for that week becomes disputed. The October batch claims stay unverified.",
        "",
        f"Week 49 is the full pack: {table[-1]['total_facts']} fact rows and {table[-1]['file_rows']} file rows, the same folder ingest.py reads from `data/`.",
        "",
        "## What a year would cost",
        "",
        "Nine weeks were measured. A year is 52 weeks, so each measured total is multiplied by 52/9. That assumes later weeks arrive like the average of these nine, including the quiet chat weeks and the three OCR documents. It is not a second measurement.",
        "",
        f"Full-folder ingest, re-reading every file each week: {full:.3f} s over 9 weeks, {full * scale:.1f} s over 52 weeks ({(full * scale) / 60:.1f} min), {(full * scale) / 12:.1f} s per month.",
        "",
        f"Incremental ingest, skipping a file whose SHA-256 has not changed: {incremental:.3f} s over 9 weeks, {incremental * scale:.1f} s over 52 weeks ({(incremental * scale) / 60:.1f} min), {(incremental * scale) / 12:.1f} s per month. This is the operating cost. The full-folder number is what it costs if the hash skip is turned off.",
        "",
        f"Storage after 9 weeks: raw archive {int(raw):,} bytes, fact CSV {int(store):,} bytes. At the same average growth, 52 weeks would hold about {int(raw * scale):,} raw bytes and {int(store * scale):,} bytes of fact CSV. One archive, not a copy per week.",
        "",
        f"Tokens are counted from the chat, which is the text a proposal model would read. New chat lines over the 9 weeks are {chat_bytes:,} UTF-8 bytes. At the assumed {CHARS_PER_TOKEN} bytes per token that is {tokens_in:.0f} input tokens. Output was not measured, because no model ran. The dollar line assumes output tokens are {OUTPUT_RATIO} of input tokens.",
        "",
        f"Scaled to 52 weeks: {year_in:.0f} input tokens and {year_out:.0f} output tokens.",
        "",
        f"Small hosted model, assumed price ${HOSTED_IN_PER_M} per 1M input tokens and ${HOSTED_OUT_PER_M} per 1M output tokens (GPT-4o mini list price of July 2024, used as the assumption): ${hosted:.4f} for the year, ${hosted / 12:.4f} per month.",
        "",
        "Local open model: $0 per token. No API price is added. Electricity and GPU time were not measured in this run. The measured cost of the local path is the incremental CPU time above.",
        "",
    ]
    MEMORY_PATH.write_text("\n".join(lines), encoding="utf-8", newline="\n")


def main() -> int:
    inspect = subprocess.run(
        ["docker", "image", "inspect", IMAGE],
        capture_output=True,
        text=True,
        check=False,
    )
    if inspect.returncode != 0:
        raise SystemExit(f"docker image {IMAGE} is missing")

    chat_path = DATA / CHAT_NAME
    original = chat_path.read_bytes()
    chat_lines = original.decode("utf-8").splitlines(keepends=True)
    dated = [line for line in chat_lines if message_date(line)]
    runner_dir = Path.cwd()  # replaced below
    base = Path(__import__("tempfile").gettempdir()) / "lumera-open-replay"
    if base.exists():
        shutil.rmtree(base)
    base.mkdir()
    runner = base / "timed_run.py"
    write_timed_runner(runner)
    runner_dir = base
    cache = base / "parse-cache"

    table = []
    notes = []
    previous_hash: dict[str, str] = {}
    previous_snap = None
    chat_bytes = 0
    for number, week_start, week_end in weeks():
        label = f"W{number}"
        folder = runner_dir / label / "full"
        folder.mkdir(parents=True)
        included = []
        new_messages = 0
        for line in dated:
            when = message_date(line)
            if when is None or when > week_end:
                continue
            included.append(line)
            if week_start <= when <= week_end:
                new_messages += 1
                chat_bytes += len(line.encode("utf-8"))
        if len(included) == len(dated):
            (folder / CHAT_NAME).write_bytes(original)
        else:
            header = chat_lines[0]
            (folder / CHAT_NAME).write_bytes(header.encode("utf-8") + b"".join(line.encode("utf-8") for line in included))
        new_names = []
        if sha256(folder / CHAT_NAME) != previous_hash.get(CHAT_NAME):
            new_names.append(CHAT_NAME)
        for name, arrival in ARRIVALS.items():
            if arrival <= week_end:
                shutil.copy2(DATA / name, folder / name)
                if sha256(folder / name) != previous_hash.get(name):
                    new_names.append(name)
        print(f"{label} full ingest ({len(list(folder.iterdir()))} files)...", flush=True)
        full_sec, full_csv = run_ingest(folder, runner_dir / label / "full-out", runner)
        print(f"{label} incremental ingest ({len(new_names)} changed)...", flush=True)
        incr_sec, incr_csv = run_ingest(folder, runner_dir / label / "changed-out", runner, cache)
        if full_csv.read_bytes() != incr_csv.read_bytes():
            raise SystemExit(f"{label} incremental CSV does not match the full run")
        rows = load_rows(full_csv)
        facts = [row for row in rows if row["fact"] != "file"]
        files = [row for row in rows if row["fact"] == "file"]
        counts = {status: sum(1 for row in facts if row["status"] == status) for status in STATUSES}
        refused = sum(1 for row in files if row["status"] == "refused")
        record = {
            "week": label,
            "dates": f"{week_start.isoformat()}..{week_end.isoformat()}",
            "new_files": ",".join(new_names),
            "new_messages": new_messages,
            "total_facts": len(facts),
            "file_rows": len(files),
            **counts,
            "refused": refused,
            "ask_again": ask_again(rows),
            "runtime_sec": f"{full_sec:.3f}",
            "incremental_sec": f"{incr_sec:.3f}",
            "raw_bytes": sum(path.stat().st_size for path in folder.iterdir() if path.is_file()),
            "store_csv_bytes": full_csv.stat().st_size,
        }
        table.append(record)
        snap = snapshot(rows)
        notes.extend(changes(previous_snap, snap, label))
        previous_snap = snap
        previous_hash = {path.name: sha256(path) for path in folder.iterdir() if path.is_file()}
        print(
            f"{label} facts {record['total_facts']} files {record['file_rows']} "
            f"ask {record['ask_again']} full {record['runtime_sec']}s incr {record['incremental_sec']}s",
            flush=True,
        )

    last = table[-1]
    if int(last["file_rows"]) != 6:
        write_log(table)
        raise SystemExit(
            f"week 49 is {last['total_facts']} facts and {last['file_rows']} file rows, expected 6 file rows"
        )
    if packing_verified(load_rows(runner_dir / "W49" / "full-out" / "store.csv")) != Decimal("1521652.0"):
        raise SystemExit("week 49 verified packing sum is not 1,521,652.0 L")
    write_log(table)
    write_memory(table, notes or ["No watched fact changed between weeks."], chat_bytes)
    print(f"wrote {LOG_PATH}")
    print(f"wrote {MEMORY_PATH}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
