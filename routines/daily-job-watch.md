# Routine: Daily Job Watch

**Schedule:** weekdays at `<YOUR_WATCH_TIME>` `<YOUR_TIME_ZONE>`
**Mode:** unattended. Read, research, and report only. No applications, emails, or account creation.

## Purpose

Find new roles that fit the owner's criteria, verify them, and present a short list for the owner to choose from.

## Configuration (placeholders)

| Setting | Placeholder |
| --- | --- |
| Target titles and levels | `<YOUR_TARGET_TITLES>` |
| Target locations and remote preference | `<YOUR_TARGET_LOCATIONS>` |
| Minimum base pay | `<YOUR_BASE_FLOOR>` |
| Companies or industries to skip | `<YOUR_EXCLUSIONS>` |
| Master tracker sheet | `<YOUR_TRACKER_SHEET_ID>` |
| Seen-roles list | `<YOUR_SEEN_LIST_LOCATION>` |
| Application email inboxes to check | `<YOUR_APPLICATION_INBOXES>` |

## Steps

1. Read the master tracker and the seen list so already-known roles are not reported again.
2. Search employer applicant tracking systems directly (Greenhouse, Ashby, Lever, Workday, SmartRecruiters, and similar), plus job boards and web search, for the target titles in the target locations.
3. Pace requests with pauses between pages so boards do not rate-limit the search.
4. If a site asks for a fresh login, skip it and note it in the report. Do not try to sign in unattended.
5. Deduplicate results against the tracker, the seen list, the watch queue and its monthly archives, and each other. When the job watch runner is used, pass the queue directory with `--queue-dir` and, if the tracker is kept outside the seen list, an application history snapshot with `--history` (see [Duplicate checks](../scripts/job-watch/README.md#duplicate-checks)).
6. Open each candidate on the employer's own posting. Drop roles that are closed, duplicates, outside the target locations, or whose posted base pay is below `<YOUR_BASE_FLOOR>`. Say when pay is not posted.
7. Drop pure hands-on individual contributor postings unless the owner has asked to see them. Keep high-fit leadership and architecture roles.
8. Apply the freshness rules. Record the posted date of each remaining role. Prioritize net-new postings from the last 24 to 72 hours. Keep postings between 3 and 14 days old, listed after the fresh ones. Drop cold postings older than 14 days unless the role is a standout fit or there is a warm recruiter contact, and say which exception applies when one is kept.
9. Check the application inboxes for new replies, interview invites, assessments, and rejections. Update tracker statuses:
   - Keep submitted applications `Idle` until a real person responds.
   - Move a row to `Active` when a human recruiter or hiring team member responds.
   - Update the separate `Stage` field: `Applied`, `HR / Recruiter Screen`, `Hiring Manager Interview`, `Technical Interview`, `Final Loop`, or `Offer`. Keep the HR or recruiter screen distinct from hiring manager and technical interviews.
   - Mark rejections by Stage: `Rejected after HR Screen`, `Rejected after Interview`, or `Rejected (no interview)` when no human was involved. Mark roles the owner dropped as `Withdrawn`.
10. Add new roles that were found to the seen list.
11. Report to the owner: verified new matches ordered newest first, with the posted date, employer link, pay, location, and why each fits; pipeline updates, with each Stage counted separately; and any sites skipped. If nothing clears the bar, say so briefly.

## Human-in-the-loop

- The routine never applies, submits, sends, or replies.
- Choosing roles to pursue is the owner's decision.
- If a rejection followed a human screen or interview, the routine may prepare a feedback request draft for review (see `skills/post-rejection-feedback`), but never sends it.
