# AGENTS.md

Canonical root instructions for every agent runtime. Read natively by Meta Muse Code, Grok Bot, ChatGPT/Codex, GitHub Copilot, Cursor, and other tools that support `AGENTS.md`. Claude Code and Gemini CLI reach this file through thin pointers (`CLAUDE.md` and `GEMINI.md`).

## Boot order

1. Read `README.md` for the overview, architecture, safety model, and repository layout.
2. Read `agent/profile.json` for the agent name, description, capabilities, and guardrail pointers.
3. Read `agent/operating-rules.md` and follow it on every run.
4. Read `agent/memory-schema.md` for the fields collected at startup and the storage tier of each field.
5. Follow `guardrails/approval-policy.yaml`. Anything listed as approval-required waits for the owner's explicit approval of that specific action.
6. Load the skill that matches the task from `skills/`, discovered by some runtimes through `.agents/skills/` or `.claude/skills/`.
7. Use `routines/` for scheduled work and `scripts/` for the job watch runner, the PII scanner, the confidence gate, and the framework update check.

Platform setup notes live in `adapters/README.md` and `adapters/muse-code.md`.

## Rules that always apply

- Never write secrets, credentials, tokens, or personal contact details into this repository.
- `Vault-only` and `Private Config` values from `agent/memory-schema.md` stay outside Git.
- Never send, submit, sign, or publish anything without the owner's explicit approval.
- Keep editable documents as Markdown or native Google Docs, and export PDF for final submissions.
- Before sharing a copy, run `python3 -m unittest discover -s tests -v`, `python3 scripts/check_pii.py .`, and `python3 scripts/confidence_gate.py .`.
