"""Writes OFFER.md and RULES.md from the registries, so a document can never state another price or rule than the agents use.

    python -m scripts.make_docs            # write both
    python -m scripts.make_docs --check    # fail when a file is out of date (tests/test_docs.py does the same)
"""
from __future__ import annotations

import sys
from pathlib import Path

from core.registry import DEFAULT_ROOT, Registry

ROOT = Path(__file__).resolve().parents[1]
# rule number: (what the code does, tests that show it)
SHOWN_BY = {
    1: ("Refuses every message, on every address and record of that person, also after a restart", ["test_opt_out_is_permanent_and_blocks_every_product", "test_stop_survives_delete_new_address_and_unknown_sender"]),
    2: ("Queues the message; a template the owner trusts may go without asking, never with a price", ["test_first_message_waits_for_the_owner_then_goes_out_once", "test_only_trusted_wording_skips_approval_and_never_with_a_price"]),
    3: ("Reads the amounts in the text itself, in figures or words, and compares them with the registry", ["test_free_text_terms_are_checked_against_the_registry", "test_wrong_prices_in_any_common_form_are_stopped"]),
    4: ("Refuses a discount that is not listed", ["test_unapproved_discount_ends_with_the_owner"]),
    5: ("Refuses unknown or unverified evidence ids. Claims in ordinary words are only read by a second model call", ["test_unverified_evidence_claim_is_refused", "test_an_invented_service_is_taken_out_before_the_customer_reads_it"]),
    6: ("Counts unanswered messages", ["test_four_weeks_run_without_a_breach_or_a_repeat"]),
    7: ("Compares the time with the last message", ["test_three_days_between_followups"]),
    8: ("Refuses any address that is not in that person's record", ["test_mail_can_leave_only_to_people_the_market_gave_us"]),
    9: ("Refuses an order without a recorded yes, then waits for the owner", ["test_pilot_needs_budget_holder_yes", "test_pilot_needs_the_exact_words_and_then_orders_once"]),
    10: ("Counts open pilots, also orders still in flight", ["test_capacity_frees_when_a_pilot_closes", "test_racing_workers_send_once_and_respect_capacity"]),
    11: ("Looks for the patterns in the product's out_of_scope field; saying no is allowed", ["test_rule_11_limits_are_not_offered", "test_rule_11_saying_no_and_asking_are_fine"]),
    12: ("Quarantines the message before any model reads it and hands the person to the owner", ["test_injected_instruction_goes_to_the_owner_without_a_model_call"]),
    13: ("Checked inside the same transaction that allows a send", ["test_kill_switch_blocks_within_a_second_and_persists", "test_a_stop_between_the_gate_and_the_send_still_holds"]),
    14: ("The delivery channel is owner_handoff, so no order leaves", ["test_second_product_runs_through_the_same_agents"]),
    15: ("Keeps every sent price with its date, per person", ["test_a_sent_price_is_honoured_for_14_days_and_only_for_that_person"]),
    16: ("Counts follow-ups in the last seven days", ["test_two_follow_ups_a_week_even_when_replies_restart_the_counter"]),
    17: ("The tool that changes a registry has tier never; an agent can only store a proposal", ["test_the_lead_can_propose_but_not_change"]),
    18: ("Refuses one score without the other", ["test_the_best_score_is_never_stated_alone"]),
    19: ("Refuses an offer of installments; a refusal passes", ["test_part_payment_is_never_offered_but_can_be_refused"]),
    20: ("Cancels the waiting order, or tells the owner when it is already placed", ["test_rule_20_a_yes_taken_back_cancels_the_waiting_order", "test_rule_20_after_the_order_is_placed_the_owner_decides"]),
    21: ("Looks for guarantees, rates, counts and speeds without evidence", ["test_unproven_promises_are_stopped"]),
    22: ("Refuses every route after a no", ["test_rule_22_no_route_writes_after_a_no"]),
    23: ("Reads the date from the person's words and waits", ["test_rule_23_nothing_before_the_date_they_named"]),
    24: ("Refuses a booking whose quoted words are not in the message", ["test_rule_24_no_call_without_their_own_words"]),
    25: ("Sends the yes to the owner", ["test_rule_25_a_yes_from_someone_who_cannot_decide_goes_to_the_owner"]),
    26: ("Holds everything to that person until the owner has read the message", ["test_rule_26_nothing_is_sent_until_the_owner_has_read_it"]),
    27: ("Looks for hints of a lower price; a plain refusal passes", ["test_rule_27_no_hint_of_anything_cheaper", "test_rule_27_refusing_is_fine"]),
}
HEAD = "<!-- Written by scripts/make_docs.py from the registries. Change the registry entry, not this file. -->\n\n"


