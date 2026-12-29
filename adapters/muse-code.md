# Meta Muse Code adapter

Thin adapter. Rules, memory schema, skills, and guardrails stay in the canonical core.

## Setup

1. Clone the repository and open it in Meta Muse Code:

   ```bash
   git clone https://github.com/generelspaz/hunter-job-search-agent.git
   cd hunter-job-search-agent
   ```

2. Muse Code reads `AGENTS.md` natively. Follow its boot order: `README.md`, `agent/profile.json`, `agent/operating-rules.md`, `agent/memory-schema.md`, and `guardrails/approval-policy.yaml`.
3. Skills are discovered through `.agents/skills/`, which links to `skills/`.
4. Run onboarding with `skills/job-hunter-getting-started/SKILL.md`. Keep real identity, contact, and account values in your vault or private configuration, never in the repository.

## Connected accounts

Hunter's routines use email, calendar, cloud drive, and job board access when the runtime provides them. When a connector is not available, Hunter drafts the output for the owner to send or submit by hand. The approval rules in `guardrails/approval-policy.yaml` apply on every runtime.

## Scheduled routines

The files in `routines/` describe the daily job watch, the weekly retrospective, and the weekly framework update check. Schedule them with whatever scheduler your runtime offers, in your own time zone.

## Verification

```bash
python3 -m unittest discover -s tests -v
python3 scripts/check_pii.py .
python3 scripts/confidence_gate.py .
```
