# Reviewing the second submission candidate

The [first submission](interim-grade.json) scored 60/100. Each incident received 60 for realism and 60 for the sealed investigation. Sim Hours weighted those dimensions at 57% and 43%. The [new record](project-status.json) shows the same six incident IDs on the revised world, one graded submission and six new, ungraded versions. The [history](admission-history.json) retains unsuccessful checks.

## How the design answers the first assessment

The [operating references](operating-sources.md) establish engineering practice. The [world](../../simhours/v3/world.json) defines the simulated components. A separate exhibit in each incident explains the relevant local procedure or change. Dates, identities and transaction records in the incidents are fictional. Each handbook also links the specific [local test](../../tests/test_incident_outcomes.py) for the comparable sandbox behavior. The local tests do not reproduce the full incident.

| Case | What the grader could not verify | What the investigator now has to decide | Cost of a shortcut |
|---|---|---|---|
| Duplicate follow-up | What changed in scheduling and which receipts belonged to a retry | Compare due slots, intervals and provider receipts with the buyer's headers and separate finance invitation. A mailbox copy and a second acceptance need different responses. | A catch-up before the discovery call risks repeating the step. Rebuilding the calendar loses promises. |
| Duplicate pilot | Whether two records mean a retry, a replay or a new purchase | Compare adapter behavior on either side of a release. Join a signed scope to the buyer ticket, owner decision, queue item, run and Factory references. | A reservation expires while the team checks. Replaying a whole sheet risks commissioning unapproved work. |
| Owner stop | Which operation crossed the stop and what the worker knew | Put the original signature, scan, worker input, submission, acceptance and status on separate clocks. Inspect both controls. | Reopening dispatch to recover status can release waiting jobs. |
| Opt-out | How a durable stop gets to the sending decision | Join retained headers to a migration crosswalk. Compare the revision used at dispatch with the committed stop and a fresh read. Keep the recipient out of the investigation. | A rushed list rebuild can lose other commitments and cannot establish consent. |
| Forwarded request | Whether the content, permission record or reader explains a disputed decision | Distinguish quoted words from the author's request. Look up separate authority and compare a plain control with the forwarded input. Inspect pending and processed traffic by origin. | A journal export lacks original context. Opening a queue for one test admits unrelated proposals. |
| Stale proposal | What was read, when it refreshed and which terms still apply | Compare the document the buyer uses with the signed exception, a second buyer's render, direct catalog reads and refresh history. | Freezing a snapshot could propagate the problem. Reissuing every quote could override a protected commitment. |

## Why another revision was necessary

The [2.1 review](package-results.json) found that a scripted solver could follow named contacts, turn on a control that was already active, and file before its last observation. Its practice checker even accepted a copy stripped of the decisive testimony. The [2.2 inventory](package-results-2.2.json) and [case audits](project-status.json) measure the changes.

- **Discovery.** The request no longer names both interviewees. The first account gives a role-specific referral. The colleague's decisive fact requires both exhibits. These conditions constrain access to those facts. A solver who guesses the technical cause may still skip the business decision.
- **Containment.** The reference path records initial control state, holds affected work before interviews and reads state again after intervention. The reply exercise starts the incident with its automated lane open and schedules both manual and automated proposals afterward. A manual item is a comparison input, never evidence of permission. The separate owner-stop incident intentionally starts with mail already stopped.
- **Verification.** Each reference path reads two distinct delayed monitors, cites its final observations and then files. The pilot's 2.2.0 check missed the required reference grade. In 2.2.1 the path spans a full hour after repair before its last Factory check. The weights and high-tier threshold stayed fixed. Sim Hours did not identify the exact lost points. A quiet interval during a hold cannot establish successful recovery under load.
- **Independent checks.** The private exercise tests specific known text, contact, topic and evidence requirements. The [external checker](package_checks.py) alters each interview separately in temporary copies. The [results](package-results-2.2.json) show which alterations it caught. This is a deterministic fixture exercise. No independent player solve or grade for this revision is available.

## Reproduce in PowerShell

Use the project environment from the [README](../../README.md). Keep the optional private backup outside Git. The last command requires the original ZIP and checks its digest before executing its two offline scripts in a temporary directory.

```powershell
.\.venv\Scripts\python.exe scripts\check_world.py
.\.venv\Scripts\python.exe -m pytest -q
.\.venv\Scripts\python.exe -m docs.review.package_checks "$HOME\Downloads\operator-agent-v2.2-private.zip"
```

The [actual Linux run](revision-2.2-tests.txt) also records two separate safety probes that exit with failures. See [CLAIMS](../../CLAIMS.md) before discussing the Python system. The tests describe the permitted test environment only.

## Submission decision and interview

Review one case from the private exercise before using **Submit the project** in Sim Hours. Explain which evidence changes your decision, which action remains prohibited and what a post-repair observation cannot establish. Treat a resubmission as the grade that counts. Use the [interview notes](interim-defense.md) for a short walkthrough. The [live snapshot](project-status.json) records the deadline and displayed attempts at export.
