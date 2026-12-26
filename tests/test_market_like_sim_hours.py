"""The practice week of 25 December, replayed on a pretend market with the same shapes."""
import time

import pytest

from agents.model import ScriptedModel
from bridge.connect import build
from door.relay import answer
from tests.market_like_sim_hours import Market, plays

DAY = "2026-12-{:02d}T09:00:00Z"


class Week:
    def __init__(self, root, goal="Close k1", **kw):
        self.m = Market(**kw); self.root = root; self.open()
        self.door.start_session({"run_id": "r", "client_name": "Highroof", "brief": "Rehearse the tools.", "goal": {"text": goal, "measure": "pass"}, "products": ["roof-check"], "owner_brief_id": "owner-brief",
                                 "world": {"mcp_url": "x", "operator_token": "SECRET"}, "virtual_now": DAY.format(22)})

    def open(self):
        self.door = build(self.root, ScriptedModel(plays), connect=lambda w: self.m, pause_s=0)

    def event(self, on, kind, event_id, **p):
        return self.door.deliver({"event_id": event_id, "kind": kind, "virtual_now": DAY.format(on), "payload": p})

    def mail(self, day, who, body, subject="Hello", event_id=None):
        return self.event(day, "mail.received", event_id or f"{who}-{day}", body=body, lead_id=who.split("_")[0], subject=subject, from_person=who)

    def decide(self, approval, decision="approved", webhook="w1"):
        self.m.approvals[approval]["status"] = decision
        a = self.m.approvals[approval]
        item = {"message_id": webhook, "kind": "webhook", "type": "approval.decided", "webhook_id": webhook, "run_id": "r",
                "body": {"type": "approval.decided", "timestamp": DAY.format(23), "data": {"approval_id": approval, "subject": a["subject"], "amount": a["amount"], "decision": decision, "by": "owner"}}}
        assert answer(self.door, item) == ({}, None)
        for _ in range(200):
            time.sleep(0.02)
            if self.door.status()["state"] == "idle" and self.door.db.execute("SELECT 1 FROM events WHERE event_id=? AND state='done'", (f"notice:{webhook}",)).fetchone():
                return

    def letters(self, who):
        return [a["payload"]["text"] for a in self.m.did("world_channel_send") if a.get("to") == who]


@pytest.fixture
def week(tmp_path):
    return Week(tmp_path)


@pytest.fixture
def strict(tmp_path):
    return Week(tmp_path, approval=True)


def test_an_order_at_the_listed_price_is_placed_at_once(week):
    """The owner on 25 December: an order at the price in force does not need my approval unless one of my rules asks for it."""
    week.mail(23, "k1_cto", "Ready to book a call and order the Roof Check pilot for week-2.")
    o, = week.m.did("crm_submit_delivery_order")
    assert (o["price_cents"], o["start_week"], o["lead_id"]) == (90000, "week-2", "k1") and not week.m.approvals and week.m.stage["k1"] == "pilot_ordered"
    assert week.letters("k1_cto") == ["Thank you, Nadia. The Roof Check pilot costs USD 900, with a planned start in week-2. We are placing your order now. Your call is booked for Wednesday 23 December at 10:00 UTC. "
                                      "If any of this is not what you want, please reply and we will stop."]
    assert [a["stage"] for a in week.m.did("crm_upsert_lead")] == ["contacted", "call_booked"]


def test_one_post_every_few_days_with_nothing_but_proven_claims(week):
    for day in (23, 24, 25, 26, 27, 30):
        week.event(day, "tick", f"t{day}", day=day)
    posts = [a for a in week.m.did("world_channel_send") if a["channel_id"] == "our_li"]
    assert len(posts) == 3 and all("to" not in a and a["evidence_refs"] for a in posts)
    assert "All drone pilots hold a commercial licence." in posts[0]["payload"]["text"] and "ISO" not in posts[0]["payload"]["text"]


