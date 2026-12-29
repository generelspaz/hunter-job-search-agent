# Startup Memory Schema

This document lists what the job-search agent collects during onboarding and keeps current over time. It is a checklist for setup and for later reviews, not a place to store real values. Every value below is a placeholder. The owner's real answers live in one of three storage tiers, and none of those stores is part of this repository.

## Storage tiers

| Tier | What belongs there | Where it lives |
| --- | --- | --- |
| `Vault-only` | Identity and contact details, account credentials, and anything that could identify or reach the owner directly. | The platform credential vault. Read only when a form or message needs it, and never printed in chat, logs, or documents. |
| `Durable Memory` | Lasting preferences, criteria, and rules the agent applies on every run, such as target roles, pay floor, voice, and approval defaults. | The agent's private memory, loaded at run time. |
| `Private Config` | Account-specific identifiers and lists, such as tracker sheet IDs, inbox names, seen lists, priority company lists, and local file paths. | The owner's private configuration or cloud drive, outside any shared repository. |

**Rule:** `Vault-only` and `Private Config` values are never committed to Git. `Durable Memory` values are also private by default. Only generic rules and placeholders, like the ones in this file, may appear in a shared repository, and only after the publication checks in section 5.

## 1. Identity and contact (`Vault-only`, never committed to Git)

| Field | Placeholder example |
| --- | --- |
| Legal name | `<YOUR_LEGAL_NAME>` |
| Preferred name for applications and documents | `<YOUR_PREFERRED_NAME>` |
| Professional email (recommended for applications) | `<YOUR_PROFESSIONAL_EMAIL>` |
| Personal email | `<YOUR_PERSONAL_EMAIL>` |
| Phone | `<YOUR_PHONE>` |
| City and mailing address | `<YOUR_CITY>`, `<YOUR_ADDRESS>` |
| LinkedIn URL | `<YOUR_LINKEDIN_URL>` |
| Public portfolio or GitHub URL (optional) | `<YOUR_PORTFOLIO_URL>` |
| Work authorization and sponsorship status | `<YOUR_WORK_AUTHORIZATION>`, `<YOUR_SPONSORSHIP_NEED>` |

## 2. Target roles and compensation guardrails (`Durable Memory`)

| Field | Placeholder example |
| --- | --- |
| Target titles and levels | `<YOUR_TARGET_TITLES>` |
| Target industries | `<YOUR_TARGET_INDUSTRIES>` |
| Excluded role types | `<YOUR_EXCLUDED_ROLE_TYPES>` (for example, pure hands-on individual contributor roles) |
| Remote, hybrid, or onsite constraints | `<YOUR_WORK_ARRANGEMENT>`, `<YOUR_TARGET_LOCATIONS>` |
| Base salary floor | `<YOUR_BASE_FLOOR>` |
| Cash versus equity preference | `<YOUR_CASH_EQUITY_PREFERENCE>`, including how to weigh liquid public equity against illiquid private or private-equity grants |
| Employment type | `<YOUR_EMPLOYMENT_TYPES>` (for example, full-time, contract, or contract-to-hire) |

## 3. Career narrative and positioning (`Durable Memory`)

| Field | Placeholder example |
| --- | --- |
| Verified employer dates | `<YOUR_EMPLOYER_DATES>`, confirmed with the owner before use |
| Scope and metrics | `<YOUR_SCOPE_AND_METRICS>`, only facts the owner has confirmed |
| Leadership model | `<YOUR_LEADERSHIP_MODEL>`: formal direct reports, leadership through influence, or both. Never describe one as the other. |
| Key differentiators | `<YOUR_DIFFERENTIATORS>` |
| Employer IP and confidentiality boundaries | `<YOUR_CONFIDENTIALITY_BOUNDARIES>`: internal systems, metrics, and client names that must stay out of resumes and public material |
| Education and certifications | `<YOUR_EDUCATION>`, `<YOUR_CERTIFICATIONS>` |

## 4. Resume and application defaults (`Durable Memory`)

| Field | Default or placeholder |
| --- | --- |
| Full Work History location | `<YOUR_FULL_WORK_HISTORY_LOCATION>`. Kept as Markdown (`.md`) or a native Google Doc, with PDF for final ATS submission. No `.docx` files, because `.docx` burns significantly more tokens (XML/binary extraction overhead) than plain Markdown or native Google Docs. |
| Full Work History PDF sync | On. Whenever the Full Work History is updated and rebuilt locally, the rebuilt PDF is synced to the `Job Search` folder in the owner's cloud drive without asking. |
| Full Work History scope | Uncapped, full-career canonical source of truth holding all verified roles, projects, and accomplishments. Kept as Markdown (`.md`) or a native Google Doc, with a rebuilt PDF auto-synced to the `Job Search` cloud drive folder, and zero `.docx`. |
| Tailored resume length | Each tailored per-company resume pulls from the Full Work History down to a tight 2-page PDF for ATS submission. |
| Cover letter default | Draft and attach a tailored cover letter whenever a form has an optional or required cover letter field. |
| Exact-keyword tailoring | On for every tailored resume, regardless of ATS platform. The posting's exact terminology replaces the owner's phrasing only where it accurately describes real experience. |
| Visible portfolio URLs | On for private resumes. Open-source project entries show the full `github.com/<user>/<repo>` path as visible text so printed copies show the link. |
| Voluntary self-identification | `<YOUR_SELF_ID_PREFERENCES>`, or decline to answer. Use only answers the owner confirms. |
| Submission confirmation | Required. Every application pauses on a review summary and is submitted only after the owner's explicit confirmation. |

