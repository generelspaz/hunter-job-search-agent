# Changelog

All notable changes to the Hunter job search agent framework are recorded here.

This project follows [Semantic Versioning 2.0.0](https://semver.org/). The current version is stored in [`VERSION`](VERSION), and [`UPGRADING.md`](UPGRADING.md) explains how to apply a new release to an existing copy.

## How versions change

| Part | When it changes | What it means for your copy |
| --- | --- | --- |
| Major (`X.0.0`) | A framework file, rule format, or routine contract changes in a way that is not backward compatible. | Read the upgrade notes closely. Some of your local edits to framework files may need to be reapplied by hand. |
| Minor (`x.Y.0`) | New starter memories, guardrails, skills, routines, or scripts are added, or existing ones gain backward-compatible behavior. | New defaults are offered to you. Your existing answers and preferences stay as they are. |
| Patch (`x.y.Z`) | Wording fixes, documentation corrections, or bug fixes that do not add or change behavior. | Safe to apply. Review the diff and accept it. |

## [1.2.1] - 2026-12-31

### Fixed

- Daily job watch duplicate checks. [`scripts/job-watch/filter_watch.py`](scripts/job-watch/filter_watch.py) adds two optional read-only inputs: `--queue-dir DIR`, which reads `watch-queue.json` and the monthly `archive/*.jsonl` files, and `--history CSV`, which reads an application history snapshot with `Company`, `Position` (or `Role`), `Status`, and `Posting URL` columns. Postings are matched by normalized URL, by requisition id together with company, and by company and title across different kinds of sources. An aggregator listing such as Built In is filtered when the same company and title were already recorded from another source, while two postings with the same company and title on the same employer board but different requisition ids are kept. A repost of an applied role under a new requisition id is skipped when the application history has the same company and title. `--include-seen` still keeps matched postings and marks them `"seen": true`.
- [`scripts/job-watch/application-history.example.csv`](scripts/job-watch/application-history.example.csv) shows the snapshot format with generic rows, and `application-history.csv` is ignored by git.
- The duplicate checks are documented in [`scripts/job-watch/README.md`](scripts/job-watch/README.md#duplicate-checks) and referenced from the daily job watch routine.
- Unit tests cover cross-source reposts, distinct requisitions on the same employer board, queue, archive, and application history matches, and `--include-seen` marking.

### Upgrade notes

- No action is required. Without the new flags, the filter behaves as before.
- To use the new checks, pass `--queue-dir` with the directory that holds your `watch-queue.json` and `archive/` folder, and export your tracker to a local `application-history.csv` to pass with `--history`. Refresh that snapshot when newer applications are not yet in the seen list or watch queue.
- Existing `--seen` CSVs keep their URL and `id` matching. If a seen list also has company and title columns, those rows now also take part in the company and title check.

## [1.2.0] - 2026-12-29

### Added

- Pipeline Stage tracking. [`schemas/application-tracker.schema.json`](schemas/application-tracker.schema.json) adds a `Stage` field separate from the `Idle` and `Active` status, with the values `Applied`, `HR / Recruiter Screen`, `Hiring Manager Interview`, `Technical Interview`, `Final Loop`, `Offer`, `Rejected after HR Screen`, `Rejected after Interview`, `Rejected (no interview)`, and `Withdrawn`. The HR or recruiter screen stays distinct from hiring manager and technical interviews. [`schemas/application-tracker.template.json`](schemas/application-tracker.template.json) shows the tracker columns with generic example rows.
- Migration note for existing trackers in [`schemas/tracker-stage-migration.md`](schemas/tracker-stage-migration.md).
- Pipeline summaries, the daily job watch report, and the weekly retrospective count each Stage separately, and report Idle and Active counts separately from Stage counts.
- Context versioning. [`agent/context-state.example.json`](agent/context-state.example.json) and [`schemas/context-state.schema.json`](schemas/context-state.schema.json) record `context_version`, `verified_context_version`, `verified_framework_version`, and `last_verified`. Whenever the owner updates the agent's context, rules, or setup, or the agent is upgraded, the agent asks the owner to verify current processes and pipeline states, listing each active company with its Stage and Status, before relying on them. This check is wired into onboarding, [`UPGRADING.md`](UPGRADING.md), the weekly framework update check, the operating rules, and the approval policy.
- [`scripts/pipeline_state.py`](scripts/pipeline_state.py), a standard-library script with `validate`, `summary`, `migrate`, `context-check`, `bump-context`, and `mark-verified` commands, and unit tests for tracker validation, Stage counts, migration proposals, and context version-bump detection.

### Upgrade notes

- Add a `Stage` column to existing trackers using the migration note, and confirm proposed stages with the owner.
- Create the owner's private context state from the example file, then run the context verification with the owner.

## [1.1.0] - 2026-12-27

### Added

- SemVer framework versioning with a `VERSION` file, this changelog, and clear Major, Minor, and Patch definitions.
- Guided upgrade flow in [`UPGRADING.md`](UPGRADING.md). When a release adds new starter memories, guardrails, skills, routines, or scripts, Hunter walks the owner through each change and applies only what the owner approves, without overwriting the owner's full work history, tracker, or preferences.
- Out-of-the-box weekly update routine template in [`routines/weekly-framework-update-check.md`](routines/weekly-framework-update-check.md) (cron `0 9 * * 1`). It stays quiet when the copy is up to date and starts the guided upgrade when a new release is available.
- [`scripts/check_framework_update.py`](scripts/check_framework_update.py), a standard-library script that compares the local `VERSION` with upstream `generelspaz/hunter-job-search-agent`, classifies the result as `up-to-date`, `ahead`, `patch`, `minor`, or `major`, and prints the relevant changelog entries. Exit codes: `0` when current, `10` when an update is available, `2` on error.
- Self-documenting code over comments guardrail in [`agent/operating-rules.md`](agent/operating-rules.md): prefer clear, self-documenting code over inline comments, and refactor with tests whenever a comment seems necessary.
- Unit tests for the update check and the new versioning, upgrade, and routine files.

## [1.0.0] - 2026-12-21

### Added

- Initial public release: sanitized job search agent template with the profile, operating rules, startup memory schema, skills, daily job watch and weekly retrospective routines, human-in-the-loop policy, job watch runner, PII scanner, confidence scoring gate, and CI.
