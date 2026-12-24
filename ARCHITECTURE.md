# Architecture

**The idea in one line: a model suggests, code checks, the owner decides.** A model never supplies an address, a price, an approval or a permission. Those come from the registry, the pipeline record and the owner.

```
 events: tick, reply, owner's decision, owner's change, order status
        |
   front door (door/)  -- stores the first answer to every event; stop never waits
        |
   team (agents/team.py) -- fixed routing: one kind of event, one specialist
        |   context recipe from the registry  ->  model  ->  a proposal in JSON
        v
   policy gate (core/policy.py)  ->  act | act and tell the owner | wait for approval | never
        |
   executor (core/executor.py)   ->  intent on disk, then the service, then done on disk
        |
   mail, calendar, orders: the sandbox, or another owner's market through bridge/
```

## The agents

All five are records in [`registries/agents/`](registries/agents/), run by one loop. A record holds the role, instructions, model, budget, tools, context recipe and memory scopes. An agent that proposes a tool outside its record is refused.

| Agent | Does | May act with | Starts on |
|---|---|---|---|
| Lead | Weekly forecast and plan, picks due follow-ups, reports risk, proposes changes to the owner | hand to owner, propose | tick |
| Research | Decides fit from the profile. To skip a customer it must quote the owner's words that rule them out | write memory | new customer |
| Outreach | First messages and follow-ups | send message | research done, follow-up due |
| Conversation | Answers, quotes, books calls, records stops | send, quote, book, record a stop, hand to owner | reply |
| Pilot delivery | Places a signed pilot once and reports its status | submit order, send | recorded yes, order status |

Work passes between them through the database, never as chat. Outreach reads what research stored, not what research "said".

## One agent or several

| Choice | Reason | Evidence |
|---|---|---|
| **Several** specialists for writing | Each reads only what it needs, which makes a call shorter and cheaper, and one role can be changed and tested alone. **It did not sell better:** one agent with everything also ended 29 of 30 customers rightly. | Measured with `python -m market.run --one-agent`: [RESULTS.md](RESULTS.md), last section |
| **One** agent for a whole reply: read it, answer, quote, book | Two agents on one message can contradict each other, for example with two prices. | One proposal per reply in the traces |
| **No** agent for routing | The right specialist follows from the kind of event. A model would add cost and a way to fail. | `Team` in [`agents/team.py`](agents/team.py) |
| **A second reader** for every message | Patterns cannot see a false claim in ordinary words. In rehearsal 4 a run met every check and still promised a service that does not exist. | [FAILURES.md](FAILURES.md). It costs about as much as all outreach, and at first it was too strict: practice month 4 |
| **Code, not an agent,** for rules | A rule in a prompt is advice. A stop, a price or an approval must hold on the fortieth message. | [RULES.md](RULES.md) |

## How a run survives

Everything lives in one SQLite file per run. The gate decision and the intent to act are written in the same transaction, so a stop comes either before the decision or after the send, never in between.

After a crash, each unfinished step is looked at: already done, close it; never sent, check the rules again and send; perhaps sent, do not send again. The last case waits for the owner, unless the service accepts a key that makes a repeat harmless. The key names the business step (person, product, step) and not the address or the text, so another draft of the same step is still the same step.

An approval belongs to the exact text and to the registry versions it was given for. When the owner changes a price, waiting drafts are thrown away and written again.

## Policy tiers

The tiers are set in [`registries/tools/tools.yaml`](registries/tools/tools.yaml). Nobody can lower one while running; the gate can only raise it, for example when a text turns out to hold a price. [AUTONOMY.md](AUTONOMY.md) lists them with their traces.

## Adding something new

| New | What to do | Shown by |
|---|---|---|
| Product | One file in `registries/products/` | The model routing audit runs through the same agents: `test_second_product_runs_through_the_same_agents` |
| Rule | One entry in `rules.yaml` that names an existing check | `test_every_owner_rule_names_a_check_that_exists` |
| Agent | One file in `registries/agents/`. A new kind of event also needs one line of routing | Schema check at start |
| Another owner | Nothing. [`bridge/owner.py`](bridge/owner.py) writes the registry entries from the owner's brief, and code keeps only prices and claims that stand in the brief | `python -m bridge.rehearse` |

An entry that fails its schema stops the start. A rule that needs a *new kind* of check still needs code: that is the limit of this design.

## What this design gives up

It is slower and more careful than it could be. Every message waits for the owner until the owner trusts a template. Routing is fixed, so an event nobody foresaw goes to nobody and is noted. Work runs one event at a time, which is simple and safe but would not carry thousands of customers.
