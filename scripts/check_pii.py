#!/usr/bin/env python3
"""Scan a directory for personally identifiable information (PII) and secrets.

Standard library only. Walks every text file under the given path and reports
pattern matches for email addresses (outside reserved example domains), US
phone numbers, street addresses, Social Security numbers, dates of birth,
common API key and token formats, private key blocks, Google Drive/Docs/Sheets
IDs, UUIDs, and hardcoded home-directory paths. Extra terms (names, employers,
handles) can be supplied with a denylist file and repeated --deny flags.

Exit codes: 0 = clean, 1 = findings, 2 = usage or I/O error.

Usage:
  python3 scripts/check_pii.py .
  python3 scripts/check_pii.py . --denylist guardrails/pii-denylist.txt
  python3 scripts/check_pii.py . --deny "Some Name" --json
"""
from __future__ import annotations

import argparse
import json
import os
import re
import sys
from dataclasses import dataclass, asdict
from pathlib import Path

# Home-directory prefixes are assembled at runtime so this scanner never
# matches its own source.
_HOME_PREFIXES = ("/" + "home" + "/", "/" + "Users" + "/")

ALLOWED_EMAIL_DOMAINS = {
    "example.com",
    "example.org",
    "example.net",
    "example.edu",
}

SKIP_DIRS = {".git", "__pycache__", ".venv", "venv", "node_modules", ".mypy_cache", ".pytest_cache"}

TEXT_SUFFIXES = {
    "", ".md", ".txt", ".json", ".yaml", ".yml", ".py", ".toml", ".cfg", ".ini",
    ".csv", ".tsv", ".html", ".htm", ".xml", ".sh", ".rst", ".env", ".example",
}
TEXT_NAMES = {"LICENSE", "NOTICE", ".gitignore", "Dockerfile", "Makefile"}

STREET_TYPES = (
    r"Street|St|Avenue|Ave|Road|Rd|Boulevard|Blvd|Lane|Ln|Drive|Dr|Court|Ct|"
    r"Way|Place|Pl|Terrace|Ter|Parkway|Pkwy|Circle|Cir|Highway|Hwy|Trail|Trl"
)


@dataclass(frozen=True)
class Rule:
    name: str
    pattern: re.Pattern
    description: str


RULES: list[Rule] = [
    Rule("email", re.compile(r"\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}\b"),
         "Email address outside reserved example domains"),
    Rule("us_phone", re.compile(
        r"(?<![\w.$-])(?:\+?1[\s.-]?)?(?:\(\d{3}\)[\s.-]?|\d{3}[\s.-])\d{3}[\s.-]\d{4}(?![\w-])"),
         "US phone number"),
    Rule("us_phone_plain", re.compile(r"(?<![\w.-])\+?1?\d{10}(?![\w.-])"),
         "US phone number without separators"),
    Rule("street_address", re.compile(
        r"\b\d{1,6}\s+(?:[NSEW]\.?\s+)?(?:[A-Z][A-Za-z0-9'.-]*\s+){1,4}(?:" + STREET_TYPES + r")\b\.?"),
         "Street address"),
    Rule("po_box", re.compile(r"\bP\.?\s?O\.?\s+Box\s+\d+", re.IGNORECASE),
         "PO Box address"),
    Rule("ssn", re.compile(r"(?<!\d)\d{3}-\d{2}-\d{4}(?!\d)"),
         "Social Security number"),
    Rule("date_of_birth", re.compile(
        r"\b(?:date of birth|birth ?date|DOB|born on)\b\s*[:\-]?\s*"
        r"(?:\d{1,2}[/-]\d{1,2}[/-]\d{2,4}|\d{4}-\d{2}-\d{2}|[A-Z][a-z]+\s+\d{1,2},?\s+\d{4})",
        re.IGNORECASE),
         "Date of birth"),
    Rule("google_file_id_url", re.compile(
        r"(?:docs|drive)\.google\.com/(?:[A-Za-z]+/)*(?:d/|folders/|open\?id=|file/d/)([A-Za-z0-9_-]{20,})"),
         "Google Drive, Docs, or Sheets ID in a URL"),
    Rule("google_file_id_bare", re.compile(r"(?<![A-Za-z0-9_-])1[A-Za-z0-9_-]{32}(?![A-Za-z0-9_-])"),
         "Bare Google Drive-style file ID"),
    Rule("uuid", re.compile(
        r"\b[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}\b"),
         "UUID (internal agent, store, or machine identifier)"),
    Rule("aws_access_key", re.compile(r"\b(?:AKIA|ASIA)[0-9A-Z]{16}\b"),
         "AWS access key ID"),
    Rule("github_token", re.compile(r"\b(?:gh[pousr]_[A-Za-z0-9]{20,}|github_pat_[A-Za-z0-9_]{20,})\b"),
         "GitHub token"),
    Rule("slack_token", re.compile(r"\bxox[abprs]-[A-Za-z0-9-]{10,}\b"),
         "Slack token"),
    Rule("google_api_key", re.compile(r"\bAIza[0-9A-Za-z_-]{35}\b"),
         "Google API key"),
    Rule("openai_style_key", re.compile(r"\bsk-(?:proj-|ant-)?[A-Za-z0-9_-]{20,}\b"),
         "Model provider API key"),
    Rule("private_key", re.compile(r"-----BEGIN (?:RSA |EC |OPENSSH |DSA |ENCRYPTED )?PRIVATE KEY-----"),
         "Private key block"),
    Rule("jwt", re.compile(r"\beyJ[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{10,}\b"),
         "JSON Web Token"),
    Rule("assigned_secret", re.compile(
        r"(?i)\b(?:password|passwd|pwd|secret|api[_-]?key|access[_-]?token|client[_-]?secret)\b"
        r"\s*[:=]\s*['\"]?(?!<|\$|\{|\*|x{3,}|your[_-]|changeme\b|placeholder\b|redacted\b|none\b|null\b)"
        r"[^\s'\"]{8,}"),
         "Hardcoded password or secret value"),
    Rule("home_path", re.compile("|".join(re.escape(p) + r"[A-Za-z0-9._-]+" for p in _HOME_PREFIXES)),
         "Hardcoded home-directory path"),
    Rule("internal_store_path", re.compile(re.escape("/" + "cursor" + "/" + "stores" + "/")),
         "Internal agent store path"),
]


