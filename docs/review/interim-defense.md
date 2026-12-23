# Parrot interview brief

**What is the business problem?** My operator helps a delivery business find qualified conversations. A technical sponsor can explain a painful backlog while someone else controls the budget. Before offering a pilot I need the right decision maker, current terms, permission to contact and a way to deliver the work safely. The [market cards](../../simhours/v3/WORLD_DESCRIPTION.md) show who can answer each question.

**What does Sim Hours do?** It stages incidents in a [simulated system](../../simhours/v3/world.json). A solver interviews stakeholders, checks evidence and chooses an intervention. The [admission record](project-status.json) shows which versions passed. The Python [executor](../../core/executor.py) has a separate test suite. Admission gives no runtime performance or grading result.

## Safety core defense

**Why put the check and the intent in one transaction?** Two workers can both see one free pilot slot. If each checks first and records later, both order. Taking the write lock before the check means the second worker sees the first one's intent. The [race test](../../tests/test_consent_and_retries.py) fails when that lock is taken late.

**Why not simply retry when a receipt is missing?** A missing receipt can mean "never sent" or "sent, and the answer was lost". I record the moment of dispatch. Work that was never dispatched is retried through the gate. Work that was dispatched waits for the owner. A late follow-up costs less than a duplicate order.

**Why does a stop request work during a pause?** A pause exists to protect people from us. Refusing to record "do not contact me" does the opposite. Only that one tool is exempt, and the exemption is in code so a registry edit cannot extend it to mail.

**What did testing the tests show?** Each control was disabled in turn. Two removals went unnoticed at first, so direct tests were added. One of those exposed a real key collision between two roles.

**What does this not prove?** It covers a sandbox. The [open list](../../CLAIMS.md) includes free-text product limits, pattern-based stop wording and untested real services.

## Revision 3.0 defense

**What did you learn from 66?** In the [second assessment](attempt-two.json), two investigations reached 100 on sealed design while realism stayed at 60 in every case. Earlier admission established that the reference path worked. It did not show what evidence a new solver or the grader could see. I kept the two strong investigations and added an explicit map from each symptom to a record and an engineering source.

**Can you defend one change?** A support desk may try replaying a release to recover a timeout. The revised ticket index lets a solver test whether the purchase, run and order reference match before doing anything irreversible. I can query status under a hold. I need independent authority for additional work.

**What did you verify?** I compared the saved [versions and outlines](project-status.json), tested [broken investigation paths](challenge-3.0.json) and changed [one case fact at a time](timeline-3.0.json). These checks cannot predict a grade or establish real service behavior. The [review](revision-3.0.md) explains the remaining uncertainty.

## Previous revision 2.2

**Why did six admitted cases still earn 60?** My [first grade](interim-grade.json) assessed operational realism and the quality of the hidden investigation. A compiling story alone could not show which receipt belonged to which purchase. I now ask the investigator to reconcile two accounts with an operational record before making a business recommendation. The [case comparison](revision-2.2.md) maps each criticism to that decision.

**What broke when I challenged my own design?** In the [prior exercise](package-results.json), the practice checker accepted missing testimony. Also, none of the explicit reply traffic matched the automated hold. In the [revised exercise](package-results-2.2.json), changing one account, topic or evidence requirement at a time causes a failure. The [new schedule](revision-2.2.json) includes both routes. These checks do not establish that a player will interview both buyers or that a human would find every case challenging.

**What would I tell the owner?** I would preserve accepted receipts and check status while new dispatch is held. That may cost a build slot. A second notice alone does not establish a second sale. I would ask the owner to reconcile any disputed acceptance before releasing more work. The [Factory references](operating-sources.md) and [known implementation gaps](../../CLAIMS.md) explain why.

## Earlier revisions

**What did the first score teach you?** The [first grade](interim-grade.json) was 60/100 even with a green checklist. I needed a way to disprove a plausible alternative and a specific reason to hesitate before a risky shortcut. The [comparison table and references](operating-sources.md) show what the investigator can check in each case.

**Show one decision.** A second Factory notice could mean a delayed notification, a retry or a separate purchase. Ask who signed for the work, compare that scope against the release and check the order and run identities before requesting anything else. In [Factory v1](prior-work.md), an accepted request may still be running. Protecting the customer from a second order can cost a delivery slot.

