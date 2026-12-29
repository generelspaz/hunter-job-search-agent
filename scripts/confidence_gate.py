#!/usr/bin/env python3
"""Deterministic confidence scoring gate for pre-publish review.

Standard library only. Runs scripts/check_pii.py and adds identity checks on
LICENSE and git author/committer metadata as hard blocks, then applies weighted
heuristic deductions for signals that deserve a human look. The result is a
score from 0.00 to 1.00 and one of three decisions:

  PASS_READY  score >= pass_ready_min (0.90): eligible for 1-tap owner publish approval
  REVIEW      review_min (0.60) <= score < pass_ready_min: detailed human review first
  BLOCK       score < review_min, or any hard-block finding (score forced to 0.00)

Thresholds and weights are read from the confidence_gate section of
guardrails/approval-policy.yaml. The same input always produces the same output.

Exit codes: 0 = PASS_READY, 1 = BLOCK, 2 = REVIEW, 3 = usage or I/O error.

Usage:
  python3 scripts/confidence_gate.py .
  python3 scripts/confidence_gate.py . --json
  python3 scripts/confidence_gate.py . --denylist /path/outside/repo/private-denylist.txt \
      --expected-author <handle> --check-git-history
  python3 scripts/confidence_gate.py . --base-ref origin/main
"""
from __future__ import annotations

import argparse
import importlib.util
import json
import math
import re
import subprocess
import sys
from collections import Counter
from dataclasses import dataclass, asdict
from pathlib import Path

SCRIPT_DIR = Path(__file__).resolve().parent
DEFAULT_POLICY = SCRIPT_DIR.parent / "guardrails" / "approval-policy.yaml"

_spec = importlib.util.spec_from_file_location("check_pii", SCRIPT_DIR / "check_pii.py")
check_pii = importlib.util.module_from_spec(_spec)
sys.modules.setdefault("check_pii", check_pii)
_spec.loader.exec_module(check_pii)

EXIT_CODES = {"PASS_READY": 0, "BLOCK": 1, "REVIEW": 2}
USAGE_ERROR = 3

DEFAULT_POLICY_VALUES = {
    "pass_ready_min": 0.90,
    "review_min": 0.60,
    "weights": {
        "ambiguous_geographic_reference": 0.05,
        "unallowlisted_file_extension": 0.05,
        "missing_tests_for_changed_code": 0.10,
        "suspicious_high_entropy_string": 0.10,
        "large_diff_surface": 0.10,
    },
    "caps": {
        "ambiguous_geographic_reference": 0.20,
        "unallowlisted_file_extension": 0.15,
        "missing_tests_for_changed_code": 0.10,
        "suspicious_high_entropy_string": 0.30,
        "large_diff_surface": 0.10,
    },
    "large_diff_lines": 400,
    "entropy_min_length": 32,
    "entropy_min_bits": 4.5,
}

ALLOWED_SUFFIXES = set(check_pii.TEXT_SUFFIXES) | {
    ".svg", ".png", ".jpg", ".jpeg", ".gif", ".webp", ".lock",
}
ALLOWED_NAMES = set(check_pii.TEXT_NAMES) | {".gitattributes", ".editorconfig"}

