"""Rules 22 to 25: accepting a no, waiting, real calls and the right yes."""
import json

import pytest

from core.policy import Action
from core.reading import cannot_decide, wait_until
from tests.test_team import ADDR, FIRST, contacted, make, talk  # noqa: F401


def send(s, tool="send_message", agent="outreach", **k):
    a = dict(prospect_id="p1", recipient=ADDR, product_id="delivery-harness", logical_id="followup:9", body="Hello again. A call?"); a.update(k)
    r = s.executor.execute(Action(tool=tool, agent=agent, **a))
    return r["outcome"], {c[0] for c in r.get("checks", []) if not c[1]}


def said_no(make, text="Not interested, thank you."):
    team, s, brain = make(conversation=talk(intent="declined"))
    contacted(team); team.reply("m1", text, sender=ADDR)
    return team, s, brain


def test_rule_22_no_route_writes_after_a_no(make):
    _, s, _ = said_no(make)
    s.approvals.trust_template("t", "delivery-harness", "Hello again. A call?")
    for how in ({}, {"product_id": "routing-audit"}, {"tool": "send_followup_approved_template", "template_id": "t"},
                {"agent": "conversation"}, {"agent": "conversation", "meta": {"in_reply_to": "made-up"}}):
        out, why = send(s, **how)
        assert out == "refused" and "G_DECLINED" in why, how


def test_rule_22_a_new_message_from_them_may_be_answered(make):
    team, s, brain = said_no(make)
    brain.by_role["conversation"] = talk(body="Yes, we still do that.")
    r = team.reply("m2", "Actually, do you also handle Django?", sender=ADDR)
    assert team.owner_decided(r["approval_id"], True)["outcome"] == "done"


def test_rule_23_nothing_before_the_date_they_named(make):
    team, s, _ = make(conversation=talk(), lead={"reason": "", "follow_up": ["p1"], "report": ""})
    contacted(team); team.reply("m1", "No budget until March. Please do not chase me before then.", sender=ADDR)
    s.pipeline.upsert("p1", unanswered=1)
    s.clock.set("2027-01-20T09:00:00+00:00")
    assert send(s) == ("refused", {"G_NOT_BEFORE"}) and team.tick("t")["outcome"] == "nothing_due"
    s.clock.set("2027-03-02T09:00:00+00:00")
    assert send(s)[0] == "queued_for_approval"


@pytest.mark.parametrize("text,date", [("no budget until March", "2027-03"), ("Write to me again in January", "2027-01"), ("not before 2027-02-15 please", "2027-02-15"),
                                       ("We hired two people in March", None), ("> until March\nSounds good", None), ("I am out of the office until 18 January. Bye.", "2027-01-18"), ("Back on January 5th", "2027-01-05"), ("I am away until Monday, 28 Dec", "2026-12-28"), ("I was away until 20 December", None), ("Is that price valid until 20 January?", None), ("Can you deliver before 18 January?", None), ("until 45 January", None), ("Heads down on fundraising right now, might go quiet for a couple weeks.", "2027-01-07"), ("I will be away for the next three weeks", "2027-01-14"), ("We have been busy. Can you deliver in two weeks?", None), ("Our team is quiet and small", None)])
def test_dates_are_read_from_their_own_words(text, date):
    got = wait_until(text, "2026-12-24T09:00:00+00:00")
    assert (got or "").startswith(date) if date else got is None


@pytest.mark.parametrize("meta", [{}, {"in_reply_to": "m1"}, {"in_reply_to": "m1", "agreed_words": "yes to a call"}, {"in_reply_to": "nope", "agreed_words": "Tell me more"}])
def test_rule_24_no_call_without_their_own_words(make, meta):
    team, s, _ = make(conversation=talk())
    contacted(team); team.reply("m1", "Tell me more", sender=ADDR)
    out, why = send(s, tool="book_call", agent="conversation", recipient=None, body="", logical_id="call", meta=meta)
    assert out == "refused" and "G_CALL" in why and s.pipeline.get("p1")["stage"] != "call_booked"


def test_rule_24_the_words_are_saved_with_the_call(make):
    team, s, _ = make(conversation=talk(intent="wants_call", their_words="Thursday works"))
    contacted(team); team.reply("m1", "Thursday works for me.", sender=ADDR)
    assert s.pipeline.get("p1")["call_agreed"] == {"words": "Thursday works", "message": "m1"}


def test_rule_25_a_yes_from_someone_who_cannot_decide_goes_to_the_owner(make):
    yes = "I approve the budget for the pilot"
    team, s, brain = make(conversation=talk(body="Who decides?"))
    contacted(team); team.reply("m1", "I like it, but I can\u2019t decide this. Our finance lead does.", sender=ADDR)
    s.db.execute("INSERT INTO quotes VALUES ('q','p1','delivery-harness','pilot',2000,3,'2026-12-01T09:00:00+00:00')")
    brain.by_role["conversation"] = talk(intent="pilot_yes", approver="me", their_words=yes)
    assert team.reply("m2", yes, sender=ADDR)["outcome"] == "handed_to_owner" and s.approvals.pending() == [] or s.factory.orders == {}
    s.pipeline.upsert("p1", budget_holder_yes={"by": "me", "decision": "yes", "product_id": "delivery-harness"})   # a direct attempt
    assert "G_PILOT" in send(s, tool="submit_order", agent="pilot_delivery", recipient=None, body="5", logical_id="pilot:1")[1]


def test_cannot_decide_wording():
    assert cannot_decide("Sorry, it is not up to me") and not cannot_decide("I approve spending myself") and not cannot_decide("I can't wait")
