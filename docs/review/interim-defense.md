# Parrot interview brief

**What is the business problem?** My operator helps a delivery business find qualified conversations. A technical sponsor can explain a painful backlog while someone else controls the budget. Before offering a pilot I need the right decision maker, current terms, permission to contact and a way to deliver the work safely. The [market cards](../../simhours/v3/WORLD_DESCRIPTION.md) show who can answer each question.

**What does Sim Hours do?** It stages incidents in a [simulated system](../../simhours/v3/world.json). A solver interviews stakeholders, checks evidence and chooses an intervention. The [admission record](project-status.json) shows which versions passed. The Python [executor](../../core/executor.py) has a separate test suite. Admission gives no runtime performance or grading result.

## Three design decisions

1. **Make the buyer matter.** Ask Tallyhop’s technical sponsor what broke and ask the budget holder whether work can start. When spending is frozen, keep the conversation technical and defer the commitment. The [buyer records and decision paths](../../simhours/v3/world.json) separate need, authority and timing.
2. **Keep authority outside the reply.** The [agent definitions](../../registries/agents/) describe separate contexts. The lead delegates work. One [policy implementation](../../core/policy.py) checks authority. Passing a request between specialists can cost time and lose context, so the system should carry the owner decision, recipient and product version rather than rely on a paraphrase.
3. **Check at the point of action.** A periodic offer refresh helps with drafting. Check the current registry again before dispatch. The world shows separate mail and pilot controls. Use an existing receipt to resolve uncertainty before retrying. The [recovery tests](../../tests/test_policy_recovery.py) cover local cases. [Known gaps](../../CLAIMS.md) include concurrent work and fresh service restarts.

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