# Place names that can identify where a person lives. Matches outside example
# code, tests, and the configurable job watch files are treated as ambiguous.
US_STATES = (
    "Alabama|Alaska|Arizona|Arkansas|California|Colorado|Connecticut|Delaware|Florida|"
    "Georgia|Hawaii|Idaho|Illinois|Indiana|Iowa|Kansas|Kentucky|Louisiana|Maine|Maryland|"
    "Massachusetts|Michigan|Minnesota|Mississippi|Missouri|Montana|Nebraska|Nevada|"
    "New Hampshire|New Jersey|New Mexico|New York|North Carolina|North Dakota|Ohio|"
    "Oklahoma|Oregon|Pennsylvania|Rhode Island|South Carolina|South Dakota|Tennessee|"
    "Texas|Utah|Vermont|Virginia|Washington|West Virginia|Wisconsin|Wyoming"
)
US_CITIES = (
    "Austin|Boston|Chicago|Dallas|Denver|Houston|Los Angeles|New York City|Philadelphia|"
    "Phoenix|Portland|San Diego|San Francisco|San Jose|Atlanta|Minneapolis|"
    "Detroit|Nashville|Charlotte|Raleigh|Pittsburgh|Baltimore|Salt Lake City|St. Louis|"
    "Kansas City|Indianapolis|Columbus|Cleveland|Tampa|Orlando|Miami|Sacramento|"
    "Tacoma|Redmond"
)
STATE_ABBR = "A[LKZR]|C[AOT]|D[EC]|FL|GA|HI|I[DLNA]|K[SY]|LA|M[EDAINSOT]|N[EVHJMYCD]|O[HKR]|PA|RI|S[CD]|T[NX]|UT|V[TA]|W[AVIY]"
GEO_PATTERNS = [
    re.compile(r"\b(?:" + US_STATES + r")\b"),
    re.compile(r"\b(?:" + US_CITIES + r")\b"),
    re.compile(r",\s?(?:" + STATE_ABBR + r")\b"),
]
GEO_EXEMPT_FILES = {"scripts/confidence_gate.py"}
GEO_EXEMPT_PREFIXES = ("tests/", "scripts/job-watch/")
GEO_EXAMPLE_HINT = re.compile(r"example|--location|--amazon-location|<YOUR_", re.IGNORECASE)

TOKEN_RE = re.compile(r"[A-Za-z0-9+/=_-]{" + "32,}")
HEX_RE = re.compile(r"^[0-9a-fA-F]+$")
COPYRIGHT_RE = re.compile(r"^\s*Copyright\s+(?:\(c\)|\u00a9)?\s*(?:\d{4}(?:\s*[-,]\s*\d{4})*\s+)?(.+?)\s*$",
                          re.IGNORECASE)


@dataclass
class Signal:
    category: str
    severity: str  # hard_block | deduction
    deduction: float
    location: str
    reason: str


class GateError(Exception):
    pass


# ---------------------------------------------------------------- policy

def _scalar(value: str):
    value = value.strip()
    if len(value) >= 2 and value[0] == value[-1] and value[0] in "'\"":
        return value[1:-1]
    try:
        return int(value)
    except ValueError:
        pass
    try:
        return float(value)
    except ValueError:
        return value


def load_policy(path: Path | None) -> dict:
    """Read thresholds and weights from the confidence_gate section of the policy file.

    Parses the small YAML subset used by that section (nested mappings of scalars).
    Missing keys fall back to DEFAULT_POLICY_VALUES.
    """
    policy = {
        "pass_ready_min": DEFAULT_POLICY_VALUES["pass_ready_min"],
        "review_min": DEFAULT_POLICY_VALUES["review_min"],
        "weights": dict(DEFAULT_POLICY_VALUES["weights"]),
        "caps": dict(DEFAULT_POLICY_VALUES["caps"]),
        "large_diff_lines": DEFAULT_POLICY_VALUES["large_diff_lines"],
        "entropy_min_length": DEFAULT_POLICY_VALUES["entropy_min_length"],
        "entropy_min_bits": DEFAULT_POLICY_VALUES["entropy_min_bits"],
    }
    if path is None or not path.is_file():
        return policy
    lines = path.read_text(encoding="utf-8").splitlines()
    in_section = False
    stack: list[tuple[int, str]] = []
    for raw in lines:
        if not raw.strip() or raw.lstrip().startswith("#"):
            continue
        raw = re.sub(r"\s+#.*$", "", raw)
        indent = len(raw) - len(raw.lstrip(" "))
        if indent == 0:
            in_section = raw.strip() == "confidence_gate:"
            stack = []
            continue
        if not in_section or ":" not in raw:
            continue
        key, _, value = raw.strip().partition(":")
        while stack and stack[-1][0] >= indent:
            stack.pop()
        if not value.strip():
            stack.append((indent, key.strip()))
            continue
        parents = [k for _, k in stack]
        val = _scalar(value)
        if parents == ["thresholds"] and key in ("pass_ready_min", "review_min"):
            policy[key] = float(val)
        if len(parents) == 2 and parents[0] == "deductions":
            category = parents[1]
            if key == "weight":
                policy["weights"][category] = float(val)
            elif key == "cap":
                policy["caps"][category] = float(val)
        elif parents == ["parameters"] and key in ("large_diff_lines", "entropy_min_length", "entropy_min_bits"):
            policy[key] = val
    return policy


