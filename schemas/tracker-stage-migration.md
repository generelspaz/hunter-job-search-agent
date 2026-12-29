# Migrating an existing tracker to Stage tracking

Use this note when an existing master tracker has no `Stage` column, or when its `Status` column holds values other than `Idle` and `Active`, such as `Rejected`, `Screen scheduled`, or `Interview`.

## What changes

- `Status` keeps its original meaning and has only two values:
  - `Idle`: the application was submitted and no real person has responded. Automated confirmations, assessments, and automated rejections leave it `Idle`.
  - `Active`: a human recruiter or hiring team member has responded.
- `Stage` is a new column, tracked separately from `Status`. It records how far the process has gone. Allowed values:
  - `Applied`
  - `HR / Recruiter Screen`
  - `Hiring Manager Interview`
  - `Technical Interview`
  - `Final Loop`
  - `Offer`
  - `Rejected after HR Screen`
  - `Rejected after Interview`
  - `Rejected (no interview)`
  - `Withdrawn`
- The HR or recruiter screen stays separate from hiring manager and technical interviews, so a summary can show how many companies stopped at the screen and how many reached an interview.
- Rejections are split three ways: after the HR screen, after an interview, and with no interview at all.

The columns and allowed values are defined in [`application-tracker.schema.json`](application-tracker.schema.json), and [`application-tracker.template.json`](application-tracker.template.json) shows the column headers with generic example rows.

## Steps

1. Back up the tracker, for example by duplicating the sheet or exporting it.
2. Add a `Stage` column next to `Status`. Do not rename or remove existing columns.
3. Export the tracker as CSV or JSON and ask the migration helper for proposed values:
   ```bash
   python3 scripts/pipeline_state.py migrate tracker-export.csv --output migrated-tracker.json
   ```
   The helper reads the old `Status`, `Stage`, `Notes`, and `Next Step` text and proposes a `Stage` and a normalized `Status` for each row. It lists every row it changed.
4. Review the proposed values with the owner, row by row. The helper guesses from text, so it can be wrong. For example, a row marked only `Rejected` with no notes becomes `Rejected (no interview)`, which is wrong if the owner had a recruiter screen. Ask the owner about any rejection where it is unclear whether a person was involved, and whether that person was a recruiter or an interviewer.
5. Write the confirmed `Status` and `Stage` values back to the tracker. Move any stage detail that lived in `Status` into `Stage`.
6. Validate the result:
   ```bash
   python3 scripts/pipeline_state.py validate migrated-tracker.json
   python3 scripts/pipeline_state.py summary migrated-tracker.json
   ```
7. Record the migration as a context change: increase `context_version` in the owner's private context state, then ask the owner to verify current processes and pipeline states before relying on them. See the context versioning section of [`../agent/memory-schema.md`](../agent/memory-schema.md).

## Mapping guide

| Old value or note | Proposed Status | Proposed Stage |
| --- | --- | --- |
| `Idle`, submitted, automated confirmation only | `Idle` | `Applied` |
| `Active`, recruiter replied, screen scheduled | `Active` | `HR / Recruiter Screen` |
| Hiring manager call or interview | `Active` | `Hiring Manager Interview` |
| Technical screen, coding, or system design interview | `Active` | `Technical Interview` |
| Final round, panel, loop, or onsite | `Active` | `Final Loop` |
| Offer received | `Active` | `Offer` |
| Rejected after a recruiter or HR screen | `Active` | `Rejected after HR Screen` |
| Rejected after a hiring manager, technical, or final interview | `Active` | `Rejected after Interview` |
| Automated rejection, no human contact | `Idle` | `Rejected (no interview)` |
| Withdrawn by the owner | Keep the prior `Idle` or `Active` | `Withdrawn` |
