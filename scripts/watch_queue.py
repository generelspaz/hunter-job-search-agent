#!/usr/bin/env python3
"""Maintain the active job watch queue and roll closed records into monthly archives.
Python 3 standard library only. watch-queue.json holds live pending hits only. Incoming records are validated against schemas/job-hit.parent.schema.json and upserted by job_id. Applied, passed, and pending records older
than 14 days move to append-only archive/YYYY-MM.jsonl files, never rewriting lines or repeating a job_id.
The optional CSV export is off unless --export-csv is given. Exit codes: 0 success, 2 error."""
import argparse
import csv
import datetime
import json
import os
import sys
from pathlib import Path
CORE_FIELDS = (
    "job_id", "title", "level", "role_type", "company", "company_summary", "location",
    "location_type", "url", "ats_platform", "posted_date", "age_days", "pay_min", "pay_max",
    "bonus_notes", "fit_verdict", "status",
)
REQUIRED_FIELDS = ("job_id", "title", "company", "url", "status")
ENUMS = {
    "role_type": ("ic", "people_management", "influence_leadership", "executive", "hybrid"),
    "location_type": ("remote", "hybrid", "onsite"),
    "status": ("pending", "applied", "passed", "expired"),
}
STRING_FIELDS = ("level", "company_summary", "location", "ats_platform", "fit_verdict", "bonus_notes", "warm_contact")
CLOSED_STATUSES = ("applied", "passed", "expired")
DEFAULT_EXPIRY_DAYS = 14
class WatchQueueError(Exception):
    pass
def parse_date(value, label):
    try:
        return datetime.date.fromisoformat(value)
    except (TypeError, ValueError):
        raise WatchQueueError(label + " must be a YYYY-MM-DD date: " + repr(value))
def validate_record(record):
    if not isinstance(record, dict):
        raise WatchQueueError("each job hit must be a JSON object")
    label = str(record.get("job_id", "<missing job_id>"))
    problems = ["missing required field " + f for f in REQUIRED_FIELDS if record.get(f) is None]
    problems += [f + " must be a non-empty string" for f in REQUIRED_FIELDS[:-1]
                 if record.get(f) is not None and (not isinstance(record[f], str) or not record[f].strip())]
    problems += [f + " must be a string" for f in STRING_FIELDS
                 if record.get(f) is not None and not isinstance(record[f], str)]
    problems += [f + " must be a number or null" for f in ("pay_min", "pay_max")
                 if record.get(f) is not None and (isinstance(record[f], bool) or not isinstance(record[f], (int, float)))]
    problems += ["invalid " + f + " " + repr(record[f]) + ", expected one of " + ", ".join(allowed)
                 for f, allowed in ENUMS.items() if record.get(f) is not None and record[f] not in allowed]
    age = record.get("age_days")
    if age is not None and (isinstance(age, bool) or not isinstance(age, int) or age < 0):
        problems.append("age_days must be an integer of 0 or more")
    if problems:
        raise WatchQueueError(label + ": " + problems[0])
    if record.get("posted_date") is not None:
        parse_date(record["posted_date"], label + ": posted_date")
    return record
def compute_age_days(record, today):
    if record.get("posted_date"):
        return max((today - parse_date(record["posted_date"], "posted_date")).days, 0)
    return record.get("age_days")
def read_json_records(text, source):
    stripped = text.strip()
    if not stripped:
        return []
    try:
        data = json.loads(stripped)
    except json.JSONDecodeError:
        data = []
        for number, line in enumerate(stripped.splitlines(), start=1):
            try:
                if line.strip():
                    data.append(json.loads(line))
            except json.JSONDecodeError as error:
                raise WatchQueueError(source + ": invalid JSON on line " + str(number) + ": " + str(error))
    if isinstance(data, dict):
        return data["jobs"] if isinstance(data.get("jobs"), list) else [data]
    if isinstance(data, list):
        return data
    raise WatchQueueError(source + ": expected a JSON object, a JSON array, or JSON Lines")
def load_queue(path):
    if not Path(path).exists():
        return []
    return [validate_record(record) for record in read_json_records(Path(path).read_text(encoding="utf-8"), str(path))]
