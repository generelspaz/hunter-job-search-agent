"""Unit tests for tracker Stage tracking, pipeline summaries, migration proposals, and context version verification."""
import importlib.util
import io
import json
import sys
import tempfile
import unittest
from contextlib import redirect_stdout, redirect_stderr
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("pipeline_state", ROOT / "scripts" / "pipeline_state.py")
pipeline_state = importlib.util.module_from_spec(spec)
sys.modules["pipeline_state"] = pipeline_state
spec.loader.exec_module(pipeline_state)
STAGES = [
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
]
def run(*args):
    out, err = io.StringIO(), io.StringIO()
    with redirect_stdout(out), redirect_stderr(err):
        code = pipeline_state.main(list(args))
    return code, out.getvalue(), err.getvalue()
def read(relative):
    return (ROOT / relative).read_text(encoding="utf-8")
def load(relative):
    return json.loads(read(relative))
def row(company="Acme Corp", role="Director of Operations", status="Idle", stage="Applied", **extra):
    record = {"Company": company, "Role": role, "Status": status, "Stage": stage}
    record.update(extra)
    return record
class TrackerSchemaTests(unittest.TestCase):
    def test_schema_defines_status_and_stage_separately(self):
        schema = load("schemas/application-tracker.schema.json")
        self.assertEqual(schema["$schema"], "https://json-schema.org/draft/2020-12/schema")
        self.assertEqual(schema["properties"]["status"]["enum"], ["Idle", "Active"])
        self.assertEqual(schema["properties"]["stage"]["enum"], STAGES)
        self.assertEqual(list(pipeline_state.STAGES), STAGES)
        for field in ("status", "stage"):
            self.assertIn(field, schema["required"])
    def test_hr_screen_is_distinct_from_interviews(self):
        stages = load("schemas/application-tracker.schema.json")["properties"]["stage"]["enum"]
        self.assertIn("HR / Recruiter Screen", stages)
        self.assertIn("Hiring Manager Interview", stages)
        self.assertIn("Technical Interview", stages)
        self.assertNotEqual(stages.index("HR / Recruiter Screen"), stages.index("Hiring Manager Interview"))
    def test_rejections_are_split_by_progress(self):
        stages = load("schemas/application-tracker.schema.json")["properties"]["stage"]["enum"]
        for stage in ("Rejected after HR Screen", "Rejected after Interview", "Rejected (no interview)"):
            self.assertIn(stage, stages)
    def test_template_rows_match_schema_and_columns(self):
        template = load("schemas/application-tracker.template.json")
        self.assertIn("Stage", template["columns"])
        self.assertIn("Status", template["columns"])
        self.assertEqual(template["columns"].index("Stage"), template["columns"].index("Status") + 1)
        rows = [pipeline_state.normalize_row(r) for r in template["example_rows"]]
        self.assertEqual(pipeline_state.validate_rows(rows), [])
        self.assertGreaterEqual(len({r["stage"] for r in rows}), 5)
    def test_migration_note_lists_every_stage(self):
        note = read("schemas/tracker-stage-migration.md")
        for stage in STAGES:
            self.assertIn("`" + stage + "`", note)
        self.assertIn("confirm", note.lower())
