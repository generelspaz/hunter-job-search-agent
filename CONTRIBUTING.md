# Contributing

Thanks for your interest in improving this template. Contributions that make the agent setup clearer, safer, or more useful across industries are welcome.

## Set up

1. Fork this repository on GitHub and clone your fork.
2. Create a branch for your change.
3. Make your edits.

The scripts use only the Python 3 standard library, so there is nothing to install. Python 3.10 or newer is enough.

## Run the checks

Run both checks from the repository root before opening a pull request:

```bash
python3 -m unittest discover -s tests -v
python3 scripts/confidence_gate.py .
```

The unit tests cover the PII scanner, the confidence scoring gate, and the job watch runner. They run offline.

The confidence scoring gate runs the PII and secret scanner and adds heuristic checks. It prints a score from 0.00 to 1.00 and one decision:

- `PASS_READY` (exit code 0): score of 0.90 or higher and no hard block.
- `REVIEW` (exit code 2): score from 0.60 to 0.89. Explain each flagged signal in your pull request.
- `BLOCK` (exit code 1): score below 0.60, or any hard block such as a secret or personal data. Fix the findings and rerun.

CI runs the same two commands on every pull request and on pushes to `main`. CI does not pass `--expected-author`, so contributors can submit pull requests under their own GitHub handles. Secrets, personal data, tests, and the heuristic checks are still enforced.

## What to contribute

- **ATS collectors.** Add a collector function in `scripts/job-watch/collect_watch.py`, register its board key in `scripts/job-watch/boards.json` with public example tenants, and document the key in `scripts/job-watch/README.md`. If the platform name should count as an employer source in filtering, add it to `EMPLOYER` in `scripts/job-watch/filter_watch.py`. Add offline tests with saved sample responses in `tests/test_job_watch.py`.
- **Skills.** Add a folder under `skills/` with a `SKILL.md` that describes the steps, inputs, outputs, and the points where the owner approves. Link it from the README.
- **Guardrails.** Update `guardrails/approval-policy.yaml` and the matching section of `agent/operating-rules.md` or the README so the policy file and the prose stay in sync. Do not loosen the prohibited actions.

## Keep contributions generic and free of personal data

- Use placeholders such as `<YOUR_TARGET_LOCATIONS>` or `<YOUR_TRACKER_SHEET_ID>` instead of real values.
- Do not include names, email addresses, phone numbers, addresses, employer-internal details, recruiter names, document IDs, or local file paths.
- Use reserved example domains such as `example.com` in sample data.
- Keep examples generic and multi-industry rather than tied to one person, employer, or region.
- Never commit `.env` files, credentials, tokens, or private denylist files. The `.gitignore` already excludes the common cases.

## Pull requests

Open a pull request against `main` and fill in the checklist in the pull request template. Keep each pull request focused on one change so it is easy to review.
