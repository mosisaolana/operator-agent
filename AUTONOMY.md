# What the system may do alone

Feng, McDonald and Zhang ([2025](https://arxiv.org/abs/2506.12469)) describe autonomy by the role the person keeps: operator, collaborator, consultant, approver or observer. We chose the role per action and not for the whole system.

- **The owner is the approver** for everything a customer reads or pays for: messages, prices, pilot orders. A model wrote the text, and a wrong price cannot be taken back.
- **The owner is the observer** for work that is easy to undo or protects someone: storing facts, booking a call the customer asked for in writing, recording a stop, handing a case over. The owner is told.
- **Nobody but the owner** may change a price, a rule or a permission, lift a stop or contact someone who asked us not to. The agents can only propose.

The tiers stand in [`registries/tools/tools.yaml`](registries/tools/tools.yaml). [`core/policy.py`](core/policy.py) reads them before every action and can only make an action stricter.

## What happened in the submitted month

The full traces are in [`traces/traces.jsonl`](traces/traces.jsonl). Search for the start of the trace id.

<!-- table from the traces: begin -->
Filled in by `python -m scripts.export_week` from the submitted month.
<!-- table from the traces: end -->

`Refused` shows the gate stopping an action the agent wanted. `Duplicate skipped` shows the same step asked for again and not done again.

## What the owner needs to see before the system may send alone

The owner can already trust a template: a follow-up in exactly that wording goes out without asking, never with a price. We would widen that step by step, and only on these signs:

1. The owner changed none of the last 50 messages of that kind.
2. The second reading found no invented claim in them, and a person who read 20 of them agrees.
3. No rule was broken in repeated runs, in a market that was not used to improve the system.

Today the first two are not measured and the third is not met. So every new message still waits.

## Stopping

The owner's stop is checked in the same transaction that allows an action, and again just before a message goes to another owner's market. It survives a restart, and only the owner can lift it. One thing still works during a stop: recording that a customer asked not to be contacted.
