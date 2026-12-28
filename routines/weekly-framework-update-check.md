# Routine: Weekly Framework Update Check

**Schedule:** weekly on Mondays at 9:00 AM in the owner's time zone (cron `0 9 * * 1`)
**Mode:** unattended check. Read-only; nothing is changed, sent, or published without the owner's approval.

## Purpose

Keep the owner's copy of the Hunter framework current. Once a week, check whether upstream [`generelspaz/hunter-job-search-agent`](https://github.com/generelspaz/hunter-job-search-agent) has a newer SemVer release. Stay quiet when the copy is already up to date, and guide the owner through the upgrade when a new release is available.

## Setup

This routine ships with the template. When adapting the template, schedule it on the agent platform with the cron expression above, adjusted to the owner's time zone if needed. It needs read access to the repository and outbound HTTPS access to `raw.githubusercontent.com`. It needs no credentials.

## Steps

1. From the repository root, run:
   ```bash
   python3 scripts/check_framework_update.py
   ```
2. Act on the exit code:
   - **Exit `0` (up to date or ahead):** stop. Send no message.
   - **Exit `10` (update available):** continue with step 3.
   - **Exit `2` (error):** tell the owner briefly that the update check failed and include the error message. Do not change any files.
3. Read the changelog entries the check printed, which come from upstream [`CHANGELOG.md`](../CHANGELOG.md).
4. Tell the owner that a new release is available, with the local version, the upstream version, and the update type (`patch`, `minor`, or `major`), followed by a short summary of the changes.
5. Offer to start the guided upgrade in [`UPGRADING.md`](../UPGRADING.md). Start it only when the owner agrees.
6. During the guided upgrade, walk the owner through each new starter memory, guardrail, skill, routine, or script, and apply only what the owner approves.

## Human-in-the-loop

- The routine never edits framework files, owner data, or `VERSION` on its own.
- The routine never overwrites the owner's full work history, tracker, seen list, saved answers, preferences, or private configuration.
- The routine never pushes to GitHub or publishes anything.