def write_queue(path, records):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(path.name + ".tmp")
    temporary.write_text(json.dumps(records, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    os.replace(temporary, path)
def upsert(queue, incoming):
    merged = {record["job_id"]: dict(record) for record in queue}
    for record in incoming:
        merged[record["job_id"]] = {**merged.get(record["job_id"], {}), **validate_record(record)}
    return list(merged.values())
def archived_job_ids(path):
    ids = set()
    for line in path.read_text(encoding="utf-8").splitlines() if path.exists() else []:
        try:
            entry = json.loads(line) if line.strip() else None
        except json.JSONDecodeError:
            entry = None
        if isinstance(entry, dict) and "job_id" in entry:
            ids.add(entry["job_id"])
    return ids
def append_archive(archive_dir, records, today):
    archive_dir, by_month, written = Path(archive_dir), {}, 0
    for record in records:
        posted = record.get("posted_date")
        month = parse_date(posted, "posted_date").strftime("%Y-%m") if posted else today.strftime("%Y-%m")
        by_month.setdefault(month, []).append(record)
    for month, group in sorted(by_month.items()):
        path = archive_dir / (month + ".jsonl")
        seen, new_lines = archived_job_ids(path), []
        for record in group:
            if record["job_id"] not in seen:
                seen.add(record["job_id"])
                new_lines.append(json.dumps(record, ensure_ascii=False, sort_keys=True) + "\n")
        if new_lines:
            archive_dir.mkdir(parents=True, exist_ok=True)
            existing = path.read_bytes() if path.exists() else b""
            with open(path, "a", encoding="utf-8") as handle:
                handle.write(("\n" if existing and not existing.endswith(b"\n") else "") + "".join(new_lines))
            written += len(new_lines)
    return written
def roll(queue, today, expiry_days=DEFAULT_EXPIRY_DAYS):
    active, closed = [], []
    for record in queue:
        record = dict(record)
        age = compute_age_days(record, today)
        if age is not None:
            record["age_days"] = age
        if record["status"] == "pending" and age is not None and age > expiry_days:
            record["status"] = "expired"
        (closed if record["status"] in CLOSED_STATUSES else active).append(record)
    return active, closed
def export_csv(records, path):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    extra = sorted({key for record in records for key in record} - set(CORE_FIELDS))
    with open(path, "w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=list(CORE_FIELDS) + extra, restval="")
        writer.writeheader()
        for record in records:
            writer.writerow({k: json.dumps(v, sort_keys=True) if isinstance(v, (dict, list)) else v
                             for k, v in record.items() if v is not None})
    return path
def update_queue(queue_path, archive_dir, incoming, today, expiry_days=DEFAULT_EXPIRY_DAYS):
    active, closed = roll(upsert(load_queue(queue_path), incoming), today, expiry_days)
    archived = append_archive(archive_dir, closed, today) if closed else 0
    write_queue(queue_path, active)
    return {"active": len(active), "rolled": len(closed), "archived": archived}
def build_parser():
    parser = argparse.ArgumentParser(description="Maintain the active job watch queue and monthly JSONL archives.")
    parser.add_argument("--input", help="New job hits as JSON, JSON Lines, or - for stdin")
    parser.add_argument("--queue", default="watch-queue.json", help="Active queue file (default: watch-queue.json)")
    parser.add_argument("--archive-dir", default="archive", help="Monthly archive directory (default: archive)")
    parser.add_argument("--today", help="Date used to compute age_days, YYYY-MM-DD (default: today)")
    parser.add_argument("--expiry-days", type=int, default=DEFAULT_EXPIRY_DAYS,
                        help="Pending records older than this many days expire (default: 14)")
    parser.add_argument("--export-csv", metavar="PATH",
                        help="Optional one-way export of the active queue to CSV (off by default)")
    parser.add_argument("--json", action="store_true", help="Print the summary as JSON")
    return parser
def main(argv=None):
    args = build_parser().parse_args(argv)
    try:
        if args.expiry_days < 0:
            raise WatchQueueError("--expiry-days must be 0 or more")
        today = parse_date(args.today, "--today") if args.today else datetime.date.today()
        incoming = []
        if args.input is not None:
            text = sys.stdin.read() if args.input == "-" else Path(args.input).read_text(encoding="utf-8")
            incoming = read_json_records(text, args.input)
        summary = update_queue(args.queue, args.archive_dir, incoming, today, args.expiry_days)
        if args.export_csv:
            export_csv(load_queue(args.queue), args.export_csv)
            summary["csv_export"] = args.export_csv
    except (WatchQueueError, OSError) as error:
        print("error: " + str(error), file=sys.stderr)
        return 2
    if args.json:
        print(json.dumps(summary, sort_keys=True))
    else:
        line = "active: {active}, rolled out: {rolled}, archived: {archived}".format(**summary)
        print(line + (", csv export: " + summary["csv_export"] if "csv_export" in summary else ""))
    return 0
if __name__ == "__main__":
    sys.exit(main())
