"""Unit tests for the job-hit schemas and scripts/watch_queue.py. All tests run offline in a temporary directory."""
import csv
import importlib.util
import io
import json
import sys
import tempfile
import unittest
from contextlib import redirect_stdout, redirect_stderr
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("watch_queue", ROOT / "scripts" / "watch_queue.py")
watch_queue = importlib.util.module_from_spec(spec)
sys.modules["watch_queue"] = watch_queue
spec.loader.exec_module(watch_queue)
CORE_FIELDS = (
    "job_id", "title", "level", "role_type", "company", "company_summary", "location",
    "location_type", "url", "ats_platform", "posted_date", "age_days", "pay_min", "pay_max",
    "bonus_notes", "fit_verdict", "status",
)
TODAY = "2026-12-28"
def hit(job_id, posted_date="2026-12-26", status="pending", **extra):
    record = {"job_id": job_id, "title": "Operations Manager", "company": "Example Health",
              "url": "https://example.com/jobs/" + job_id, "location_type": "remote",
              "role_type": "people_management", "posted_date": posted_date, "pay_min": None, "status": status}
    record.update(extra)
    return record
def load_schema(name):
    return json.loads((ROOT / "schemas" / name).read_text(encoding="utf-8"))
class SchemaTests(unittest.TestCase):
    def test_parent_schema_defines_core_fields_and_enums(self):
        parent = load_schema("job-hit.parent.schema.json")
        props = parent["properties"]
        self.assertEqual(parent["$schema"], "https://json-schema.org/draft/2020-12/schema")
        self.assertEqual((len(CORE_FIELDS), set(props) - {"warm_contact"}, tuple(watch_queue.CORE_FIELDS)), (17, set(CORE_FIELDS), CORE_FIELDS))
        self.assertEqual(props["role_type"]["enum"], ["ic", "people_management", "influence_leadership", "executive", "hybrid"])
        self.assertEqual(props["location_type"]["enum"], ["remote", "hybrid", "onsite"])
        self.assertEqual(props["status"]["enum"], ["pending", "applied", "passed", "expired"])
        self.assertEqual((props["url"]["format"], props["posted_date"]["format"]), ("uri", "date"))
        self.assertEqual((props["age_days"]["type"], props["age_days"]["minimum"]), ("integer", 0))
        self.assertEqual([props[f]["type"] for f in ("pay_min", "pay_max", "bonus_notes")],
                         [["number", "null"], ["number", "null"], ["string", "null"]])
        self.assertTrue(parent["additionalProperties"])
        self.assertLessEqual(set(parent["required"]), set(CORE_FIELDS))
        self.assertEqual(props["warm_contact"]["type"], ["string", "null"])
        self.assertNotIn("warm_contact", parent["required"])
    def test_child_schema_inherits_parent(self):
        child = load_schema("job-hit.child.example.schema.json")
        self.assertEqual(child["$schema"], "https://json-schema.org/draft/2020-12/schema")
        self.assertIn({"$ref": "./job-hit.parent.schema.json"}, child["allOf"])
        for field in ("shift_type", "license_required", "equity_type"):
            self.assertIn("Optional", child["properties"][field]["description"])
        self.assertFalse(set(child["properties"]) & set(CORE_FIELDS))
class QueueUpdateTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.dir = Path(self.tmp.name)
        self.queue, self.archive = self.dir / "watch-queue.json", self.dir / "archive"
    def tearDown(self):
        self.tmp.cleanup()
    def run_with(self, records=None, *extra):
        args = ["--queue", str(self.queue), "--archive-dir", str(self.archive), "--today", TODAY]
        if records is not None:
            source = self.dir / "incoming.json"
            source.write_text(records if isinstance(records, str) else json.dumps(records), encoding="utf-8")
            args += ["--input", str(source)]
        out, err = io.StringIO(), io.StringIO()
        with redirect_stdout(out), redirect_stderr(err):
            code = watch_queue.main(args + list(extra))
        return code, out.getvalue(), err.getvalue()
    def queue_records(self):
        return json.loads(self.queue.read_text(encoding="utf-8"))
    def queue_ids(self):
        return [record["job_id"] for record in self.queue_records()]
    def archive_lines(self, month):
        path = self.archive / (month + ".jsonl")
        return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()] if path.exists() else []
    def test_upserts_pending_records_by_job_id(self):
        self.assertEqual(self.run_with([hit("a1"), hit("a2")])[0], 0)
        self.assertEqual(self.run_with([hit("a1", fit_verdict="good"), hit("a3")])[0], 0)
        records = self.queue_records()
        self.assertEqual([r["job_id"] for r in records], ["a1", "a2", "a3"])
        self.assertEqual((records[0]["fit_verdict"], records[0]["age_days"]), ("good", 2))
        self.assertFalse(self.archive.exists())
    def test_rolls_applied_passed_and_expired_records_to_monthly_archive(self):
        code, _, err = self.run_with([
            hit("live"), hit("done", status="applied"), hit("skip", status="passed"),
            hit("old", posted_date="2026-12-10"), hit("edge", posted_date="2026-12-14"),
            hit("nov", posted_date="2026-11-20", status="applied"),
        ])
        self.assertEqual(code, 0, err)
        self.assertEqual(self.queue_ids(), ["live", "edge"])
        december = {r["job_id"]: r for r in self.archive_lines("2026-12")}
        self.assertEqual(set(december), {"done", "skip", "old"})
        self.assertEqual((december["old"]["status"], december["old"]["age_days"]), ("expired", 18))
        self.assertEqual([r["job_id"] for r in self.archive_lines("2026-11")], ["nov"])
        self.run_with([hit("stale", posted_date="2026-12-01")])
        self.assertEqual(self.run_with()[0], 0)
        self.assertEqual(self.queue_ids(), ["live", "edge"])
    def test_archive_is_append_only_and_skips_duplicate_job_ids(self):
        self.archive.mkdir()
        existing = self.archive / "2026-12.jsonl"
        original = json.dumps(hit("done", status="applied"), sort_keys=True) + "\n"
        existing.write_text(original, encoding="utf-8")
        self.run_with([hit("done", status="applied"), hit("skip", status="passed")])
        after_first = existing.read_text(encoding="utf-8")
        self.assertTrue(after_first.startswith(original))
        self.assertEqual([r["job_id"] for r in self.archive_lines("2026-12")], ["done", "skip"])
        self.run_with([hit("done", status="applied"), hit("skip", status="passed")])
        self.assertEqual(existing.read_text(encoding="utf-8"), after_first)
    def test_csv_export_is_off_by_default_and_writes_snapshot_when_requested(self):
        self.assertEqual(self.run_with([hit("a1", shift_type="night"), hit("a2", status="passed")])[0], 0)
        self.assertEqual(list(self.dir.rglob("*.csv")), [])
        target = self.dir / "snapshot.csv"
        self.assertEqual(self.run_with(None, "--export-csv", str(target))[0], 0)
        with open(target, encoding="utf-8", newline="") as handle:
            rows = list(csv.reader(handle))
        self.assertEqual(rows[0][:17], list(CORE_FIELDS))
        self.assertEqual((len(rows), rows[1][0], rows[1][rows[0].index("shift_type")]), (2, "a1", "night"))
        self.assertEqual(rows[1][CORE_FIELDS.index("pay_min")], "")
        self.assertEqual(self.queue_ids(), ["a1"])
    def test_rejects_invalid_records(self):
        missing_url = hit("nourl")
        del missing_url["url"]
        cases = [(hit("bad", status="maybe"), "invalid status"), (hit("bad", role_type="contractor"), "invalid role_type"),
                 (hit("bad", location_type="office"), "invalid location_type"), (missing_url, "missing required field url"),
                 (hit("negage", age_days=-1), "age_days")]
        for record, message in cases:
            with self.subTest(message=message):
                code, _, err = self.run_with([record])
                self.assertEqual(code, 2)
                self.assertIn(message, err)
                self.assertFalse(self.queue.exists())
    def test_optional_warm_contact_accepts_string_or_null_and_rejects_other_types(self):
        code, _, err = self.run_with([hit("w1", warm_contact="Example Recruiter, Talent Partner"), hit("w2", warm_contact=None)])
        self.assertEqual(code, 0, err)
        self.assertEqual([r.get("warm_contact") for r in self.queue_records()], ["Example Recruiter, Talent Partner", None])
        code, _, err = self.run_with([hit("w3", warm_contact=42)])
        self.assertEqual((code, "warm_contact must be a string" in err), (2, True))
class RepositoryFileTests(unittest.TestCase):
    def test_gitignore_excludes_runtime_queue_and_archives(self):
        lines = (ROOT / ".gitignore").read_text(encoding="utf-8").splitlines()
        self.assertIn("watch-queue.json", lines)
        self.assertIn("archive/*.jsonl", lines)
