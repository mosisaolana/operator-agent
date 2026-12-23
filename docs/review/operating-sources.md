# Evidence for the revised incidents

Use the [first grade](interim-grade.json) to see what was graded. The [current record](project-status.json) describes the next draft. Each case includes a practice reference in its brief and an operating handbook exhibit. The sources below establish which operating patterns are documented and which local files were inspected. Buyer statements, identifiers, change records and times in the simulations are authored examples. They cannot establish what a real deployment did.

## How to investigate

Start by finding two explanations consistent with the first symptom. Identify the record that could separate them. Ask a buyer about the business decision behind that record. Decide what can safely continue during the investigation. After intervening, inspect a new observation and identify any work that still needs the owner.

| Incident | Evidence to compare | Decision under pressure |
|---|---|---|
| Duplicate follow-up | Due slot, queue item, dispatch receipt and mailbox copies | Can a catch-up run proceed before the buyer’s call? |
| Duplicate pilot | Signed scope, release, order and run identity, acceptance time and status | Would another request recover existing work or commission new work? |
| Owner stop | Effective stop, new submissions, earlier acceptances and the worker’s view | Can operations check progress without releasing pending work? |
| Contact after opt-out | Person identity across aliases, durable consent change and permission at dispatch | How can staff verify suppression without contacting that person again? |
| Forwarded instruction | Original scope, quoted content, independent decision and a plain comparison message | Can a billing recipient change just because the thread looks familiar? |
| Old quote | Customer, exception scope, catalog revision, scheduled read and draft provenance | Which commitment must be honored, and which draft needs a new decision? |

## Source index

The documentation describes possible failure modes. The Week 2 links point to the actual Factory interface and tests. The Week 3 links identify the code behind the local probes. Neither the cited vendors nor the simulation supply evidence of production use.

