# Operator Agent

Mosisa Olana · 10 Academy / Tenacious Intelligence · TRP2 Week 3

This test-mode project models a sales operator for a software delivery harness. A lead coordinates research, outreach, conversation and pilot delivery. This snapshot contains the agent configurations, a Python execution core, sandbox services, tests and an offline Sim Hours snapshot.

**Keep this version in the sandbox.** The [safety audit](CLAIMS.md) documents fixes for changed approvals and unsafe retries. Service receipts still live in memory. Restarting every service together can lose evidence of a previous delivery. No real customer data, external mail account or production delivery service is needed.

## Run in Windows PowerShell

Use Python 3.10 or newer with the terminal in the repository root. Create the environment once if it is missing.

```powershell
if (-not (Test-Path .\.venv\Scripts\python.exe)) { py -m venv .venv }
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe -m pytest -q
.\.venv\Scripts\python.exe scripts\check_world.py
.\.venv\Scripts\python.exe -m docs.review.review_safety
```

The audit uses synthetic data and a blocking stub. A true value for `restart_reached_blocking_stub` or `changed_body_accepted_by_gate` identifies a safety problem, even when the unit tests pass. Compare the [original probe](docs/review/review_safety.json), [patched probe](docs/review/review_safety_after.json) and [test results](docs/review/verification.txt).

## Where to look

| Area | Evidence |
|---|---|
| Python dependencies | [Configuration, validation, testing and planned HTTP integration](requirements.txt) |
| Policy decisions and execution | [Gate](core/policy.py), [executor](core/executor.py), [tools](registries/tools/tools.yaml) |
| Registry validation | [Loader](core/registry.py), [owner](registries/owners/mosisa.yaml), [rules](registries/rules/rules.yaml), [agent definitions](registries/agents/) |
| Offers pending owner confirmation | [Delivery harness](registries/products/delivery-harness.yaml), [routing audit](registries/products/routing-audit.yaml) |
| Restart and memory | [SQLite WAL](core/db.py), [ledger](core/ledger.py), [memory](core/memory.py) |
| Test services | [Mail and Factory doubles](services/sandbox/services.py), [tests](tests/test_core.py) |
| Sim Hours | [World](simhours/v3/world.json), [market description](simhours/v3/WORLD_DESCRIPTION.md), [recorded checks](docs/review/project-status.json) |

The offline checker validates the saved record and world structure. Admission happens on Sim Hours. Sealed scenario files, answer keys, private rubrics, credentials and local database state stay outside Git. Keep product terms in the product registry and business policy in the rules registry. No API key is required to run this version.

## Interim checkpoint

**Revision 2.1 is saved in Sim Hours and awaits the owner’s decision.** The [current snapshot](docs/review/project-status.json) shows six admitted scenarios on world 2.0.0, all seven checks green and one earlier submission. Only [attempt one](docs/review/interim-grade.json) has a grade, 60/100. The [original snapshot](docs/review/attempt-one.json) and [check history](docs/review/admission-history.json) preserve the comparison.

Start with the [revision comparison and verification steps](docs/review/revision-2.1.md) and [six decisions and source index](docs/review/operating-sources.md). Then read the [interview brief](docs/review/interim-defense.md), [test log](docs/review/revision-2.1-tests.txt) and [open issues](CLAIMS.md). In Sim Hours, review the saved project under Play → Projects before the Wednesday 23 December 2026 deadline at 20:00 UTC. No upload is needed for the existing drafts. Keep the recovery files private.

## Interview notes

A shared executor gives each role one place to enforce permissions and record actions. Retries create a second decision point. When a receipt is missing, recheck consent, kill state and the approved payload before retrying. When a receipt exists, reconcile it without repeating the effect. The [audit probe](docs/review/review_safety.py) shows why passing the existing crash tests alone is insufficient.

## Contributors

- **[Mosisa Olana](https://github.com/mosisaolana)** — Project owner and lead developer. Built the [Week 1 routing plugin and Week 2 delivery harness](docs/review/prior-work.md), supplied the Week 3 implementation and ran the [test suite](tests/) on Windows.
- **ChatGPT (OpenAI)** — AI assistant. Helped author and check [Sim Hours scenarios](docs/review/project-status.json), reviewed the [safety failures](CLAIMS.md), and contributed [retry safeguards](core/executor.py), [approval checks](core/approvals.py), [regression tests](tests/test_policy_recovery.py) and documentation.
