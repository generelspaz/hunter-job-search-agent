"""Offline unit tests for the job watch filter. No network access is used."""
import importlib.util
import json
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
JW = ROOT / "scripts" / "job-watch"


def load(name):
    spec = importlib.util.spec_from_file_location(name, JW / (name + ".py"))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


fw = load("filter_watch")
cw = load("collect_watch")


class TitleTests(unittest.TestCase):
    def test_leadership_titles(self):
        for title in ["Director of Engineering", "VP, Software Engineering", "Head of AI Platform"]:
            self.assertEqual(fw.classify(title), "leadership", title)

    def test_distinguished_titles(self):
        self.assertEqual(fw.classify("Distinguished Engineer"), "distinguished")

    def test_principal_strategy_titles(self):
        self.assertEqual(fw.classify("Principal Architect, AI Platform"), "principal-strategy")

    def test_excluded_titles(self):
        for title in [
            "Director of Marketing",
            "Forward Deployed Engineer",
            "Senior Software Engineer",
            "Director of Sales Engineering",
            "Software Engineering Intern",
        ]:
            self.assertIsNone(fw.classify(title), title)


class LocationTests(unittest.TestCase):
    def test_no_local_filter_keeps_remote_and_us_wide(self):
        self.assertEqual(fw.locok({"location": "Remote - US"}), "remote")
        self.assertEqual(fw.locok({"location": "United States"}), "us?")
        self.assertEqual(fw.locok({"location": "Austin, TX"}), "")

    def test_local_patterns_match_target_metro(self):
        local = fw.compile_locations(["austin", ", TX"])
        self.assertEqual(fw.locok({"location": "Austin, TX"}, local), "local")
        self.assertEqual(fw.locok({"location": "Round Rock, TX"}, local), "local")

    def test_non_us_remote_dropped(self):
        self.assertEqual(fw.locok({"location": "Remote - Germany"}), "")

    def test_blank_patterns_ignored(self):
        self.assertIsNone(fw.compile_locations(["", "  "]))
        self.assertIsNone(fw.compile_locations(None))


ROWS = [
    {"src": "greenhouse", "company": "examplecorp", "id": "1", "title": "Director of Engineering",
     "location": "Austin, TX", "url": "https://example.com/jobs/1", "posted": "2026-12-20"},
    {"src": "greenhouse", "company": "examplecorp", "id": "2", "title": "Head of Platform",
     "location": "Remote - US", "url": "https://example.com/jobs/2", "posted": "2026-12-19"},
    {"src": "builtin", "company": "ExampleCorp", "id": "b1", "title": "Head of Platform",
     "location": "Remote, USA", "url": "https://example.com/b/1", "posted": "2 Days Ago"},
    {"src": "lever", "company": "examplecorp", "id": "3", "title": "Director of Marketing",
     "location": "Remote - US", "url": "https://example.com/jobs/3", "posted": "2026-12-19"},
    {"src": "ashby", "company": "examplecorp", "id": "4", "title": "VP Engineering",
     "location": "Berlin, Germany", "url": "https://example.com/jobs/4", "posted": "2026-12-19"},
    {"src": "ashby", "company": "examplecorp", "id": "5", "title": "Distinguished Engineer",
     "location": "United States", "url": "https://example.com/jobs/5", "posted": "2026-12-18"},
]


class PipelineTests(unittest.TestCase):
    def run_filter(self, *extra):
        d = Path(self.tmp.name)
        (d / "all.json").write_text(json.dumps(ROWS))
        fw.main(["--dir", str(d), *extra])
        return json.loads((d / "cand.json").read_text())

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)

    def test_default_keeps_remote_and_us_only(self):
        out = self.run_filter()
        ids = [x["id"] for x in out]
        self.assertEqual(sorted(ids), ["2", "5"])
        self.assertEqual(out[0]["tier"], "leadership")

    def test_location_adds_local_matches(self):
        out = self.run_filter("--location", "austin")
        self.assertEqual(sorted(x["id"] for x in out), ["1", "2", "5"])
        self.assertEqual({x["id"]: x["loctype"] for x in out}["1"], "local")

    def test_seen_file_is_read_only_and_skips_known(self):
        seen = Path(self.tmp.name) / "seen.csv"
        seen.write_text("id,link\n,https://example.com/jobs/5?utm=x\n")
        before = seen.read_bytes()
        out = self.run_filter("--seen", str(seen))
        self.assertEqual([x["id"] for x in out], ["2"])
        self.assertEqual(seen.read_bytes(), before)

    def test_include_seen_marks_instead_of_dropping(self):
        seen = Path(self.tmp.name) / "seen.csv"
        seen.write_text("id,link\n5,\n")
        out = self.run_filter("--seen", str(seen), "--include-seen")
        marked = {x["id"]: x["seen"] for x in out}
        self.assertEqual(marked, {"2": False, "5": True})

    def test_missing_seen_file_warns_but_continues(self):
        out = self.run_filter("--seen", str(Path(self.tmp.name) / "missing.csv"))
        self.assertEqual(len(out), 2)


class ConfigTests(unittest.TestCase):
    def test_boards_config_has_expected_sources(self):
        boards = json.loads((JW / "boards.json").read_text())
        for key in ["greenhouse", "ashby", "lever", "workday", "workday_queries", "smartrecruiters",
                    "eightfold", "eightfold_queries", "workable", "oracle", "builtin", "amazon_locations", "aliases"]:
            self.assertIn(key, boards)
        self.assertTrue(boards["amazon_locations"])

    def test_collector_help_exits_cleanly(self):
        with self.assertRaises(SystemExit) as cm:
            import contextlib
            import io
            with contextlib.redirect_stdout(io.StringIO()):
                cw.argparse.ArgumentParser.parse_args  # attribute exists
                import sys
                old = sys.argv
                sys.argv = ["collect_watch.py", "--help"]
                try:
                    cw.main()
                finally:
                    sys.argv = old
        self.assertEqual(cm.exception.code, 0)


if __name__ == "__main__":
    unittest.main()
