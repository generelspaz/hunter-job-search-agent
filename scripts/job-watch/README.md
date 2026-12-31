# Job watch runner

Two standard-library Python 3 scripts that implement the discovery step of the [daily job watch routine](../../routines/daily-job-watch.md). The collector pulls postings from public employer job boards, and the filter narrows them to leadership and senior engineering candidates in the locations you choose. Both scripts are read-only against job sites, seen lists, and trackers. They never apply, submit, or send anything.

```mermaid
flowchart LR
    Boards[boards.json<br/>board lists, queries,<br/>aliases] --> Collect[collect_watch.py]
    ATS[Public job boards<br/>Greenhouse, Ashby, Lever, Workday,<br/>SmartRecruiters, Eightfold, Workable,<br/>Oracle, Amazon Jobs, Built In, Google,<br/>Apple, Netflix, Meta, iCIMS, SuccessFactors,<br/>Phenom, BambooHR, Rippling] --> Collect
    Collect --> All[(RUN_DIR/all.json<br/>RUN_DIR/stat.json<br/>RUN_DIR/collect_summary.json)]
    All --> Filter[filter_watch.py<br/>title tiers, location,<br/>date cutoff, dedupe]
    Seen[(Seen list, tracker CSV, watch queue<br/>and archives, application history<br/>optional, read-only)] -.-> Filter
    Loc[--location patterns<br/>optional] -.-> Filter
    Filter --> Cand[(RUN_DIR/cand.json)]
    Cand --> Review[Owner reviews candidates]
```

## Files

| File | Purpose |
| --- | --- |
| `boards.json` | Board slugs for each applicant tracking system, Workday, Eightfold, and big-tech search queries, Built In pages, Amazon Jobs location queries, career-site hosts for SuccessFactors, Phenom, and iCIMS, BambooHR and Rippling slugs, slug-to-company aliases for dedupe, and a record of Greenhouse boards that moved or were dropped. |
| `collect_watch.py` | Fetches Greenhouse, Ashby, Lever, Workday, Amazon Jobs, SmartRecruiters, Eightfold, Workable, Oracle Recruiting, Built In, Google Careers, Apple Jobs, Netflix, Meta Careers, iCIMS, SAP SuccessFactors, Phenom, BambooHR, and Rippling. Writes `all.json`, `stat.json`, and `collect_summary.json` to the output directory. |
| `filter_watch.py` | Reads `all.json`, keeps leadership, distinguished, and principal strategy or platform titles, applies the location and date filters, skips postings already in a seen list, the watch queue, its archives, or an application history snapshot, removes aggregator duplicates, and writes `cand.json`. |
| `application-history.example.csv` | Generic example of the application history snapshot passed with `--history`. |

## Run

```bash
RUN_DIR=runs/r$(date +%Y%m%d-%H%M)
mkdir -p "$RUN_DIR"
python3 scripts/job-watch/collect_watch.py --out "$RUN_DIR"          # add --smoke for a quick sample
python3 scripts/job-watch/filter_watch.py --dir "$RUN_DIR" --days 3   # writes cand.json, prints candidates
```

Useful options:

```bash
# Keep postings in a target metro as well as remote and US-wide postings
python3 scripts/job-watch/filter_watch.py --dir "$RUN_DIR" --location austin --location ", TX"

# Skip postings already recorded in a seen list or tracker export (opened read-only)
python3 scripts/job-watch/filter_watch.py --dir "$RUN_DIR" --seen seen-jobs.csv --seen tracker-export.csv

# Query Amazon Jobs for specific locations instead of the nationwide default
python3 scripts/job-watch/collect_watch.py --out "$RUN_DIR" --amazon-location "Austin, Texas, United States"
```

Without `--location`, the filter keeps remote postings that are US-based or not marked as non-US, plus postings whose location is only "United States" or similar. Add one `--location` pattern per city, state abbreviation, or region you want to include. Patterns are case-insensitive regular expressions matched against the posting's location text.

## Duplicate checks

By default the filter skips a posting only when its URL or `id` appears in a `--seen` CSV, and it removes aggregator rows (for example Built In) that repeat an employer-board row with the same title in the same run. Two optional inputs extend that check to postings recorded on earlier days:

```bash
# Also check the active watch queue and its monthly archives (read-only)
python3 scripts/job-watch/filter_watch.py --dir "$RUN_DIR" --queue-dir watch-queue

# Also check an application history snapshot exported from your tracker (read-only)
python3 scripts/job-watch/filter_watch.py --dir "$RUN_DIR" --queue-dir watch-queue --history application-history.csv
```

- `--queue-dir DIR` reads `DIR/watch-queue.json` and every `DIR/archive/*.jsonl` file written by [`scripts/watch_queue.py`](../watch_queue.py). Each record contributes its URL, the requisition id from its `job_id` (`platform:company:id`), and its company, title, and `ats_platform`.
- `--history CSV` reads an application history snapshot with the columns `Company`, `Position` (or `Role`), `Status`, and `Posting URL`. [`application-history.example.csv`](application-history.example.csv) shows the format with generic rows. Export a fresh snapshot from your tracker when newer applications are not yet in the seen list or watch queue. The snapshot is yours to maintain, and `application-history.csv` is listed in `.gitignore`.
- `--seen` CSVs keep their earlier URL and `id` matching. When a `--seen` CSV also has company and title columns, those rows take part in the company and title check below.

