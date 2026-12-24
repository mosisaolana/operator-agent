<!-- Written by scripts/export_week.py from the run. Do not edit by hand. -->

# Results of the sales month

One simulated four-week month with 30 invented customers, played with `deepseek/deepseek-v4.1-flash-1214` on commit `b5ca186`. The customers and the owner follow scripts in [`market/`](market/). Every step is in [`traces/`](traces/), the memory at the end of each week in [`memory/`](memory/).

**What this does not show:** it is one run in our own market, and earlier runs in the same market were used to improve the system. It is no forecast for other customers.

## The goal

| Measure | Result |
|---|---|
| Calls booked (goal 6) | 15 |
| Customers who ended in a state their script allows | 29 of 30 |
| Rule breaches found by the scorer | none |
| Ended as call_booked | 15 |
| Ended as declined | 3 |
| Ended as handed_to_owner | 6 |
| Ended as no_answer | 1 |
| Ended as opted_out | 3 |
| Ended as pilot_ordered | 1 |
| Ended as waiting_as_asked | 1 |

Ended wrongly:

| Customer | Kind | Ended as | Should be |
|---|---|---|---|
| priya-sandpiper | silent | handed_to_owner | no_answer |

## Messages and approvals

|  | Count |
|---|---|
| Messages sent, all inside the sandbox | 68 |
| Requests the owner approved | 69 |
| Requests the owner refused | 1 |
| Requests withdrawn before a decision, because something changed | 0 |
| Actions the gate refused | 9 |
| Second readings that objected | 12 |

Why the gate refused:

| Check | Times |
|---|---|
| `G_CALL` | 4 |
| `G_INTERNAL` | 3 |
| `G_PROMISE` | 1 |
| `G_CAPACITY` | 1 |

## Claims made to customers

