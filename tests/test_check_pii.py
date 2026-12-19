"""Unit tests for scripts/check_pii.py.

Sample PII values are assembled from pieces at runtime so this file does not
itself contain anything the scanner would flag.
"""
import importlib.util
import io
import sys
import tempfile
import unittest
from contextlib import redirect_stdout, redirect_stderr
from pathlib import Path

SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "check_pii.py"
spec = importlib.util.spec_from_file_location("check_pii", SCRIPT)
check_pii = importlib.util.module_from_spec(spec)
sys.modules["check_pii"] = check_pii
spec.loader.exec_module(check_pii)


def rules_hit(text, deny=()):
    deny_pats = check_pii._denylist_patterns(list(deny))
    return {f.rule for f in check_pii.scan_text(text, "sample", deny_pats)}


class PatternTests(unittest.TestCase):
    def test_real_email_flagged(self):
        email = "jane.doe" + "@" + "gmail" + ".com"
        self.assertIn("email", rules_hit("Contact " + email))

    def test_example_email_allowed(self):
        email = "jane.doe" + "@" + "example" + ".com"
        sub = "recruiter" + "@" + "careers.example" + ".org"
        self.assertEqual(rules_hit(email + " " + sub), set())

    def test_phone_formats_flagged(self):
        for phone in ["(" + "555" + ") " + "123" + "-" + "4567",
                      "555" + "." + "123" + "." + "4567",
                      "+1 " + "555" + "-" + "123" + "-" + "4567",
                      "555" + "123" + "4567"]:
            with self.subTest(phone=phone):
                self.assertTrue({"us_phone", "us_phone_plain"} & rules_hit("Call " + phone))

    def test_salary_ranges_not_phones(self):
        self.assertEqual(rules_hit("Base $190,000 to $296,900; range 250000-300000"), set())

    def test_street_address_flagged(self):
        addr = "742" + " Example " + "Street"
        self.assertIn("street_address", rules_hit("Lives at " + addr))

    def test_ssn_flagged(self):
        ssn = "123" + "-" + "45" + "-" + "6789"
        self.assertIn("ssn", rules_hit("SSN " + ssn))

    def test_dob_flagged(self):
        dob = "DOB" + ": " + "01/02/1990"
        self.assertIn("date_of_birth", rules_hit(dob))

    def test_google_ids_flagged(self):
        gid = "1" + "AbCdEfGhIjKlMnOpQrStUvWxYz" + "012345"
        url = "https://" + "docs.google.com/spreadsheets/d/" + gid + "/edit"
        self.assertIn("google_file_id_url", rules_hit(url))
        self.assertIn("google_file_id_bare", rules_hit("sheet " + gid))

    def test_placeholder_sheet_id_allowed(self):
        self.assertEqual(rules_hit("tracker: <YOUR_TRACKER_SHEET_ID>"), set())

    def test_uuid_flagged(self):
        uid = "-".join(["a1b2c3d4", "e5f6", "4a7b", "8c9d", "0e1f2a3b4c5d"])
        self.assertIn("uuid", rules_hit("agent " + uid))

    def test_tokens_flagged(self):
        gh = "gh" + "p_" + "A" * 36
        aws = "AK" + "IA" + "ABCDEFGHIJKLMNOP"
        self.assertIn("github_token", rules_hit(gh))
        self.assertIn("aws_access_key", rules_hit(aws))
        pk = "-----BEGIN " + "PRIVATE KEY-----"
        self.assertIn("private_key", rules_hit(pk))

    def test_assigned_secret_flagged_but_placeholder_ok(self):
        bad = "pass" + "word = " + "hunter2secret"
        self.assertIn("assigned_secret", rules_hit(bad))
        self.assertNotIn("assigned_secret", rules_hit("password: <VAULT_GENERATED_PASSWORD>"))

    def test_home_paths_flagged(self):
        for p in ["/" + "home" + "/someuser/project", "/" + "Users" + "/someuser/project",
                  "/" + "cursor" + "/" + "stores" + "/abc"]:
            with self.subTest(p=p):
                self.assertTrue({"home_path", "internal_store_path"} & rules_hit(p))

    def test_denylist_word_boundary_and_case(self):
        self.assertIn("denylist", rules_hit("Worked at Acme Widgets.", ["acme widgets"]))
        self.assertNotIn("denylist", rules_hit("The token QZXO is unrelated.", ["case:QZX"]))
        self.assertIn("denylist", rules_hit("Used QZX here", ["case:QZX"]))

    def test_scanner_source_is_clean(self):
        findings, _ = check_pii.scan_path(SCRIPT, [])
        self.assertEqual(findings, [])


class CliTests(unittest.TestCase):
    def run_cli(self, *args):
        out, err = io.StringIO(), io.StringIO()
        with redirect_stdout(out), redirect_stderr(err):
            code = check_pii.main(list(args))
        return code, out.getvalue() + err.getvalue()

    def test_clean_directory_passes(self):
        with tempfile.TemporaryDirectory() as d:
            Path(d, "README.md").write_text("Email me at you" + "@" + "example.com\n")
            code, out = self.run_cli(d)
            self.assertEqual(code, 0, out)
            self.assertIn("PASS", out)

    def test_dirty_directory_fails(self):
        with tempfile.TemporaryDirectory() as d:
            Path(d, "notes.md").write_text("Reach " + "bob" + "@" + "mail" + ".net\n")
            code, out = self.run_cli(d)
            self.assertEqual(code, 1)
            self.assertIn("[email]", out)

    def test_denylist_file_fails(self):
        with tempfile.TemporaryDirectory() as d:
            Path(d, "a.md").write_text("Former employer: Globex Corp\n")
            deny = Path(d, "deny.txt")
            deny.write_text("# comment\nGlobex Corp\n")
            code, out = self.run_cli(d, "--denylist", str(deny))
            self.assertEqual(code, 1)
            self.assertIn("[denylist]", out)

    def test_missing_path_is_error(self):
        code, _ = self.run_cli("/nonexistent/path/for/test")
        self.assertEqual(code, 2)

    def test_json_output(self):
        with tempfile.TemporaryDirectory() as d:
            Path(d, "x.md").write_text("clean text\n")
            code, out = self.run_cli(d, "--json")
            self.assertEqual(code, 0)
            self.assertIn('"findings": []', out)


if __name__ == "__main__":
    unittest.main()