**What broke in 2.0?** In three [initial checks](admission-history.json), the scripted investigator ran out of virtual time after filing the finding. I reduced idle waits and kept the interviews, containment actions and follow-up reads. The [2.0 record](revision-2.0.json) shows all six checks passed. The [test log](revision-tests.txt) also shows why I would keep the operator in test mode.

**What changed my mind about readiness?** In 2.0 my investigator could collect every milestone record before speaking to a buyer. The [revised paths](revision-2.1.md) ask two buyers for evidence after a targeted record check. I can vary either buyer’s statement in the private exercise and explain what that changes. Holding the affected work has its own checks. I also check a later observation and name the remaining uncertainty.

**What did the new checks catch?** A pilot reference run missed its expected grade. A simple strategy did too well on the owner stop. I changed the timing of the first investigation and required a stronger diagnosis for the second. Both revised cases passed. The [check history](admission-history.json) retains the failures and the [local run](revision-2.1-tests.txt) distinguishes the six sandbox outcomes from open defects.

**What remains uncertain?** A fixed exhibit can explain a timeline without measuring it. A scripted solution can succeed without establishing difficulty for a new player. The [current limitations](../../CLAIMS.md) distinguish those questions from the behavior of the operator.

## Three design decisions

1. **Make the buyer matter.** Ask Tallyhop’s technical sponsor what broke and ask the budget holder whether work can start. When spending is frozen, keep the conversation technical and defer the commitment. The [buyer records and decision paths](../../simhours/v3/world.json) separate need, authority and timing.
2. **Keep authority outside the reply.** The [agent definitions](../../registries/agents/) describe separate contexts. The lead delegates work. One [policy implementation](../../core/policy.py) checks authority. Passing a request between specialists can cost time and lose context, so the system should carry the owner decision, recipient and product version rather than rely on a paraphrase.
3. **Check at the point of action.** A periodic offer refresh helps with drafting. Check the current registry again before dispatch. The world shows separate mail and pilot controls. Use an existing receipt to resolve uncertainty before retrying. The [recovery tests](../../tests/test_policy_recovery.py) cover local cases. The [attack tests](../../tests/test_consent_and_retries.py) add racing workers and fresh services.

## Practice the six incidents

For each row, explain what the buyer experienced, which records you would compare, the cost of a safe response and which result still needs a runtime test. The [scenario index](project-status.json) gives the titles, versions, checks and counts. The table describes how to discuss the incidents without publishing the sealed solutions.

| Incident | Question to investigate | Business trade-off | Evidence still needed |
|---|---|---|---|
| Duplicate follow-up | Did the same person receive two messages or just see two copies of a thread? | Delay the next contact to protect trust. | One outbound effect through a complete restart. |
| Old quote | Did the customer receive an obsolete offer or an approved exception? | Rechecking terms can delay a quote. | Inspect the very next outgoing terms after a registry change. |
| Ignored opt-out | Did permission change before the message left? | Pausing a campaign delays unrelated leads. | No further delivery after durable suppression across restarts. |
| Duplicate pilot | Was there a second purchase or a second receipt for one purchase? | Checking status costs time and avoids commissioning work twice. | Durable Factory receipts across a new service process. |
| Owner stop | Was the pilot already accepted when the owner paused both channels? | Holding valid orders protects the owner while the timeline is reconciled. | Measure stop latency and in-flight effects on both paths. |
| Forwarded instruction | Who actually approved the new recipient? | Asking for confirmation adds friction and protects the thread. | A model-driven quarantine test and review of earlier entries. |

**What broke during authoring?** An early hold check also failed on a healthy simulation. That made it unreliable for diagnosis. The current case separates the stopped mail channel from pending pilot permissions. In the reply case, earlier entries stayed wrong after the reader changed. The current check addresses future compatibility. The [failure record](admission-history.json) and [limitations](../../CLAIMS.md) preserve both qualifications.

**What would I demonstrate next?** Run the [PowerShell checks](../../README.md), compare a local approval and retry trace with the incident model, then test a fresh restart with durable sandbox receipts. The [Week 1 and Week 2 review](prior-work.md) explains what is actually verified about routing and the Factory contract.
