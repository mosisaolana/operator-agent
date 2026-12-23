# Operator Agent

Mosisa Olana · 10 Academy / Tenacious Intelligence · TRP2 Week 3

This test-mode project models a sales operator for a software delivery harness. A lead coordinates research, outreach, conversation and pilot delivery. This snapshot contains the agent configurations, a Python execution core, sandbox services, tests and an offline Sim Hours snapshot.

**Keep this version in the sandbox.** The [safety audit](CLAIMS.md) lists what is fixed and what is still open. Sandbox receipts now survive a restart, and an effect that nobody can confirm is held for the owner. The real mail and Factory services are untested. No real customer data, external mail account or production delivery service is needed.

**Taking over development?** Start with the [developer handoff](docs/HANDOFF.md) for a runnable example, known failure cases, the current Sim Hours contract and the next work in priority order.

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
| Replies and stop requests | [Inbox](core/inbox.py), [reply scan](core/quarantine.py), [attack tests](tests/test_consent_and_retries.py) |
| Test services | [Mail and Factory doubles](services/sandbox/services.py), [tests](tests/test_core.py) |
| Sim Hours | [World](simhours/v3/world.json), [market description](simhours/v3/WORLD_DESCRIPTION.md), [recorded checks](docs/review/project-status.json) |

The offline checker validates the saved record and world structure. Admission happens on Sim Hours. Sealed scenario files, answer keys, private rubrics, credentials and local database state stay outside Git. Keep product terms in the product registry and business policy in the rules registry. No API key is required to run this version.

## Interim checkpoint

**Revision 3.0 is saved in Sim Hours and has not been graded.** The [current snapshot](docs/review/project-status.json) records six admitted scenarios on world 2.0.0 with all seven checks green. [Attempt one](docs/review/interim-grade.json) earned 60/100. [Attempt two](docs/review/attempt-two.json) earned 66/100. The latest eligible drafts have different hashes from both submissions.

Start with the [six-case review](docs/review/revision-3.0.md), [source index](docs/review/operating-sources.md), [interview notes](docs/review/interim-defense.md), [test results](docs/review/revision-3.0-tests.txt) and [open failures](CLAIMS.md). Confirm the applicable attempt limit before submitting. The interim deadline is Wednesday 23 December 2026 at 20:00 UTC. Keep the private exercise and recovery archive outside Git.

## Interview notes

A shared executor gives each role one place to enforce permissions and record actions. Retries create a second decision point. When a receipt is missing, recheck consent, kill state and the approved payload before retrying. When a receipt exists, reconcile it without repeating the effect. The [audit probe](docs/review/review_safety.py) shows why passing the existing crash tests alone is insufficient.

## Contributors

- **[Mosisa Olana](https://github.com/mosisaolana)** — Project owner and lead developer. Built the [Week 1 routing plugin and Week 2 delivery harness](docs/review/prior-work.md), supplied the Week 3 implementation and ran the [test suite](tests/) on Windows.
- **ChatGPT (OpenAI)** — AI assistant. Helped author and check [Sim Hours scenarios](docs/review/project-status.json), reviewed the [safety failures](CLAIMS.md), and contributed [retry safeguards](core/executor.py), [approval checks](core/approvals.py), [regression tests](tests/test_policy_recovery.py) and documentation.
