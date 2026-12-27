#!/usr/bin/env python3
"""Check whether a newer Hunter framework release is available upstream.

Python 3 standard library only.

Usage:
  python3 scripts/check_framework_update.py [--upstream OWNER/REPO] [--branch NAME]
                                           [--upstream-dir PATH] [--repo PATH] [--json]

Reads the local VERSION file, reads the upstream VERSION file (from GitHub raw
content, or from a local directory with --upstream-dir), and compares the two
SemVer versions. When upstream is newer, it prints the CHANGELOG.md entries
between the two versions and points to UPGRADING.md.

Exit codes:
  0   local version is up to date or ahead of upstream
  10  an update is available (patch, minor, or major)
  2   invalid SemVer, missing VERSION, or fetch error
"""

import argparse
import json
import os
import re
import sys
import urllib.error
import urllib.request

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DEFAULT_UPSTREAM = "generelspaz/hunter-job-search-agent"
DEFAULT_BRANCH = "main"
RAW_URL = "https://raw.githubusercontent.com/{upstream}/{branch}/{name}"
SEMVER_PATTERN = re.compile(r"^(0|[1-9]\d*)\.(0|[1-9]\d*)\.(0|[1-9]\d*)$")
CHANGELOG_HEADING = re.compile(r"^## \[?v?(\d+\.\d+\.\d+)\]?")
UPSTREAM_SLUG = re.compile(r"^[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+$")
EXIT_OK = 0
EXIT_ERROR = 2
EXIT_UPDATE_AVAILABLE = 10
UPDATE_STATUSES = ("patch", "minor", "major")


class UpdateCheckError(Exception):
    pass


def parse_semver(text):
    candidate = text.strip()
    if candidate.startswith("v"):
        candidate = candidate[1:]
    match = SEMVER_PATTERN.match(candidate)
    if not match:
        raise UpdateCheckError("invalid SemVer version: " + repr(text.strip()))
    return tuple(int(part) for part in match.groups())


def format_semver(version):
    return ".".join(str(part) for part in version)


def classify(local, upstream):
    if local == upstream:
        return "up-to-date"
    if local > upstream:
        return "ahead"
    if upstream[0] != local[0]:
        return "major"
    if upstream[1] != local[1]:
        return "minor"
    return "patch"


def read_local_file(directory, name):
    path = os.path.join(directory, name)
    try:
        with open(path, encoding="utf-8") as handle:
            return handle.read()
    except OSError as error:
        raise UpdateCheckError("cannot read " + path + ": " + str(error))


def read_optional_local_file(directory, name):
    try:
        return read_local_file(directory, name)
    except UpdateCheckError:
        return None


def fetch_remote_file(upstream, branch, name, required):
    if not UPSTREAM_SLUG.match(upstream):
        raise UpdateCheckError("upstream must look like OWNER/REPO: " + upstream)
    url = RAW_URL.format(upstream=upstream, branch=branch, name=name)
    request = urllib.request.Request(url, headers={"User-Agent": "hunter-framework-update-check"})
    try:
        with urllib.request.urlopen(request, timeout=20) as response:
            return response.read().decode("utf-8")
    except urllib.error.HTTPError as error:
        if error.code == 404 and not required:
            return None
        raise UpdateCheckError("cannot fetch " + url + ": HTTP " + str(error.code))
    except (urllib.error.URLError, OSError, UnicodeDecodeError) as error:
        if not required:
            return None
        raise UpdateCheckError("cannot fetch " + url + ": " + str(error))


def load_upstream(args, name, required):
    if args.upstream_dir:
        if required:
            return read_local_file(args.upstream_dir, name)
        return read_optional_local_file(args.upstream_dir, name)
    return fetch_remote_file(args.upstream, args.branch, name, required)


def split_changelog(changelog):
    sections = []
    current_version = None
    current_lines = []
    for line in changelog.splitlines():
        heading = CHANGELOG_HEADING.match(line)
        if heading:
            if current_version is not None:
                sections.append((current_version, "\n".join(current_lines).rstrip()))
            current_version = parse_semver(heading.group(1))
            current_lines = [line]
        elif current_version is not None:
            current_lines.append(line)
    if current_version is not None:
        sections.append((current_version, "\n".join(current_lines).rstrip()))
    return sections


def entries_between(changelog, local, upstream):
    if not changelog:
        return ""
    selected = [
        (version, text)
        for version, text in split_changelog(changelog)
        if local < version <= upstream
    ]
    selected.sort(key=lambda item: item[0], reverse=True)
    return "\n\n".join(text for _, text in selected)


def build_report(args):
    local = parse_semver(read_local_file(args.repo, "VERSION"))
    upstream = parse_semver(load_upstream(args, "VERSION", required=True))
    status = classify(local, upstream)
    update_available = status in UPDATE_STATUSES
    changelog = ""
    if update_available:
        changelog = entries_between(load_upstream(args, "CHANGELOG.md", required=False), local, upstream)
    return {
        "local_version": format_semver(local),
        "upstream_version": format_semver(upstream),
        "upstream": args.upstream_dir or args.upstream + "@" + args.branch,
        "status": status,
        "update_available": update_available,
        "changelog": changelog,
        "upgrade_guide": "UPGRADING.md",
    }


def render_text(report):
    lines = [
        "Local version:    " + report["local_version"],
        "Upstream version: " + report["upstream_version"] + " (" + report["upstream"] + ")",
    ]
    if report["status"] == "up-to-date":
        lines.append("Status: up to date.")
    elif report["status"] == "ahead":
        lines.append("Status: local version is ahead of upstream.")
    else:
        lines.append("Status: " + report["status"] + " update available.")
        if report["changelog"]:
            lines.extend(["", "Changes since " + report["local_version"] + ":", "", report["changelog"]])
        lines.extend(["", "Follow " + report["upgrade_guide"] + " to apply this update without losing personal data."])
    return "\n".join(lines)


def parse_args(argv):
    parser = argparse.ArgumentParser(description="Check for a newer Hunter framework release upstream.")
    parser.add_argument("--repo", default=ROOT, help="repository root that holds VERSION (default: this repository)")
    parser.add_argument("--upstream", default=DEFAULT_UPSTREAM, help="upstream GitHub repository as OWNER/REPO")
    parser.add_argument("--branch", default=DEFAULT_BRANCH, help="upstream branch to read")
    parser.add_argument("--upstream-dir", help="read upstream VERSION and CHANGELOG.md from a local directory instead of GitHub")
    parser.add_argument("--json", action="store_true", help="print the result as JSON")
    return parser.parse_args(argv)


def main(argv=None):
    args = parse_args(argv)
    try:
        report = build_report(args)
    except UpdateCheckError as error:
        if args.json:
            print(json.dumps({"status": "error", "error": str(error)}, indent=2))
        else:
            print("Error: " + str(error), file=sys.stderr)
        return EXIT_ERROR
    print(json.dumps(report, indent=2) if args.json else render_text(report))
    return EXIT_UPDATE_AVAILABLE if report["update_available"] else EXIT_OK


if __name__ == "__main__":
    sys.exit(main())