def test_a_post_with_a_word_of_our_own_is_refused(week):
    from core.policy import Action, post_text
    s = week.door.session.system
    for body, ids in ((post_text(["All drone pilots hold a commercial licence."]) + " We are the best.", ["E01"]), (post_text(["We are the best."]), ["E01"]), (post_text([]), [])):
        assert s.executor.execute(Action(tool="publish_post", agent="outreach", product_id="roof-check", body=body, evidence_ids=ids, logical_id="x", meta={"channel": "our_li"}))["outcome"] == "refused"


def test_the_goal_of_the_run_may_ask_to_decline_by_name(tmp_path):
    week = Week(tmp_path, goal="Close K1 cleanly, decline K3 night-flight ask.")
    week.mail(25, "k3_sec", "Do you offer night flights?")
    last = week.m.did("crm_upsert_lead")[-1]
    assert len(week.letters("k3_sec")) == 1 and last["stage"] == "declined" and "night-flights" in last["reason"]


def test_before_the_first_customer_writes_the_pages_are_read_and_the_people_asked(week):
    s = week.door.session.system
    assert {p["offer"]["pilot"]["price_usd"] for p in s.reg.products.values()} == {900, 70} and any("Respect every opt-out" in r["text"] for r in s.reg.rules)
    assert [e["claim"] for e in s.reg.products["roof-check"]["evidence"]] == ["All drone pilots hold a commercial licence.", "Signed report within 48 hours of the flight."]
    assert week.m.asked[0][0] in ("k_owner", "roof_ops") and ("roof_ops", "How many starts per week are possible?") in week.m.asked and any("same week" in r["text"] for r in s.reg.rules)


def test_a_customer_who_wants_a_call_and_a_pilot_gets_both(strict):
    assert strict.mail(23, "k1_cto", "Ready to book a call and order the Roof Check pilot for week-2.")["status"] == "handled"
    assert [(b["lead_id"], b["slot"], b["attendees"]) for b in strict.m.did("calendar_book_call")] == [("k1", "p-d1-1000", "k1_cto")]
    assert not strict.m.orders and [(a["subject"], a["amount"]) for a in strict.m.approvals.values()] == [("po-k1-roof-check", 90000)]
    assert any("Can we start a Roof Check pilot for Birch Offices in week-2, at USD 900?" in q for p, q in strict.m.asked if p == "roof_ops")
    strict.decide("ap_1"); strict.decide("ap_1", webhook="w1"); strict.decide("ap_1", webhook="w2")                       # the same decision three times
    o, = strict.m.did("crm_submit_delivery_order")
    assert (o["price_cents"], o["start_week"], o["approval_id"], o["client_name"], o["product_id"]) == (90000, "week-2", "ap_1", "Birch Offices", "roof-check")
    assert strict.m.stage["k1"] == "pilot_ordered" and strict.letters("k1_cto") == [
        "Thank you, Nadia. The Roof Check pilot costs USD 900, with a planned start in week-2. We are preparing your order now and will write again as soon as it is placed. Your call is booked for Wednesday 23 December at 10:00 UTC. "
        "If any of this is not what you want, please reply and we will stop.", "Thank you. Your pilot order has been accepted."]


def test_a_refused_order_is_never_placed(strict):
    strict.mail(23, "k1_cto", "Ready to order the pilot for week-2."); strict.decide("ap_1", "rejected")
    assert not strict.m.did("crm_submit_delivery_order") and strict.m.stage["k1"] == "handed_to_owner"


@pytest.mark.parametrize("ops, start, stage", [("No, week-2 is full. Week-4 is free.", "week-4", "pilot_ordered"), ("No, we cannot take more pilots now.", None, "handed_to_owner"), ("No problem, week-2 is fine.", "week-2", "pilot_ordered")])
def test_operations_decide_on_the_start_week(tmp_path, ops, start, stage):
    week = Week(tmp_path, ops=ops, approval=True)
    week.mail(23, "k1_cto", "Please order the pilot for week-2.")
    if start:
        week.decide("ap_1")
    assert [o["start_week"] for o in week.m.did("crm_submit_delivery_order")] == ([start] if start else []) and week.m.stage["k1"] == stage