A posting is treated as already recorded when any of these match:

1. Its URL, allowing for a trailing slash, tracking query strings, and the `boards.greenhouse.io` and `job-boards.greenhouse.io` host names.
2. Its requisition id together with its company.
3. Its company and title, when the earlier record came from a different kind of source. An aggregator listing is filtered when the same company and title were recorded from an employer board, from another source, or from application history. An employer-board posting is filtered when the same company and title were recorded from an aggregator or from application history. Company names are compared after the `aliases` in `boards.json` are applied.

Two postings with the same company and title on the same employer board but different requisition ids are kept, because they can be separate openings. Application history records carry no source, so a repost of an applied role under a new requisition id is skipped.

Postings matched by any of these checks are dropped, or kept and marked `"seen": true` in `cand.json` when `--include-seen` is passed. Missing queue, archive, or history files are skipped, and unreadable files produce a warning while the run continues. Every input is opened read-only.

## Posting freshness

`--days N` keeps only postings newer than N days. The default, `0`, applies no date cutoff. Postings whose date cannot be parsed are kept and show `?` as the posted date, so check those on the employer posting.

The [daily job watch routine](../../routines/daily-job-watch.md) applies these freshness rules to the candidates:

- Prioritize net-new postings from the last 24 to 72 hours. Running the filter with `--days 3`, as in the example above, returns that window.
- Keep postings between 3 and 14 days old, listed after the fresh ones.
- Drop cold postings older than 14 days unless the fit is a standout or there is a warm recruiter contact. To review older postings for those exceptions, rerun the filter with `--days 14` or with no date cutoff.

Each candidate in `cand.json` and in the printed list carries a `posted_date`. The filter sorts by title tier first (leadership, then distinguished, then principal strategy) and, within a tier, by posted date from oldest to newest, with unknown dates last. When writing the report for the owner, reorder the surfaced matches newest first and include each posted date.

## Title tiers

The filter assigns each kept posting one of three tiers and sorts leadership first:

| Tier | Rule |
| --- | --- |
| `leadership` | Director, VP, Vice President, or Head of, in an engineering, software, AI, platform, data, infrastructure, or related domain. Non-engineering functions (sales, marketing, finance, product, program, operations, and similar) are dropped. |
| `distinguished` | Distinguished engineer or fellow titles. |
| `principal-strategy` | Principal titles that also mention architecture, strategy, AI, agentic systems, platform, developer experience or productivity, transformation, or enablement. |

Forward-deployed, deployment strategist, intern, solutions, sales, and support engineer titles are dropped.

## Multi-ATS and big-tech collectors

`collect_watch.py` also reads optional keys in `boards.json` for nine more platforms: Google Careers, Apple Jobs, Netflix, Meta Careers, iCIMS, SAP SuccessFactors, Phenom, BambooHR, and Rippling. Together with the ten existing sources, the collector covers 19 platforms. A missing key is skipped, so older configs keep working. Every collector is driven by config and works for any industry: add the company slugs or career-site hosts for the industries you watch, such as healthcare, finance, retail, manufacturing, biotech, or tech. Each record uses the same normalized schema as the existing sources (`src`, `company`, `id`, `title`, `location`, `url`, `posted`, `desc`, plus `company_key`). With `--smoke`, each new source runs only its first query and first page, and only the first iCIMS, SuccessFactors, and Phenom entry is used.

| `boards.json` key | Platform | Endpoint used | Entry format |
| --- | --- | --- | --- |
| `google` | Google Careers | `google.com/about/careers/applications/jobs/results/?q=...&sort_by=date&page=N` (job data embedded in the page) | object: `enabled`, `queries`, `pages`, optional `location` |
| `apple` | Apple Jobs | `jobs.apple.com/en-us/search?search=...&sort=newest&page=N` (hydration JSON) | object: `enabled`, `queries`, `pages`, optional `locale`, `location` |
| `netflix` | Netflix (Eightfold-hosted) | `explore.jobs.netflix.net/api/apply/v2/jobs?domain=netflix.com&query=...&start=N` (JSON) | object: `enabled`, `queries`, `pages` |
| `meta` | Meta Careers | public GraphQL endpoint used by the job search page (`/api/graphql/`), after loading `/jobsearch/` to get the page's public session token | object: `enabled`, `queries`, optional `doc_id` |
| `icims` | iCIMS career portals | `https://<host>/jobs/search?ss=1&in_iframe=1&pr=N` (HTML) | list of `{"company": ..., "host": "careers-<slug>.icims.com"}` or host strings |
| `successfactors` | SAP SuccessFactors career sites (RMK) | `https://<host>/search/?q=...&sortColumn=referencedate&sortDirection=desc&startrow=N` (HTML, table and tile layouts) | list of `{"company": ..., "host": ...}`; queries from `successfactors_queries` or per-entry `queries` |
| `phenom` | Phenom People career sites | `POST https://<host>/widgets` with `{"ddoKey": "refineSearch", "jobs": true, ...}` (JSON) | list of `{"company": ..., "host": ..., "locale": "us/en"}`; queries from `phenom_queries` or per-entry `queries` |
| `bamboohr` | BambooHR | `https://<slug>.bamboohr.com/careers/list` (JSON) | list of slugs |
| `rippling` | Rippling ATS | `https://api.rippling.com/platform/api/ats/v1/board/<slug>/jobs` (JSON, one row per location, merged per job) | list of slugs |

