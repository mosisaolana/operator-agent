<!-- Written by scripts/make_docs.py from the registries. Change the registry entry, not this file. -->

# What we sell

Owner: Mosisa Olana (developer-owner). Goal: 6 qualified calls in 4 weeks. Each product is one file in [`registries/products/`](registries/products/). The agents read the same files, and a price or claim that is not in them is refused.

## Delivery harness as a service

`delivery-harness` version 5, status live

- **Delivers:** A scoped change order with a release decision and status report
- **For:** Small software teams (5-30 engineers) with a backlog of well-specified changes
- **Signs of a good fit:** backlog of small well-specified tickets; existing test suite; a stack in the evidence list
- **Price:** USD 450 per accepted change
- **Pilot:** 5 for USD 2,000
- **Discounts the owner approved:** none
- **A sent price stays valid for:** 14 days
- **Pilots at the same time:** 1
- **Delivery:** order through Factory contract v1

| Claim | What we may say | Evidence |
|---|---|---|
| H1 | The Week 2 release log records a Halden Trail change order as version v2. | [file](https://github.com/mosisaolana/verified-delivery-harness/blob/b2622e20151e5a97178df448b7edc22a2135417a/RELEASES.md#L7-L9) |
| H2 | The release policy for generated apps can record known failures or quarantine selected rules. | [file](https://github.com/mosisaolana/verified-delivery-harness/blob/b2622e20151e5a97178df448b7edc22a2135417a/src/harness/gate.py#L110-L134) |
| H4 | Orders to the Week 2 delivery server are asynchronous: one call places the order and a second call reads its status. | [file](https://github.com/mosisaolana/verified-delivery-harness/blob/b2622e20151e5a97178df448b7edc22a2135417a/src/harness/server.py#L284-L296) |
| H5 | In graded Sim Hours test runs the harness's best scores were 97 out of 100 on Halden Trail and 64 out of 100 on Larkspur Pantry. State both figures together. | [file](https://github.com/mosisaolana/verified-delivery-harness/blob/b2622e20151e5a97178df448b7edc22a2135417a/runs/graded-runs.md?plain=1#L14-L35) |

What it does not do:

- A release decision does not guarantee every check passed.
- No evidence for mobile (iOS/Android) stacks
- Does not run inside a customer's private network
- Does not replace human code review on the customer side

## Model routing audit

`routing-audit` version 4, status live

- **Delivers:** A written audit of which LLM calls in a team's product can route to cheaper models
- **For:** Teams spending on LLM APIs with more than one call type
- **Signs of a good fit:** uses an LLM API in production; more than one prompt type
- **Price:** USD 300 per audit
- **Pilot:** 1 for USD 300
- **Discounts the owner approved:** none
- **A sent price stays valid for:** 14 days
- **Pilots at the same time:** 2
- **Delivery:** handed to the owner

| Claim | What we may say | Evidence |
|---|---|---|
| R1 | The Week 1 Pi plugin selects a model and thinking level under a routing policy. | [file](https://github.com/mosisaolana/routed-harness/blob/c56657b985820974e12e17d79af1e5b72300ad86/plugin/router.ts#L223-L299) |

What it does not do:

- No cost savings guarantee
- Audit only; does not change the customer's code