class TrackerValidationTests(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.dir = Path(self._tmp.name)
    def tearDown(self):
        self._tmp.cleanup()
    def write(self, name, data):
        path = self.dir / name
        path.write_text(data if isinstance(data, str) else json.dumps(data), encoding="utf-8")
        return str(path)
    def test_valid_rows_pass(self):
        path = self.write("t.json", [row(), row(status="Active", stage="HR / Recruiter Screen")])
        code, out, _ = run("validate", path)
        self.assertEqual(code, 0, out)
        self.assertIn("2 tracker rows valid", out)
    def test_csv_with_sheet_headers_is_accepted(self):
        csv_text = "Company,Role,Status,Stage,Stage Date\nAcme Corp,Director of Operations,Active,Technical Interview,2026-12-16\n"
        code, out, _ = run("validate", self.write("t.csv", csv_text))
        self.assertEqual(code, 0, out)
    def test_rows_wrapper_is_accepted(self):
        code, _, _ = run("validate", self.write("t.json", {"rows": [row()]}))
        self.assertEqual(code, 0)
    def test_missing_stage_fails(self):
        bad = row()
        del bad["Stage"]
        code, out, _ = run("validate", self.write("t.json", [bad]))
        self.assertEqual(code, 1)
        self.assertIn("missing stage", out)
    def test_unknown_stage_fails(self):
        code, out, _ = run("validate", self.write("t.json", [row(stage="Screen scheduled")]))
        self.assertEqual(code, 1)
        self.assertIn("invalid stage", out)
    def test_legacy_rejected_status_fails(self):
        code, out, _ = run("validate", self.write("t.json", [row(status="Rejected", stage="Rejected (no interview)")]))
        self.assertEqual(code, 1)
        self.assertIn("status must be Idle or Active", out)
    def test_interview_stage_with_idle_status_fails(self):
        code, out, _ = run("validate", self.write("t.json", [row(status="Idle", stage="Hiring Manager Interview")]))
        self.assertEqual(code, 1)
        self.assertIn("should be Active", out)
    def test_bad_date_fails(self):
        code, out, _ = run("validate", self.write("t.json", [row(**{"Stage Date": "Dec 16"})]))
        self.assertEqual(code, 1)
        self.assertIn("stage_date", out)
    def test_missing_file_exits_two(self):
        code, _, err = run("validate", str(self.dir / "missing.json"))
        self.assertEqual(code, 2)
        self.assertIn("cannot read tracker", err)
class SummaryTests(unittest.TestCase):
    def test_each_stage_is_counted_separately(self):
        rows = [pipeline_state.normalize_row(r) for r in [
            row(),
            row(status="Active", stage="HR / Recruiter Screen"),
            row(status="Active", stage="HR / Recruiter Screen"),
            row(status="Active", stage="Hiring Manager Interview"),
            row(status="Active", stage="Technical Interview"),
            row(status="Active", stage="Rejected after HR Screen"),
            row(status="Active", stage="Rejected after Interview"),
            row(status="Idle", stage="Rejected (no interview)"),
        ]]
        summary = pipeline_state.summarize(rows)
        self.assertEqual(summary["by_stage"]["HR / Recruiter Screen"], 2)
        self.assertEqual(summary["by_stage"]["Hiring Manager Interview"], 1)
        self.assertEqual(summary["by_stage"]["Technical Interview"], 1)
        self.assertEqual(summary["by_stage"]["Rejected after HR Screen"], 1)
        self.assertEqual(summary["by_stage"]["Rejected after Interview"], 1)
        self.assertEqual(summary["by_stage"]["Rejected (no interview)"], 1)
        self.assertEqual(summary["by_stage"]["Final Loop"], 0)
        self.assertEqual(summary["by_status"], {"Idle": 2, "Active": 6})
        self.assertEqual((summary["open"], summary["closed"]), (5, 3))
        text = pipeline_state.format_summary(summary)
        for stage in STAGES:
            self.assertIn(stage + ": ", text)
    def test_summary_command_json(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "t.json"
            path.write_text(json.dumps(load("schemas/application-tracker.template.json")["example_rows"]), encoding="utf-8")
            code, out, _ = run("summary", str(path), "--json")
        self.assertEqual(code, 0, out)
        self.assertEqual(json.loads(out)["total"], 6)
class MigrationTests(unittest.TestCase):
    def migrate(self, rows):
        migrated, review = pipeline_state.migrate_rows([pipeline_state.normalize_row(r) for r in rows])
        return migrated, review
    def test_legacy_values_map_to_stage_and_status(self):
        migrated, review = self.migrate([
            {"Company": "Acme Corp", "Role": "A", "Status": "Idle"},
            {"Company": "Acme Corp", "Role": "B", "Status": "Screen scheduled"},
            {"Company": "Acme Corp", "Role": "C", "Status": "Rejected", "Notes": "after recruiter screen"},
            {"Company": "Acme Corp", "Role": "D", "Status": "Rejected", "Notes": "after technical interview"},
            {"Company": "Acme Corp", "Role": "E", "Status": "Rejected"},
            {"Company": "Acme Corp", "Role": "F", "Status": "Active", "Notes": "hiring manager interview"},
        ])
        self.assertEqual([r["stage"] for r in migrated], [
            "Applied", "HR / Recruiter Screen", "Rejected after HR Screen", "Rejected after Interview",
            "Rejected (no interview)", "Hiring Manager Interview"])
        self.assertEqual([r["status"] for r in migrated], ["Idle", "Active", "Active", "Active", "Idle", "Active"])
        self.assertTrue(review)
        self.assertEqual(pipeline_state.validate_rows(migrated), [])
    def test_existing_valid_stage_is_kept(self):
        migrated, review = self.migrate([row(status="Active", stage="Final Loop")])
        self.assertEqual(migrated[0]["stage"], "Final Loop")
        self.assertEqual(review, [])
    def test_migrate_command_writes_output_without_touching_input(self):
        with tempfile.TemporaryDirectory() as tmp:
            src = Path(tmp) / "old.json"
            dst = Path(tmp) / "new.json"
            src.write_text(json.dumps([{"Company": "Acme Corp", "Role": "A", "Status": "Idle"}]), encoding="utf-8")
            before = src.read_text()
            code, out, _ = run("migrate", str(src), "--output", str(dst))
            self.assertEqual(code, 0, out)
            self.assertEqual(src.read_text(), before)
            self.assertEqual(json.loads(dst.read_text())[0]["stage"], "Applied")
class ContextVersionTests(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.dir = Path(self._tmp.name)
        self.state = self.dir / "state.json"
        self.version = self.dir / "VERSION"
        self.version.write_text("1.2.0\n", encoding="utf-8")
        self.tracker = self.dir / "t.json"
        self.tracker.write_text(json.dumps(load("schemas/application-tracker.template.json")["example_rows"]), encoding="utf-8")
    def tearDown(self):
        self._tmp.cleanup()
    def set_state(self, **fields):
        state = {"context_version": 1, "verified_context_version": None, "verified_framework_version": None, "last_verified": None}
        state.update(fields)
        self.state.write_text(json.dumps(state), encoding="utf-8")
    def check(self, *extra):
        return run("context-check", "--state", str(self.state), "--tracker", str(self.tracker),
                   "--framework-version-file", str(self.version), *extra)
    def verified(self):
        self.set_state(verified_context_version=1, verified_framework_version="1.2.0", last_verified="2026-12-29")
    def test_example_state_and_schema(self):
        example = load("agent/context-state.example.json")
        schema = load("schemas/context-state.schema.json")
        for field in ("context_version", "verified_context_version", "verified_framework_version", "last_verified"):
            self.assertIn(field, example)
            self.assertIn(field, schema["properties"])
        pipeline_state.validate_state(example)
    def test_never_verified_requires_verification_and_lists_companies(self):
        self.set_state()
        code, out, _ = self.check()
        self.assertEqual(code, 10)
        self.assertIn("Context verification required", out)
        self.assertIn("Acme Corp | Director of Operations | Stage: Applied | Status: Idle", out)
        self.assertIn("Example Health | Program Manager | Stage: HR / Recruiter Screen | Status: Active", out)
        self.assertIn("Closed rows to confirm", out)
        self.assertIn("confirm or correct", out)
    def test_verified_context_exits_zero(self):
        self.verified()
        code, out, _ = self.check()
        self.assertEqual(code, 0, out)
        self.assertIn("Context verified on 2026-12-29", out)
    def test_context_bump_requires_verification_until_marked(self):
        self.verified()
        code, _, _ = run("bump-context", "--state", str(self.state))
        self.assertEqual(code, 0)
        self.assertEqual(json.loads(self.state.read_text())["context_version"], 2)
        code, out, _ = self.check()
        self.assertEqual(code, 10)
        self.assertIn("context_version changed from 1 to 2", out)
        code, _, _ = run("mark-verified", "--state", str(self.state), "--date", "2026-12-30",
                         "--framework-version-file", str(self.version))
        self.assertEqual(code, 0)
        state = json.loads(self.state.read_text())
        self.assertEqual((state["verified_context_version"], state["last_verified"]), (2, "2026-12-30"))
        self.assertEqual(self.check()[0], 0)
    def test_framework_upgrade_requires_verification(self):
        self.verified()
        self.version.write_text("1.3.0\n", encoding="utf-8")
        code, out, _ = self.check()
        self.assertEqual(code, 10)
        self.assertIn("framework version changed from 1.2.0 to 1.3.0", out)
    def test_changed_flag_requires_verification(self):
        self.verified()
        code, out, _ = self.check("--changed")
        self.assertEqual(code, 10)
        self.assertIn("were updated", out)
    def test_json_output(self):
        self.set_state()
        code, out, _ = self.check("--json")
        self.assertEqual(code, 10)
        self.assertTrue(json.loads(out)["verification_required"])
    def test_invalid_state_exits_two(self):
        self.set_state(context_version=0)
        code, _, err = self.check()
        self.assertEqual(code, 2)
        self.assertIn("context_version", err)
    def test_mark_verified_rejects_bad_date(self):
        self.set_state()
        code, _, err = run("mark-verified", "--state", str(self.state), "--date", "today")
        self.assertEqual(code, 2)
        self.assertIn("--date", err)
class DocumentationTests(unittest.TestCase):
    def test_stage_tracking_documented_in_rules_routines_and_skills(self):
        for relative in (
            "README.md",
            "agent/operating-rules.md",
            "agent/memory-schema.md",
            "routines/weekly-retrospective.md",
            "routines/daily-job-watch.md",
            "skills/job-hunter-getting-started/SKILL.md",
            "skills/post-rejection-feedback/SKILL.md",
            "guardrails/approval-policy.yaml",
        ):
            with self.subTest(file=relative):
                text = read(relative)
                self.assertIn("HR / Recruiter Screen", text)
                self.assertIn("Rejected after Interview", text)
    def test_context_verification_wired_into_onboarding_and_upgrades(self):
        for relative in (
            "README.md",
            "UPGRADING.md",
            "agent/operating-rules.md",
            "agent/memory-schema.md",
            "skills/job-hunter-getting-started/SKILL.md",
            "routines/weekly-framework-update-check.md",
            "guardrails/approval-policy.yaml",
            "CHANGELOG.md",
        ):
            with self.subTest(file=relative):
                self.assertIn("context_version", read(relative))
        self.assertIn("verify current processes and pipeline states", read("UPGRADING.md"))
        self.assertIn("scripts/pipeline_state.py", read("UPGRADING.md"))
    def test_public_wording_rules(self):
        for relative in ("README.md", "CHANGELOG.md", "schemas/tracker-stage-migration.md", "scripts/pipeline_state.py"):
            text = read(relative)
            with self.subTest(file=relative):
                self.assertNotIn("HITL", text)
                self.assertNotIn("Master Resume", text)
                self.assertNotIn("\u2014", text)
                self.assertNotIn("\u2013", text)
if __name__ == "__main__":
    unittest.main()