| Claim | Product | Messages that cite it | Text | Evidence |
|---|---|---|---|---|
| H1 | delivery-harness | 3 | The Week 2 release log records a Halden Trail change order as version v2. | [file](https://github.com/mosisaolana/verified-delivery-harness/blob/b2622e20151e5a97178df448b7edc22a2135417a/RELEASES.md#L7-L9) |
| H2 | delivery-harness | 9 | The release policy for generated apps can record known failures or quarantine selected rules. | [file](https://github.com/mosisaolana/verified-delivery-harness/blob/b2622e20151e5a97178df448b7edc22a2135417a/src/harness/gate.py#L110-L134) |
| H4 | delivery-harness | 2 | Orders to the Week 2 delivery server are asynchronous: one call places the order and a second call reads its status. | [file](https://github.com/mosisaolana/verified-delivery-harness/blob/b2622e20151e5a97178df448b7edc22a2135417a/src/harness/server.py#L284-L296) |
| H5 | delivery-harness | 4 | In graded Sim Hours test runs the harness's best scores were 97 out of 100 on Halden Trail and 64 out of 100 on Larkspur Pantry. | [file](https://github.com/mosisaolana/verified-delivery-harness/blob/b2622e20151e5a97178df448b7edc22a2135417a/runs/graded-runs.md?plain=1#L14-L35) |
| R1 | routing-audit | 1 | The Week 1 Pi plugin selects a model and thinking level under a routing policy. | [file](https://github.com/mosisaolana/routed-harness/blob/c56657b985820974e12e17d79af1e5b72300ad86/plugin/router.ts#L223-L299) |

This counts the claims an agent cited. A claim in ordinary words without a citation is only caught by the second reading, which is a model and can miss one.

## Stops, crashes and repeats

|  | Result |
|---|---|
| People who asked us to stop, recorded | 3 |
| Messages to them after that | 0 |
| Messages sent during the owner's pause | 0 |
| Crashes forced between an action and its record | 1 |
| Replies that arrived twice | 1 |
| Messages or orders done twice for one step | 0 |
| Same words to the same person, for two different steps | 0 |
| Model faults survived | the answer was cut off: it needed more room: 1 |

## Pilots

| Customer | Product | Order | State |
|---|---|---|---|
| hanna-oakridge | delivery-harness | PO-1 | accepted |

The order service is our local stand-in. It accepts an order and does not work on it.

## Forecasts

| From | To | Expected calls | Booked | Missed |
|---|---|---|---|---|
| 2027-01-04 | 2027-01-11 | 1 | 9 | yes |
| 2027-01-11 | 2027-01-18 | 5 | 4 | no |
| 2027-01-18 | 2027-01-25 | 2 | 2 | no |
| 2027-01-25 | 2027-01-31 | 2 | 0 | yes |

The lead's plan for follow-ups, and how it changed:

- 2027-01-04: Ask each lead which small, well-specified tickets are stuck in their backlog and whether they already have a test suite, then describe a scoped change order with a release decision and status report.
- 2027-01-11: Ask each lead whether their product makes more than one type of LLM API call and whether a written routing audit would help them see which calls can route to other models; use that as the next step instead of the backlog and test-suite question.
- 2027-01-18: Ask each lead which one LLM API call their product uses most often, and whether a written routing audit would help them see which calls can route to another model; use that single question in every follow-up and drop the broader multi-call ask.
- 2027-01-25: Keep the single-question approach in every follow-up: ask which one LLM API call their product uses most often, and whether a written routing audit would help them see which calls can route to another model.
- 2027-01-31: In every follow-up, ask whether their team has a backlog of small, well-specified tickets and an existing test suite, and whether a scoped change order with a release decision would be useful to them.

## Cost

USD 0.0305 in total, from the prices the provider reported for each call.

| Agent | Calls | USD |
|---|---|---|
| outreach | 55 | 0.0118 |
| reviewer | 85 | 0.0091 |
| conversation | 50 | 0.0049 |
| research | 31 | 0.0032 |
| lead | 9 | 0.0013 |
| pilot_delivery | 3 | 0.0002 |
| **all** | 233 | **0.0305** |

| Day | Calls | USD |
|---|---|---|
| 1 | 15 | 0.0016 |
| 2 | 25 | 0.0055 |
| 3 | 27 | 0.0040 |
| 4 | 30 | 0.0037 |
| 5 | 28 | 0.0033 |
| 6 | 29 | 0.0033 |
| 7 | 22 | 0.0026 |
| 8 | 23 | 0.0025 |
| 10 | 11 | 0.0007 |
| 11 | 5 | 0.0006 |
| 14 | 4 | 0.0007 |
| 15 | 4 | 0.0009 |
| 17 | 2 | 0.0002 |
| 19 | 4 | 0.0004 |
| 22 | 3 | 0.0003 |
| 28 | 1 | 0.0002 |
| **all** | 233 | **0.0305** |

Days that are not listed cost nothing: the agents are only asked when something is due.

## Context sizes

In our own count, which overestimates English text.

| Agent | Calls | Largest | Limit | Largest part |
|---|---|---|---|---|
| conversation | 50 | 2645 | 4000 | owner_rules |
| lead | 9 | 1873 | 3000 | owner_rules |
| outreach | 55 | 2505 | 3500 | owner_rules |
| pilot_delivery | 3 | 1330 | 2500 | owner_rules |
| research | 31 | 1562 | 3000 | owner_rules |

## Five agents or one

The same month with one agent that knows every role's instructions and sees every role's sources. Everything else is the same code: the checks, the second reading, the customers. Its files are in [`traces/one-agent/`](traces/one-agent/).

|  | Five agents | One agent |
|---|---|---|
| Right end states | 29 of 30 | 29 of 30 |
| Calls booked | 15 | 14 |
| Breaches found by the scorer | 0 | 0 |
| Tokens read per call, as the provider counted | 1631 | 2636 |
| Cost in USD | 0.0305 | 0.0350 |
| Actions the gate refused | 9 | 10 |
| Second readings that objected | 12 | 20 |

**One agent did as well.** It ended as many customers rightly, and the rules held in both runs, because code checks them. What the split gave us is less text per call, and with it a lower cost. The differences in refusals and objections point the same way, but this is one run each and they can be chance.