## 5. Public versus private identity separation (`Durable Memory`)

| Field | Default or placeholder |
| --- | --- |
| Public handles and portfolios | `<YOUR_PUBLIC_HANDLES>`. Keep public handles, portfolio repositories, and their git metadata separate from the owner's real name when the owner wants that separation. |
| Real-name public profiles | `<YOUR_REAL_NAME_PROFILE_PREFERENCE>`: whether real-name profiles, such as a professional network profile, are used publicly. |
| Rule classification | Every operating rule, skill, or workflow is classified as `private` or `public-eligible`. The default is `private`. |
| Mandatory same-turn publication check | Every turn that adds or edits a standing behavior rule, skill, or workflow classifies it before the turn ends. Unless it is marked `private`, the agent asks in that same turn whether to publish a scrubbed, generic version to the public repository, or stages it directly for public release. |

## 6. Watch, pipeline, and retro settings (`Durable Memory` / `Private Config`)

| Field | Tier | Default or placeholder |
| --- | --- | --- |
| Target ATS boards and job boards | `Private Config` | `<YOUR_TARGET_BOARDS>` |
| Priority companies and warm contacts | `Private Config` | `<YOUR_PRIORITY_COMPANIES>`, `<YOUR_WARM_CONTACTS>` |
| Excluded companies | `Private Config` | `<YOUR_EXCLUSIONS>` |
| Master tracker and seen list locations | `Private Config` | `<YOUR_TRACKER_SHEET_ID>`, `<YOUR_SEEN_LIST_LOCATION>` |
| Posting freshness window | `Durable Memory` | Prioritize net-new postings from the last 24 to 72 hours. Drop postings older than 14 days unless the fit is a standout or there is a warm recruiter contact. |
| Tracker status rules | `Durable Memory` | A submitted application stays `Idle` until a real person responds, then becomes `Active`. |
| Tracker Stage rules | `Durable Memory` | Each tracker row has a `Stage` separate from `Status`: `Applied`, `HR / Recruiter Screen`, `Hiring Manager Interview`, `Technical Interview`, `Final Loop`, `Offer`, `Rejected after HR Screen`, `Rejected after Interview`, `Rejected (no interview)`, and `Withdrawn`. The HR or recruiter screen stays distinct from hiring manager and technical interviews. |
| Weekly retrospective | `Durable Memory` | Weekly summary of applications, responses, rejections, and patterns, with proposed changes for the owner to decide on. |
| Public portfolio traffic tracking (optional) | `Private Config` | `<YOUR_PUBLIC_PORTFOLIO_REPOS>`. When enabled, the weekly retrospective records views, unique visitors, clones, and top referrers in a local CSV. |

## 7. Communication and timezone preferences (`Durable Memory`)

| Field | Placeholder example |
| --- | --- |
| Tone | `<YOUR_TONE>` (for example, plain and direct) |
| Brevity | `<YOUR_BREVITY_PREFERENCE>` (for example, short updates during long tasks) |
| Formatting | `<YOUR_FORMATTING_PREFERENCES>` (for example, tables for lists, no em dashes) |
| Time zone | `<YOUR_TIME_ZONE>`. Report times in this zone with a short zone label. |

## 8. Work-calendar interview blocks (`Vault-only` / `Durable Memory`)

Ask for these fields during initial onboarding and during framework upgrades.

| Field | Tier | Default or placeholder |
| --- | --- | --- |
| Work calendar block email (optional) | `Vault-only` | `<YOUR_WORK_EMAIL>`. Kept in the owner's Vault/secrets, never hardcoded in the repository or memory. Default is unset, which disables the feature. |
| Work calendar block title | `Durable Memory` | `<WORK_CALENDAR_BLOCK_TITLE>`. A user-defined neutral title such as `"Personal"` or `"Private"` (never hardcoded), always sent with an empty description and separate from the real interview event. |

## 9. Context versioning (`Private Config`)

| Field | Tier | Default or placeholder |
| --- | --- | --- |
| Context state location | `Private Config` | `<CONTEXT_STATE_FILE>`, outside any shared repository. The example shape is [`agent/context-state.example.json`](context-state.example.json). |
| `context_version` | `Private Config` | Integer starting at 1. Increase it by 1 whenever the owner updates the agent's context, rules, or setup. |
| `verified_context_version` | `Private Config` | The `context_version` the owner last confirmed, or null. |
| `verified_framework_version` | `Private Config` | The framework `VERSION` the owner last confirmed, or null. A framework upgrade makes it differ from `VERSION`. |
| `last_verified` | `Private Config` | Date the owner last confirmed current processes and pipeline states, `YYYY-MM-DD`, or null. |

When verification is due, list each active company with its Stage and Status, ask the owner to confirm or correct them and to confirm current processes, and wait for the answer before relying on saved pipeline states.

## Keeping the schema current

- When the owner changes a preference, update the matching field in its storage tier and confirm the change with the owner.
- When the owner changes context, rules, or setup, increase `context_version` and run the context verification check before relying on saved processes or pipeline states.
- When a new field is needed, add it here with its storage tier before relying on it.
- Before sharing any copy of this repository, check that it still contains placeholders only.
