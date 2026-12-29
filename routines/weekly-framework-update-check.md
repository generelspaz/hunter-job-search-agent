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
   After the approved changes are applied, the framework version differs from `verified_framework_version`, and `context_version` may have changed, in the owner's context state, so ask the owner to verify current processes and pipeline states: list each active company with its Stage and Status and ask for confirmation or corrections before relying on them. See Step 6 of [`UPGRADING.md`](../UPGRADING.md).
7. During that guided upgrade, if the owner has not already been asked about work-calendar interview blocks, prompt for:
   - **Work calendar block email:** `<YOUR_WORK_EMAIL>` (optional). Have the owner save it directly to their Vault/secrets through a secure hand-off, and never hardcode it in the repository or memory. If it is not configured, send no work-calendar block.
   - **Work calendar block title:** `<WORK_CALENDAR_BLOCK_TITLE>`. Ask for a user-defined neutral title such as `"Personal"` or `"Private"` (never hardcoded), and save it in private Durable Memory. The block is always a separate event from the real interview event and is always sent with an empty description.

   Enable the blocks only with the owner's approval, and preserve any existing settings or previous decision to decline.

## Human-in-the-loop

- The routine never edits framework files, owner data, or `VERSION` on its own.
- The routine never overwrites the owner's full work history, tracker, seen list, saved answers, preferences, or private configuration.
- The routine never pushes to GitHub or publishes anything.