# ---------------------------------------------------------------- helpers

def shannon_entropy(text: str) -> float:
    if not text:
        return 0.0
    counts = Counter(text)
    n = len(text)
    return -sum((c / n) * math.log2(c / n) for c in counts.values())


def _rel(path: Path, base: Path) -> str:
    try:
        return path.relative_to(base).as_posix()
    except ValueError:
        return path.name


def list_files(root: Path) -> list[Path]:
    return list(check_pii.iter_files(root))


def _read_text(path: Path) -> str | None:
    try:
        return path.read_text(encoding="utf-8")
    except (UnicodeDecodeError, OSError):
        return None


def _git(root: Path, *args: str) -> str:
    try:
        proc = subprocess.run(["git", "-C", str(root), *args], capture_output=True, text=True, check=False)
    except OSError as exc:
        raise GateError(f"git not available: {exc}") from exc
    if proc.returncode != 0:
        raise GateError(f"git {' '.join(args)} failed: {proc.stderr.strip()}")
    return proc.stdout


def _deny_patterns(terms: list[str]):
    return check_pii._denylist_patterns(terms)


def _allowed(value: str, allowed: set[str]) -> bool:
    return value.strip().lower() in allowed


# ---------------------------------------------------------------- hard blocks

def pii_hard_blocks(root: Path, deny_terms: list[str], allowed: set[str]) -> tuple[list[Signal], int]:
    findings, scanned = check_pii.scan_path(root, deny_terms)
    signals = []
    for f in findings:
        if f.rule == "denylist" and _allowed(f.match, allowed):
            continue
        signals.append(Signal("pii_or_secret", "hard_block", 1.0, f"{f.path}:{f.line}",
                              f"check_pii [{f.rule}] {f.description}"))
    return signals, scanned


def license_identity_blocks(root: Path, deny_terms: list[str], expected: str | None,
                            allowed: set[str]) -> list[Signal]:
    lic = root / "LICENSE" if root.is_dir() else None
    if lic is None or not lic.is_file():
        return []
    signals = []
    deny = _deny_patterns(deny_terms)
    for lineno, line in enumerate(lic.read_text(encoding="utf-8").splitlines(), start=1):
        m = COPYRIGHT_RE.match(line)
        if not m:
            continue
        holder = m.group(1).strip()
        if expected and holder.lower() != expected.lower():
            signals.append(Signal("license_identity", "hard_block", 1.0, f"LICENSE:{lineno}",
                                  f"LICENSE copyright holder is not the expected author '{expected}'"))
        for term, pat in deny:
            for hit in pat.finditer(holder):
                if _allowed(hit.group(0), allowed):
                    continue
                signals.append(Signal("license_identity", "hard_block", 1.0, f"LICENSE:{lineno}",
                                      f"LICENSE copyright holder matches denylisted term ({term})"))
    return signals


def git_identity_blocks(root: Path, deny_terms: list[str], expected: str | None,
                        allowed: set[str]) -> list[Signal]:
    out = _git(root, "log", "HEAD", "--format=%H%x1f%an%x1f%ae%x1f%cn%x1f%ce%x1f%B%x1e")
    deny = _deny_patterns(deny_terms)
    signals = []
    for record in out.split("\x1e"):
        record = record.strip("\n")
        if not record:
            continue
        sha, an, ae, cn, ce, body = record.split("\x1f", 5)
        short = sha[:7]
        fields = [("author name", an), ("author email", ae), ("committer name", cn),
                  ("committer email", ce), ("commit message", body)]
        if expected:
            for label, value in (("author name", an), ("committer name", cn)):
                if value.strip().lower() != expected.lower():
                    signals.append(Signal("git_identity", "hard_block", 1.0, f"commit {short}",
                                          f"{label} is not the expected author '{expected}'"))
        for label, value in fields:
            for term, pat in deny:
                for hit in pat.finditer(value):
                    if _allowed(hit.group(0), allowed):
                        continue
                    signals.append(Signal("git_identity", "hard_block", 1.0, f"commit {short}",
                                          f"{label} matches denylisted term ({term})"))
    return signals


