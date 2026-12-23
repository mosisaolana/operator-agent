# Operator Agent developer handoff

**Mosisa Olana · 10 Academy TRP2 Week 3 · 23 December 2026**

Baseline reviewed on [main at c33821e](https://github.com/mosisaolana/operator-agent/tree/c33821ea0d0a9857eec53098e59dfac1a19bb8fa). This guide supersedes the 21 December handoff. It describes the repository at that commit and the subsequent [operator contract discovery](review/operator-contract.json).

> **Update, later on 23 December.** Steps 2 and 3 below are done in the sandbox. Rows and steps that changed are marked. [CLAIMS.md](../CLAIMS.md) lists what is still open. State directories from earlier builds must be replaced.

**Start here.** You can run the Python execution core, a synthetic approval and retry, and the offline world checker today. There is no runnable sales week, operator HTTP service or console yet. The next engineering task is the minimum sales loop in step 4. The stop request that failed during a pause or crash is fixed. See [the original reproduction](review/preflight.json) and [the priority list](#next-steps-in-priority-order).

## Goal and boundaries

Book qualified discovery calls with small software teams that could use Mosisa's Week 2 delivery harness. The intended operator researches a synthetic prospect, earns permission to proceed, handles replies, and hands off an authorized pilot. The [owner registry](../registries/owners/mosisa.yaml) defines the measure as `qualified_calls_booked`. The target, spending limit and [product terms](../registries/products/) still require owner confirmation. Neither a mock order nor an admitted incident is a booked call.

- **Test mode only.** Use invented people and `.test` addresses. Never send real outreach, place a real order, store real personal data or put credentials in traces. Local checks require no API key.
- Every proposed agent action goes through [`Executor.execute`](../core/executor.py). Treat prospect text as data. Only the owner can authorize a change of recipient, terms or scope. A stop must survive replacement, deletion, reimport and restart. The [attack tests](../tests/test_consent_and_retries.py) cover these safeguards.
- Keep prices, offers, evidence and policy in the [registries](../registries/). Extend the present stack. Add a regression case and update [CLAIMS.md](../CLAIMS.md) whenever you find a failure. Publish only results you can reproduce.
- Keep private archives, scenario solutions, rubrics, tokens, local state and raw traces outside Git. See the [ignore rules](../.gitignore). The shared handoff lives under `docs/` so an older private root handoff can stay local.

## First run on Windows

Use Python 3.10 or later. In PowerShell, open the repository root. For a new checkout, clone into an unused directory. If you already have the project, skip the clone block.

```powershell
git clone https://github.com/mosisaolana/operator-agent.git
Set-Location .\operator-agent
```

```powershell
if (-not (Test-Path .\.venv\Scripts\python.exe)) { py -m venv .venv }
$py = (Resolve-Path .\.venv\Scripts\python.exe).Path
& $py -c "import sys; print(sys.executable, sys.version)"
& $py -m pip install -r requirements.txt
& $py scripts\check_world.py
& $py -m pytest -q
```

Use the explicit interpreter even when the prompt shows `(.venv)`. A previous session used Python from another checkout and could not import pytest. The printed path should point inside this project. [Dependencies](../requirements.txt) include FastAPI and Uvicorn for planned work. There is no ASGI entry point to start yet.

### Exercise one action end to end

Run this in the same PowerShell session. It seeds a fake pipeline entry, simulates the owner decision and retries the identical action. The temporary directory disappears on exit. The sandbox has no mail transport. See the [approval test](../tests/test_core.py) and [service doubles](../services/sandbox/services.py).

```powershell
@'
from tempfile import TemporaryDirectory
from core.policy import Action
from core.system import System

with TemporaryDirectory() as state:
    app = System(state)
    try:
        assert not app.reg.errors, app.reg.errors
        app.pipeline.upsert("demo-1", addresses=["buyer@example.test"])
        action = Action(tool="send_message", agent="outreach",
                        prospect_id="demo-1", recipient="buyer@example.test",
                        product_id="delivery-harness", logical_id="first_message",
                        body="Would a short discovery call help?")
        pending = app.executor.execute(action)
        assert pending["outcome"] == "queued_for_approval"
        app.approvals.resolve(pending["approval_id"], "approved")
        action.approval_id = pending["approval_id"]
        first = app.executor.execute(action)
        replay = app.executor.execute(action)
        print(pending["outcome"], first["outcome"], replay["outcome"])
        assert first["outcome"] == "done"
        assert replay["outcome"] == "duplicate_skipped"
        assert len(app.mail.outbox) == 1
    finally:
        app.db.close()
'@ | & $py -
```

Expected output is `queued_for_approval done duplicate_skipped`. This exercises one route with one surviving service instance. A fresh downstream process is a different failure case.

## Architecture and decisions

[System](../core/system.py) wires the registry, SQLite database, policy, approvals, ledger, memory, pipeline, tracer and local services. For a persistent synthetic experiment, pass an ignored directory such as `state/demo` to `System`. It creates `state.db` and `traces.jsonl`. Opening the database does not trigger reconciliation. A runner must explicitly call `app.executor.restart_reconcile()` after restoring its dependencies. That call retries only work that was never dispatched. Anything dispatched without a receipt is listed by `app.executor.uncertain()` for the owner. Pass every reply through `app.inbox.receive()` before acknowledging it.

| Decision | How it works and why |
|---|---|
| One plain Python executor | The [lead and four specialists](../registries/agents/) each have an allowed tool list. The [tool registry](../registries/tools/tools.yaml) sets the default policy tier for each tool. Central checks make an approval or retry auditable across roles. The five records describe intended behavior. No model loop consumes them yet. |
| Validate before execution | [Registry](../core/registry.py) loads YAML and validates against [JSON Schemas](../registries/schemas/). Inspect `reg.errors`. The [policy gate](../core/policy.py) evaluates agent, recipient, consent, terms, evidence, versions and permissions. The tiers are `act`, `act_and_notify`, `wait_for_approval` and `never`. Notification currently means an outcome label. |
| Bind decisions to content | [Approvals](../core/approvals.py) compare the payload, owner edit and registry snapshot. After a registry edit, explicitly call `reload_registry()`, render a new action and seek fresh approval if needed. Broad invalidation can void unrelated approvals. Adding a rule to [rules.yaml](../registries/rules/rules.yaml) does not implement its enforcement. |
| Record intent before dispatch | [SQLite WAL](../core/db.py) and the [ledger](../core/ledger.py) preserve intent before a service call. The gate decision, including the [kill switch](../core/killswitch.py), and the intent commit in one transaction. The executor then calls the service with a key, records completion and writes a [trace](../core/trace.py). A landed receipt can be recorded during a pause. A missing receipt requires a fresh gate decision. |
| Separate consent from editable facts | [Memory](../core/memory.py) tracks source, time, replacement and forgetting across prospect, own-work and business scopes. A separate append-only table protects consent for a known person ID. [Pipeline](../core/pipeline.py) holds routing and stage data. Consent follows every address a person has used, and records that share a mailbox are held for the owner. |

### Earlier approaches and why they changed

- **Blind restart retries and approval by ID alone.** Both failed the [original probe](review/review_safety.json). Checking receipts, stored intent, current policy and the complete approved payload closed those specific paths. Compare the [patched probe](review/review_safety_after.json) and [recovery tests](../tests/test_policy_recovery.py).
- **Using a successful mock acceptance as delivery proof.** [FactoryMock](../services/sandbox/services.py) returns placeholder fields and keeps receipts in memory. The real Week 2 contract is asynchronous. Persist order and run IDs before submission, reconcile uncertainty by status and distinguish acceptance from a completed release. A changed run can restart work. See the [pinned interface and contract tests](review/prior-work.md).
- **Relying on admission and guided answers.** The [first grade](review/interim-grade.json) and [second grade](review/attempt-two.json) exposed weaknesses despite passing admission. Earlier practice checks even accepted missing testimony. [Revision 3.0](review/revision-3.0.md) names timed exhibits, ties sources to claims and checks deliberately altered cases. It cannot establish what the grader sees.

## What is tested and where it breaks

The [Linux baseline](review/revision-3.0-tests.txt) records **62 pytest passes and one AnyIO deprecation warning**. It covers registration of two products, policy and approval checks, same-key retries, simulated crashes with surviving service objects, and public review records. Read [the incident tests](../tests/test_incident_outcomes.py) for the exact scope. The second product exercises a shared outreach path. Its owner-only fulfillment route is still unenforced.

Run these separately from pytest. They operate on synthetic data. Inspect the JSON even when a command exits successfully.

```powershell
& $py -m docs.review.review_safety
& $py -m docs.review.preflight
& $py -m docs.review.second_pass --check
Write-Output "second_pass exit $LASTEXITCODE"
& $py -m docs.review.boundary_checks --check
Write-Output "boundary_checks exit $LASTEXITCODE"
```

| Check | Current result and consequence |
|---|---|
| [Safety](review/review_safety.py) | Expect both `changed_body_accepted_by_gate` and `restart_reached_blocking_stub` to be false. A regression here blocks further dispatch testing. |
| [Preflight](review/preflight.py) | **Changed.** A stop is recorded during a pause, a missing destination is refused, and fresh services repeat nothing. A zero exit records observations only, so read the output. |
| [Second pass](review/second_pass.py) | **Changed.** Exit 0. All 11 targets hold. |
| [Boundary checks](review/boundary_checks.py) | **Changed.** Exit 0. All 9 targets hold. |

The [before and after record](review/safety-core.json) keeps the old results. The [test log](review/safety-core-tests.txt) shows 110 passes and the sabotage check.

The two target lists overlap. Do not add them into a bug count. The [quarantine helper](../core/quarantine.py) labels and wraps suspicious replies. End-to-end model isolation is unproven. The kill test covers a subsequent local refusal. It cannot guarantee interruption of in-flight requests. Forgetting a memory entry does not erase ledger, approval, pipeline, trace or export copies.

## Sim Hours and delivery status

The [admission snapshot](review/project-status.json) records world **2.0.0**, 44 components, 73 connections and six admitted **3.0.0** scenarios. All seven checks passed. The latest recorded interim grade is **66/100 on attempt two**. Revision 3.0 is ungraded. [The offline checker](../scripts/check_world.py) validates the saved snapshot in a clean checkout. A private legacy `simhours/scenarios.yaml` selects a different path. Keep old authoring material separate.

The [23 December lookup](review/operator-contract.json) supersedes the [older contract list](review/endpoints.json). Sim Hours now advertises `operator@1.0.0` over MCP Streamable HTTP. Sim Hours initiates `start_session`. The other tools are `describe`, `deliver`, `status` and `stop`. The two listed registrations were Factory endpoints. The Week 3 operator still needs an adapter and a separate registration. The platform documents part of the boundary. Requests are signed with Standard Webhooks (`webhook-id`, `webhook-timestamp`, `webhook-signature`). Reject timestamps more than five minutes off, and answer a repeated `webhook-id` with the first result. A run ends at once unless `start_session` answers `{"accepted": true}`. The `operator` input and output schemas were not readable from this connection, and no Week 3 operator scenario was listed on 23 December. Get both from the assignment before coding the boundary. Do not infer a working operator from a Factory health check.

Mosisa owns [Week 1 routing and the Week 2 delivery harness](review/prior-work.md). The [routing audit](../registries/products/routing-audit.yaml) is the second registered offer. Week 1 routing is not embedded in the runtime. Earlier claims about policy constitutions and a Lean appendix remain unverified in the reviewed commits. Keep them out of sales claims pending pinned evidence.

## Next steps in priority order

The builder's schedule is in UTC. Interim is due **23 December 2026 at 20:00**. Market Week opens **25 December at 06:00**. The graded run and repository evidence are due **26 December at 20:00**. Confirm any extensions in the current assignment.

1. **Protect the submission and start contract discovery today.** Recheck Sim Hours project status, version hashes and attempt rules with Mosisa. The [snapshot](review/project-status.json) displayed three remaining, while [earlier guidance](../CLAIMS.md) allowed fewer. Leave graded submissions to the owner, and note that the platform may submit the saved draft itself at the deadline. Obtain the operator schemas now so local contract tests can proceed alongside safety work.
2. **Done in the sandbox. Fix loss of consent first.** Reproduce `opt_out_paused` in [preflight](review/preflight.py) and `inbound_interrupted` in [second pass](review/second_pass.py). Persist pending inbound events before acknowledging them. Allow protective stop recording during a pause while keeping outbound effects blocked. Crash before and after each write, then resume, replay and reimport an alias. Require durable suppression and zero mock sends.
3. **Done in the sandbox. Close authorization and retry gaps.** Make a rejection terminal for the exact request, require affirmative budget authority and enforce recipient, memory, customer and fulfillment scope. Deduplicate the business step across routes. Persist downstream receipts and reconcile pipeline state. Repeat the probes with fresh services, conflicting decisions and concurrent workers. Require one effect and distinct trace IDs.
4. **Build the minimum working sales loop.** Confirm owner settings and terms. Implement lead, research, outreach, conversation and pilot delivery through the executor. Assemble per-role context with budgets, provenance and commitment-preserving compaction. Wire reply quarantine, owner edits, heartbeat and notification. Exercise the operator and Factory contracts against local doubles before connecting to the designated test environment.
5. **Prove the final run.** Build `market/` with at least 30 synthetic prospects, including five or more edge cases, and an owner script. Run four simulated weeks, export `memory/week_1.json` through `memory/week_4.json`, capture `traces/` and compute repeated-run `pass^k` in `evals/` from retained outcomes. Add the console for approval, stop, incident and trace review. Pass endpoint health and contract checks, then practice before any owner-authorized graded run.
6. **Reconcile the evidence.** Use the registries to prepare `OFFER.md` and `RULES.md` with at least ten numbered rules, each with an owner and scope. Document the implementation in `ARCHITECTURE.md` (two pages maximum) and `CONTEXT.md`. Ground `FAILURES.md`, `RESULTS.md` and the one-page `AUTONOMY.md` (Feng et al., 2025) in the same run artifacts. Refresh [README.md](../README.md) with the verified run commands. Update [CLAIMS.md](../CLAIMS.md) with every remaining limitation. Recheck the [interview brief](review/interim-defense.md) against what the code actually demonstrates.
