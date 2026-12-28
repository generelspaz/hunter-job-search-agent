# Changelog

All notable changes to the Hunter job search agent framework are recorded here.

This project follows [Semantic Versioning 2.0.0](https://semver.org/). The current version is stored in [`VERSION`](VERSION), and [`UPGRADING.md`](UPGRADING.md) explains how to apply a new release to an existing copy.

## How versions change

| Part | When it changes | What it means for your copy |
| --- | --- | --- |
| Major (`X.0.0`) | A framework file, rule format, or routine contract changes in a way that is not backward compatible. | Read the upgrade notes closely. Some of your local edits to framework files may need to be reapplied by hand. |
| Minor (`x.Y.0`) | New starter memories, guardrails, skills, routines, or scripts are added, or existing ones gain backward-compatible behavior. | New defaults are offered to you. Your existing answers and preferences stay as they are. |
| Patch (`x.y.Z`) | Wording fixes, documentation corrections, or bug fixes that do not add or change behavior. | Safe to apply. Review the diff and accept it. |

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