@dataclass
class Finding:
    path: str
    line: int
    rule: str
    match: str
    description: str


def _email_allowed(value: str) -> bool:
    domain = value.rsplit("@", 1)[-1].lower().rstrip(".")
    return domain in ALLOWED_EMAIL_DOMAINS or any(
        domain.endswith("." + d) for d in ALLOWED_EMAIL_DOMAINS
    )


def _is_text_file(path: Path) -> bool:
    if path.name in TEXT_NAMES:
        return True
    return path.suffix.lower() in TEXT_SUFFIXES


def load_denylist(path: Path | None, extra: list[str]) -> list[str]:
    terms = [t.strip() for t in extra if t.strip()]
    if path is not None:
        for raw in path.read_text(encoding="utf-8").splitlines():
            line = raw.strip()
            if line and not line.startswith("#"):
                terms.append(line)
    # Longer terms first so overlapping terms report the most specific one.
    return sorted(set(terms), key=len, reverse=True)


def _denylist_patterns(terms: list[str]) -> list[tuple[str, re.Pattern]]:
    out = []
    for term in terms:
        flags = 0 if term.startswith("case:") else re.IGNORECASE
        text = term[5:] if term.startswith("case:") else term
        out.append((text, re.compile(r"(?<![A-Za-z0-9])" + re.escape(text) + r"(?![A-Za-z0-9])", flags)))
    return out


def scan_text(text: str, rel_path: str, deny: list[tuple[str, re.Pattern]]) -> list[Finding]:
    findings: list[Finding] = []
    for lineno, line in enumerate(text.splitlines(), start=1):
        for rule in RULES:
            for m in rule.pattern.finditer(line):
                value = m.group(0)
                if rule.name == "email" and _email_allowed(value):
                    continue
                findings.append(Finding(rel_path, lineno, rule.name, value, rule.description))
        for term, pat in deny:
            for m in pat.finditer(line):
                findings.append(Finding(rel_path, lineno, "denylist", m.group(0),
                                        f"Denylisted term ({term})"))
    return findings


def iter_files(root: Path):
    if root.is_file():
        yield root
        return
    for dirpath, dirnames, filenames in os.walk(root):
        dirnames[:] = sorted(d for d in dirnames if d not in SKIP_DIRS)
        for name in sorted(filenames):
            yield Path(dirpath) / name


def scan_path(root: Path, deny_terms: list[str]) -> tuple[list[Finding], int]:
    deny = _denylist_patterns(deny_terms)
    findings: list[Finding] = []
    scanned = 0
    base = root if root.is_dir() else root.parent
    for path in iter_files(root):
        if not _is_text_file(path):
            continue
        try:
            text = path.read_text(encoding="utf-8")
        except (UnicodeDecodeError, OSError):
            continue
        scanned += 1
        rel = str(path.relative_to(base)) if path != root or root.is_dir() else path.name
        findings.extend(scan_text(text, rel, deny))
    return findings, scanned


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Scan a repo for PII and secrets.")
    parser.add_argument("path", nargs="?", default=".", help="File or directory to scan (default: .)")
    parser.add_argument("--denylist", type=Path, help="File with one denylisted term per line")
    parser.add_argument("--deny", action="append", default=[],
                        help="Extra denylisted term (repeatable). Prefix with 'case:' for case-sensitive.")
    parser.add_argument("--json", action="store_true", help="Print findings as JSON")
    args = parser.parse_args(argv)

    root = Path(args.path)
    if not root.exists():
        print(f"error: path not found: {root}", file=sys.stderr)
        return 2
    if args.denylist and not args.denylist.is_file():
        print(f"error: denylist not found: {args.denylist}", file=sys.stderr)
        return 2

    try:
        terms = load_denylist(args.denylist, args.deny)
    except OSError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2

    findings, scanned = scan_path(root, terms)

    if args.json:
        print(json.dumps({"scanned_files": scanned, "findings": [asdict(f) for f in findings]}, indent=2))
    else:
        for f in findings:
            print(f"{f.path}:{f.line}: [{f.rule}] {f.match!r} - {f.description}")
        status = "FAIL" if findings else "PASS"
        print(f"{status}: scanned {scanned} text files, {len(findings)} finding(s), "
              f"{len(terms)} denylist term(s).")
    return 1 if findings else 0


if __name__ == "__main__":
    sys.exit(main())
