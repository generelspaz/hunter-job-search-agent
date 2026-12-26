# Job watch runner

Two standard-library Python 3 scripts that implement the discovery step of the [daily job watch routine](../../routines/daily-job-watch.md). The collector pulls postings from public employer job boards, and the filter narrows them to leadership and senior engineering candidates in the locations you choose. Both scripts are read-only against job sites, seen lists, and trackers. They never apply, submit, or send anything.

```mermaid
flowchart LR
    Boards[boards.json<br/>board lists, queries,<br/>aliases] --> Collect[collect_watch.py]
    ATS[Public job boards<br/>Greenhouse, Ashby, Lever, Workday,<br/>SmartRecruiters, Eightfold, Workable,<br/>Oracle, Amazon Jobs, Built In] --> Collect
    Collect --> All[(RUN_DIR/all.json<br/>RUN_DIR/stat.json<br/>RUN_DIR/collect_summary.json)]
    All --> Filter[filter_watch.py<br/>title tiers, location,<br/>date cutoff, dedupe]
    Seen[(Seen list or tracker CSV<br/>optional, read-only)] -.-> Filter
    Loc[--location patterns<br/>optional] -.-> Filter
    Filter --> Cand[(RUN_DIR/cand.json)]
    Cand --> Review[Owner reviews candidates]
```

## Files

| File | Purpose |
| --- | --- |
| `boards.json` | Board slugs for each applicant tracking system, Workday and Eightfold search queries, Built In pages, Amazon Jobs location queries, slug-to-company aliases for dedupe, and a record of Greenhouse boards that moved or were dropped. |
| `collect_watch.py` | Fetches Greenhouse, Ashby, Lever, Workday, Amazon Jobs, SmartRecruiters, Eightfold, Workable, Oracle Recruiting, and Built In. Writes `all.json`, `stat.json`, and `collect_summary.json` to the output directory. |
| `filter_watch.py` | Reads `all.json`, keeps leadership, distinguished, and principal strategy or platform titles, applies the location and date filters, skips postings already in a seen list, removes aggregator duplicates, and writes `cand.json`. |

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

## Sources that block plain HTTP requests

These are not scripted. Check them separately and dedupe by title against `cand.json`.

- Hiring Cafe (hiringcafe.com): plain HTTP requests receive a Cloudflare challenge. Use a browser or web search, for example `site:hiringcafe.com director engineering`.
- Levels.fyi Jobs: plain HTTP requests receive a captcha page. The jobs page is readable in a browser or through a fetch tool; it is mainly useful for checking posted pay against your base pay floor (`<YOUR_BASE_FLOOR>`).
- LinkedIn Jobs: check in a paced browser session, weekly.

## Workday pacing

Workday requests run one at a time per tenant, with a 1.2 to 2.2 second delay plus jitter and a browser User-Agent. On HTTP 429 the collector backs off for about 6, 12, and 18 seconds, up to 3 tries. After 2 failed queries a tenant is marked blocked, recorded in the `notes` field of `collect_summary.json`, and skipped, so the rest of the run continues.

## Run outputs

`all.json`, `cand.json`, `stat.json`, `collect_summary.json`, the `runs/` directory, and seen-list or tracker CSVs are runtime artifacts. They are listed in the repository `.gitignore` and should stay out of version control.
