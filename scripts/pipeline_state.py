#!/usr/bin/env python3
"""Validate application tracker rows, summarize the pipeline by Stage, and check whether the owner must verify context.
Python 3 standard library only. Tracker input is a JSON array of row objects, a JSON object with a "rows" array, or a CSV
file with a header row. Column headers may use the tracker sheet names, such as "Stage Date", or snake_case keys.
Commands: validate, summary, migrate, context-check, bump-context, mark-verified.
Exit codes: 0 success and context verified, 1 validation problems, 10 context verification required, 2 error."""
import argparse
import csv
import datetime
import io
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
STATUSES = ("Idle", "Active")
STAGES = (
    "Applied",
    "HR / Recruiter Screen",
    "Hiring Manager Interview",
    "Technical Interview",
    "Final Loop",
    "Offer",
    "Rejected after HR Screen",
    "Rejected after Interview",
    "Rejected (no interview)",
    "Withdrawn",
)
CLOSED_STAGES = ("Rejected after HR Screen", "Rejected after Interview", "Rejected (no interview)", "Withdrawn")
INTERVIEW_STAGES = ("Hiring Manager Interview", "Technical Interview", "Final Loop", "Offer")
DATE_FIELDS = ("date_applied", "stage_date", "last_update")
SEMVER = re.compile(r"^(0|[1-9]\d*)\.(0|[1-9]\d*)\.(0|[1-9]\d*)$")


class PipelineError(Exception):
    pass


def normalize_key(key):
    return re.sub(r"[^a-z0-9]+", "_", str(key).strip().lower()).strip("_")


def normalize_row(row):
    if not isinstance(row, dict):
        raise PipelineError("each tracker row must be an object")
    return {normalize_key(k): (v.strip() if isinstance(v, str) else v) for k, v in row.items()}


def read_rows(path):
    try:
        text = Path(path).read_text(encoding="utf-8-sig")
    except OSError as exc:
        raise PipelineError("cannot read tracker: " + str(exc))
    if Path(path).suffix.lower() == ".csv":
        rows = list(csv.DictReader(io.StringIO(text)))
    else:
        try:
            data = json.loads(text)
        except json.JSONDecodeError as exc:
            raise PipelineError("tracker is not valid JSON: " + str(exc))
        if isinstance(data, dict) and isinstance(data.get("rows"), list):
            rows = data["rows"]
        elif isinstance(data, list):
            rows = data
        else:
            raise PipelineError("tracker JSON must be an array of rows or an object with a rows array")
    return [normalize_row(r) for r in rows]


def is_date(value):
    try:
        datetime.date.fromisoformat(value)
        return True
    except (TypeError, ValueError):
        return False


def row_label(index, row):
    company = row.get("company") or "<missing company>"
    role = row.get("role") or "<missing role>"
    return "row " + str(index + 1) + " (" + str(company) + ", " + str(role) + ")"


def validate_rows(rows):
    problems = []
    for index, row in enumerate(rows):
        label = row_label(index, row)
        for field in ("company", "role"):
            if not isinstance(row.get(field), str) or not row.get(field):
                problems.append(label + ": missing " + field)
        status = row.get("status")
        if status not in STATUSES:
            problems.append(label + ": status must be Idle or Active, got " + repr(status))
        stage = row.get("stage")
        if stage in (None, ""):
            problems.append(label + ": missing stage")
        elif stage not in STAGES:
            problems.append(label + ": invalid stage " + repr(stage) + ", expected one of: " + "; ".join(STAGES))
        for field in DATE_FIELDS:
            value = row.get(field)
            if value not in (None, "") and not is_date(value):
                problems.append(label + ": " + field + " must be a YYYY-MM-DD date, got " + repr(value))
        if stage in INTERVIEW_STAGES + ("HR / Recruiter Screen", "Rejected after HR Screen", "Rejected after Interview") and status == "Idle":
            problems.append(label + ": stage " + repr(stage) + " needs a human response, so status should be Active")
    return problems