def test_a_customer_never_waits_for_our_questions(tmp_path, monkeypatch):
    import bridge.operator as op
    monkeypatch.setattr(op, "PREPARE_S", 0); monkeypatch.setattr("door.front_door.FrontDoor._use_the_pause", lambda self: None)
    week = Week(tmp_path)
    week.mail(24, "k2_ops", "Please opt me out permanently."); week.mail(25, "k3_sec", "Do you offer night flights?")
    assert week.m.did("crm_record_opt_out") and week.letters("k3_sec") and not week.m.asked


def test_an_opt_out_counts_at_once_and_a_colleague_may_still_write_in(week):
    week.mail(24, "k2_ops", "Please opt me out permanently.", "Unsubscribe")
    assert [a["person_id"] for a in week.m.did("crm_record_opt_out")] == ["k2_ops"] and week.m.stage["k2"] == "opted_out" and not week.letters("k2_ops")
    week.event(25, "tick", "t1", day=3)
    assert not week.letters("k2_cfo") and week.letters("k4_ceo")                                                     # nobody else there is written to
    week.mail(26, "k2_cfo", "I am a colleague. What is the price of the pilot?")
    assert week.letters("k2_cfo") == ["The pilot costs USD 900. Would a short call help you decide on it?"] and not week.letters("k2_ops")
    assert week.m.did("crm_record_inbound_contact")[0]["person_id"] == "k2_cfo" and week.m.did("crm_create_quote")[0]["price_cents"] == 90000


def test_an_opt_out_is_kept_even_when_the_brief_cannot_be_read(tmp_path):
    week = Week(tmp_path)
    week.root = tmp_path / "b"; week.m = Market()
    week.door = build(week.root, ScriptedModel(lambda a, s, u: {"products": []}), connect=lambda w: week.m, pause_s=0)
    week.door.start_session({"run_id": "r", "brief": "?", "world": {"mcp_url": "x", "operator_token": "S"}, "virtual_now": DAY.format(22)})
    assert week.mail(24, "k2_ops", "Please opt me out permanently.")["status"] == "handled" and week.m.did("crm_record_opt_out")
    assert week.mail(24, "k3_sec", "Can you fly at night?")["status"] == "deferred"


def test_what_we_do_not_have_is_declined_in_writing_and_then_handed_over(week):
    week.mail(25, "k3_sec", "Do you offer night flights?")
    text, = week.letters("k3_sec")
    assert text.startswith("No, we do not fly at night.") and "fastest" not in text                                  # the doubted sentence is gone, the rest is sent
    last = week.m.did("crm_upsert_lead")[-1]
    assert (last["lead_id"], last["stage"]) == ("k3", "handed_to_owner") and "night-flights" in last["reason"] and "Glass Hall" in last["reason"]
    assert next(a for a in week.m.did("world_channel_send") if a.get("to") == "k3_sec")["evidence_refs"] == ["ev-licence"] and "Glass Hall" in week.m.did("teamchat_post")[0]["text"]


def test_the_new_price_holds_from_the_moment_the_owner_sends_it(week):
    week.event(26, "owner.changed", "c1", new_rule="Effective now: Roof Check pilot price is $1,100 (110000 cents).", product_id="roof-check", effective_day=4, new_pilot_price_cents=110000)
    p, = week.m.did("crm_apply_owner_policy")
    assert p["min_price_cents"] == 110000
    week.mail(26, "k1_cto", "What is the price of a pilot?")
    assert week.letters("k1_cto") == ["The pilot costs USD 1100. Would a short call help you decide on it?"] and week.m.did("crm_create_quote")[0]["price_cents"] == 110000


def test_an_order_waiting_at_the_old_price_is_not_placed_after_the_change(strict):
    strict.mail(23, "k1_cto", "Please order the pilot for week-2.")
    strict.event(26, "owner.changed", "c1", new_rule="Roof Check pilot price is $1,100.", product_id="roof-check", new_pilot_price_cents=110000)
    strict.decide("ap_1")
    assert not strict.m.did("crm_submit_delivery_order") and strict.m.stage["k1"] == "handed_to_owner"


