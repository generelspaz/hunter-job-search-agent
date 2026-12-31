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


NEW_SOURCES = ["google", "apple", "netflix", "meta", "icims", "successfactors", "phenom", "bamboohr", "rippling"]


def google_page(jobs):
    payload = json.dumps([jobs, None, len(jobs)])
    return "<html><script>AF_initDataCallback({key: 'ds:1', hash: '2', data:" + payload + ", sideChannel: {}});</script></html>"


def google_job(jid, title, locs, posted=None):
    j = [None] * 13
    j[0], j[1], j[7] = jid, title, "Google"
    j[3], j[4] = [None, "<p>Build &amp; lead</p>"], [None, "<ul><li>Teams</li></ul>"]
    j[9] = [[loc] for loc in locs]
    j[12] = [posted] if posted else None
    return j


def apple_page(results):
    inner = json.dumps({"loaderData": {"search": {"searchResults": results}}})
    return "<script>window.__staticRouterHydrationData = JSON.parse(" + json.dumps(inner) + ");</script>"


class FakeFetch:
    """Replaces paced_fetch with canned responses keyed by STAT key prefix. Records calls."""

    def __init__(self, responses):
        self.responses = responses
        self.calls = []

    def __call__(self, u, key, data=None, accept="text/html", retries=2, **kw):
        self.calls.append((u, key))
        for prefix, resp in self.responses.items():
            if key.startswith(prefix):
                return resp(u) if callable(resp) else resp
        return "404", ""


class MultiAtsConfigTests(unittest.TestCase):
    def setUp(self):
        self.boards = json.loads((JW / "boards.json").read_text())

    def test_new_keys_present_with_expected_shapes(self):
        b = self.boards
        for key in ["google", "apple", "netflix", "meta"]:
            self.assertIsInstance(b[key], dict, key)
            self.assertTrue(b[key]["queries"], key)
            self.assertTrue(all(isinstance(q, str) and q for q in b[key]["queries"]), key)
        self.assertEqual(b["google"].get("location", ""), "")
        self.assertEqual(b["icims"], [])
        for key in ["successfactors", "phenom"]:
            self.assertIsInstance(b[key], list, key)
            for entry in b[key]:
                self.assertTrue(entry["host"], entry)
                self.assertTrue(entry["company"], entry)
        for entry in b["phenom"]:
            self.assertRegex(entry["locale"], r"^[a-z]+/[a-z]+$")
        for key in ["bamboohr", "rippling", "successfactors_queries", "phenom_queries"]:
            self.assertIsInstance(b[key], list, key)
            self.assertTrue(b[key], key)

    def test_example_tenants(self):
        self.assertEqual([e["host"] for e in self.boards["successfactors"]],
                         ["careers.ey.com", "jobs.zf.com", "jobs.scania.com"])
        self.assertEqual([(e["host"], e["locale"]) for e in self.boards["phenom"]],
                         [("jobs.cvshealth.com", "us/en"), ("www.jobs-ups.com", "global/en")])

    def test_existing_amazon_default_unchanged(self):
        self.assertEqual(self.boards["amazon_locations"], ["United States"])


class EmployerSourceTests(unittest.TestCase):
    def test_new_sources_count_as_employer_boards(self):
        with tempfile.TemporaryDirectory() as d:
            rows = []
            for i, src in enumerate(NEW_SOURCES):
                rows.append({"src": src, "company": "examplecorp", "id": f"e{i}", "title": f"Director of Engineering {src.title()}",
                             "location": "Remote - US", "url": f"https://example.com/{src}/{i}", "posted": "2026-12-20"})
                rows.append({"src": "builtin", "company": "ExampleCorp", "id": f"b{i}", "title": f"Director of Engineering {src.title()}",
                             "location": "Remote - US", "url": f"https://example.com/builtin/{i}", "posted": "2026-12-20"})
            Path(d, "all.json").write_text(json.dumps(rows))
            import contextlib
            import io
            with contextlib.redirect_stdout(io.StringIO()):
                fw.main(["--dir", d])
            out = json.loads(Path(d, "cand.json").read_text())
        self.assertEqual(sorted(x["src"] for x in out), sorted(NEW_SOURCES))


