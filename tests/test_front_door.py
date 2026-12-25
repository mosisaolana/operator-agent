"""operator@1.0.0 behaviour, from the contract guide supplied on 24 December 2026."""
import threading
import time

import pytest

from core.policy import Action
from door.front_door import FrontDoor

TOKEN = "tok-do-not-leak"


def start(run="r1"):
    return {"run_id": run, "client_name": "sim", "brief": "b", "goal": {"text": "book calls", "measure": "calls"},
            "world": {"mcp_url": "https://world.test/mcp", "operator_token": TOKEN, "expires_at": "2026-12-26T00:00:00Z"},
            "virtual_now": "2026-12-25T09:00:00+00:00"}


def ev(i, kind="tick", **payload):
    return {"event_id": i, "kind": kind, "virtual_now": "2026-12-25T10:00:00+00:00", "payload": payload}


class Counter:
    def __init__(self, fail=0, wait=0.0):
        self.seen, self.fail, self.wait = [], fail, wait

    def __call__(self, session, event):
        time.sleep(self.wait)
        if self.fail:
            self.fail -= 1
            raise RuntimeError("model down")
        self.seen.append(event["event_id"])
        return {"status": "handled", "summary": "ok"}


def test_describe_uses_the_exact_strings(tmp_path):
    d = FrontDoor(tmp_path, Counter()).describe()
    assert (d["contract"], d["contract_version"]) == ("operator", "1") and d["name"] and d["version"]


def test_start_is_idempotent_and_keeps_the_first_brief(tmp_path):
    door = FrontDoor(tmp_path, Counter())
    first = door.start_session(start())
    assert first["accepted"] is True and door.start_session({**start(), "brief": "changed"}) == first
    assert door.session.request["brief"] == "b"


def test_repeated_event_acts_once_even_after_a_restart(tmp_path):
    h = Counter()
    door = FrontDoor(tmp_path, h)
    door.start_session(start())
    first = door.deliver(ev("e1"))
    assert first["status"] == "handled" and door.deliver(ev("e1")) == first
    again = Counter()
    assert FrontDoor(tmp_path, again).deliver(ev("e1")) == first
    assert h.seen == ["e1"] and again.seen == []


def test_parallel_repeat_acts_once(tmp_path):
    h = Counter(wait=0.2)
    door = FrontDoor(tmp_path, h)
    door.start_session(start())
    out = []
    ts = [threading.Thread(target=lambda: out.append(door.deliver(ev("e1")))) for _ in range(4)]
    [t.start() for t in ts]; [t.join() for t in ts]
    assert h.seen == ["e1"] and all(o == out[0] for o in out)


def test_failed_event_is_deferred_then_finished_with_the_next_one(tmp_path):
    h = Counter(fail=1)
    door = FrontDoor(tmp_path, h)
    door.start_session(start())
    first = door.deliver(ev("e1"))
    assert first["status"] == "deferred" and door.status()["in_flight"] == ["e1"]
    door.deliver(ev("e2"))
    assert h.seen == ["e1", "e2"] and door.deliver(ev("e1")) == first and door.status()["state"] == "idle"


def test_slow_event_is_accepted_in_time_and_still_finishes(tmp_path):
    h = Counter(wait=0.4)
    door = FrontDoor(tmp_path, h, answer_within_s=0.05)
    door.start_session(start())
    first = door.deliver(ev("e1"))
    assert first["status"] == "accepted" and door.status()["state"] == "working"
    time.sleep(0.8)
    assert h.seen == ["e1"] and door.status()["state"] == "idle" and door.deliver(ev("e1")) == first


