# Operator Agent

Mosisa Olana · 10 Academy / Tenacious Intelligence · TRP2 Week 3

Five AI agents that sell for an owner over weeks: they find who fits, write, answer, follow up, book calls and place a paid pilot. **A model suggests, code checks, the owner decides.** Everything runs in a sandbox with invented people and `.test` addresses. Nothing here contacts a real person or moves real money.

**The submitted month:** 29 of 30 invented customers ended where their script allows, and 15 calls were booked against a goal of 6 ([RESULTS.md](RESULTS.md)). It is one run in our own market. On 30 other customers it had never met, the agent got 25 of 30 right ([what went wrong](CLAIMS.md#after-the-submitted-month)). What this does not show stands in [CLAIMS.md](CLAIMS.md).

**The Sim Hours market week:** three graded runs scored 57, 100 and 97 ([scores](evals/results/market-runs.json)). We fixed what the first run showed before the second, so the later scores show that the fixes work there, not how the agent does in a new market.

## Start here

| Question | Document |
|---|---|
| What is sold, and what must the agents never do? | [OFFER.md](OFFER.md), [RULES.md](RULES.md) |
| How is it built, and why this way? | [ARCHITECTURE.md](ARCHITECTURE.md), [CONTEXT.md](CONTEXT.md) |
| What may it do alone? | [AUTONOMY.md](AUTONOMY.md) |
| How well did it do, and what went wrong? | [RESULTS.md](RESULTS.md), [FAILURES.md](FAILURES.md) |
| What is proven, what is not? | [CLAIMS.md](CLAIMS.md) |

## Run it

Windows PowerShell, Python 3.10 or newer, in this folder:

```powershell
py -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
python -m pytest -q
```

The tests take about 3 minutes on a fast Linux machine with four workers (`-n 4`, needs `pytest-xdist`) and took 23 minutes on the owner's Windows laptop.

A sales month without a key or any cost. Plain rules play the agents, so it tests the machinery and not the model:

```powershell
python -m market.run --model offline --out state/my-first-month
```

The same month with a real model, about 16 minutes and USD 0.07. The key stays in this window:

```powershell
$env:OPENROUTER_API_KEY = Read-Host "OpenRouter key"
python -m market.run --model openrouter --out state/my-real-month
```

| To do this | Command |
|---|---|
| Turn a finished month into RESULTS.md, traces and memory | `python -m scripts.export_week state/my-real-month --commit <commit>` |
| Run the eval cases three times | `python -m evals.run --times 3` |
| Judge older versions with the six interim scenarios | `python -m evals.interim --times 5 --versions d6befd2 bfaa616 now` |
| Rehearse with another business, five times | `python -m bridge.rehearse --model openrouter --times 5 --out state/rehearsal` |
| Connect to Sim Hours | set `SIMHOURS_RELAY_KEY`, then `python -m bridge.connect` |
| Rewrite OFFER.md and RULES.md after a registry change | `python -m scripts.make_docs` |

## Where things are

| Folder | Holds |
|---|---|
| [`registries/`](registries/) | Owner, products, rules, agents and tools, each checked against a schema |
| [`agents/`](agents/) | The loop that runs all five agents, what they see, the model connection with its budget |
| [`core/`](core/) | Policy gate, executor, ledger, memory, inbox, approvals, stop |
| [`market/`](market/) | 30 simulated customers, the owner's script, the month and its scorer |
| [`door/`](door/), [`bridge/`](bridge/) | The Sim Hours `operator@1.0.0` connection, and working for another owner |
| [`evals/`](evals/), [`tests/`](tests/) | Eval cases with results, and the tests |
| [`traces/`](traces/), [`memory/`](memory/) | The submitted month, step by step and week by week |
| [`simhours/`](simhours/), [`docs/review/`](docs/review/) | The interim world and the records of earlier reviews |

## Models and tools

No agent framework. The five agents, their context and the model connection are about 870 lines of Python. The larger part of the code is the checks around them. All agents used `deepseek/deepseek-v4.1-flash-1214` through [OpenRouter](https://openrouter.ai). State is kept in SQLite. Sim Hours is reached with the [MCP Python SDK](https://github.com/modelcontextprotocol/python-sdk). Other libraries are in [requirements.txt](requirements.txt).

## Who made what

- **Mosisa Olana**, owner. Built the two products that are sold here, the [Week 1 router and the Week 2 delivery harness](docs/review/prior-work.md). Set the goal, prices and business rules, approved every rule (rule 19 comes from a customer he invented), chose what to fix, and ran the sales months, the rehearsals and the Sim Hours connection on his computer.
- **Claude (Anthropic)**, AI assistant. Wrote most of the Week 3 code, tests and documents from commit `bfaa616` on, under his direction, and read the mail of the runs.
- **ChatGPT (OpenAI)**, AI assistant. Helped with the earlier core, the interim scenarios and their reviews.
- **Reused:** the message handling in [`door/relay.py`](door/relay.py) follows the relay loop of the Week 2 harness (`scripts/relay.py` at commit `b2622e2`), rewritten.