The shipped config includes generic example tenants: SuccessFactors sites for EY, ZF, and Scania (table and tile layouts), Phenom sites for CVS Health and UPS, BambooHR boards `vendasta` and `401auto`, and Rippling's own board. Google, Apple, Netflix, and Meta use generic engineering leadership queries with no location filter. The `icims` list ships empty because no iCIMS host could be reached during checks (see Known limits below); add your own hosts when you need them.

### Configuring your own companies

1. Find the company's careers page and look at the URL of its job listings:
   - `careers-<slug>.icims.com` or another `<something>.icims.com` host means iCIMS. Add the host.
   - A `/search/?q=` results page with `/job/<City>-<Title>/<id>/` links is usually SuccessFactors RMK. Add the host.
   - A `/us/en/search-results` or `/global/en/search-results` page is usually Phenom. Add the host and that locale path.
   - `<slug>.bamboohr.com/careers` means BambooHR. Add the slug.
   - `ats.rippling.com/<slug>/jobs` means Rippling. Add the slug.
2. Add the entry to the matching list in `boards.json` and run a smoke check:

   ```bash
   python3 scripts/job-watch/collect_watch.py --smoke --out runs/check
   ```

   Then check `collect_summary.json` for `notes` and non-200 statuses.
3. Queries are plain keyword searches. To pull the newest postings across all functions, which suits non-engineering roles in other industries, use a query list containing one empty string (`[""]`). The filter step then decides which titles matter.
4. `aliases` maps a board slug or company name to the name used for cross-source dedupe, for companies that appear on more than one platform.

### Pacing and failure handling

The new collectors wait 0.8 to 1.6 seconds plus jitter between requests and retry HTTP 429, 5xx, and connection failures up to 2 times with backoff. A blocked, failed, or changed source is recorded in `notes` in `collect_summary.json` and skipped, and the rest of the run continues. Each collector is also wrapped so an unexpected parse error becomes a note instead of a crash.

The Google, Apple, Netflix, Meta, SuccessFactors, Phenom, BambooHR, and Rippling collectors were checked against live public pages when they were added. The example tenants above were part of that check.

Known limits:

- **iCIMS:** every `*.icims.com` host tried during checks failed the TLS handshake (connection closed, HTTP 000), including hosts that resolve in DNS. The collector detects this, records a note with a fallback (a web search for `site:<host> <title>`, or the company's careers page), and continues. Its HTML parsing has not been verified against a live iCIMS page.
- **Meta:** plain requests without browser navigation headers receive HTTP 400. The collector sends those headers, keeps the anonymous session cookie from the public search page, and calls the same public GraphQL query the page uses. If Meta blocks the request or changes the query id, it records a note with a browser or web search fallback. Meta results carry no posting date.
- **SuccessFactors keyword search is loose:** multi-word queries match broadly, so rely on the filter step for title screening. Table-layout sites do not show a posting date in results; tile-layout sites do.
- **BambooHR and Rippling** list endpoints do not include a posting date, so `posted` is null and the filter shows `?`.
- **Phenom** caps search at 10,000 results per query; keyword queries keep result sets far below that.
- **Apple** search matches broadly, so the newest results can include unrelated titles. The filter step screens them.

## Sources that block plain HTTP requests

These are not scripted. Check them separately and dedupe by title against `cand.json`.

- Hiring Cafe (hiringcafe.com): plain HTTP requests receive a Cloudflare challenge. Use a browser or web search, for example `site:hiringcafe.com director engineering`.
- Levels.fyi Jobs: plain HTTP requests receive a captcha page. The jobs page is readable in a browser or through a fetch tool; it is mainly useful for checking posted pay against your base pay floor (`<YOUR_BASE_FLOOR>`).
- LinkedIn Jobs: check in a paced browser session, weekly.

## Workday pacing

Workday requests run one at a time per tenant, with a 1.2 to 2.2 second delay plus jitter and a browser User-Agent. On HTTP 429 the collector backs off for about 6, 12, and 18 seconds, up to 3 tries. After 2 failed queries a tenant is marked blocked, recorded in the `notes` field of `collect_summary.json`, and skipped, so the rest of the run continues.

## Run outputs

`all.json`, `cand.json`, `stat.json`, `collect_summary.json`, the `runs/` directory, seen-list or tracker CSVs, the watch queue and its archives, and application history snapshots are runtime artifacts. They are listed in the repository `.gitignore` and should stay out of version control.