# ---------------------------------------------------------------- heuristics

def _fenced_lines(text: str) -> set[int]:
    fenced, inside = set(), False
    for lineno, line in enumerate(text.splitlines(), start=1):
        if line.lstrip().startswith("```"):
            inside = not inside
            fenced.add(lineno)
            continue
        if inside:
            fenced.add(lineno)
    return fenced


def geographic_signals(root: Path, weight: float, cap: float) -> list[Signal]:
    base = root if root.is_dir() else root.parent
    hits: list[Signal] = []
    for path in list_files(root):
        rel = _rel(path, base)
        if rel in GEO_EXEMPT_FILES or rel.startswith(GEO_EXEMPT_PREFIXES) or not check_pii._is_text_file(path):
            continue
        text = _read_text(path)
        if text is None:
            continue
        fenced = _fenced_lines(text) if path.suffix.lower() == ".md" else set()
        for lineno, line in enumerate(text.splitlines(), start=1):
            if lineno in fenced or GEO_EXAMPLE_HINT.search(line):
                continue
            found = None
            for pat in GEO_PATTERNS:
                m = pat.search(line)
                if m:
                    found = m.group(0)
                    break
            if found:
                hits.append(Signal("ambiguous_geographic_reference", "deduction", weight, f"{rel}:{lineno}",
                                   f"Place name {found!r} outside an example block or configurable file"))
    return _apply_cap(hits, cap)


def extension_signals(root: Path, weight: float, cap: float) -> list[Signal]:
    base = root if root.is_dir() else root.parent
    hits = []
    for path in list_files(root):
        if path.name in ALLOWED_NAMES or path.suffix.lower() in ALLOWED_SUFFIXES:
            continue
        hits.append(Signal("unallowlisted_file_extension", "deduction", weight, _rel(path, base),
                           f"File extension {path.suffix or '(none)'!r} is outside the text/code/config allowlist"))
    return _apply_cap(hits, cap)


def entropy_signals(root: Path, weight: float, cap: float, min_len: int, min_bits: float) -> list[Signal]:
    base = root if root.is_dir() else root.parent
    hits = []
    for path in list_files(root):
        if not check_pii._is_text_file(path):
            continue
        text = _read_text(path)
        if text is None:
            continue
        rel = _rel(path, base)
        for lineno, line in enumerate(text.splitlines(), start=1):
            for m in TOKEN_RE.finditer(line):
                tok = m.group(0)
                if len(tok) < min_len or "/" in tok:
                    continue
                if HEX_RE.match(tok) and len(tok) in (32, 40, 64):
                    continue
                classes = sum(bool(re.search(p, tok)) for p in (r"[a-z]", r"[A-Z]", r"[0-9]"))
                if classes < 2:
                    continue
                bits = shannon_entropy(tok)
                if bits >= min_bits:
                    hits.append(Signal("suspicious_high_entropy_string", "deduction", weight, f"{rel}:{lineno}",
                                       f"Token of length {len(tok)} with Shannon entropy {bits:.2f} bits/char"))
    return _apply_cap(hits, cap)


def _changed_files(root: Path, base_ref: str) -> tuple[list[str], int]:
    names = set(_git(root, "diff", "--name-only", base_ref).split())
    names |= set(_git(root, "ls-files", "--others", "--exclude-standard").split())
    total = 0
    for row in _git(root, "diff", "--numstat", base_ref).splitlines():
        parts = row.split("\t")
        if len(parts) >= 2:
            for n in parts[:2]:
                if n.isdigit():
                    total += int(n)
    for rel in _git(root, "ls-files", "--others", "--exclude-standard").splitlines():
        p = root / rel
        text = _read_text(p) if p.is_file() else None
        if text is not None:
            total += len(text.splitlines())
    return sorted(names), total


