# Adapter layer

**One canonical core, many thin platform adapters.** No adapter copies Hunter's rules, memory schema, skills, or guardrails. Each adapter only maps a runtime's native instruction file and skill discovery onto the same core, so every platform boots the same agent with the same guardrails and zero vendor lock-in.

## Canonical core

- `AGENTS.md`: the single canonical root instruction file and boot order.
- `agent/profile.json`: agent name, description, and capabilities.
- `agent/operating-rules.md`: generalized operating and preference rules.
- `agent/memory-schema.md`: startup fields and storage tiers.
- `guardrails/approval-policy.yaml`: autonomous, approval-required, and prohibited actions.
- `skills/`, `routines/`, and `scripts/`: reusable skills, scheduled workflows, and tools.

## What the adapters do

| Platform | Native entry point | Notes |
| --- | --- | --- |
| Meta Muse Code | `AGENTS.md`, `.agents/skills/` | See [muse-code.md](muse-code.md). |
| Grok Bot and Grok Build | `AGENTS.md`, `.agents/skills/` | Reads the canonical file directly. |
| Claude Code and Claude Projects | `CLAUDE.md` (imports `@AGENTS.md`), `.claude/skills/` | Claude Projects attach the core files listed in `CLAUDE.md`. |
| Gemini CLI and Gemini Gems | `GEMINI.md` (imports `@AGENTS.md`), `.gemini/settings.json`, `.agents/skills/` | Gemini Gems attach the core files listed in `GEMINI.md`. |
| OpenAI Codex and ChatGPT | `AGENTS.md`, `.agents/skills/` | Custom GPTs attach the core files instead of cloning. |
| GitHub Copilot | `.github/copilot-instructions.md`, `AGENTS.md`, `.agents/skills/` | The Copilot instructions file is a thin pointer to `AGENTS.md`. |

## Discovery links

- `.agents/skills` is a relative symlink to `../skills`.
- `.claude/skills` is a relative symlink to `../skills`.

Both links are stored in Git as symlinks (mode `120000`), so there is one copy of every skill.

## Adding a new platform

1. Find the file the runtime auto-loads and the folder where it discovers skills.
2. Add a thin pointer file that sends the runtime to `AGENTS.md`, or rely on `AGENTS.md` if the runtime reads it natively.
3. If the runtime looks for skills in its own folder, add a relative symlink to `skills/`.
4. Add a row to the table above.
5. Run `python3 -m unittest discover -s tests -v`, `python3 scripts/check_pii.py .`, and `python3 scripts/confidence_gate.py .` before pushing.
