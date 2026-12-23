# Revision 3.0 | What to check before another submission

**Status, 23 December 2026.** [Sim Hours](project-status.json) admitted all six version 3.0.0 scenarios against the unchanged world 2.0.0. The [last graded project](attempt-two.json) earned 66. This revision has no grade. The assignment deadline is 20:00 UTC on Wednesday, 23 December, or 23:00 in Addis Ababa.

## What changed after the second grade

Every incident earned 60 for realism. Two earned 100 for their sealed design. I kept the answer keys and rubrics for those two intact, including their investigation paths. I changed their public evidence. In the other four, each of the four milestones now uses separate exhibits. The fixes, containment objectives, thresholds and weights remain the same. See the [previous snapshot](revision-2.2.json), [current snapshot](project-status.json) and [original feedback](attempt-two.json).

| Incident | Evidence a solver can now inspect | What the review challenged |
|---|---|---|
| Double follow-ups | Business slot, job intervals, transport event and message identifiers | Distinguish two executions from repeated notifications. A partial interval cannot verify a later sweep. |
| Duplicate pilot orders | A ticket index available at the desk, release records, timeout pairs and order status | Establish purchase scope independently from accepted order count. A replay is a risky proposal, never a status query. |
| Owner stop | Release decisions, independent channel states, worker handles and a dated translation record | Compare authorization at dispatch to a direct read from before pickup. A late status receipt and a new request require different responses. |
| Opt-out | Envelope status, route directory, permanent person-level stop and an independent earlier read | Resolve the complaint with existing records. A reading time does not establish dispatch time. Keep the original recipient out of the investigation. |
| Forwarded request | Plain and forwarded comparisons, cutover times and intake origin | A proposal route cannot establish owner approval. Preserve disputed history for reconciliation. |
| Stale pricing | Customer files, independent render comparison, source revisions and refresh history | A previous commitment, a new proposal and another buyer's draft need distinct checks. A price freeze could propagate the issue. |

## Where the evidence appears

The public summary and brief identify four records. The short desk procedure appears first in the authored evidence, followed by the late confirmation, first monitor and operating references. The solver should check initial state and contain the affected work immediately. These are lookup aids, not a recommended execution order.

| ID | Purpose | Availability |
|---|---|---|
| `ev-desk` | Local operations and scope | At the incident page |
| `ev-confirm` | Second monitor, with its release time in the brief | 13:00 for pilot orders, 12:35 for the other five |
| `ev-watch` | First dynamic observation | 12:20 |
| `ev-practice` | Source-specific support and local engineering links | At the incident page |

Times are virtual. [Engineering references](operating-sources.md) support particular patterns. The fictional deadlines, people, records and timings remain test fixtures. The grader may receive a different presentation. Source order does not guarantee display order. A missing sample leaves recovery unresolved.

## What the tests establish

- [Public evidence inventory](project-status.json) checks every submitted draft's public source against the manager outline using its version hash. The 112 entries matched on ID, release time, title and generator. The outline does not include every body or runtime value.
- [Fifty negative controls](challenge-3.0.json) use separate in-memory copies to remove a record, change a monitor time, strip sources or a brief pointer, remove waits or citations, and substitute an unsafe action. The four redesigned cases also test a late pressure message and reused milestone evidence.
- [Six timeline checks](timeline-3.0.json) change one operational fact in each synthetic case. They test interval overlap, run identity, control ordering, envelope routing, the plain control and the comparison quote. These are targeted consistency checks. They cannot establish every detail of the simulator.
- [Interview tests](decision-checks.json) and [archive mutations](package-results-3.0.json) separately check role, disclosure topics, record requirements and selected testimony. They do not reproduce a conversation with a human player.
- [Repository and safety checks](revision-3.0-tests.txt) retain the two failing application probes. The runtime remains in test mode. See [CLAIMS](../../CLAIMS.md).

## Reproduce in Windows PowerShell

From the repository root with dependencies installed, run the following. The third command is optional and requires the original private archive outside the repository. It verifies the ZIP digest before running the archived inspection scripts on a temporary copy.

```powershell
.\.venv\Scripts\python.exe scripts\check_world.py
.\.venv\Scripts\python.exe -m pytest -q
.\.venv\Scripts\python.exe -m docs.review.package_checks "$HOME\Downloads\operator-agent-v3.0-private.zip"
```

The private archive includes PUBLIC-REVIEW.md, a public-material exercise without the solution, alongside separate private walkthroughs. Do not put the archive in Git or upload it as a submission.

## Interview defense

**Why did admission and grading diverge?** The reference investigator could find every required record in version 2.2. The grader still questioned their visibility and the connection to practice. Version 3.0 states the evidence IDs, times and supporting practice in the public task itself. I can verify the stored materials and the reference path. I cannot verify the grader's private input or guarantee a score.

**What is the business trade-off?** Holding uncertain work can cost a build slot. Repeating a release can create an obligation the customer never authorized. Keep accepted work traceable, poll status without resubmitting and take unresolved purchases back to the owner.