def diff_signals(root: Path, base_ref: str | None, policy: dict) -> tuple[list[Signal], dict]:
    if not base_ref:
        return [], {"base_ref": None}
    names, total = _changed_files(root, base_ref)
    signals: list[Signal] = []
    code = [n for n in names if n.startswith("scripts/") and n.endswith(".py")]
    tests_changed = any(n.startswith("tests/") for n in names)
    if code and not tests_changed:
        w = policy["weights"]["missing_tests_for_changed_code"]
        signals.append(Signal("missing_tests_for_changed_code", "deduction",
                              min(w, policy["caps"]["missing_tests_for_changed_code"]),
                              ", ".join(code),
                              f"{len(code)} changed code file(s) under scripts/ with no change under tests/"))
    limit = int(policy["large_diff_lines"])
    if total > limit:
        w = policy["weights"]["large_diff_surface"]
        signals.append(Signal("large_diff_surface", "deduction", min(w, policy["caps"]["large_diff_surface"]),
                              f"diff {base_ref}", f"{total} changed lines exceeds {limit}"))
    return signals, {"base_ref": base_ref, "changed_files": len(names), "changed_lines": total}


def _apply_cap(hits: list[Signal], cap: float) -> list[Signal]:
    out, used = [], 0.0
    for h in hits:
        remaining = round(cap - used, 4)
        if remaining <= 0:
            h.deduction = 0.0
            h.reason += " (category cap reached)"
        elif h.deduction > remaining:
            h.deduction = remaining
        used = round(used + h.deduction, 4)
        out.append(h)
    return out


# ---------------------------------------------------------------- scoring

def decide(score: float, hard_blocks: int, policy: dict) -> str:
    if hard_blocks:
        return "BLOCK"
    if score >= policy["pass_ready_min"] - 1e-9:
        return "PASS_READY"
    if score >= policy["review_min"] - 1e-9:
        return "REVIEW"
    return "BLOCK"


def evaluate(root: Path, *, denylist: Path | None = None, deny: list[str] | None = None,
             expected_author: str | None = None, allow_handles: list[str] | None = None,
             check_git_history: bool = False, base_ref: str | None = None,
             policy_path: Path | None = DEFAULT_POLICY) -> dict:
    policy = load_policy(policy_path)
    terms = check_pii.load_denylist(denylist, list(deny or []))
    allowed = {h.strip().lower() for h in (allow_handles or []) if h.strip()}
    if expected_author:
        allowed.add(expected_author.strip().lower())

    hard, scanned = pii_hard_blocks(root, terms, allowed)
    if root.is_dir():
        hard += license_identity_blocks(root, terms, expected_author, allowed)
    if check_git_history:
        hard += git_identity_blocks(root, terms, expected_author, allowed)

    weights, caps = policy["weights"], policy["caps"]
    soft: list[Signal] = []
    soft += geographic_signals(root, weights["ambiguous_geographic_reference"], caps["ambiguous_geographic_reference"])
    soft += extension_signals(root, weights["unallowlisted_file_extension"], caps["unallowlisted_file_extension"])
    soft += entropy_signals(root, weights["suspicious_high_entropy_string"], caps["suspicious_high_entropy_string"],
                            int(policy["entropy_min_length"]), float(policy["entropy_min_bits"]))
    diff_soft, diff_info = diff_signals(root, base_ref, policy)
    soft += diff_soft

    deducted = round(sum(s.deduction for s in soft), 4)
    heuristic_score = round(max(0.0, 1.0 - deducted), 2)
    decision = decide(heuristic_score, len(hard), policy)
    score = 0.0 if hard else heuristic_score
    return {
        "decision": decision,
        "confidence_score": score,
        "heuristic_score": heuristic_score,
        "threshold": policy["pass_ready_min"] if decision != "REVIEW" else policy["review_min"],
        "thresholds": {"pass_ready_min": policy["pass_ready_min"], "review_min": policy["review_min"]},
        "hard_blocks": len(hard),
        "total_deduction": deducted,
        "signals": [asdict(s) for s in hard + soft],
        "scanned_files": scanned,
        "denylist_terms": len(terms),
        "git_history_checked": check_git_history,
        "diff": diff_info,
    }


