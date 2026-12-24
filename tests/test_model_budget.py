import json
from concurrent.futures import ThreadPoolExecutor

import httpx
import pytest

from agents.model import Budget, BudgetExceeded, ModelError, OpenRouter, Price

KEY = "test-key-not-real"


def router(tmp_path, reply, cap=3.0, **kw):
    calls = []

    def handle(request):
        calls.append(json.loads(request.content))
        r = reply(request) if callable(reply) else reply
        if isinstance(r, Exception):
            raise r
        return r
    b = Budget(tmp_path / "b.db", cap)
    return OpenRouter("m/x", Price(0.1, 0.5), b, client=httpx.Client(transport=httpx.MockTransport(handle)), **kw), b, calls


def good(content='{"ok": 1}', **usage):
    return httpx.Response(200, json={"model": "m/x", "choices": [{"message": {"content": content}}], "usage": usage})


@pytest.fixture(autouse=True)
def key(monkeypatch):
    monkeypatch.setenv("OPENROUTER_API_KEY", KEY)


def test_actual_cost_replaces_the_reservation(tmp_path):
    m, b, calls = router(tmp_path, good(prompt_tokens=100, completion_tokens=20, cost=0.0002))
    out, usage = m.ask("research", "s", "u")
    assert out == {"ok": 1} and usage["usd"] == 0.0002 and b.spent() == pytest.approx(0.0002) and b.by_agent() == {"research": 0.0002}
    assert calls[0]["provider"]["max_price"] == {"prompt": 0.1, "completion": 0.5}


def test_no_call_is_made_when_the_worst_case_would_pass_the_cap(tmp_path):
    m, b, calls = router(tmp_path, good(), cap=0.0001)
    with pytest.raises(BudgetExceeded):
        m.ask("research", "s", "u")
    assert calls == [] and b.spent() == 0


def test_parallel_agents_cannot_overspend_together(tmp_path):
    b = Budget(tmp_path / "b.db", 1.0)

    def one(i):
        try:
            Budget(tmp_path / "b.db", 1.0).reserve("a", "m", 0.3); return 1
        except BudgetExceeded:
            return 0
    with ThreadPoolExecutor(8) as p:
        assert sum(p.map(one, range(24))) == 3
    assert b.spent() == pytest.approx(0.9)


def test_the_cap_survives_a_restart(tmp_path):
    Budget(tmp_path / "b.db", 1.0).reserve("a", "m", 0.8)
    with pytest.raises(BudgetExceeded):
        Budget(tmp_path / "b.db", 1.0).reserve("a", "m", 0.3)


def test_a_lost_answer_counts_as_spent_and_a_refused_call_does_not(tmp_path):
    m, b, _ = router(tmp_path, httpx.ReadTimeout("x"))
    with pytest.raises(ModelError):
        m.ask("a", "s", "u")
    lost = b.spent()
    assert lost > 0
    m.http = httpx.Client(transport=httpx.MockTransport(lambda r: httpx.Response(429)))
    with pytest.raises(ModelError):
        m.ask("a", "s", "u")
    assert b.spent() == lost


@pytest.mark.parametrize("content", ["not json", "[1]", ""])
def test_unusable_answers_are_errors_but_still_cost(tmp_path, content):
    m, b, _ = router(tmp_path, good(content, prompt_tokens=10, completion_tokens=5, cost=0.0001))
    with pytest.raises(ModelError):
        m.ask("a", "s", "u")
    assert b.spent() == pytest.approx(0.0002)                                            # asked twice, paid twice


def test_the_key_never_appears_in_errors_or_the_budget_file(tmp_path):
    m, b, _ = router(tmp_path, httpx.Response(401, text=KEY))
    with pytest.raises(ModelError) as e:
        m.ask("a", "s", "u")
    assert KEY not in str(e.value) and KEY.encode() not in (tmp_path / "b.db").read_bytes()


