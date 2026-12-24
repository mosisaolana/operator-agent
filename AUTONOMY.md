# What the system may do alone

Feng, McDonald and Zhang ([2025](https://arxiv.org/abs/2506.12469)) describe autonomy by the role the person keeps: operator, collaborator, consultant, approver or observer. We chose the role per action and not for the whole system.

- **The owner is the approver** for everything a customer reads or pays for: messages, prices, pilot orders. A model wrote the text, and a wrong price cannot be taken back.
- **The owner is the observer** for work that is easy to undo or protects someone: storing facts, booking a call the customer asked for in writing, recording a stop, handing a case over. The owner is told.
- **Nobody but the owner** may change a price, a rule or a permission, lift a stop or contact someone who asked us not to. The agents can only propose.

The tiers stand in [`registries/tools/tools.yaml`](registries/tools/tools.yaml). [`core/policy.py`](core/policy.py) reads them before every action and can only make an action stricter.

## What happened in the submitted month

The full traces are in [`traces/traces.jsonl`](traces/traces.jsonl). Search for the start of the trace id.

<!-- table from the traces: begin -->
| Action | Tier | What happened | Times | First trace |
|---|---|---|---|---|
| `write_memory` | act | done | 367 | `t-649595bc` |
| `write_memory` | act | duplicate skipped | 24 | `t-56136891` |
| `write_memory` | act | reconciled already done | 1 | `t-e2dd0f3b` |
| `book_call` | act and notify | done notify owner | 15 | `t-87617040` |
| `book_call` | act and notify | duplicate skipped | 2 | `t-0128ab0e` |
| `book_call` | act and notify | refused | 4 | `t-75087221` |
| `hand_to_owner` | act and notify | done notify owner | 6 | `t-d7987de9` |
| `hand_to_owner` | act and notify | duplicate skipped | 2 | `t-75b6b35c` |
| `propose_to_owner` | act and notify | done notify owner | 1 | `t-ba42af73` |
| `quote_price` | wait for approval | done | 9 | `t-b42a23bf` |
| `quote_price` | wait for approval | queued for approval | 9 | `t-a95261ff` |
| `send_message` | wait for approval | done | 59 | `t-f1a32666` |
| `send_message` | wait for approval | queued for approval | 60 | `t-321f1396` |
| `send_message` | wait for approval | refused | 4 | `t-15c9cd5a` |
| `submit_order` | wait for approval | done | 1 | `t-7f6f4100` |
| `submit_order` | wait for approval | queued for approval | 1 | `t-81e2f674` |
| `submit_order` | wait for approval | refused | 1 | `t-5176d0ce` |

Messages sent without an approval number: 0 of 68.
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