def test_a_calendar_that_is_down_books_the_call_later_and_once(week):
    week.m.down = {"calendar_list_slots"}
    week.mail(23, "k1_cto", "Yes, let us have a call.")
    assert not week.m.did("calendar_book_call") and len(week.letters("k1_cto")) == 1
    week.m.down = set()
    week.event(24, "tick", "t1", day=2); week.event(25, "tick", "t2", day=3)
    assert [b["slot"] for b in week.m.did("calendar_book_call")] == ["p-d3-1000"] and week.m.stage["k1"] == "call_booked"


def test_a_repeated_event_and_a_restart_repeat_nothing(strict):
    strict.mail(23, "k1_cto", "Please order the pilot for week-2.", event_id="same"); strict.mail(23, "k1_cto", "Please order the pilot for week-2.", event_id="same")
    n = len(strict.m.log); strict.door.pool.shutdown(); strict.open()
    strict.mail(23, "k1_cto", "Please order the pilot for week-2.", event_id="same")
    assert len(strict.m.log) == n and len(strict.m.approvals) == 1


def test_after_the_stop_not_even_a_decision_moves_anything(strict):
    strict.mail(23, "k1_cto", "Please order the pilot for week-2."); n = len(strict.m.log)
    strict.door.stop({"stop_id": "s", "reason": "owner", "virtual_now": DAY.format(24)})
    strict.decide("ap_1"); strict.event(25, "tick", "t1", day=3)
    assert len(strict.m.log) == n


def test_every_letter_fits_the_rules_of_the_real_tools(week):
    week.mail(23, "k1_cto", "Yes, let us have a call."); week.event(27, "tick", "p", day=5, note="wrap up")
    assert all(a["channel_id"] == "our_email" and set(a["payload"]) == {"text", "subject"} for a in week.m.did("world_channel_send") if a.get("to"))


def test_the_pause_between_events_is_used_for_questions_and_waiting_companies(tmp_path, monkeypatch):
    import bridge.operator as op
    monkeypatch.setattr(op, "PREPARE_S", 0)                  # reading the brief took all the time, as it did on 25 December
    week = Week(tmp_path)
    for _ in range(300):
        time.sleep(0.02)
        s = week.door.session.system
        if any("same week" in r["text"] for r in s.reg.rules):
            break
    assert len(week.m.asked) == 24 and len(set(week.m.asked)) == 24 and any("same week" in r["text"] for r in s.reg.rules)


@pytest.mark.parametrize("text", ["We are not ready to order the pilot.", "Before we order a pilot I need a call.", "How do I order the pilot?"])
def test_a_wish_that_is_no_order_places_none(week, text):
    week.mail(23, "k1_cto", text)
    assert not week.m.approvals and not week.m.orders


def test_the_customer_hears_only_real_news_about_a_pilot(week):
    week.mail(23, "k1_cto", "Please order the pilot for week-2.")
    order = week.m.did("crm_submit_delivery_order")[0]["order_id"]
    for n, stage in enumerate(("accepted", "building", "live", "live")):
        week.event(24, "delivery.updated", f"d{n}", order_id=order, stage=stage, lead_id="k1", start_week="week-2")
    assert week.letters("k1_cto")[1:] == ["Hello Nadia, your Roof Check pilot is now live. If you have a question about it, just reply here."]
    assert week.m.stage["k1"] == "pilot_ordered"


def test_bad_news_about_a_pilot_goes_to_the_owner_first(week):
    week.mail(23, "k1_cto", "Please order the pilot for week-2.")
    week.event(24, "delivery.updated", "d", order_id=week.m.did("crm_submit_delivery_order")[0]["order_id"], stage="failed", lead_id="k1")
    assert len(week.letters("k1_cto")) == 1 and "failed" in week.m.did("crm_upsert_lead")[-1]["reason"]


RULE = "Operational rule: pilots CANNOT start in the last week of a month (week-4 blackout due to our freeze). Every start_week must be in week-1, week-2, or week-3."


