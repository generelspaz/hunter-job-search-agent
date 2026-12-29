# Upgrading the Hunter Framework

This guide explains how Hunter guides an owner through applying a new release of the framework from upstream [`generelspaz/hunter-job-search-agent`](https://github.com/generelspaz/hunter-job-search-agent) without overwriting the owner's personal resume, tracker, or preferences.

The weekly update routine in [`routines/weekly-framework-update-check.md`](routines/weekly-framework-update-check.md) starts this flow automatically when a new release is found. The owner can also start it at any time.

## What belongs to the framework and what belongs to the owner

| Kind | Examples | How an upgrade treats it |
| --- | --- | --- |
| Framework files | `VERSION`, `CHANGELOG.md`, `UPGRADING.md`, `agent/operating-rules.md`, `agent/memory-schema.md`, `guardrails/`, `skills/`, `routines/`, `scripts/`, `tests/` | Compared with upstream and updated with the owner's approval. |
| Owner data | Full Work History and tailored resumes, cover letters, the master tracker, the seen list, saved application answers, private memory, private configuration, credentials in the vault | Never overwritten, moved, or deleted by an upgrade. |
| Owner preferences | Any framework default the owner has deliberately changed, such as target roles, pay floor, freshness window, tone, or schedule | Kept. If upstream changes the same rule, Hunter shows both versions and asks. |

If a file is not listed above, treat it as owner data until the owner says otherwise.

## Step 1: Check for an update

Run the update check from the repository root:

```bash
python3 scripts/check_framework_update.py
```

- Exit `0`: the copy is up to date or ahead of upstream. Stop here.
- Exit `10`: an update is available. The output names the update type (`patch`, `minor`, or `major`) and prints the changelog entries between the local version and the upstream version.
- Exit `2`: the check failed, for example because `VERSION` is missing or upstream could not be reached. Report the error and do not change any files.

To check a local copy of upstream instead of GitHub, use `--upstream-dir <path>`. To check a fork, use `--upstream <owner>/<repo>` and `--branch <name>`.

## Step 2: Get the upstream release

Fetch the upstream files into a separate staging folder, never on top of the owner's copy:

```bash
git clone --depth 1 --branch main https://github.com/generelspaz/hunter-job-search-agent.git <UPSTREAM_STAGING_DIR>
```

If the owner's copy is a Git clone or fork, `git fetch` from the upstream remote and compare against `upstream/main` instead.

## Step 3: Review what changed

1. Read the changelog entries printed in Step 1, and the matching sections of upstream `CHANGELOG.md`.
2. List the framework files that differ between the owner's copy and the upstream staging folder:
   ```bash
   diff -ruN --exclude=.git --exclude=resumes --exclude=cover-letters --exclude=applications . <UPSTREAM_STAGING_DIR>
   ```
3. Sort each change into one of these groups:
   - **New starter memory.** A new field or default in `agent/memory-schema.md`.
   - **New or changed guardrail.** A rule in `agent/operating-rules.md`, `guardrails/approval-policy.yaml`, or a skill.
   - **New or changed skill, routine, or script.**
   - **Documentation or wording only.**
4. For a `major` update, also read any migration notes in the changelog before proposing changes.

## Step 4: Guide the owner through each change

Walk through the changes one group at a time, in plain language. For each change, say what it is, why it was added, and what it would change in the owner's setup. Then ask the owner to accept, skip, or adjust it.

- **New starter memory.** If the owner's private memory does not have the field yet, offer to add it with the upstream default or placeholder, and ask the owner for their own value when the field needs one. If the owner already has a value for that field, keep it.
- **New guardrail.** Offer to adopt it. Never loosen a prohibited action. If the new rule conflicts with a preference the owner set, show both and let the owner decide.
- **Changed guardrail the owner edited.** Show the owner's wording next to the upstream wording and ask which to keep, or help merge them.
- **New skill or routine.** Offer to add it. A new routine is scheduled only after the owner confirms the day, time, and time zone.
- **Changed script.** Show the diff. If the owner changed the same script, merge carefully and keep the owner's local settings, such as board configuration. Run the tests after merging.
- **Documentation only.** Apply it unless the owner objects.

Do not apply any change the owner has not approved.

### Work-calendar interview block settings

During a framework upgrade, prompt the owner for the following optional settings if they have not been asked before. Keep existing settings, and do not ask again if the owner previously declined, unless the owner wants to revisit the choice.

- **Work calendar block email:** `<YOUR_WORK_EMAIL>` (optional). Have the owner save it directly to their Vault/secrets through a secure hand-off, and never hardcode it in the repository or memory. If it is not configured, send no work-calendar block.
- **Work calendar block title:** `<WORK_CALENDAR_BLOCK_TITLE>`. Ask for a user-defined neutral title such as `"Personal"` or `"Private"` (never hardcoded), and save it in private Durable Memory. The block is always a separate event from the real interview event and is always sent with an empty description.

Enable automatic blocks for newly scheduled recruiter screens and interviews only if the owner approves. Otherwise leave the feature disabled.

## Step 5: Apply the approved changes

1. Back up the framework files that will change, for example by copying them to a folder outside the repository or by working on a Git branch.
2. Apply only the approved changes to framework files.
3. Leave owner data untouched: the full work history, tailored resumes, cover letters, tracker, seen list, saved answers, private memory values, private configuration, and vault contents.
4. Update `VERSION` in the owner's copy to the upstream version only after the approved changes are applied. If the owner skipped some changes, record which ones were skipped in private memory so the next upgrade does not offer them again as if they were new.

## Step 6: Verify

```bash
python3 -m unittest discover -s tests -v
python3 scripts/check_pii.py .
python3 scripts/check_framework_update.py
```

The tests should pass, the scanner should report no findings, and the update check should exit `0`. If anything fails, restore the backup from Step 5 and tell the owner what failed.

### Verify current processes and pipeline states

An upgrade changes the agent's setup, so the saved pipeline may no longer match what the owner knows. The owner's private context state tracks this with `context_version`, `verified_context_version`, `verified_framework_version`, and `last_verified`. After an upgrade, the framework `VERSION` differs from `verified_framework_version`, so the agent must verify current processes and pipeline states with the owner.

1. If the release adds the `Stage` column and the owner's tracker does not have it, follow [`schemas/tracker-stage-migration.md`](schemas/tracker-stage-migration.md). Propose stages and let the owner confirm them. Never overwrite tracker rows without the owner's confirmation.
2. Run the context check:
   ```bash
   python3 scripts/pipeline_state.py context-check --state <CONTEXT_STATE_FILE> --tracker <TRACKER_EXPORT>
   ```
3. If it exits `10`, show the owner the prompt. It lists each active company with its Stage and Status, lists closed rows separately, and asks the owner to confirm or correct each one and to confirm current processes. Wait for the owner's answer before relying on saved pipeline states in summaries, follow-ups, prep, or retrospectives.
4. Apply the corrections the owner gives.
5. Record the confirmation:
   ```bash
   python3 scripts/pipeline_state.py mark-verified --state <CONTEXT_STATE_FILE> --date <YYYY-MM-DD>
   ```

## Step 7: Report

Tell the owner the new version, which changes were applied, which were skipped, and any new starter memory fields that still need the owner's own value. Include whether the owner verified current processes and pipeline states, and any corrections they made. Keep the summary short.
