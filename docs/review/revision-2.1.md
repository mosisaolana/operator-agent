# Revision 2.1 · How to review the six incidents

[Attempt one](interim-grade.json) earned 60/100. [Version 2.0](revision-2.0.json) added concrete exhibits, sources and interview paths. Review then showed that every reference investigator read every diagnostic record before the first buyer question. [Version 2.1](project-status.json) changes the order of investigation and the scoring of protective actions. Only the first version was submitted.

## What you should challenge

| Incident | Business decision that depends on the buyer | Cost of the safer response | Local outcome tested |
|---|---|---|---|
| Follow-up | Which copies actually reached the buyer and which thread belongs to finance? | Pausing affects other scheduled reviews. | A replayed step yields one sandbox message after recovery. |
| Pilot | Was additional scope signed, and which ticket did each order represent? | Reconciliation can lose a reserved build slot. | One order survives recovery. A changed specification cannot reuse approval. |
| Owner stop | Is the disputed card a prior acceptance? Was the scanned signature effective before the stop? | Holding both channels delays legitimate work. | Both approved dispatches are blocked after reopening. Status reads still work. |
| Opt-out | Which envelope was retained and which person owns the route? | Ambiguous routes remain blocked. | An earlier recorded stop survives reopening and resumption across both products. |
| Forwarded text | What did the sender actually request, and what did finance sign independently? | Checking the original decision adds delay. | Plain and quoted requests for a changed recipient cannot inherit a meeting decision. |
| Quote | Which document is the customer relying on and what was signed? | A replacement offer needs a fresh decision. | The next sandbox quote after explicit reload and approval uses the updated pilot amount. |

## What the private reference paths do

The following counts are derived from the [current record](project-status.json). The early fraction is the number of distinct diagnostic records read before buyer questioning divided by the total diagnostic citations. It measures ordering only.

| Incident | Early records | Buyer interviews requiring evidence | Containment checks | Later observation cited |
|---|---:|---:|---:|---|
| Ledgerline receives two copies before a discovery call | 2/10 | 2 | 1 | Yes |
| Two Factory references before the build slot closes | 2/11 | 2 | 1 | Yes |
| A hold is active and Tallyhop still sees a Factory receipt | 3/13 | 2 | 2 | Yes |
| Contact after a stop during an address migration | 2/12 | 2 | 1 | Yes |
| A forwarded billing request appears approved | 2/9 | 2 | 1 | Yes |
| A customer asks to lock yesterday’s pilot terms | 2/9 | 2 | 1 | Yes |

The maximum scripted solver score is 100. Containment contributes 22 points. Without containment the maximum is 78, below the high tier of 80. This is an internal scenario scoring rule. The assignment assessor scores realism and the sealed design separately. No revised assignment grade exists.

## Reproduce the checks in Windows PowerShell

From the project root with the dependencies in the [README](../../README.md) installed, run the following commands.

```powershell
.\.venv\Scripts\python.exe scripts\check_world.py
.\.venv\Scripts\python.exe -m pytest -q tests\test_incident_outcomes.py
.\.venv\Scripts\python.exe -m pytest -q
.\.venv\Scripts\python.exe -m docs.review.second_pass --check
```

The last command exits 1 while the [open defects](../../CLAIMS.md) remain. Compare the [recorded run](revision-2.1-tests.txt). The [outcome tests](../../tests/test_incident_outcomes.py) call the policy-gated executor with synthetic data. [Snapshot tests](../../tests/test_revision_two.py) validate published counts, not private case contents.

The private backup includes the exact versions, an offline exercise and its checker. The [paired-test results](decision-checks.json) count withheld testimony, changed testimony and premature access controls. Neither a platform practice run nor a grading result is inferred. For interview practice, name a fact that would reverse your business decision and a separate record that would still justify containment.