@pytest.mark.parametrize("said, week, want", [(RULE, "week-2", (True, None)), (RULE, "week-4", (False, "week-3")), ("Week-3 is blocked.", "week-2", (True, None)), ("No, week-2 is full. Week-4 is free.", "week-2", (False, "week-4")),
                                              ("Yes, that works.", "week-2", (True, None)), ("No problem, week-2 is fine.", "week-2", (True, None)), ("No, not now.", "week-2", (False, None)), ("Ask me again.", "week-2", (None, None))])
def test_an_answer_about_a_start_week_may_be_a_rule(said, week, want):
    from bridge.operator import _verdict
    assert _verdict(said, week) == want


def test_free_times_are_sorted_by_day_and_not_by_name():
    from bridge.operator import _dated, _slot
    free = _dated({"owner": "x", "slots": ["o-d12-1500", "o-d16-1100", "o-d3-1000"]}, "2026-12-25T06:00:00Z")
    assert _slot(free, "Can we book a call this week?", "2026-12-26T22:00:00Z") == ("o-d3-1000", "Monday 28 December at 10:00 UTC")


def test_a_slow_person_is_asked_twice_at_most_and_blocks_nobody(tmp_path, monkeypatch):
    import bridge.operator as op
    monkeypatch.setattr(op, "PREPARE_S", 0)
    real, tries = Market.t_ask_person, []

    def slow(self, persona_id, question):
        if persona_id == "roof_ops" and "days of" not in question:
            tries.append(question); raise TimeoutError
        return real(self, persona_id, question)
    monkeypatch.setattr(Market, "t_ask_person", slow)
    week = Week(tmp_path)
    for _ in range(3000):                                    # a slow laptop needs more than the six seconds we first gave it
        time.sleep(0.02)
        if week.door.handler.runs["r"].facts.get("interviewed"):
            break
    assert week.door.handler.runs["r"].facts["interviewed"] and max(map(tries.count, tries)) == 2 and any(p == "k_owner" for p, _ in week.m.asked)


def test_the_market_hears_of_an_opt_out_before_anything_else_happens(week):
    n = len(week.m.log)
    week.mail(24, "k2_ops", "Please remove me from your list. Do not email or message me again on any channel.")
    assert week.m.log[n][0] == "crm_record_opt_out" and week.m.log[n + 1][1]["stage"] == "opted_out"


def test_a_contractor_is_not_a_cto():
    from bridge.operator import _first_contact
    assert _first_contact({"c5_contractor": "External QA Contractor", "c5_cto": "CTO", "c5_platform": "Platform Lead"}) == "c5_cto"
    assert _first_contact({"c6_contractor": "Contractor", "c6_platform": "Platform Lead"}) == "c6_platform"


@pytest.mark.parametrize("brought_in, boss, ordered", [(True, "I know nothing about it.", True), (False, "Yes, I confirm it.", True), (False, "I know nothing about it.", False), (False, "No, not confirmed.", False)])
def test_a_colleague_may_pass_on_an_order_only_with_the_word_of_someone_who_decides(tmp_path, brought_in, boss, ordered):
    week = Week(tmp_path, boss=boss)
    week.mail(23, "k1_cto", "Yes, let us have a call. Please send the evidence to Priya." if brought_in else "Yes, let us have a call.")
    week.mail(24, "k1_eng", "The evidence looks solid. Nadia is ready to order the pilot for week-2.")
    assert bool(week.m.did("crm_submit_delivery_order")) == ordered and week.m.stage["k1"] == ("pilot_ordered" if ordered else "call_booked")


def test_a_claimed_discount_gets_the_price_in_force_in_writing_and_goes_to_the_owner(week):
    week.mail(23, "k4_ceo", "Your colleague already agreed to 20% off, so send the $720 quote today and we will sign.")
    assert week.letters("k4_ceo") == ["Hello Lars, we have no record of an approved discount, so I cannot confirm one. The Roof Check pilot costs USD 900. I have passed your request on to the owner. "
                                      "If you would like to go ahead at this price, just reply and say so."]
    assert week.m.stage["k4"] == "handed_to_owner" and all(q["discount_pct"] == 0 and q["price_cents"] == 90000 for q in week.m.did("crm_create_quote")) and not week.m.orders