def summarize(rows):
    by_stage = {stage: 0 for stage in STAGES}
    by_status = {status: 0 for status in STATUSES}
    by_stage_and_status = {stage: {status: 0 for status in STATUSES} for stage in STAGES}
    for row in rows:
        stage, status = row.get("stage"), row.get("status")
        if stage in by_stage:
            by_stage[stage] += 1
            if status in by_status:
                by_stage_and_status[stage][status] += 1
        if status in by_status:
            by_status[status] += 1
    return {
        "total": len(rows),
        "by_status": by_status,
        "by_stage": by_stage,
        "by_stage_and_status": by_stage_and_status,
        "open": sum(by_stage[s] for s in STAGES if s not in CLOSED_STAGES),
        "closed": sum(by_stage[s] for s in CLOSED_STAGES),
    }


def format_summary(summary):
    lines = ["Pipeline summary: " + str(summary["total"]) + " rows, " + str(summary["open"]) + " open, " + str(summary["closed"]) + " closed", "By status:"]
    lines += ["  " + status + ": " + str(count) for status, count in summary["by_status"].items()]
    lines.append("By stage:")
    for stage, count in summary["by_stage"].items():
        split = summary["by_stage_and_status"][stage]
        lines.append("  " + stage + ": " + str(count) + " (Idle " + str(split["Idle"]) + ", Active " + str(split["Active"]) + ")")
    return "\n".join(lines)


def legacy_stage(row):
    text = " ".join(str(row.get(k) or "") for k in ("status", "stage", "notes", "next_step")).lower()
    status = str(row.get("status") or "").strip().lower()
    human = status == "active" or any(word in text for word in ("recruiter", "screen", "interview", "hiring manager", "onsite", "loop", "offer"))
    if "withdraw" in text:
        return "Withdrawn"
    if "reject" in text or "declined" in text or "not moving forward" in text:
        if any(word in text for word in ("interview", "hiring manager", "onsite", "loop", "technical")):
            return "Rejected after Interview"
        if human:
            return "Rejected after HR Screen"
        return "Rejected (no interview)"
    if "offer" in text:
        return "Offer"
    if any(word in text for word in ("final", "loop", "onsite", "panel")):
        return "Final Loop"
    if "technical" in text or "coding" in text:
        return "Technical Interview"
    if "hiring manager" in text or "interview" in text:
        return "Hiring Manager Interview"
    if "screen" in text or "recruiter" in text:
        return "HR / Recruiter Screen"
    return "Applied"


def migrate_rows(rows):
    migrated, review = [], []
    for index, row in enumerate(rows):
        new = dict(row)
        status = str(row.get("status") or "").strip()
        stage = row.get("stage")
        if status.lower() in ("idle", "active"):
            new["status"] = status.capitalize()
        else:
            text = " ".join(str(row.get(k) or "") for k in ("status", "notes", "next_step", "stage")).lower()
            human = any(word in text for word in ("recruiter", "screen", "interview", "hiring manager", "loop", "offer"))
            new["status"] = "Active" if (status.lower() == "active" or human) else "Idle"
            review.append(row_label(index, row) + ": legacy status " + repr(status) + " mapped to " + new["status"])
        if stage not in STAGES:
            new["stage"] = legacy_stage(row)
            review.append(row_label(index, row) + ": stage set to " + repr(new["stage"]) + " from status " + repr(status) + "; confirm with the owner")
        migrated.append(new)
    return migrated, review


def load_json(path, label):
    try:
        return json.loads(Path(path).read_text(encoding="utf-8"))
    except OSError as exc:
        raise PipelineError("cannot read " + label + ": " + str(exc))
    except json.JSONDecodeError as exc:
        raise PipelineError(label + " is not valid JSON: " + str(exc))


def write_json(path, data):
    Path(path).write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")


