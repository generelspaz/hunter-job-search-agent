"""Unit tests for scripts/confidence_gate.py.

Sample PII values and identity strings are assembled from pieces at runtime so
this file does not itself contain anything the scanner would flag.
"""
import importlib.util
import io
import json
import os
import subprocess
import sys
import tempfile
import unittest
from contextlib import redirect_stdout, redirect_stderr
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "scripts" / "confidence_gate.py"
spec = importlib.util.spec_from_file_location("confidence_gate", SCRIPT)
gate = importlib.util.module_from_spec(spec)
sys.modules["confidence_gate"] = gate
spec.loader.exec_module(gate)

HANDLE = "generel" + "spaz"
NOREPLY = "8548409+" + HANDLE + "@users.noreply.github.com"


def git(cwd, *args, name=HANDLE, email=NOREPLY):
    env = dict(os.environ, GIT_AUTHOR_NAME=name, GIT_AUTHOR_EMAIL=email,
               GIT_COMMITTER_NAME=name, GIT_COMMITTER_EMAIL=email)
    subprocess.run(["git", "-C", str(cwd), *args], check=True, env=env,
                   capture_output=True, text=True)


class GateCase(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.repo = Path(self._tmp.name)
        (self.repo / "LICENSE").write_text("MIT License\n\nCopyright (c) 2026 " + HANDLE + "\n")
        (self.repo / "README.md").write_text("# Sample\n\nGeneric template text.\n")
        (self.repo / "scripts").mkdir()
        (self.repo / "tests").mkdir()

    def tearDown(self):
        self._tmp.cleanup()

    def run_cli(self, *args):
        out, err = io.StringIO(), io.StringIO()
        with redirect_stdout(out), redirect_stderr(err):
            code = gate.main([str(self.repo), *args])
        return code, out.getvalue(), err.getvalue()

    def evaluate(self, **kw):
        return gate.evaluate(self.repo, **kw)

    def categories(self, result):
        return [s["category"] for s in result["signals"]]


class TierTests(GateCase):
    def test_clean_repo_is_pass_ready(self):
        r = self.evaluate()
        self.assertEqual(r["decision"], "PASS_READY")
        self.assertEqual(r["confidence_score"], 1.0)
        code, out, _ = self.run_cli()
        self.assertEqual(code, 0)
        self.assertIn("decision: PASS_READY", out)

    def test_three_geographic_references_land_in_review(self):
        (self.repo / "README.md").write_text(
            "Lives in Portland.\nWorked in Denver.\nStudied in Boston.\n")
        r = self.evaluate()
        self.assertEqual(self.categories(r), ["ambiguous_geographic_reference"] * 3)
        self.assertAlmostEqual(r["total_deduction"], 0.15)
        self.assertEqual(r["confidence_score"], 0.85)
        self.assertEqual(r["decision"], "REVIEW")
        code, out, _ = self.run_cli()
        self.assertEqual(code, 2)
        self.assertIn("decision: REVIEW", out)

    def test_many_heuristic_signals_block_below_review_min(self):
        (self.repo / "README.md").write_text(
            "Portland.\nDenver.\nBoston.\nChicago.\n")
        for i in range(3):
            (self.repo / f"blob{i}.bin").write_bytes(b"\x00\x01")
        token = "aB3dE6gH9jK2mN5pQ" + "8rS1tU4vW7xY0zC9d"
        (self.repo / "notes.txt").write_text(token + "\n" + token[::-1] + "\n")
        r = self.evaluate()
        # geo 4 x 0.05 = 0.20 (cap), extensions 3 x 0.05 = 0.15 (cap), entropy 2 x 0.10 = 0.20
        self.assertAlmostEqual(r["total_deduction"], 0.55)
        self.assertEqual(r["confidence_score"], 0.45)
        self.assertEqual(r["decision"], "BLOCK")
        self.assertEqual(r["hard_blocks"], 0)
        code, _, _ = self.run_cli()
        self.assertEqual(code, 1)

    def test_boundary_scores(self):
        policy = gate.load_policy(gate.DEFAULT_POLICY)
        self.assertEqual(gate.decide(0.90, 0, policy), "PASS_READY")
        self.assertEqual(gate.decide(0.89, 0, policy), "REVIEW")
        self.assertEqual(gate.decide(0.60, 0, policy), "REVIEW")
        self.assertEqual(gate.decide(0.59, 0, policy), "BLOCK")
        self.assertEqual(gate.decide(1.00, 1, policy), "BLOCK")


class HardBlockTests(GateCase):
    def test_secret_forces_block_and_zero_score(self):
        (self.repo / "config.txt").write_text("gh" + "p_" + "A" * 36 + "\n")
        r = self.evaluate()
        self.assertEqual(r["decision"], "BLOCK")
        self.assertEqual(r["confidence_score"], 0.0)
        self.assertEqual(r["heuristic_score"], 1.0)
        self.assertGreaterEqual(r["hard_blocks"], 1)
        self.assertIn("pii_or_secret", self.categories(r))
        code, _, _ = self.run_cli()
        self.assertEqual(code, 1)

    def test_personal_email_is_hard_block(self):
        (self.repo / "contact.md").write_text("Write to jane" + "@" + "mailbox" + ".net\n")
        r = self.evaluate()
        self.assertEqual(r["decision"], "BLOCK")
        self.assertEqual(r["confidence_score"], 0.0)

    def test_hard_block_overrides_clean_heuristics_and_review_level_deductions(self):
        (self.repo / "README.md").write_text("Portland.\nDenver.\nBoston.\n")
        (self.repo / "leak.txt").write_text("/" + "home" + "/someuser/notes\n")
        r = self.evaluate()
        self.assertEqual(r["heuristic_score"], 0.85)
        self.assertEqual(r["confidence_score"], 0.0)
        self.assertEqual(r["decision"], "BLOCK")


class IdentityTests(GateCase):
    def denylist(self, *terms):
        p = self.repo.parent / (self.repo.name + "-deny.txt")
        p.write_text("\n".join(terms) + "\n")
        self.addCleanup(lambda: p.unlink(missing_ok=True))
        return p

    def test_license_holder_mismatch_blocks(self):
        (self.repo / "LICENSE").write_text("MIT License\n\nCopyright (c) 2026 Someone Else\n")
        r = self.evaluate(expected_author=HANDLE)
        self.assertEqual(r["decision"], "BLOCK")
        self.assertEqual(r["confidence_score"], 0.0)
        self.assertIn("license_identity", self.categories(r))

    def test_license_expected_holder_passes(self):
        r = self.evaluate(expected_author=HANDLE)
        self.assertEqual(r["decision"], "PASS_READY")

    def test_denylisted_handle_allowed_with_allow_handle(self):
        deny = self.denylist(HANDLE)
        blocked = self.evaluate(denylist=deny)
        self.assertEqual(blocked["decision"], "BLOCK")
        allowed = self.evaluate(denylist=deny, allow_handles=[HANDLE])
        self.assertEqual(allowed["decision"], "PASS_READY")
        allowed2 = self.evaluate(denylist=deny, expected_author=HANDLE)
        self.assertEqual(allowed2["decision"], "PASS_READY")

    def test_denylisted_real_name_in_license_blocks(self):
        name = "Pat" + " Example"
        (self.repo / "LICENSE").write_text("MIT License\n\nCopyright (c) 2026 " + name + "\n")
        deny = self.denylist(name, HANDLE)
        r = self.evaluate(denylist=deny, allow_handles=[HANDLE])
        self.assertEqual(r["decision"], "BLOCK")
        self.assertIn("license_identity", self.categories(r))

    def init_git(self, name=HANDLE):
        git(self.repo, "init", "-q")
        git(self.repo, "add", "-A")
        git(self.repo, "commit", "-q", "-m", "Initial commit", name=name)

    def test_git_author_mismatch_blocks(self):
        self.init_git(name="Other Person")
        r = self.evaluate(expected_author=HANDLE, check_git_history=True)
        self.assertEqual(r["decision"], "BLOCK")
        self.assertIn("git_identity", self.categories(r))

    def test_git_expected_author_passes(self):
        self.init_git()
        r = self.evaluate(expected_author=HANDLE, check_git_history=True)
        self.assertEqual(r["decision"], "PASS_READY")
        self.assertTrue(r["git_history_checked"])

    def test_denylisted_name_in_old_commit_blocks(self):
        self.init_git()
        name = "Pat" + " Example"
        (self.repo / "README.md").write_text("# Sample\n")
        git(self.repo, "commit", "-q", "-a", "-m", "Update", name=name)
        (self.repo / "README.md").write_text("# Sample repo\n")
        git(self.repo, "commit", "-q", "-a", "-m", "Update again")
        deny = self.denylist(name)
        r = self.evaluate(denylist=deny, check_git_history=True)
        self.assertEqual(r["decision"], "BLOCK")
        self.assertIn("git_identity", self.categories(r))
        skipped = self.evaluate(denylist=deny, check_git_history=False)
        self.assertNotIn("git_identity", self.categories(skipped))


class HeuristicTests(GateCase):
    def test_unallowlisted_extension(self):
        (self.repo / "data.bin").write_bytes(b"\x00")
        r = self.evaluate()
        self.assertEqual(self.categories(r), ["unallowlisted_file_extension"])
        self.assertAlmostEqual(r["signals"][0]["deduction"], 0.05)
        self.assertEqual(r["confidence_score"], 0.95)
        self.assertEqual(r["decision"], "PASS_READY")

    def test_github_workflow_and_yaml_paths_are_allowlisted(self):
        wf = self.repo / ".github" / "workflows"
        wf.mkdir(parents=True)
        (wf / "ci.yml").write_text("name: CI\non: [push]\n")
        (self.repo / ".github" / "pull_request_template.md").write_text("## Checklist\n")
        (self.repo / "config.yaml").write_text("key: value\n")
        (self.repo / "CONTRIBUTING.md").write_text("# Contributing\n")
        r = self.evaluate()
        self.assertNotIn("unallowlisted_file_extension", self.categories(r))
        self.assertEqual(r["signals"], [])
        self.assertEqual(r["decision"], "PASS_READY")

    def test_high_entropy_token_flagged_and_sha_skipped(self):
        token = "aB3dE6gH9jK2mN5pQ" + "8rS1tU4vW7xY0zC9d"
        sha = "0123456789abcdef" * 2 + "01234567"
        (self.repo / "notes.txt").write_text(token + "\ncommit " + sha + "\n")
        r = self.evaluate()
        self.assertEqual(self.categories(r), ["suspicious_high_entropy_string"])
        self.assertAlmostEqual(r["confidence_score"], 0.90)

    def test_geographic_examples_in_fenced_blocks_and_tests_are_ignored(self):
        (self.repo / "README.md").write_text("Intro.\n\n```bash\nrun --city Portland\n```\n")
        (self.repo / "tests" / "test_x.py").write_text("CITY = 'Denver'\n")
        r = self.evaluate()
        self.assertEqual(r["signals"], [])

    def test_caps_limit_category_deductions(self):
        (self.repo / "README.md").write_text("Portland.\nDenver.\nBoston.\nChicago.\nDallas.\nAustin.\n")
        r = self.evaluate()
        self.assertAlmostEqual(r["total_deduction"], 0.20)
        self.assertEqual(r["confidence_score"], 0.80)

    def test_missing_tests_and_large_diff_with_base_ref(self):
        git(self.repo, "init", "-q")
        git(self.repo, "add", "-A")
        git(self.repo, "commit", "-q", "-m", "Initial commit")
        (self.repo / "scripts" / "tool.py").write_text("\n".join(f"x{i} = {i}" for i in range(450)) + "\n")
        r = self.evaluate(base_ref="HEAD")
        cats = self.categories(r)
        self.assertIn("missing_tests_for_changed_code", cats)
        self.assertIn("large_diff_surface", cats)
        self.assertEqual(r["confidence_score"], 0.80)
        self.assertEqual(r["decision"], "REVIEW")
        (self.repo / "tests" / "test_tool.py").write_text("def test_ok():\n    pass\n")
        r2 = self.evaluate(base_ref="HEAD")
        self.assertNotIn("missing_tests_for_changed_code", self.categories(r2))

    def test_policy_file_drives_thresholds(self):
        policy = gate.load_policy(ROOT / "guardrails" / "approval-policy.yaml")
        self.assertEqual(policy["pass_ready_min"], 0.90)
        self.assertEqual(policy["review_min"], 0.60)
        self.assertEqual(policy["weights"]["ambiguous_geographic_reference"], 0.05)
        self.assertEqual(policy["weights"]["suspicious_high_entropy_string"], 0.10)
        self.assertEqual(policy["large_diff_lines"], 400)


class OutputTests(GateCase):
    def test_json_schema(self):
        code, out, _ = self.run_cli("--json")
        self.assertEqual(code, 0)
        data = json.loads(out)
        for key in ("decision", "confidence_score", "threshold", "thresholds", "signals"):
            self.assertIn(key, data)
        self.assertEqual(set(data["thresholds"]), {"pass_ready_min", "review_min"})
        (self.repo / "data.bin").write_bytes(b"\x00")
        _, out, _ = self.run_cli("--json")
        sig = json.loads(out)["signals"][0]
        self.assertEqual(set(sig), {"category", "severity", "deduction", "location", "reason"})

    def test_usage_error_exit_code(self):
        out, err = io.StringIO(), io.StringIO()
        with redirect_stdout(out), redirect_stderr(err):
            code = gate.main(["/nonexistent/path/for/gate"])
        self.assertEqual(code, 3)

    def test_deterministic_output(self):
        (self.repo / "README.md").write_text("Portland.\n")
        a = self.run_cli("--json")
        b = self.run_cli("--json")
        self.assertEqual(a, b)

    def test_repository_itself_is_pass_ready(self):
        out, err = io.StringIO(), io.StringIO()
        with redirect_stdout(out), redirect_stderr(err):
            code = gate.main([str(ROOT), "--json"])
        data = json.loads(out.getvalue())
        self.assertEqual(code, 0, out.getvalue())
        self.assertEqual(data["decision"], "PASS_READY")
        self.assertGreaterEqual(data["confidence_score"], 0.90)


if __name__ == "__main__":
    unittest.main()