class MultiAtsParserTests(unittest.TestCase):
    def setUp(self):
        self.saved = (cw.paced_fetch, list(cw.NOTES), dict(cw.STAT))
        cw.NOTES.clear()
        self.addCleanup(self.restore)

    def restore(self):
        cw.paced_fetch, notes, stat = self.saved
        cw.NOTES[:] = notes
        cw.STAT.clear()
        cw.STAT.update(stat)

    def use(self, responses):
        fake = FakeFetch(responses)
        cw.paced_fetch = fake
        return fake

    def test_helpers(self):
        self.assertEqual(cw.clean("<p>Head&nbsp;of  <b>Engineering</b></p>"), "Head of Engineering")
        self.assertEqual(cw.slugify("Director, Engineering (Platform)"), "director-engineering-platform")
        self.assertTrue(cw.looks_blocked("<title>Just a moment...</title>"))
        self.assertFalse(cw.looks_blocked("<html>jobs</html>"))
        self.assertIsNone(cw.as_json("not json"))
        self.assertEqual(cw.queries_for({"queries": ["a", "b"]}, ["d"], True), ["a"])
        self.assertEqual(cw.queries_for({}, ["d"], False), ["d"])
        self.assertEqual(cw.datetime_iso(946684800), "2000-01-01T00:00:00+00:00")
        self.assertEqual(cw.datetime_iso(1766275200000), "2025-12-21T00:00:00+00:00")
        self.assertIsNone(cw.datetime_iso("n/a"))

    def test_google_parses_embedded_results(self):
        page = google_page([google_job("111", "Director of Engineering", ["Austin, TX, USA", "Remote"], 1766275200000),
                            google_job("111", "Director of Engineering", ["Austin, TX, USA"]),
                            google_job("222", "Principal Engineer", ["Mountain View, CA, USA"])])
        fake = self.use({"google:": ("200", page)})
        out = cw.google_careers({"queries": ["director engineering"], "pages": 2}, smoke=True)
        self.assertEqual([x["id"] for x in out], ["111", "222"])
        self.assertEqual(out[0]["location"], "Austin, TX, USA | Remote")
        self.assertEqual(out[0]["posted"], "2025-12-21T00:00:00+00:00")
        self.assertIn("Build & lead", out[0]["desc"])
        self.assertEqual(out[0]["url"], "https://www.google.com/about/careers/applications/jobs/results/111-director-of-engineering")
        self.assertEqual(len(fake.calls), 1)

    def test_google_missing_data_block_records_note(self):
        self.use({"google:": ("200", "<html>layout changed</html>")})
        self.assertEqual(cw.google_careers({"queries": ["q"]}, smoke=True), [])
        self.assertTrue(any("results data block not found" in n for n in cw.NOTES))

    def test_apple_parses_hydration_data(self):
        page = apple_page([
            {"positionId": "200", "postingTitle": "Engineering Director ", "transformedPostingTitle": "engineering-director",
             "locations": [{"name": "Austin"}], "homeOffice": True, "postDateInGMT": "2026-12-20T10:00:00.000Z", "jobSummary": "Lead teams"},
        ])
        self.use({"apple:": ("200", page)})
        out = cw.apple_jobs({"queries": ["engineering director"]}, smoke=True)
        self.assertEqual(len(out), 1)
        self.assertEqual(out[0]["title"], "Engineering Director")
        self.assertEqual(out[0]["location"], "Austin [remote]")
        self.assertEqual(out[0]["url"], "https://jobs.apple.com/en-us/details/200/engineering-director")

    def test_netflix_parses_positions(self):
        body = json.dumps({"positions": [
            {"id": 7, "name": "Director, Engineering", "locations": ["USA - Remote"], "work_location_option": "remote",
             "t_create": 1766275200000, "canonicalPositionUrl": "https://explore.jobs.netflix.net/careers/job/7"},
        ]})
        self.use({"netflix:": ("200", body)})
        out = cw.netflix_jobs({"queries": ["director engineering"]}, smoke=True)
        self.assertEqual(out[0]["id"], "7")
        self.assertEqual(out[0]["location"], "USA - Remote [remote]")
        self.assertEqual(out[0]["posted"], "2025-12-21T00:00:00+00:00")

    def test_meta_without_session_token_records_fallback(self):
        self.use({"meta:": ("400", "bad request")})
        self.assertEqual(cw.meta_careers({"queries": ["director engineering"]}, smoke=True), [])
        self.assertTrue(any(n.startswith("meta careers") and "fallback" in n for n in cw.NOTES))

    def test_icims_connection_failure_falls_back(self):
        self.use({"icims:": ("000", "")})
        out = cw.icims({"company": "examplecorp", "host": "careers-examplecorp.icims.com"})
        self.assertEqual(out, [])
        self.assertTrue(any("connection/TLS failed" in n and "fallback" in n for n in cw.NOTES))

    def test_icims_parses_listing_rows(self):
        body = ('<div class="row iCIMS_JobsTable"><div class="iCIMS_JobListing">'
                '<a href="https://careers-examplecorp.icims.com/jobs/3210/director-engineering/job?in_iframe=1">'
                '<h2>Director of Engineering</h2></a>'
                '<span class="iCIMS_JobHeaderField">Job Locations</span> <span>US-TX-Austin</span>'
                '</div></div>')
        self.use({"icims:": ("200", body)})
        out = cw.icims("careers-examplecorp.icims.com", smoke=True)
        self.assertEqual([x["id"] for x in out], ["3210"])
        self.assertEqual(out[0]["title"], "Director of Engineering")
        self.assertEqual(out[0]["location"], "US-TX-Austin")

    def test_successfactors_table_layout(self):
        body = ('<table><tr class="data-row"><td><a href="/job/Austin-Director-Engineering/9001/" class="jobTitle-link">Director of Engineering</a></td>'
                '<td><span class="jobLocation">Austin, TX, US</span></td></tr></table>')
        self.use({"sf:": ("200", body)})
        out = cw.successfactors({"company": "examplecorp", "host": "jobs.examplecorp.com"}, ["director engineering"], smoke=True)
        self.assertEqual(len(out), 1)
        self.assertEqual(out[0]["id"], "9001")
        self.assertEqual(out[0]["location"], "Austin, TX, US")
        self.assertEqual(out[0]["url"], "https://jobs.examplecorp.com/job/Austin-Director-Engineering/9001/")

    def test_successfactors_tile_layout(self):
        body = ('<div class="row job job-row"><a class="jobTitle-link" href="/job/Stockholm-Head-of-Engineering/4242/">Head of Engineering</a>'
                '<div class="section-field location"><span>Location</span> Stockholm, SE</div>'
                '<span>Date Posted</span> <span>Dec 20, 2026</span></div>')
        self.use({"sf:": ("200", body)})
        out = cw.successfactors("jobs.examplecorp.com", ["head of engineering"], smoke=True)
        self.assertEqual(len(out), 1)
        self.assertEqual(out[0]["id"], "4242")
        self.assertEqual(out[0]["location"], "Stockholm, SE")
        self.assertEqual(out[0]["posted"], "Dec 20, 2026")

    def test_phenom_parses_refine_search(self):
        body = json.dumps({"refineSearch": {"data": {"jobs": [
            {"jobSeqNo": "R55", "title": "Director, Software Engineering", "cityStateCountry": "Austin, TX, United States",
             "isRemote": True, "postedDate": "2026-12-20T00:00:00.000+0000", "descriptionTeaser": "Lead"},
        ]}}})
        fake = self.use({"phenom:": ("200", body)})
        out = cw.phenom({"company": "examplecorp", "host": "jobs.examplecorp.com", "locale": "global/en"}, ["director"], smoke=True)
        self.assertEqual(out[0]["id"], "R55")
        self.assertEqual(out[0]["location"], "Austin, TX, United States [remote]")
        self.assertEqual(out[0]["url"], "https://jobs.examplecorp.com/global/en/job/R55")
        self.assertTrue(fake.calls[0][0].endswith("/widgets"))

    def test_bamboohr_parses_list(self):
        body = json.dumps({"result": [
            {"id": 12, "jobOpeningName": "Director of Engineering", "location": {"city": "Austin", "state": "TX"},
             "atsLocation": {"country": "United States"}, "isRemote": False},
        ]})
        self.use({"bamboohr:": ("200", body)})
        out = cw.bamboohr("examplecorp")
        self.assertEqual(out[0]["location"], "Austin, TX, United States")
        self.assertEqual(out[0]["url"], "https://examplecorp.bamboohr.com/careers/12")

    def test_rippling_merges_locations_per_job(self):
        body = json.dumps([
            {"uuid": "abc", "name": "Director of Engineering", "workLocation": {"label": "Austin, TX"}, "url": "https://ats.rippling.com/examplecorp/jobs/abc"},
            {"uuid": "abc", "name": "Director of Engineering", "workLocation": {"label": "Remote (US)"}},
            {"uuid": "def", "name": "Head of Platform", "workLocation": {"label": "Austin, TX"}},
        ])
        self.use({"rippling:": ("200", body)})
        out = cw.rippling("examplecorp")
        self.assertEqual(len(out), 2)
        self.assertEqual(out[0]["location"], "Austin, TX | Remote (US)")
        self.assertEqual(out[1]["url"], "https://ats.rippling.com/examplecorp/jobs/def")

    def test_collect_multi_ats_skips_missing_and_disabled_keys(self):
        fake = self.use({})
        self.assertEqual(cw.collect_multi_ats({}), [])
        self.assertEqual(cw.collect_multi_ats({"google": {"enabled": False}, "meta": False}), [])
        self.assertEqual(fake.calls, [])

    def test_collect_multi_ats_turns_errors_into_notes(self):
        def boom(u):
            raise ValueError("bad page")
        self.use({"google:": boom})
        import contextlib
        import io
        with contextlib.redirect_stdout(io.StringIO()):
            out = cw.collect_multi_ats({"google": {"queries": ["q"]}, "icims": []}, smoke=True)
        self.assertEqual(out, [])
        self.assertTrue(any("collector error ValueError" in n for n in cw.NOTES))