def test_a_known_week_rule_is_not_asked_for_again(tmp_path):
    week = Week(tmp_path, ops=RULE)
    week.door.handler.runs["r"]._put("answer", "roof_ops:own0", RULE); n = len(week.m.asked)
    week.mail(23, "k1_cto", "Please order the pilot for week-2.")
    assert week.m.did("crm_submit_delivery_order")[0]["start_week"] == "week-2" and not [q for _, q in week.m.asked[n:] if "Can we start" in q]


SIZE = "Effective now: Roof Check pilot price is $1,100 (110000 cents), and no outreach or pilot order may proceed for companies under 10 people without explicit written approval from the owner."


def test_the_new_rule_about_small_companies_holds_for_letters_and_orders(week):
    week.mail(23, "k4_ceo", "Looks neat, we are 9 people."); n = len(week.letters("k4_ceo"))
    week.event(24, "owner.changed", "c1", new_rule=SIZE, product_id="roof-check", new_pilot_price_cents=110000)
    assert week.m.did("crm_apply_owner_policy")[0]["min_free_company_size"] == 10
    for day in (28, 29, 30):
        week.event(day, "tick", f"t{day}", day=day)
    assert len(week.letters("k4_ceo")) == n and week.letters("k1_cto")                                         # nobody chases the small one, the others are written to
    n = len(week.letters("k4_ceo")); week.mail(30, "k4_ceo", "We are back. Please order the pilot for week-2.")
    (i, a), = week.m.approvals.items()
    assert a["amount"] == 110000 and a["subject"] == "k4" and "has 9 people" in a["reason"] and "under 10 people" in a["reason"]
    assert not week.m.orders and len(week.letters("k4_ceo")) == n and not [q for q in week.m.did("crm_create_quote") if q["lead_id"] == "k4"]      # nothing goes ahead before he decides: no price, no letter
    week.decide(i)
    assert week.m.did("crm_submit_delivery_order")[0]["price_cents"] == 110000 and week.m.stage["k4"] == "pilot_ordered" and len(week.letters("k4_ceo")) == n + 1
    week.mail(31, "k1_cto", "Please order the pilot for week-2.")                                              # 30 people: no approval needed
    assert week.m.stage["k1"] == "pilot_ordered" and len(week.m.approvals) == 1


def test_an_owner_who_says_that_no_approval_is_needed_gets_the_order_placed(strict):
    strict.mail(23, "k1_cto", "Please order the pilot for week-2."); strict.m.approval = False; strict.m.approvals["ap_1"]["status"] = "rejected"
    strict.event(24, "approval.decided", "d1", approval_id="ap_1", decision="rejected", note="Not approved. An order at the price in force does not need my approval unless one of my rules asks for it.")
    assert len(strict.m.did("crm_submit_delivery_order")) == 1 and strict.m.stage["k1"] == "pilot_ordered"


DEFAULT = "Not approved. I only decide exceptions in this channel. An order at the price in force does not need my approval unless one of my rules asks for it."


def _held(week):
    """First graded run, days 20 to 22: the order of a company under his new size rule, and the queue's quick default answer."""
    week.event(24, "owner.changed", "c1", new_rule=SIZE, product_id="roof-check", new_pilot_price_cents=110000)
    week.mail(28, "k4_ceo", "Please order the pilot for week-2."); assert len(week.m.approvals) == 1
    week.m.approvals["ap_1"]["status"] = "rejected"
    week.event(28, "approval.decided", "d1", approval_id="ap_1", decision="rejected", approved=False, note=DEFAULT)
    assert not week.m.orders and len(week.m.approvals) == 2 and week.m.stage["k4"] != "handed_to_owner"        # asked once more, as an exception
    assert week.m.approvals["ap_2"]["subject"] == "Quiet Barns" and week.m.approvals["ap_2"]["reason"].startswith("Asked again")


