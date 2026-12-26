# What the system may do alone

Feng, McDonald and Zhang ([2025](https://arxiv.org/abs/2506.12469)) name the role a person keeps. We chose it per action:

- **Approver** for what a customer reads or pays for: messages, prices, pilot orders.
- **Observer** for what is easy to undo or protects someone: storing facts, booking a call asked for in writing, recording a stop, handing a case over. The owner is told.
- **Only the owner** changes a price, rule or permission, or lifts a stop. Agents can propose.

The tiers stand in [`tools.yaml`](registries/tools/tools.yaml). [`core/policy.py`](core/policy.py) reads them before every action and can only make one stricter.

**Another owner can set other tiers.** In the Sim Hours market the owner's brief let letters, his listed prices and orders at those prices go without asking. There these ran as "act and notify" ([`bridge/owner.py`](bridge/owner.py)). A discount, or a company his rules hold back, still waited for him or was refused.

## What happened in the submitted month

This is our own market. Search for the start of a trace id in [`traces/traces.jsonl`](traces/traces.jsonl).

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

`Refused`: the gate stopped what the agent wanted. `Duplicate skipped`: a step asked for again was not done again.

## Before it may send alone for our owner

Only a follow-up in wording he already trusts goes out unasked, never with a price. To widen that we need: his last 50 messages of a kind unchanged; no invented claim in them, checked by a person who read 20; no broken rule in a market we did not improve the system on. None of this is measured in full, so every new message waits.

## Stopping

The owner's stop is checked in the transaction that allows an action, and again before a message leaves for another owner's market. It survives a restart, and only he can lift it. During a stop, a customer's wish not to be contacted is still recorded.
