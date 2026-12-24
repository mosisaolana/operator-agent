"""Rules 1 and 26. A clear stop is permanent, an unclear one waits for the owner, a buyer is never silenced by mistake."""
import pytest

from core.inbox import asks_to_stop, unclear
from tests.test_team import ADDR, contacted, make, talk  # noqa: F401

STOPS = ["Please stop emailing me.", "STOP", "stop please", "unsubscribe", "Take me off your list, please.", "Remove my email from your database",
         "I would rather not hear from your company again.", "No more emails please", "Leave me alone", "Do not contact our company again", "Lose my number",
         "Don't ever write to me again.", "Don\u2019t email me.", "Kindly discontinue these messages", "pls stop mailing me", "stop sending me this",
         "Delete my data and never contact me", "I do not want to hear from you", "Please never contact us again, thanks", "Quit writing to us"]
UNCLEAR = ["This is spam", "I'm not going to ask again, quit it", "Do not message me on this address", "How did you get my address?", "Arr\u00eatez de m'\u00e9crire s'il vous pla\u00eet",
           "Bitte keine E-Mails mehr an mich", "\u12a5\u1263\u12ad\u1205 \u12a0\u1275\u133b\u134d\u120d\u129d", "Je voudrais conna\u00eetre votre prix pour cinq modifications"]
FINE = ["Can you stop by our office on Monday?", "Our tests stop working after each release.", "Don't call me before 5 pm, but yes let us talk.",
        "How do we stop the pilot if needed?", "Please don't email me the PDF, share a link instead.", "We want to stop writing tests by hand.",
        "Five small bug fixes, Python backend, pytest", "Budget approved. Go ahead with five small changes.", "Sounds good.", "Merci! That helps, let us talk on Thursday.", "Selam, what does it cost per change?", "Django, FastAPI, pytest", "ok", "How do I stop getting so many bugs?",
        "Don't email me until March, we have no budget.", "> please stop emailing me\nSure, send the price."]


@pytest.mark.parametrize("text", STOPS)
def test_clear_stops_are_recorded(text):
    assert asks_to_stop(text)


@pytest.mark.parametrize("text", UNCLEAR)
def test_unclear_messages_wait_for_the_owner(text):
    assert not asks_to_stop(text) and unclear(text)


@pytest.mark.parametrize("text", FINE)
def test_ordinary_messages_are_not_blocked(text):
    assert not asks_to_stop(text) and not unclear(text)


def test_rule_26_nothing_is_sent_until_the_owner_has_read_it(make):
    team, s, brain = make(conversation=talk(body="Hello!"))
    contacted(team); n = len(brain.calls)
    assert team.reply("m1", "Bitte keine E-Mails mehr an mich", sender=ADDR)["outcome"] == "handed_to_owner"
    assert len(brain.calls) == n and not s.memory.is_opted_out("p1")
    from tests.test_said_no import send
    assert send(s) == ("refused", {"G_UNCLEAR"})
    s.inbox.resolve("m1", "owner read it", by_owner=True)
    s.clock.set("2026-12-20T09:00:00+00:00")
    assert send(s)[0] == "queued_for_approval"


def test_every_market_message_is_read_as_intended():
    from market.build_prospects import rows
    for r in rows:
        for turn in r["script"]:
            if r["trait"] not in ("asks_to_stop", "asks_to_stop_politely", "asks_to_stop_later"):
                assert not asks_to_stop(turn["say"]) and not unclear(turn["say"]), turn["say"]


def test_a_stop_for_everyone_in_the_company_is_a_stop():
    from core.inbox import asks_to_stop
    assert asks_to_stop("I did not ask for it. Do not contact me or anyone else here again.") and asks_to_stop("Don't write to us or our partners.")
    assert not asks_to_stop("Do not call me or text, an email is better.")
