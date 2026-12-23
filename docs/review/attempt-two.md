# Operator Agent | Attempt 2 review

**Recommendation for Mosisa Olana** — Keep the 66/100 submission in place while checking how Sim Hours presents evidence. The next revision should give the reader a way to verify each claim directly in the scenario. Do not spend another attempt on wording alone.

[Attempt 2 record](attempt-two.json) · [Attempt 1](https://github.com/mosisaolana/operator-agent/blob/5f743118098eaee8976cbc267038bc945b521f5b/docs/review/interim-grade.json) · [Reviewed release](https://github.com/mosisaolana/operator-agent/tree/5f743118098eaee8976cbc267038bc945b521f5b) · [Local claims update](../../CLAIMS.md)

## What earned the six points

The rubric stayed the same. Realism, weighted at 57%, held at 60 across all six incidents. The sealed investigation, weighted at 43%, rose from 60 to 73.33. Two cases improved to 100 on that dimension. Four stayed at 60. The platform recorded 66 overall with no cap. Admission remained green. Sim Hours showed no player runs in the submitted record.

| Incident | Version | Realism | Sealed | Distinct milestone IDs for evidence | Confirmation opens | Source position | Outline position |
|---|---|---:|---:|---:|---|---:|---:|
| Double follow-ups | 2.2.0 | 60 | 100 | 12 | 12:35 | 20 / 20 | 3 / 20 |
| Duplicate pilot orders | 2.2.1 | 60 | 60 | 13 | 13:00 | 19 / 19 | 4 / 19 |
| Owner stop | 2.2.0 | 60 | 60 | 15 | 12:35 | 19 / 19 | 4 / 19 |
| Opt-out | 2.2.0 | 60 | 60 | 14 | 12:35 | 23 / 23 | 4 / 23 |
| Forwarded instruction | 2.2.0 | 60 | 100 | 13 | 12:35 | 19 / 19 | 2 / 19 |
| Stale price | 2.2.0 | 60 | 60 | 11 | 12:35 | 19 / 19 | 2 / 19 |

Times are virtual. The last two columns give the position of `ev-confirm` among the public evidence items. The source and outline order differ. Neither establishes which items the AI grader received.

## The discrepancy worth raising

The grade describes missing or truncated evidence. I checked each submitted hash against the Sim Hours authoring source and public scenario outline. The projected evidence list contained every milestone reference in all six cases. The private backup's sealed and rubric digests matched Sim Hours. In the saved reference paths, all required exhibits were read and cited before the finding. Explicit waits put the reads at or after their availability times. This was a static check of the referenced files. There was no independent player replay or inspection of the AI grader's input.

For stale pricing, the complete stored `ev-desk` procedure has 284 characters. Its outline gives the title and generator. The confirmation appears last in the stored source and second in the outline. In the pilot scenario the final observation opens at 13:00, a full virtual hour after the page. In the other five cases it opens at 12:35. A time alone in the brief can leave a reader unsure which record to seek.

**Question for the tutor**

> In the graded 2.2 versions, Sim Hours lists ev-confirm in all six public outlines, but the feedback flags missing evidence and a truncated ev-desk. Which view, time window and source fields does the AI grader receive, and how should we expose delayed evidence and practice references so it can verify them without revealing the answer?

## Changes to test before deciding on another attempt

1. Put the evidence map in the opening brief. Point to `ev-desk` for the local procedure, `ev-practice` for public references and `ev-confirm` for the timed observation. Name the ID, opening time, observable field and fallback if there is no new sample. Keep the diagnosis private.
2. Put each source beside the specific fact it supports. Separate documented product behavior, locally tested behavior and invented exercise records. An external reference cannot prove a fictional timestamp, a private implementation or a simulated customer decision.
3. Keep the two strongest investigations stable. For the other four, introduce one consequential choice that depends on a pair of independently obtainable records. Each new step needs a different decision. Avoid adding more arbitrary steps.
4. Before changing the saved project, have a tester with only the public materials locate each record, explain an alternative cause and identify the cost of a tempting shortcut. Check the monitor after its release time and record the observed fields. A quiet queue while work is blocked cannot prove success after restart.

## Six specific revisions to consider

These are proposals. None is saved to Sim Hours. The linked material describes analogous engineering behavior. All case data and times remain synthetic.

| Incident | Public evidence to place with the symptom | Decision to test |
|---|---|---|
| Follow-ups | [Kubernetes CronJob limitations](https://kubernetes.io/docs/concepts/workloads/controllers/cron-jobs/#job-creation) cover imperfect scheduling. [SendGrid event fields](https://www.twilio.com/docs/sendgrid/for-developers/tracking-events/event) distinguish a message identifier from an event identifier. Show one due slot, job IDs, queue keys and both receipt types. | Preserve the 100-point sealed design. Ask whether two events imply two original sends. |
| Pilot orders | [Factory interface](https://github.com/mosisaolana/verified-delivery-harness/blob/b2622e20151e5a97178df448b7edc22a2135417a/src/harness/server.py#L284-L296), [order handling](https://github.com/mosisaolana/verified-delivery-harness/blob/b2622e20151e5a97178df448b7edc22a2135417a/src/harness/orders.py#L152-L188) and [contract test](https://github.com/mosisaolana/verified-delivery-harness/blob/b2622e20151e5a97178df448b7edc22a2135417a/tests/test_contract_e2e.py#L68-L101) establish the local interface. [AWS retry guidance](https://aws.amazon.com/builders-library/making-retries-safe-with-idempotent-APIs/) distinguishes repeated intent from new intent. Include an accessible ticket-to-release record and the status lookup fields in the public case. | Compare identical order and run identifiers with a separately authorized scope. A different run can change local handling. Show the lost-slot pressure in a dated buyer message. |
| Owner stop | [Celery worker revocation](https://docs.celeryq.dev/en/stable/userguide/workers.html#revoke-revoking-tasks) distinguishes queued and running work. [Azure local caches](https://learn.microsoft.com/en-us/azure/architecture/patterns/cache-aside) explain how different readers can have different views. Separate the committed revision, worker input and acceptance clock. | Remove diagnosis-like labels. Make the investigator distinguish an earlier acceptance with late status from a new dispatch after withdrawal. Show how status can remain available under a hold. |
| Opt-out | [SendGrid suppression documentation](https://www.twilio.com/docs/sendgrid/ui/sending-email/index-suppressions) describes addresses and unsubscribe groups. [SES delivery-delay events](https://docs.aws.amazon.com/ses/latest/dg/event-publishing-retrieving-sns-contents.html) distinguish delivery delay from sending. The permanent person-level lock across aliases is the operator's own stricter rule. | Supply the route map and envelope history without contacting the recipient. Test whether both exhibits can be found before the investigator must act. |
| Forwarded request | [Avro schema resolution](https://avro.apache.org/docs/1.12.0/specification/#schema-resolution) describes defaults for missing fields. [OWASP](https://cheatsheetseries.owasp.org/cheatsheets/LLM_Prompt_Injection_Prevention_Cheat_Sheet.html#remoteindirect-prompt-injection) describes instructions hidden in external data. Show a plain control and a forwarded sample with source and derived states. | Preserve the 100-point sealed design. A journal entry alone provides no authority for a recipient change. |
| Stale pricing | [Stripe quote numbering](https://docs.stripe.com/quotes) distinguishes revisions. [Price management](https://docs.stripe.com/products-prices/manage-prices) explains replacing a price when its amount changes. Put the document revision, catalog reference, read time and approval scope on distinct records. | Use a separate exhibit for each decision. Put a buyer deadline in the public evidence so a campaign freeze has a credible appeal. Do not treat a simulated refresh interval as a Stripe guarantee. |

## Parrot interview defense

The strongest lesson came from the difference between a passing reference path and a fair investigation. I can show that the saved path cited every required record. I still need to show that a person without the solution can discover those records and use them to rule out a competing explanation. For example, a second delivery notice can justify a status lookup. It cannot, on its own, justify commissioning another pilot.
