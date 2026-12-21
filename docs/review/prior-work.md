# Prior work and the Factory v1 boundary

Mosisa Olana built both earlier projects. This review on 21 December 2026 inspected pinned GitHub source. No earlier harness was run and no order was placed. The product registries hold the active sales wording and commercial terms.

| Evidence | What the inspected files support | Boundary |
|---|---|---|
| [Routing audit R1](../../registries/products/routing-audit.yaml) | The [Pi router](https://github.com/mosisaolana/routed-harness/blob/c56657b985820974e12e17d79af1e5b72300ad86/plugin/router.ts#L223-L299) uses a [policy decision](https://github.com/mosisaolana/routed-harness/blob/c56657b985820974e12e17d79af1e5b72300ad86/plugin/src/decide.ts#L84-L149) to select a model and thinking level. | No measured Week 3 savings or embedded router. |
| [Delivery H1](../../registries/products/delivery-harness.yaml) | The [release log](https://github.com/mosisaolana/verified-delivery-harness/blob/b2622e20151e5a97178df448b7edc22a2135417a/RELEASES.md#L7-L9) records a Halden Trail change as v2. | Historical example only. |
| Delivery H2 | The [release gate](https://github.com/mosisaolana/verified-delivery-harness/blob/b2622e20151e5a97178df448b7edc22a2135417a/src/harness/gate.py#L110-L134) can record known failures or quarantine rules. | A release alone cannot support an all-tests-pass claim. |
| Retired H3 | The inspected Week 2 trees did not establish the V1/V2 constitutions or Lean 4 appendix. | Leave these out until there is a verifiable path or commit. |
| Delivery H4 | The [Factory server](https://github.com/mosisaolana/verified-delivery-harness/blob/b2622e20151e5a97178df448b7edc22a2135417a/src/harness/server.py#L284-L296) and [contract test](https://github.com/mosisaolana/verified-delivery-harness/blob/b2622e20151e5a97178df448b7edc22a2135417a/tests/test_contract_e2e.py#L68-L101) define asynchronous submission and polling. | Week 3 still uses a [local double](../../services/sandbox/services.py). |

## Factory hand-off to implement

1. Persist the synthetic pilot's stable order and run identifiers before submitting. The declared inputs to `submit_order` are `order_id` and `kind` (`new_product` or `change`). Optional fields are `run_id`, `product_id`, `client_name`, `request_text`, `world`, `virtual_now` and `model_gateway`. Approval must bind the final request.
2. [Acceptance](https://github.com/mosisaolana/verified-delivery-harness/blob/b2622e20151e5a97178df448b7edc22a2135417a/src/harness/orders.py#L185-L200) returns `accepted`, `product_id` and `message`. Keep the caller's order ID. Poll `order_status(order_id)` for `order_id`, `state`, `stage`, `note` and optional `release`. An unknown ID returns a failed state with an explanatory note. Acceptance alone proves no release.
3. Reconcile ambiguous timeouts before considering another submission. The [webhook handler](https://github.com/mosisaolana/verified-delivery-harness/blob/b2622e20151e5a97178df448b7edc22a2135417a/src/harness/server.py#L172-L199) caches transport replies by webhook ID. The [order pipeline](https://github.com/mosisaolana/verified-delivery-harness/blob/b2622e20151e5a97178df448b7edc22a2135417a/src/harness/orders.py#L152-L188) can treat a changed run as new work and can requeue failed or interrupted work. Blind resubmission can restart delivery. Test this boundary with persistent sandbox receipts before integrating.

## Parrot interview defense

**Why share one executor?** Every agent can use the same policy and ledger. The old retry path bypassed policy and the approval check accepted changed wording. The [regression suite](../../tests/test_policy_recovery.py) forces both failures and checks the corrected decisions.

**What is still uncertain?** The [local results](verification.txt) exercise SQLite with surviving sandbox services. Loss of downstream state still needs a separate restart test. The [limitations](../../CLAIMS.md) distinguish local recovery, scenario admission and a graded run.