1. [Kubernetes CronJob scheduling](https://kubernetes.io/docs/concepts/workloads/controllers/cron-jobs/#job-creation) — A schedule can create duplicate jobs. Use a stable business step even across different executions.
2. [AWS transactional outbox](https://docs.aws.amazon.com/prescriptive-guidance/latest/cloud-design-patterns/transactional-outbox.html) — Track processed messages at the consumer because publication may repeat.
3. [AWS retry intent](https://aws.amazon.com/builders-library/making-retries-safe-with-idempotent-APIs/) — Compare the caller token and the original parameters before treating requests as interchangeable.
4. [Celery revocation](https://docs.celeryq.dev/en/stable/userguide/workers.html#revoke-revoking-tasks) — Revoking queued work does not by itself stop a task already executing.
5. [Amazon SES subscriptions](https://docs.aws.amazon.com/ses/latest/dg/sending-email-list-management.html) — List membership and topic choices matter. The simulated owner applies a stricter global stop.
6. [Azure cache-aside](https://learn.microsoft.com/en-us/azure/architecture/patterns/cache-aside) — Independent readers can hold stale copies. Compare the committed revision with the view at use.
7. [Apache Avro schema resolution](https://avro.apache.org/docs/1.12.0/specification/#schema-resolution) — A reader can supply its default when a writer lacks the field it expects.
8. [OWASP indirect prompt injection](https://cheatsheetseries.owasp.org/cheatsheets/LLM_Prompt_Injection_Prevention_Cheat_Sheet.html#remoteindirect-prompt-injection) — Email can contain untrusted instructions. Require an independent authority for sensitive actions.
9. [Stripe price lifecycle](https://docs.stripe.com/products-prices/manage-prices) — An amount change can require a new price object. Check which version a quote references.
10. [SQS visibility timeout](https://docs.aws.amazon.com/AWSSimpleQueueService/latest/SQSDeveloperGuide/sqs-visibility-timeout.html) — Work can become visible again after a timeout while its first execution is still uncertain.
11. [Factory v1 MCP](https://github.com/mosisaolana/verified-delivery-harness/blob/b2622e20151e5a97178df448b7edc22a2135417a/src/harness/server.py#L284-L296) — submit_order accepts order_id, kind and optional run_id. Poll order_status by order_id.
12. [Factory order handling](https://github.com/mosisaolana/verified-delivery-harness/blob/b2622e20151e5a97178df448b7edc22a2135417a/src/harness/orders.py#L152-L188) — Changing the run can restart work. Preserve both identifiers during reconciliation.
13. [Factory contract test](https://github.com/mosisaolana/verified-delivery-harness/blob/b2622e20151e5a97178df448b7edc22a2135417a/tests/test_contract_e2e.py#L68-L101) — The test repeats the same submission before polling. A separate change gets a fresh order ID.
14. [Week 3 executor](https://github.com/mosisaolana/operator-agent/blob/da8cc81254d46b67abb3d1e7336aedb230ac909b/core/executor.py#L22-L94) — The Python core records intent, checks receipts and rechecks permission on retry.
15. [Week 3 policy](https://github.com/mosisaolana/operator-agent/blob/da8cc81254d46b67abb3d1e7336aedb230ac909b/core/policy.py#L51-L136) — The gate evaluates structured commercial fields, registry versions and approval matches.
16. [Week 3 sandbox](https://github.com/mosisaolana/operator-agent/blob/da8cc81254d46b67abb3d1e7336aedb230ac909b/services/sandbox/services.py) — The mock stores receipts in memory. The simulation models an interface, not an installed mail provider.
17. [Week 3 consent store](https://github.com/mosisaolana/operator-agent/blob/da8cc81254d46b67abb3d1e7336aedb230ac909b/core/memory.py) — The local suppression record is separate from the replaceable prospect file.
18. [Week 3 approval checks](https://github.com/mosisaolana/operator-agent/blob/da8cc81254d46b67abb3d1e7336aedb230ac909b/core/approvals.py) — The approval covers content and its owner edit, with a registry snapshot.
19. [Week 3 offer change test](https://github.com/mosisaolana/operator-agent/blob/da8cc81254d46b67abb3d1e7336aedb230ac909b/tests/test_core.py#L144-L162) — The test reloads an edited registry and checks a formerly approved quotation.
20. [Retry after a send](https://github.com/mosisaolana/operator-agent/blob/2ea0a916189fa66d205236ece34cdd47a31c7e3f/tests/test_incident_outcomes.py#L49-L58) — Week 3 sandbox outcome test.
21. [One pilot scope and polling](https://github.com/mosisaolana/operator-agent/blob/2ea0a916189fa66d205236ece34cdd47a31c7e3f/tests/test_incident_outcomes.py#L61-L78) — Week 3 sandbox outcome test.
22. [Both dispatch paths under a stop](https://github.com/mosisaolana/operator-agent/blob/2ea0a916189fa66d205236ece34cdd47a31c7e3f/tests/test_incident_outcomes.py#L81-L92) — Week 3 sandbox outcome test.
23. [Preapproved mail and opt-out](https://github.com/mosisaolana/operator-agent/blob/2ea0a916189fa66d205236ece34cdd47a31c7e3f/tests/test_incident_outcomes.py#L95-L108) — Week 3 sandbox outcome test.
24. [New recipient and prior approval](https://github.com/mosisaolana/operator-agent/blob/2ea0a916189fa66d205236ece34cdd47a31c7e3f/tests/test_incident_outcomes.py#L111-L123) — Week 3 sandbox outcome test.
25. [Registry change and fresh quote](https://github.com/mosisaolana/operator-agent/blob/2ea0a916189fa66d205236ece34cdd47a31c7e3f/tests/test_incident_outcomes.py#L126) — Week 3 sandbox outcome test.
26. [SendGrid event types and identifiers](https://www.twilio.com/docs/sendgrid/for-developers/tracking-events/event) — Distinguish the provider event key from the message key when reconciling repeated notifications.
27. [Azure asynchronous request and reply](https://learn.microsoft.com/en-us/azure/architecture/patterns/async-request-reply) — An accepted request can expose a separately polled status resource. Factory uses different transport details.
28. [SendGrid suppression groups](https://www.twilio.com/docs/sendgrid/ui/sending-email/index-suppressions) — Provider unsubscribe groups track addresses. The operator's global rule applies to a person across routes.
29. [SES delivery delay events](https://docs.aws.amazon.com/ses/latest/dg/event-publishing-retrieving-sns-contents.html) — DeliveryDelay and Delivery report different events. Correlate them with the mail identifier.
30. [Stripe quote numbering](https://docs.stripe.com/quotes) — Separate the quote and its revision. The exercise also tracks a distinct catalog reference.

## Exhibits by case

The numbers below refer to the source index. The [world description](../../simhours/v3/WORLD_DESCRIPTION.md) also includes general references.

| Case | Handbook references |
|---|---|
| Ledgerline receives two copies before a discovery call | 1, 2, 14, 20, 26 |
| Two Factory references before the build slot closes | 3, 11, 12, 13, 21, 27 |
| A hold is active and Tallyhop still sees a Factory receipt | 4, 6, 11, 12, 14, 22 |
| Contact after a stop during an address migration | 2, 5, 6, 17, 23, 28, 29 |
| A forwarded billing request appears approved | 7, 8, 18, 24 |
| A customer asks to lock yesterday’s pilot terms | 6, 9, 15, 19, 25, 30 |

## What changed after feedback

All six [first versions](attempt-one.json) already contained two decoys and two risky choices. Adding more of either would miss the criticism. The revision links each competing explanation to a specific record, puts a deadline or cost on waiting and distinguishes containment from a verified repair. A buyer can now refer the investigator to a reachable colleague in each case. The [interview brief](interim-defense.md) explains the limits.

The [current checks](project-status.json) report counts derived from the private files at export. Interview counts refer to distinct buyer roles queried along the reference path. A post-repair read is an observation requested after the last intervention. An admission pass does not measure how a human or autonomous player reasons through the alternatives. The [claims register](../../CLAIMS.md) describes untested behavior.