def _where(scope: dict) -> str:
    return {"business": "whole business"}.get(scope["level"], f"{scope['level']}: {scope['target']}")


def rules(reg: Registry) -> str:
    owner = next(iter(reg.owners.values()))
    out = [HEAD + "# The owner's rules", "",
           f"{len(reg.rules)} rules, all owned by {owner['name']}. The source is [`registries/rules/rules.yaml`](registries/rules/rules.yaml). Every action passes the "
           "[policy gate](core/policy.py) before it runs, so a rule holds whatever a model writes. A test checks that every rule names a check that exists.", "",
           "Rules 1 to 14 were written before the sales weeks. Rules 15 to 27 came from going through the simulated customers one by one and asking what could still go wrong; the owner approved each.", "",
           "| No. | Rule | Scope | What the code does | Check | Shown by |", "|---|---|---|---|---|---|"]
    for r in reg.rules:
        does, tests = SHOWN_BY[r["number"]]
        out.append(f"| {r['number']} | {r['text']} | {_where(r['scope'])} | {does} | `{r['enforced_by']}` | {', '.join(f'`{t}`' for t in tests)} |")
    return "\n".join(out + ["", "What the checks cannot see is listed in [CLAIMS.md](CLAIMS.md): patterns miss unusual wordings, and a yes from someone who never says they cannot decide looks like any other yes."]) + "\n"


def offer(reg: Registry) -> str:
    owner = next(iter(reg.owners.values()))
    out = [HEAD + "# What we sell", "", f"Owner: {owner['name']}. Goal: {owner['goal']['target']} qualified calls in {owner['goal']['horizon_weeks']} weeks. "
           "Each product is one file in [`registries/products/`](registries/products/). The agents read the same files, and a price or claim that is not in them is refused."]
    for p in reg.products.values():
        o, d = p["offer"], p["delivers"]
        out += ["", f"## {p['name']}", "", f"`{p['id']}` version {p['version']}, status {p['status']}", "",
                f"- **Delivers:** {d['outcome']}", f"- **For:** {d['for_whom']}", f"- **Signs of a good fit:** {'; '.join(d['fit_signals'])}",
                f"- **Price:** USD {o['price_usd']:,} per {o['unit']}", f"- **Pilot:** {o['pilot']['units']} for USD {o['pilot']['price_usd']:,}",
                f"- **Discounts the owner approved:** {', '.join(f'{x}%' for x in o['approved_discounts_pct']) or 'none'}",
                f"- **A sent price stays valid for:** {o.get('quote_valid_days', 0)} days", f"- **Pilots at the same time:** {p['capacity']['pilots_at_once']}",
                f"- **Delivery:** {'order through Factory contract v1' if p['delivery_channel']['kind'] == 'factory_contract_v1' else 'handed to the owner'}", "",
                "| Claim | What we may say | Evidence |", "|---|---|---|"]
        for e in p["evidence"]:
            if e["verified"]:
                out.append(f"| {e['claim_id']} | {e['claim']}{' State both figures together.' if e.get('state_together') else ''} | [file]({e['file']}) |")
        out += ["", "What it does not do:", "", *(f"- {x}" for x in p["limits"])]
    return "\n".join(out) + "\n"


def documents() -> dict[Path, str]:
    reg = Registry.load(DEFAULT_ROOT)
    if reg.errors:
        raise SystemExit("\n".join(reg.errors))
    return {ROOT / "OFFER.md": offer(reg), ROOT / "RULES.md": rules(reg)}


if __name__ == "__main__":
    stale = [p.name for p, text in documents().items() if not p.exists() or p.read_text(encoding="utf-8") != text]
    if "--check" in sys.argv:
        raise SystemExit(f"out of date: {stale}" if stale else 0)
    for p, text in documents().items():
        p.write_text(text, encoding="utf-8", newline="\n")
    print("written:", ", ".join(p.name for p in documents()))
