# Routine: Weekly Job-Hunt Retrospective

**Schedule:** weekly on `<YOUR_RETRO_DAY>` at `<YOUR_RETRO_TIME>` `<YOUR_TIME_ZONE>`
**Mode:** unattended analysis and report. Drafts only; nothing is sent.

## Purpose

Review the week's job search and explain what is working, what is not, and what to change, because response patterns shift over time.

## Configuration (placeholders)

| Setting | Placeholder |
| --- | --- |
| Master tracker sheet | `<YOUR_TRACKER_SHEET_ID>` |
| Application email inboxes | `<YOUR_APPLICATION_INBOXES>` |
| Minimum base pay | `<YOUR_BASE_FLOOR>` |
| Public portfolio repositories | `<YOUR_PUBLIC_PORTFOLIO_REPOS>` |
| Local traffic history file | `<YOUR_TRAFFIC_HISTORY_CSV>` (for example `github-traffic-history.csv`, kept outside the repository) |

## Steps

1. Read the master tracker and both application inboxes for the past 7 days.
2. Count applications sent this week and in total, human responses, screens and interviews, assessments, and rejections. Separate automated rejections from rejections after human contact.
3. Group outcomes by role level, role type, application channel or ATS, domain match, and company type. Note small sample sizes instead of overstating patterns.
4. Check for loose ends: applications missing confirmation, incomplete portal submissions, stale active threads, and tracker rows with inconsistent statuses.
5. Take the weekly GitHub traffic snapshot (see [GitHub traffic snapshot](#github-traffic-snapshot)).
6. Write the retrospective:
   - **Summary:** the week's numbers.
   - **What's working:** patterns with human responses, with the evidence.
   - **What isn't working:** patterns with no responses or rejections, with the evidence.
   - **Portfolio traffic:** views, unique visitors, and clones per repository, notable spikes compared with earlier snapshots, and any ATS or email referrers.
   - **For next week:** 2 to 4 specific changes to consider.
   - **Upcoming:** scheduled calls and interviews, with times in the owner's time zone.
7. Include any interview feedback logged during the week.
8. Deliver the retrospective to the owner in chat.

## GitHub traffic snapshot

GitHub keeps repository traffic data for a rolling 14 days only. Recording a snapshot every week keeps a longer history for the retrospective.

1. For each repository in `<YOUR_PUBLIC_PORTFOLIO_REPOS>`, read the last 14 days of traffic from GitHub's native Traffic API. The endpoints require push access to the repository, so use the owner's existing authenticated GitHub access:
   - `GET /repos/{owner}/{repo}/traffic/views` for views and unique visitors, per day and in total.
   - `GET /repos/{owner}/{repo}/traffic/clones` for clones and unique cloners, per day and in total.
   - `GET /repos/{owner}/{repo}/traffic/popular/referrers` for the top referring domains.
2. Append one row per repository to the local file `<YOUR_TRAFFIC_HISTORY_CSV>`. Create the file with a header row if it does not exist, and never rewrite earlier rows. Suggested columns:
   `snapshot_date,repo,window_start,window_end,views,unique_visitors,clones,unique_cloners,top_referrers`
   Store `top_referrers` as a semicolon-separated list such as `github.com:12;google.com:3`.
3. Compare this week's snapshot with earlier rows. Flag notable spikes, such as views or unique visitors well above the recent weekly level, and name the days they happened.
4. Flag referrers that suggest a recruiter or hiring team opened the portfolio, such as applicant tracking systems (`greenhouse.io`, `ashbyhq.com`, `lever.co`) or webmail domains. Treat these as signals to mention, not proof of who visited, because the API reports domains only.
5. If a repository returns an error or no access, record that in the retrospective and continue with the others.

Keep portfolio links on job applications direct. Do not add link shorteners or UTM tracking redirects, because some ATS forms and recruiters treat redirected links with suspicion. The native traffic data is enough to see whether portfolio interest lines up with applications.

## Human-in-the-loop

- The routine recommends changes; the owner decides which to adopt.
- Any follow-up or nudge it suggests is a draft for the owner to review, never a sent message.
- Tracker corrections that change a status the owner set are proposed, not applied silently.
- The traffic snapshot is read-only. It never changes repository settings, visibility, or content.
