# What each agent sees

An agent sees only what its registry record lists under `context_recipe`. [`agents/context.py`](agents/context.py) builds it, one function per source, and measures each part. `test_each_agent_sees_only_its_recipe` checks it, and the size of every part is in the trace of every model call. The largest sizes of the submitted month are in [RESULTS.md](RESULTS.md).

## Per agent

Sizes are limits in tokens. We count one token per three characters, which overestimates English text.

| Agent | Sees (limit) | Total | May write | Kept out |
|---|---|---|---|---|
| Lead | owner rules (1500), goal (200), pipeline counts, due follow-ups, past forecasts, its plan (1200), what the products deliver and their limits (600) | 3000 | its own work | message texts, replies, drafts |
| Research | owner rules (1500), this customer's profile (1000), what the products deliver and their limits (600) | 3000 | this customer | prices, other customers, message history |
| Outreach | owner rules (1500), this customer's file (1200), the offer (800), our earlier messages to them (800), promises (300), the owner's last three corrections (300), the lead's plan (150) | 3500 | its own work | other customers, pipeline numbers, replies |
| Conversation | owner rules (1500), this customer's file (1200), the last three messages (1200), the offer (800), promises (300), the owner's corrections (300) | 4000 | this customer, its own work | other customers, older messages, pipeline numbers |
| Pilot delivery | owner rules (1500), this pilot (600), the delivery channel (300), promises (300) | 2500 | its own work | reply texts, other customers |

The parts add up to more than the total on purpose: they are never all full at once. When the total would be passed, the model is not called and the work goes to the owner.

For another owner, whose rules may be longer than ours, code gives the rules more room and raises each agent's total to 9000 ([`bridge/owner.py`](bridge/owner.py)). In the first graded Sim Hours run the largest call read 3286 tokens.

A second reading of each message, before it is sent, sees the offer, the customer's file, the last messages, the promises and the rules. With another owner it also sees that owner's brief without its prices.

The lead's plan and the owner's corrections are read while writing to every customer. So code drops a plan that names a customer or a company, and replaces the names in a correction. Before 24 December, 21:00, it did neither, and a plan with two customers' names was shown (practice month 5).

## Where each shared fact lives

| Fact | One source | How others get it |
|---|---|---|
| Price, claims, limits | the product entry in `registries/products/` | read fresh for every call; the gate compares every amount in a text with it |
| A price already sent to a person | table `quotes` | shown as "use this price for this person" while it is valid |
| Rules, goal, voice | `registries/rules/`, `registries/owners/` | read fresh for every call |
| What a customer said or wants | table `memory`, scope prospect | only in that customer's file |
| A stop request | table `opt_outs`, which cannot be edited or deleted | the gate, before every message |
| Who wrote what | tables `inbound_events` and `outbound_ledger` | last three messages; our earlier messages |
| What we promised | table `commitments` | shown in full, never cut |

## Text from customers

A reply enters a prompt only inside a `<prospect_data>` block that is labelled as data. Text that looks like an instruction to the agent is held back before any model reads it, and the owner is told (rule 12).

## Memory

Every entry has a scope (`prospect`, `own_work`, `business`), a subject, a source and a time.

- **Replaced:** a newer value for the same key marks the old one with `replaced_by`. The old one stays for the record and is never shown to an agent.
- **Forgotten:** the value is wiped and the entry excluded from every read. An old write that never landed is closed too, so a restart cannot bring it back.
- **Scoped:** an agent may only write the scopes in its record, and only about the customer it is working on.

`test_memory_supersedes_and_forgets` and `test_write_that_never_landed_cannot_overwrite_newer_or_forgotten_facts` show this. [`memory/`](memory/) holds the state at the end of each week.

## When a conversation gets long

We do not ask a model to summarise. A summary can lose the one sentence that mattered. Instead:

1. Only the last three messages are shown word for word. A message without an answer is always shown whole; the others only while they fit. If the unanswered ones are too long for the prompt, the work goes to the owner.
2. Facts worth keeping were stored as memory when each message was read.
3. Promises and quoted prices are stored by code at the moment a message is sent, and are always shown in full. If they do not fit, the work goes to the owner. They are never cut.

**What this loses:** a detail in an older message that nobody stored as a fact is gone for the agent. The owner can still read it in the database.