def format_summary(result: dict, root: Path) -> str:
    t = result["thresholds"]
    lines = [
        "Confidence scoring gate",
        f"  path: {root}",
        f"  scanned: {result['scanned_files']} text files, {result['denylist_terms']} denylist term(s), "
        f"git history {'checked' if result['git_history_checked'] else 'not checked'}",
        f"  base ref: {result['diff'].get('base_ref') or 'none'}",
        "",
        f"  {'severity':<10}  {'deduction':>9}  {'category':<34}  {'location':<40}  reason",
    ]
    if not result["signals"]:
        lines.append("  (no signals)")
    for s in result["signals"]:
        lines.append(f"  {s['severity']:<10}  {s['deduction']:>9.2f}  {s['category']:<34}  "
                     f"{s['location'][:40]:<40}  {s['reason']}")
    lines += [
        "",
        f"  hard blocks: {result['hard_blocks']}    heuristic deductions: {result['total_deduction']:.2f}",
        f"  confidence score: {result['confidence_score']:.2f}",
        f"  thresholds: PASS_READY >= {t['pass_ready_min']:.2f}, REVIEW >= {t['review_min']:.2f}, "
        f"BLOCK < {t['review_min']:.2f} or any hard block",
        f"  decision: {result['decision']}",
    ]
    notes = {
        "PASS_READY": "  next step: eligible for 1-tap owner publish approval",
        "REVIEW": "  next step: owner reviews each flagged signal before approving",
        "BLOCK": "  next step: cannot proceed; fix the findings and rerun",
    }
    lines.append(notes[result["decision"]])
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Deterministic confidence scoring gate for pre-publish review.")
    parser.add_argument("path", nargs="?", default=".", help="Repository directory to evaluate (default: .)")
    parser.add_argument("--denylist", type=Path, help="Private denylist file kept outside the repository")
    parser.add_argument("--deny", action="append", default=[], help="Extra denylisted term (repeatable)")
    parser.add_argument("--expected-author", help="Expected LICENSE holder and git author/committer name")
    parser.add_argument("--allow-handle", action="append", default=[],
                        help="Public handle that is allowed even if it appears on the denylist (repeatable)")
    parser.add_argument("--check-git-history", action="store_true",
                        help="Check author, committer, and messages of every commit reachable from HEAD")
    parser.add_argument("--base-ref", help="Git ref to diff against for changed-code and diff-size checks")
    parser.add_argument("--policy", type=Path, default=DEFAULT_POLICY, help="Policy YAML (default: guardrails/approval-policy.yaml)")
    parser.add_argument("--json", action="store_true", help="Print the result as JSON")
    args = parser.parse_args(argv)

    root = Path(args.path)
    if not root.exists():
        print(f"error: path not found: {root}", file=sys.stderr)
        return USAGE_ERROR
    if args.denylist and not args.denylist.is_file():
        print(f"error: denylist not found: {args.denylist}", file=sys.stderr)
        return USAGE_ERROR
    if args.policy and not args.policy.is_file():
        print(f"error: policy not found: {args.policy}", file=sys.stderr)
        return USAGE_ERROR
    try:
        result = evaluate(root, denylist=args.denylist, deny=args.deny, expected_author=args.expected_author,
                          allow_handles=args.allow_handle, check_git_history=args.check_git_history,
                          base_ref=args.base_ref, policy_path=args.policy)
    except (GateError, OSError, ValueError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return USAGE_ERROR

    if args.json:
        print(json.dumps(result, indent=2))
    else:
        print(format_summary(result, root))
    return EXIT_CODES[result["decision"]]


if __name__ == "__main__":
    sys.exit(main())