def test_without_a_key_nothing_is_reserved(tmp_path, monkeypatch):
    monkeypatch.delenv("OPENROUTER_API_KEY")
    m, b, calls = router(tmp_path, good())
    with pytest.raises(ModelError):
        m.ask("a", "s", "u")
    assert calls == [] and b.spent() == 0


def test_an_object_inside_a_code_fence_is_read(tmp_path):
    m, _, _ = router(tmp_path, good('```json\n{"ok": 2}\n```', prompt_tokens=1, completion_tokens=1, cost=0.0))
    assert m.ask("a", "s", "u")[0] == {"ok": 2}


def _router(tmp_path, monkeypatch, handler, key="sk-or-abc"):
    import httpx
    from agents.model import Budget, OpenRouter, Price
    monkeypatch.setenv("OPENROUTER_API_KEY", key)
    budget = Budget(tmp_path / "b.db", 1.0)
    return OpenRouter("m", Price(1, 1), budget, pause_s=0, patience_s=3, client=httpx.Client(transport=httpx.MockTransport(handler))), budget


def _good(request):
    import httpx
    return httpx.Response(200, json={"choices": [{"message": {"content": "{}"}}], "usage": {"prompt_tokens": 1, "completion_tokens": 1, "cost": 0.001}})


def test_a_key_pasted_with_a_line_break_still_works(tmp_path, monkeypatch):
    seen = []
    model, _ = _router(tmp_path, monkeypatch, lambda r: seen.append(r.headers["authorization"]) or _good(r), " sk-or-abc\r\n")
    model.ask("a", "s", "u")
    assert seen == ["Bearer sk-or-abc"]


def test_a_failed_connection_is_tried_again_and_costs_nothing(tmp_path, monkeypatch):
    import httpx
    import pytest
    from agents.model import ModelError
    tries = []

    def handler(r):
        tries.append(1)
        if len(tries) != 3:
            raise httpx.ConnectError("down")
        return _good(r)
    model, budget = _router(tmp_path, monkeypatch, handler)
    model.ask("a", "s", "u")
    assert len(tries) == 3 and budget.spent() == 0.001
    with pytest.raises(ModelError, match="ConnectError"):
        model.ask("a", "s", "u")
    assert budget.spent() == 0.001


def test_a_refused_key_stops_before_the_run_and_is_not_shown(tmp_path, monkeypatch):
    import httpx
    import pytest
    from agents.model import check_ready
    model, _ = _router(tmp_path, monkeypatch, lambda r: httpx.Response(401))
    with pytest.raises(SystemExit) as e:
        check_ready(model)
    assert "does not accept this key" in str(e.value) and "abc" not in str(e.value)


def test_an_answer_that_was_cut_off_is_asked_for_again_with_more_room(tmp_path, monkeypatch):
    import httpx
    import json
    import pytest
    from agents.model import ModelError
    rooms = []

    def handler(r):
        body = json.loads(r.content); rooms.append(body["max_tokens"])
        if len(rooms) == 1 or len(rooms) > 2:
            return httpx.Response(200, json={"choices": [{"message": {"content": None}}], "usage": {"prompt_tokens": 5, "completion_tokens": body["max_tokens"], "cost": 0.01}})
        return _good(r)
    model, budget = _router(tmp_path, monkeypatch, handler)
    model.ask("owner_reader", "s", "u")
    assert rooms == [12000, 24000] and abs(budget.spent() - 0.011) < 1e-9                     # both answers are paid for
    with pytest.raises(ModelError, match="cut off"):
        model.ask("outreach", "s", "u")
    assert rooms[2:] == [3000, 6000]


def test_an_outage_is_waited_out_and_a_broken_answer_is_asked_again(tmp_path, monkeypatch):
    import httpx
    faults = [httpx.ConnectError("down")] * 3 + [httpx.RemoteProtocolError("cut")]
    model, budget = _router(tmp_path, monkeypatch, lambda r: (_ for _ in ()).throw(faults.pop(0)) if faults else _good(r))
    model.ask("a", "s", "u")
    assert budget.spent() > 0.001                                                            # the broken answer may have been paid for