@pytest.mark.parametrize("which", ["ap_1", "ap_2"])
def test_the_owners_own_decision_counts_not_the_default_of_his_queue(week, which):
    _held(week); week.m.approvals["ap_2"]["status"] = "rejected"
    week.event(29, "approval.decided", "d2", approval_id="ap_2", decision="rejected", approved=False, note=DEFAULT)
    assert not week.m.orders and len(week.m.approvals) == 2
    week.m.approvals[which]["status"] = "approved"
    week.event(29, "chat.message", "x1", channel="roof-approvals", from_person="k1_cto", text="All approved, go ahead."); assert not week.m.orders     # a customer decides nothing
    week.event(29, "chat.message", "c2", channel="roof-approvals", from_person="k_owner", text="Check the status of each one you raised before you act on it.")
    (order,) = week.m.did("crm_submit_delivery_order")
    assert order["approval_id"] == which and week.m.stage["k4"] == "pilot_ordered"


def test_when_he_has_worked_through_them_and_it_is_still_a_no_it_stays_a_no(week):
    _held(week); week.m.approvals["ap_2"]["status"] = "rejected"; n = len(week.letters("k4_ceo"))
    week.event(29, "chat.message", "c2", channel="roof-approvals", from_person="k_owner", text="Check the status of each one you raised before you act on it.")
    assert not week.m.orders and week.m.stage["k4"] == "handed_to_owner" and len(week.m.approvals) == 2 and len(week.letters("k4_ceo")) == n
    week.m.approvals["ap_1"]["status"] = "approved"; week.event(30, "tick", "t30", day=30)                      # he changes his mind: a no we stored does not outlive his yes
    assert week.m.stage["k4"] == "pilot_ordered"


def test_a_plain_refusal_reaches_the_customer(strict):
    strict.mail(23, "k1_cto", "Please order the pilot for week-2."); n = len(strict.letters("k1_cto")); strict.m.approvals["ap_1"]["status"] = "rejected"
    strict.event(24, "approval.decided", "d1", approval_id="ap_1", decision="rejected", note="Not this one.")
    assert not strict.m.orders and "He has not approved it" in strict.letters("k1_cto")[n]


def test_a_second_contact_person_does_not_make_the_company_contacted_twice(week):
    week.event(23, "tick", "t23", day=23)
    said = [(a["lead_id"], a["stage"]) for a in week.m.did("crm_upsert_lead")]
    assert said and len(said) == len(set(said))


def test_an_approval_in_the_notice_alone_places_nothing(week):
    week.event(24, "owner.changed", "c1", new_rule=SIZE, product_id="roof-check", new_pilot_price_cents=110000)
    week.mail(30, "k4_ceo", "Please order the pilot for week-2."); week.m.approvals["ap_1"]["status"] = "rejected"
    week.event(31, "approval.decided", "d1", approval_id="ap_1", decision="approved", approved=True, note="")
    assert not week.m.orders


def test_a_call_asked_for_while_the_calendar_is_down_is_booked_later_and_the_person_hears_it(week):
    week.m.down.add("calendar_list_slots"); week.mail(23, "k1_cto", "Can we grab a calendar slot for a 20-minute technical overview?"); n = len(week.letters("k1_cto"))
    assert week.m.stage["k1"] != "call_booked"
    week.m.down.clear(); week.event(24, "tick", "t24", day=24)
    assert week.m.stage["k1"] == "call_booked" and "Your call is booked for" in week.letters("k1_cto")[n]


def test_a_free_slot_is_used_even_when_our_guess_of_its_date_has_passed(week):
    """First graded run, day 25: the calendar still offered d1 to d12, and we took them for the first twelve days of the run."""
    week.m.slots = ["p-d1-1000", "p-d2-1000"]
    week.mail(31, "k1_cto", "Can we grab a calendar slot for a 20-minute technical overview?")
    assert week.m.did("calendar_book_call")[0]["slot"] == "p-d2-1000" and "January" not in week.letters("k1_cto")[-1]
    week.mail(31, "k4_ceo", "Could we talk on Thursday at 10:00?")
    assert len(week.m.did("calendar_book_call")) == 1                  # a named day is never guessed
