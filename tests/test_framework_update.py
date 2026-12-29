"""Unit tests for scripts/check_framework_update.py and the SemVer release files.

All upstream comparisons use local directories through --upstream-dir, so the
tests run offline.
"""
import importlib.util
import io
import json
import re
import sys
import tokenize
import tempfile
import unittest
from contextlib import redirect_stdout, redirect_stderr
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "scripts" / "check_framework_update.py"
spec = importlib.util.spec_from_file_location("check_framework_update", SCRIPT)
update_check = importlib.util.module_from_spec(spec)
sys.modules["check_framework_update"] = update_check
spec.loader.exec_module(update_check)

SEMVER = re.compile(r"^(0|[1-9]\d*)\.(0|[1-9]\d*)\.(0|[1-9]\d*)$")
GUARDRAIL = (
    "Prefer clear, self-documenting code over inline comments because comments burn tokens "
    "without adding value. Whenever a comment seems necessary, review what is unclear in the "
    "codebase and refactor it with tests so the code speaks for itself."
)

CHANGELOG = """# Changelog

## [2.0.0] - 2027-02-01

- Breaking change to the routine contract.

## [1.2.0] - 2027-01-15

- New starter memory field.

## [1.1.1] - 2027-01-08

- Fix a typo in the daily job watch.

## [1.1.0] - 2026-12-27

- SemVer framework versioning.

## [1.0.0] - 2026-12-21

- Initial public release.
"""


def run_check(*args):
    out, err = io.StringIO(), io.StringIO()
    with redirect_stdout(out), redirect_stderr(err):
        code = update_check.main(list(args))
    return code, out.getvalue(), err.getvalue()


class SemverParsingTests(unittest.TestCase):
    def test_parses_plain_and_prefixed_versions(self):
        self.assertEqual(update_check.parse_semver("1.2.3\n"), (1, 2, 3))
        self.assertEqual(update_check.parse_semver("v0.10.0"), (0, 10, 0))

    def test_numeric_order_not_string_order(self):
        self.assertGreater(update_check.parse_semver("1.10.0"), update_check.parse_semver("1.9.9"))

    def test_rejects_invalid_versions(self):
        for bad in ("", "1.2", "1.2.3.4", "01.2.3", "1.2.3-beta", "release"):
            with self.subTest(bad=bad), self.assertRaises(update_check.UpdateCheckError):
                update_check.parse_semver(bad)


class ClassificationTests(unittest.TestCase):
    def test_all_statuses(self):
        cases = {
            ((1, 1, 0), (1, 1, 0)): "up-to-date",
            ((1, 2, 0), (1, 1, 0)): "ahead",
            ((2, 0, 0), (1, 9, 9)): "ahead",
            ((1, 1, 0), (1, 1, 1)): "patch",
            ((1, 1, 0), (1, 2, 0)): "minor",
            ((1, 1, 5), (1, 2, 0)): "minor",
            ((1, 1, 0), (2, 0, 0)): "major",
            ((1, 9, 9), (2, 0, 0)): "major",
        }
        for (local, upstream), expected in cases.items():
            with self.subTest(local=local, upstream=upstream):
                self.assertEqual(update_check.classify(local, upstream), expected)


class ChangelogTests(unittest.TestCase):
    def test_selects_versions_after_local_up_to_upstream(self):
        entries = update_check.entries_between(CHANGELOG, (1, 1, 0), (1, 2, 0))
        self.assertIn("## [1.2.0]", entries)
        self.assertIn("## [1.1.1]", entries)
        self.assertNotIn("## [2.0.0]", entries)
        self.assertNotIn("## [1.1.0]", entries)
        self.assertNotIn("## [1.0.0]", entries)
        self.assertLess(entries.index("## [1.2.0]"), entries.index("## [1.1.1]"))

    def test_empty_changelog(self):
        self.assertEqual(update_check.entries_between("", (1, 0, 0), (1, 1, 0)), "")


