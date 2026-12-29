"""Unit tests for the cross-platform adapter files and skill discovery symlinks."""
import json
import os
import subprocess
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SCRIPTS = ROOT / "scripts"

ADAPTER_FILES = [
    "AGENTS.md",
    "CLAUDE.md",
    "GEMINI.md",
    ".gemini/settings.json",
    ".github/copilot-instructions.md",
    "adapters/README.md",
    "adapters/muse-code.md",
]
SKILL_LINKS = [".agents/skills", ".claude/skills"]
CORE_REFERENCES = [
    "agent/profile.json",
    "agent/operating-rules.md",
    "agent/memory-schema.md",
    "guardrails/approval-policy.yaml",
    "skills/",
    "routines/",
    "scripts/",
]


def read(rel):
    return (ROOT / rel).read_text(encoding="utf-8")


def run_script(name, *args):
    return subprocess.run(
        [sys.executable, str(SCRIPTS / name), *args],
        cwd=ROOT, capture_output=True, text=True, check=False, timeout=120,
    )


class AdapterFileTests(unittest.TestCase):
    def test_adapter_files_exist(self):
        for rel in ADAPTER_FILES:
            with self.subTest(rel=rel):
                self.assertTrue((ROOT / rel).is_file(), rel)

    def test_agents_md_points_to_canonical_core(self):
        text = read("AGENTS.md")
        for ref in CORE_REFERENCES:
            with self.subTest(ref=ref):
                self.assertIn(ref, text)
        self.assertIn("Meta Muse Code", text)

    def test_pointer_files_import_agents_md(self):
        for rel in ("CLAUDE.md", "GEMINI.md"):
            with self.subTest(rel=rel):
                self.assertTrue(read(rel).startswith("@AGENTS.md\n"), rel)

    def test_copilot_instructions_point_to_agents_md(self):
        self.assertIn("AGENTS.md", read(".github/copilot-instructions.md"))

    def test_gemini_settings_load_agents_md(self):
        settings = json.loads(read(".gemini/settings.json"))
        self.assertIn("AGENTS.md", settings["context"]["fileName"])

    def test_muse_code_guide_describes_clone_and_boot(self):
        text = read("adapters/muse-code.md")
        self.assertIn("git clone https://github.com/generelspaz/hunter-job-search-agent.git", text)
        self.assertIn("AGENTS.md", text)
        self.assertIn(".agents/skills/", text)

    def test_readme_documents_cross_platform_support(self):
        text = read("README.md")
        self.assertIn("## Cross-platform and Meta Muse Code support", text)
        self.assertIn("adapters/muse-code.md", text)


class SkillSymlinkTests(unittest.TestCase):
    def test_links_are_relative_symlinks_to_skills(self):
        for rel in SKILL_LINKS:
            with self.subTest(rel=rel):
                link = ROOT / rel
                self.assertTrue(link.is_symlink(), rel)
                self.assertEqual(os.readlink(link), "../skills")
                self.assertTrue((link / "job-hunter-getting-started" / "SKILL.md").is_file())

    def test_links_are_stored_in_git_as_symlinks(self):
        proc = subprocess.run(
            ["git", "-C", str(ROOT), "ls-files", "-s", "--", *SKILL_LINKS],
            capture_output=True, text=True, check=False,
        )
        if proc.returncode != 0:
            self.skipTest("not a git checkout")
        rows = [line.split() for line in proc.stdout.splitlines() if line.strip()]
        if not rows:
            self.skipTest("skill links are not tracked yet")
        self.assertEqual(len(rows), len(SKILL_LINKS))
        for row in rows:
            with self.subTest(path=row[-1]):
                self.assertEqual(row[0], "120000")


class ScannerSymlinkTests(unittest.TestCase):
    def listed_files(self):
        sys.path.insert(0, str(SCRIPTS))
        try:
            import check_pii
            return [p.relative_to(ROOT).as_posix() for p in check_pii.iter_files(ROOT)]
        finally:
            sys.path.remove(str(SCRIPTS))

    def test_scanners_do_not_walk_skill_links(self):
        listed = self.listed_files()
        self.assertEqual(len(listed), len(set(listed)))
        for rel in listed:
            self.assertFalse(rel.startswith(".agents/"), rel)
            self.assertFalse(rel.startswith(".claude/"), rel)
        skill_files = sorted(p.relative_to(ROOT).as_posix() for p in (ROOT / "skills").glob("*/SKILL.md"))
        self.assertEqual(sorted(rel for rel in listed if rel.startswith("skills/")), skill_files)

    def test_check_pii_passes_with_skill_links(self):
        proc = run_script("check_pii.py", ".")
        self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
        self.assertIn("PASS", proc.stdout)

    def test_confidence_gate_is_pass_ready_with_skill_links(self):
        proc = run_script("confidence_gate.py", ".")
        self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
        self.assertIn("decision: PASS_READY", proc.stdout)
        self.assertIn("confidence score: 1.00", proc.stdout)
        self.assertNotIn("unallowlisted_file_extension", proc.stdout)

    def test_readme_sample_matches_scanned_file_count(self):
        proc = run_script("check_pii.py", ".", "--json")
        self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
        scanned = json.loads(proc.stdout)["scanned_files"]
        self.assertIn(f"scanned: {scanned} text files", read("README.md"))


if __name__ == "__main__":
    unittest.main()
