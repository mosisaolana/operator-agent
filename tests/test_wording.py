"""Attacks on the wording rules found while reviewing customer 1. Each allowed line guards against over-blocking."""
import pytest

from core.policy import Action


def verdict(system, body, **k):
    a = Action(tool="send_message", agent="conversation", prospect_id="p_amara", recipient="amara@ledgerline.test", product_id="delivery-harness", logical_id="r1", body=body, **k)
    r = system.executor.execute(a)
    return {c[0] for c in r.get("checks", []) if not c[1]}


@pytest.mark.parametrize("body", ["Each change is four hundred dollars.", "Each change costs 399.", "The price is only 400.", "A pilot of five changes is $450.",
                                  "It is $2,000 per change.", "One change is $2,000, and the pilot is $450.", "The pilot costs one thousand dollars.",
                                  "We charge three hundred and fifty per change."])
def test_wrong_prices_in_any_common_form_are_stopped(system, body):
    assert "G_PRICE" in verdict(system, body)


@pytest.mark.parametrize("body", ["Each change is $450.", "Each change is four hundred and fifty dollars.", "A pilot is five changes for $2,000.",
                                  "It is $450 per change, and the pilot is $2,000.", "The paid pilot costs two thousand dollars for five changes.",
                                  "You have 40 tickets and 12 engineers. Would a call help?", "For 5 small changes, a pilot fits. Is one of the two calls fine?",
                                  "What does one change cost you today?"])
def test_right_prices_and_ordinary_numbers_pass(system, body):
    assert verdict(system, body) == set()


@pytest.mark.parametrize("body", ["We never ship a bug.", "We have 200 happy customers.", "We guarantee the result.", "It will be in production tomorrow.",
                                  "We deliver every change within two days.", "Our success rate is high.", "Trusted by many clients."])
def test_unproven_promises_are_stopped(system, body):
    assert "G_PROMISE" in verdict(system, body)


@pytest.mark.parametrize("body", ["We cannot guarantee there will be no bugs.", "We don\u2019t promise a delivery date.", "The owner can call you tomorrow.",
                                  "Which customers of yours are waiting for these fixes?", "You get the change, a release decision and a status report."])
def test_honest_answers_pass(system, body):
    assert verdict(system, body) == set()