def test_stop_does_not_wait_for_a_slow_event_and_blocks_its_later_writes(tmp_path):
    began, go, results = threading.Event(), threading.Event(), []

    def slow(session, event):
        """The message is approved and ready before the stop. Only the stop can prevent it."""
        app = session.system
        app.pipeline.upsert("p1", addresses=["buyer@example.test"])
        a = Action(tool="send_message", agent="outreach", prospect_id="p1", recipient="buyer@example.test",
                   product_id="delivery-harness", logical_id="first_message", body="Would a short discovery call help?")
        a.approval_id = app.executor.execute(a)["approval_id"]
        app.approvals.resolve(a.approval_id, "approved")
        began.set(); go.wait(5)
        results.append(app.executor.execute(a))
        return {"status": "handled"}

    door = FrontDoor(tmp_path, slow)
    door.start_session(start())
    t = threading.Thread(target=door.deliver, args=(ev("e1"),)); t.start(); assert began.wait(5)
    t0 = time.monotonic()
    first = door.stop({"stop_id": "s1", "reason": "owner", "virtual_now": "x"})
    assert first["stopped"] is True and first["open_actions"] >= 0 and time.monotonic() - t0 < 2
    go.set(); t.join()
    assert results[0]["outcome"] == "refused" and door.session.system.mail.outbox == []
    assert door.stop({"stop_id": "s1", "reason": "again", "virtual_now": "x"}) == first
    assert door.status()["state"] == "stopped" and door.deliver(ev("e2"))["status"] == "ignored"


def test_stop_survives_a_restart_but_not_into_the_next_run(tmp_path):
    h = Counter()
    door = FrontDoor(tmp_path, h)
    door.start_session(start())
    door.stop({"stop_id": "s1", "reason": "owner", "virtual_now": "x"})
    door = FrontDoor(tmp_path, h)
    assert door.status()["state"] == "stopped"
    door.start_session(start("r2"))
    assert door.status()["state"] == "idle" and door.deliver(ev("e1"))["status"] == "handled"


def test_calls_without_a_session_answer_safely(tmp_path):
    door = FrontDoor(tmp_path, Counter())
    assert door.status()["state"] == "idle" and door.stop({"stop_id": "s", "reason": "x", "virtual_now": "x"})["stopped"]
    assert door.deliver(ev("e1"))["status"] == "ignored"


def test_world_token_is_only_in_its_own_file(tmp_path):
    door = FrontDoor(tmp_path, Counter(fail=1))
    door.start_session(start()); door.deliver(ev("e1"))
    leaks = [p.name for p in tmp_path.rglob("*") if p.is_file() and TOKEN.encode() in p.read_bytes()]
    assert leaks == ["world.secret.json"] and TOKEN not in repr(door.session)
    assert FrontDoor(tmp_path, Counter()).session.world["operator_token"] == TOKEN


@pytest.mark.parametrize("bad", ["../../x", "a/b", "..", "C:\\x"])
def test_run_id_cannot_leave_the_state_directory(tmp_path, bad):
    door = FrontDoor(tmp_path / "state", Counter())
    door.start_session(start(bad))
    assert [p.name for p in tmp_path.iterdir()] == ["state"]


def test_over_mcp_stop_answers_while_an_event_is_running(tmp_path):
    """A real MCP client calls all five tools; stop must not queue behind deliver."""
    import anyio
    from mcp.client.client import Client
    from door.mcp_server import build_server
    door, took = FrontDoor(tmp_path, Counter(wait=1.5)), {}

    async def main():
        async with Client(build_server(door)) as c:
            async def call(name, args=None):
                r = await c.call_tool(name, args or {})
                assert not r.is_error, r
                return r.structured_content.get("result", r.structured_content)
            assert sorted(t.name for t in (await c.list_tools()).tools) == ["deliver", "describe", "start_session", "status", "stop"]
            assert (await call("describe"))["contract"] == "operator"
            assert (await call("start_session", start()))["accepted"] is True
            async with anyio.create_task_group() as tg:
                async def slow():
                    took["event"] = await call("deliver", ev("e1"))
                tg.start_soon(slow)
                await anyio.sleep(0.3)
                t0 = time.monotonic()
                assert (await call("status"))["state"] == "working"
                assert (await call("stop", {"stop_id": "s1", "reason": "owner", "virtual_now": "x"}))["stopped"] is True
                took["stop"] = time.monotonic() - t0
    anyio.run(main)
    assert took["stop"] < 1 and took["event"]["event_id"] == "e1"


def test_many_threads_may_ask_for_the_stop_at_once(tmp_path):
    from concurrent.futures import ThreadPoolExecutor

    from core.system import System
    kill = System(tmp_path).kill
    with ThreadPoolExecutor(8) as pool:
        assert set(pool.map(lambda _: kill.is_on(), range(4000))) == {False}