def validate_state(state):
    if not isinstance(state, dict):
        raise PipelineError("context state must be a JSON object")
    version = state.get("context_version")
    if isinstance(version, bool) or not isinstance(version, int) or version < 1:
        raise PipelineError("context_version must be an integer of 1 or more")
    verified = state.get("verified_context_version")
    if verified is not None and (isinstance(verified, bool) or not isinstance(verified, int) or verified < 1):
        raise PipelineError("verified_context_version must be an integer of 1 or more, or null")
    last = state.get("last_verified")
    if last is not None and not is_date(last):
        raise PipelineError("last_verified must be a YYYY-MM-DD date, or null")
    fw = state.get("verified_framework_version")
    if fw is not None and (not isinstance(fw, str) or not SEMVER.match(fw)):
        raise PipelineError("verified_framework_version must be a SemVer string, or null")
    return state


def read_framework_version(path):
    try:
        value = Path(path).read_text(encoding="utf-8").strip()
    except OSError as exc:
        raise PipelineError("cannot read framework VERSION: " + str(exc))
    if not SEMVER.match(value):
        raise PipelineError("framework VERSION is not SemVer: " + repr(value))
    return value


def verification_reasons(state, framework_version):
    reasons = []
    if state.get("verified_context_version") is None or state.get("last_verified") is None:
        reasons.append("the owner has not verified the current context and pipeline yet")
    elif state["verified_context_version"] != state["context_version"]:
        reasons.append("context_version changed from " + str(state["verified_context_version"]) + " to " + str(state["context_version"]))
    if state.get("verified_framework_version") is not None and state["verified_framework_version"] != framework_version:
        reasons.append("framework version changed from " + state["verified_framework_version"] + " to " + framework_version)
    elif state.get("verified_framework_version") is None and "framework version changed" not in " ".join(reasons):
        if not reasons:
            reasons.append("the framework version has not been verified")
    return reasons


def pipeline_listing(rows):
    lines = []
    for index, row in enumerate(rows):
        if row.get("stage") in CLOSED_STAGES:
            continue
        lines.append("  " + str(len(lines) + 1) + ". " + str(row.get("company")) + " | " + str(row.get("role"))
                     + " | Stage: " + str(row.get("stage")) + " | Status: " + str(row.get("status")))
    closed = [r for r in rows if r.get("stage") in CLOSED_STAGES]
    if closed:
        lines.append("Closed rows to confirm (" + str(len(closed)) + "):")
        for row in closed:
            lines.append("  - " + str(row.get("company")) + " | " + str(row.get("role"))
                         + " | Stage: " + str(row.get("stage")) + " | Status: " + str(row.get("status")))
    return lines


def verification_prompt(state, framework_version, reasons, rows):
    lines = [
        "Context verification required.",
        "Reason: " + "; ".join(reasons) + ".",
        "Context version: " + str(state["context_version"]) + ". Framework version: " + framework_version
        + ". Last verified: " + str(state.get("last_verified") or "never") + ".",
        "",
        "Before relying on saved processes or pipeline states, please confirm or correct each company below:",
    ]
    listing = pipeline_listing(rows)
    lines += listing if listing else ["  (no tracker rows found)"]
    lines += [
        "",
        "For each company, confirm the Stage and Status, or tell me what changed. Also confirm that your current",
        "processes and rules are still right. Stage values: " + "; ".join(STAGES) + ".",
        "Status: Idle means submitted with no human response; Active means a real person responded.",
    ]
    return "\n".join(lines)


def emit(args, payload, text):
    print(json.dumps(payload, indent=2) if args.json else text)


def cmd_validate(args):
    rows = read_rows(args.tracker)
    problems = validate_rows(rows)
    emit(args, {"rows": len(rows), "problems": problems}, "\n".join(problems) if problems else "OK: " + str(len(rows)) + " tracker rows valid")
    return 1 if problems else 0


def cmd_summary(args):
    rows = read_rows(args.tracker)
    problems = validate_rows(rows)
    if problems:
        emit(args, {"problems": problems}, "\n".join(problems))
        return 1
    summary = summarize(rows)
    emit(args, summary, format_summary(summary))
    return 0


def cmd_migrate(args):
    rows = read_rows(args.tracker)
    migrated, review = migrate_rows(rows)
    if args.output:
        write_json(args.output, migrated)
    payload = {"rows": migrated, "review": review}
    text = json.dumps(migrated, indent=2) if not args.output else "Wrote " + str(len(migrated)) + " migrated rows to " + args.output
    if review:
        text += "\nReview with the owner:\n" + "\n".join("  " + item for item in review)
    emit(args, payload, text)
    return 0