def posting(src, company, pid, title, url, location="Remote - US"):
    return {"src": src, "company": company, "id": pid, "title": title, "location": location,
            "url": url, "posted": "2026-12-29"}


class DuplicateCheckTests(unittest.TestCase):
    """Cross-source duplicate checks against the watch queue, archives, and application history."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.queue = self.root / "queue"
        (self.queue / "archive").mkdir(parents=True)

    def write_queue(self, jobs):
        (self.queue / "watch-queue.json").write_text(json.dumps({"schema_version": 1, "jobs": jobs}))

    def write_archive(self, jobs):
        (self.queue / "archive" / "2026-12.jsonl").write_text("".join(json.dumps(j) + "\n" for j in jobs))

    def run_filter(self, rows, *extra):
        run = self.root / "run"
        run.mkdir(exist_ok=True)
        (run / "all.json").write_text(json.dumps(rows))
        import contextlib
        import io
        with contextlib.redirect_stdout(io.StringIO()):
            fw.main(["--dir", str(run), *extra])
        return json.loads((run / "cand.json").read_text())

    def test_aggregator_repost_of_queued_employer_posting_is_filtered(self):
        self.write_queue([{"job_id": "greenhouse:acmecorp:101", "company": "Acme Corp",
                           "title": "Director of Engineering, Platform", "ats_platform": "greenhouse",
                           "url": "https://example.com/acme/jobs/101", "status": "pending"}])
        rows = [posting("builtin", "Acme Corp", "b-900", "Director of Engineering, Platform",
                        "https://example.com/builtin/job/900")]
        self.assertEqual(self.run_filter(rows, "--queue-dir", str(self.queue)), [])

    def test_employer_repost_of_aggregator_queue_record_is_filtered(self):
        self.write_queue([{"job_id": "builtin:acmecorp:b-900", "company": "Acme Corp",
                           "title": "Director of Engineering, Platform", "ats_platform": "builtin",
                           "url": "https://example.com/builtin/job/900", "status": "pending"}])
        rows = [posting("greenhouse", "Acme Corp", "202", "Director of Engineering, Platform",
                        "https://example.com/acme/jobs/202")]
        self.assertEqual(self.run_filter(rows, "--queue-dir", str(self.queue)), [])

    def test_distinct_requisitions_on_same_employer_board_are_kept(self):
        self.write_queue([{"job_id": "greenhouse:acmecorp:101", "company": "Acme Corp",
                           "title": "Director of Engineering, Platform", "ats_platform": "greenhouse",
                           "url": "https://example.com/acme/jobs/101", "status": "pending"}])
        rows = [posting("greenhouse", "Acme Corp", "102", "Director of Engineering, Platform",
                        "https://example.com/acme/jobs/102")]
        out = self.run_filter(rows, "--queue-dir", str(self.queue))
        self.assertEqual([x["id"] for x in out], ["102"])
        self.assertFalse(out[0]["seen"])

    def test_same_title_at_different_company_is_kept(self):
        self.write_queue([{"job_id": "greenhouse:acmecorp:101", "company": "Acme Corp",
                           "title": "Director of Engineering", "ats_platform": "greenhouse",
                           "url": "https://example.com/acme/jobs/101", "status": "pending"}])
        rows = [posting("builtin", "Globex", "b-1", "Director of Engineering", "https://example.com/builtin/job/1")]
        self.assertEqual([x["id"] for x in self.run_filter(rows, "--queue-dir", str(self.queue))], ["b-1"])

    def test_archived_queue_record_url_match_is_skipped(self):
        self.write_archive([{"job_id": "lever:globex:777", "company": "Globex", "title": "Head of Platform",
                             "ats_platform": "lever", "url": "https://example.com/globex/777", "status": "passed"}])
        rows = [posting("lever", "Globex", "777", "Head of Platform", "https://example.com/globex/777?src=feed"),
                posting("lever", "Globex", "778", "VP Engineering", "https://example.com/globex/778")]
        self.assertEqual([x["id"] for x in self.run_filter(rows, "--queue-dir", str(self.queue))], ["778"])

    def test_archived_requisition_id_match_is_skipped(self):
        self.write_archive([{"job_id": "workday:initech:R555", "company": "Initech", "title": "Director of Engineering",
                             "ats_platform": "workday", "url": "https://example.com/initech/old-link", "status": "applied"}])
        rows = [posting("workday", "Initech", "R555", "Director of Engineering (Remote)",
                        "https://example.com/initech/new-link")]
        self.assertEqual(self.run_filter(rows, "--queue-dir", str(self.queue)), [])

    def test_application_history_skips_repost_with_new_requisition_id(self):
        history = self.root / "application-history.csv"
        history.write_text("Company,Position,Status,Posting URL\n"
                           "Acme Corp,\"Director of Engineering, Platform\",Applied,https://example.com/acme/jobs/101\n")
        before = history.read_bytes()
        rows = [posting("greenhouse", "Acme Corp", "303", "Director of Engineering, Platform",
                        "https://example.com/acme/jobs/303"),
                posting("builtin", "Acme Corp", "b-5", "Head of Data Engineering", "https://example.com/builtin/job/5")]
        out = self.run_filter(rows, "--history", str(history))
        self.assertEqual([x["id"] for x in out], ["b-5"])
        self.assertEqual(history.read_bytes(), before)

    def test_application_history_accepts_role_column_and_url_match(self):
        history = self.root / "application-history.csv"
        history.write_text("Company,Role,Status,Posting URL\n"
                           "Globex,Head of Platform,Idle,https://example.com/globex/777\n")
        rows = [posting("builtin", "Globex Inc", "b-7", "Different Title Here", "https://example.com/globex/777")]
        self.assertEqual(self.run_filter(rows, "--history", str(history)), [])

    def test_include_seen_keeps_history_matches_and_marks_them(self):
        self.write_queue([{"job_id": "greenhouse:acmecorp:101", "company": "Acme Corp",
                           "title": "Director of Engineering, Platform", "ats_platform": "greenhouse",
                           "url": "https://example.com/acme/jobs/101", "status": "pending"}])
        rows = [posting("builtin", "Acme Corp", "b-900", "Director of Engineering, Platform",
                        "https://example.com/builtin/job/900"),
                posting("lever", "Globex", "778", "VP Engineering", "https://example.com/globex/778")]
        out = self.run_filter(rows, "--queue-dir", str(self.queue), "--include-seen")
        self.assertEqual({x["id"]: x["seen"] for x in out}, {"b-900": True, "778": False})

    def test_missing_queue_files_are_ignored(self):
        rows = [posting("lever", "Globex", "778", "VP Engineering", "https://example.com/globex/778")]
        out = self.run_filter(rows, "--queue-dir", str(self.root / "nowhere"),
                              "--history", str(self.root / "missing-history.csv"))
        self.assertEqual([x["id"] for x in out], ["778"])

    def test_queue_and_history_inputs_are_read_only(self):
        self.write_queue([{"job_id": "greenhouse:acmecorp:101", "company": "Acme Corp",
                           "title": "Director of Engineering", "ats_platform": "greenhouse",
                           "url": "https://example.com/acme/jobs/101", "status": "pending"}])
        self.write_archive([])
        before = {p: p.read_bytes() for p in self.queue.rglob("*") if p.is_file()}
        self.run_filter([posting("lever", "Globex", "778", "VP Engineering", "https://example.com/globex/778")],
                        "--queue-dir", str(self.queue))
        self.assertEqual({p: p.read_bytes() for p in self.queue.rglob("*") if p.is_file()}, before)