class CommandLineTests(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        base = Path(self._tmp.name)
        self.local = base / "local"
        self.upstream = base / "upstream"
        self.local.mkdir()
        self.upstream.mkdir()
        (self.upstream / "CHANGELOG.md").write_text(CHANGELOG)

    def tearDown(self):
        self._tmp.cleanup()

    def check(self, local_version, upstream_version, *extra):
        (self.local / "VERSION").write_text(local_version + "\n")
        (self.upstream / "VERSION").write_text(upstream_version + "\n")
        return run_check("--repo", str(self.local), "--upstream-dir", str(self.upstream), *extra)

    def test_default_upstream_is_public_hunter_repo(self):
        self.assertEqual(update_check.DEFAULT_UPSTREAM, "generelspaz/hunter-job-search-agent")
        self.assertEqual(update_check.DEFAULT_BRANCH, "main")

    def test_up_to_date_exits_zero(self):
        code, out, _ = self.check("1.1.0", "1.1.0")
        self.assertEqual(code, 0)
        self.assertIn("up to date", out)

    def test_ahead_exits_zero(self):
        code, out, _ = self.check("1.2.0", "1.1.0")
        self.assertEqual(code, 0)
        self.assertIn("ahead", out)

    def test_patch_minor_and_major_exit_ten(self):
        for local, upstream, status in (
            ("1.1.0", "1.1.1", "patch"),
            ("1.1.0", "1.2.0", "minor"),
            ("1.1.0", "2.0.0", "major"),
        ):
            with self.subTest(status=status):
                code, out, _ = self.check(local, upstream)
                self.assertEqual(code, 10)
                self.assertIn(status + " update available", out)
                self.assertIn("UPGRADING.md", out)

    def test_update_prints_only_relevant_changelog_entries(self):
        code, out, _ = self.check("1.1.0", "1.2.0")
        self.assertEqual(code, 10)
        self.assertIn("New starter memory field.", out)
        self.assertIn("Fix a typo", out)
        self.assertNotIn("Breaking change", out)
        self.assertNotIn("Initial public release.", out)

    def test_json_output(self):
        code, out, _ = self.check("1.1.0", "2.0.0", "--json")
        self.assertEqual(code, 10)
        report = json.loads(out)
        self.assertEqual(report["status"], "major")
        self.assertEqual(report["local_version"], "1.1.0")
        self.assertEqual(report["upstream_version"], "2.0.0")
        self.assertTrue(report["update_available"])
        self.assertIn("## [2.0.0]", report["changelog"])
        self.assertEqual(report["upgrade_guide"], "UPGRADING.md")

    def test_json_up_to_date(self):
        code, out, _ = self.check("1.1.0", "1.1.0", "--json")
        self.assertEqual(code, 0)
        report = json.loads(out)
        self.assertEqual(report["status"], "up-to-date")
        self.assertFalse(report["update_available"])
        self.assertEqual(report["changelog"], "")

    def test_missing_upstream_changelog_still_reports_update(self):
        (self.upstream / "CHANGELOG.md").unlink()
        code, out, _ = self.check("1.1.0", "1.2.0")
        self.assertEqual(code, 10)
        self.assertIn("minor update available", out)

    def test_missing_local_version_exits_two(self):
        (self.upstream / "VERSION").write_text("1.1.0\n")
        code, _, err = run_check("--repo", str(self.local), "--upstream-dir", str(self.upstream))
        self.assertEqual(code, 2)
        self.assertIn("VERSION", err)

    def test_invalid_upstream_version_exits_two_with_json_error(self):
        code, out, _ = self.check("1.1.0", "not-a-version", "--json")
        self.assertEqual(code, 2)
        self.assertEqual(json.loads(out)["status"], "error")

    def test_invalid_upstream_slug_exits_two(self):
        (self.local / "VERSION").write_text("1.1.0\n")
        code, _, err = run_check("--repo", str(self.local), "--upstream", "https://example.com/x")
        self.assertEqual(code, 2)
        self.assertIn("OWNER/REPO", err)

    def test_upstream_and_branch_flags_build_raw_url(self):
        args = update_check.parse_args(["--upstream", "example/fork", "--branch", "release"])
        self.assertEqual(args.upstream, "example/fork")
        self.assertEqual(args.branch, "release")
        url = update_check.RAW_URL.format(upstream=args.upstream, branch=args.branch, name="VERSION")
        self.assertEqual(url, "https://raw.githubusercontent.com/example/fork/release/VERSION")


class ReleaseFilesTests(unittest.TestCase):
    def read(self, relative):
        return (ROOT / relative).read_text(encoding="utf-8")

    def test_version_file_is_semver_and_matches_latest_changelog_entry(self):
        version = self.read("VERSION").strip()
        self.assertRegex(version, SEMVER)
        headings = [v for v, _ in update_check.split_changelog(self.read("CHANGELOG.md"))]
        self.assertEqual(update_check.format_semver(headings[0]), version)

    def test_changelog_lists_releases_and_semver_definitions(self):
        changelog = self.read("CHANGELOG.md")
        versions = {update_check.format_semver(v) for v, _ in update_check.split_changelog(changelog)}
        self.assertIn("1.0.0", versions)
        self.assertIn("1.1.0", versions)
        for part in ("Major", "Minor", "Patch"):
            self.assertIn(part, changelog)
        for phrase in ("guided upgrade", "weekly update routine", "Self-documenting code"):
            self.assertIn(phrase, changelog)

    def test_upgrade_guide_protects_owner_data_and_requires_approval(self):
        guide = self.read("UPGRADING.md")
        for phrase in (
            "scripts/check_framework_update.py",
            "generelspaz/hunter-job-search-agent",
            "full work history",
            "tracker",
            "preferences",
            "New starter memory",
            "approved",
        ):
            self.assertIn(phrase, guide)

    def test_weekly_routine_template(self):
        routine = self.read("routines/weekly-framework-update-check.md")
        self.assertIn("0 9 * * 1", routine)
        self.assertIn("python3 scripts/check_framework_update.py", routine)
        self.assertIn("UPGRADING.md", routine)
        self.assertIn("CHANGELOG.md", routine)
        self.assertIn("Send no message", routine)

    def test_guardrail_in_operating_rules_and_readme(self):
        self.assertIn(GUARDRAIL, self.read("agent/operating-rules.md"))
        self.assertIn(GUARDRAIL, self.read("README.md"))

    def test_readme_documents_versioning_upgrades_and_routine(self):
        readme = self.read("README.md")
        for phrase in (
            "VERSION",
            "CHANGELOG.md",
            "UPGRADING.md",
            "scripts/check_framework_update.py",
            "routines/weekly-framework-update-check.md",
            "test_framework_update.py",
        ):
            self.assertIn(phrase, readme)

    def test_repository_check_against_itself_is_up_to_date(self):
        code, out, _ = run_check("--repo", str(ROOT), "--upstream-dir", str(ROOT))
        self.assertEqual(code, 0)
        self.assertIn("up to date", out)

    def test_new_python_code_has_no_comments(self):
        for relative in ("scripts/check_framework_update.py", "tests/test_framework_update.py"):
            with open(ROOT / relative, "rb") as handle:
                comments = [
                    token
                    for token in tokenize.tokenize(handle.readline)
                    if token.type == tokenize.COMMENT and not token.string.startswith("#!")
                ]
            with self.subTest(file=relative):
                self.assertEqual(comments, [])


class WorkCalendarBlockTests(unittest.TestCase):
    def read(self, relative):
        return (ROOT / relative).read_text(encoding="utf-8")

    def test_policy_limits_blocks_to_opted_in_owner(self):
        policy = self.read("guardrails/approval-policy.yaml")
        autonomous = policy.split("\nautonomous:\n", 1)[1].split("\napproval_required:\n", 1)[0]
        match = re.search(r"^  - id: send_work_calendar_block\n(.*?)(?=^  - id: |\Z)", autonomous, re.M | re.S)
        self.assertIsNotNone(match)
        entry = match.group(1)
        for line in (
            "      requires_owner_opt_in: true",
            "      recipient: vault/work_calendar_block_email",
            '      title: "<WORK_CALENDAR_BLOCK_TITLE>"',
            '      description: ""',
            "      additional_recipients: []",
        ):
            self.assertIn(line + "\n", entry)

    def test_onboarding_and_upgrade_prompt_for_block_settings(self):
        for relative in (
            "agent/memory-schema.md",
            "skills/job-hunter-getting-started/SKILL.md",
            "UPGRADING.md",
            "routines/weekly-framework-update-check.md",
        ):
            with self.subTest(file=relative):
                content = self.read(relative)
                for phrase in (
                    "<YOUR_WORK_EMAIL>",
                    "<WORK_CALENDAR_BLOCK_TITLE>",
                    "Vault/secrets",
                    '"Personal"',
                    '"Private"',
                    "empty description",
                ):
                    self.assertIn(phrase, content)

    def test_block_rule_is_documented(self):
        for relative in ("README.md", "agent/operating-rules.md"):
            with self.subTest(file=relative):
                content = self.read(relative)
                self.assertIn('### Work-calendar interview blocks' if relative == "README.md" else '## Work-calendar interview blocks', content)
                self.assertIn("empty description", content)
                self.assertIn("no work-calendar block email is configured", content)


if __name__ == "__main__":
    unittest.main()