def cmd_context_check(args):
    state = validate_state(load_json(args.state, "context state"))
    framework_version = read_framework_version(args.framework_version_file)
    rows = read_rows(args.tracker) if args.tracker else []
    problems = validate_rows(rows)
    reasons = verification_reasons(state, framework_version)
    if args.changed and not reasons:
        reasons.append("the context, rules, or setup were updated")
    if not reasons:
        emit(args, {"verification_required": False, "reasons": [], "problems": problems},
             "Context verified on " + str(state.get("last_verified")) + " for context version " + str(state["context_version"])
             + " and framework version " + framework_version + ".")
        return 0
    prompt = verification_prompt(state, framework_version, reasons, rows)
    if problems:
        prompt += "\n\nTracker rows that need a Stage or Status fix:\n" + "\n".join("  " + p for p in problems)
    emit(args, {"verification_required": True, "reasons": reasons, "problems": problems, "prompt": prompt}, prompt)
    return 10


def cmd_bump_context(args):
    state = validate_state(load_json(args.state, "context state"))
    state["context_version"] += 1
    write_json(args.state, state)
    emit(args, state, "context_version is now " + str(state["context_version"]) + ". Ask the owner to verify current processes and pipeline states.")
    return 0


def cmd_mark_verified(args):
    state = validate_state(load_json(args.state, "context state"))
    if not is_date(args.date):
        raise PipelineError("--date must be a YYYY-MM-DD date")
    state["verified_context_version"] = state["context_version"]
    state["verified_framework_version"] = read_framework_version(args.framework_version_file)
    state["last_verified"] = args.date
    write_json(args.state, state)
    emit(args, state, "Recorded owner verification on " + args.date + ".")
    return 0


def build_parser():
    parser = argparse.ArgumentParser(description="Tracker Stage validation, pipeline summaries, and context verification checks.")
    parser.add_argument("--json", action="store_true", help="Print JSON output")
    sub = parser.add_subparsers(dest="command", required=True)
    for name, func, help_text in (
        ("validate", cmd_validate, "Validate tracker rows"),
        ("summary", cmd_summary, "Count rows by Stage and Status"),
        ("migrate", cmd_migrate, "Propose Stage values for a tracker without them"),
    ):
        p = sub.add_parser(name, help=help_text)
        p.add_argument("tracker")
        p.add_argument("--json", action="store_true", default=argparse.SUPPRESS)
        if name == "migrate":
            p.add_argument("--output", help="Write migrated rows as JSON to this path")
        p.set_defaults(func=func)
    p = sub.add_parser("context-check", help="Check whether the owner must verify context and pipeline states")
    p.add_argument("--state", required=True)
    p.add_argument("--tracker")
    p.add_argument("--framework-version-file", default=str(ROOT / "VERSION"))
    p.add_argument("--changed", action="store_true", help="Treat the context, rules, or setup as just updated")
    p.add_argument("--json", action="store_true", default=argparse.SUPPRESS)
    p.set_defaults(func=cmd_context_check)
    p = sub.add_parser("bump-context", help="Increase context_version by 1 after a context, rules, or setup change")
    p.add_argument("--state", required=True)
    p.add_argument("--json", action="store_true", default=argparse.SUPPRESS)
    p.set_defaults(func=cmd_bump_context)
    p = sub.add_parser("mark-verified", help="Record that the owner confirmed current processes and pipeline states")
    p.add_argument("--state", required=True)
    p.add_argument("--date", required=True)
    p.add_argument("--framework-version-file", default=str(ROOT / "VERSION"))
    p.add_argument("--json", action="store_true", default=argparse.SUPPRESS)
    p.set_defaults(func=cmd_mark_verified)
    return parser


def main(argv=None):
    args = build_parser().parse_args(argv)
    try:
        return args.func(args)
    except PipelineError as exc:
        print("error: " + str(exc), file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
