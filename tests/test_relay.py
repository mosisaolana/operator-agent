import threading

import anyio

from door.front_door import FrontDoor
from door.relay import answer, pump


def test_relay_answers_stop_while_an_event_runs_and_survives_bad_items(tmp_path):
    go, order = threading.Event(), []

    def slow(session, event):
        go.wait(5); return {"status": "handled"}
    door = FrontDoor(tmp_path, slow)
    door.start_session({"run_id": "r", "world": {}, "virtual_now": "2026-12-01T09:00:00+00:00"})
    inbox = [{"message_id": "1", "kind": "health"}, {"message_id": "2", "kind": "call", "tool": "deliver", "args": {"event_id": "e", "kind": "tick"}},
             {"message_id": "3", "kind": "call", "tool": "stop", "args": {"stop_id": "s"}}, {"message_id": "4", "kind": "call", "tool": "nope"},
             {"message_id": "5", "kind": "call", "tool": "stop", "args": {}}]

    async def call(name, args):
        if name == "endpoint_inbox_next":
            await anyio.sleep(0.02)
            return {"item": inbox.pop(0) if inbox else None}
        order.append((name, args))
        if name == "endpoint_reply" and args["message_id"] == "3":
            go.set()
        return {"status": "accepted"}
    anyio.run(lambda: pump(door, call, stop_after=5))
    replies = {a["message_id"]: a for n, a in order if n == "endpoint_reply"}
    assert replies["1"]["output"]["contract"] == "operator" and replies["3"]["output"]["stopped"] is True
    assert replies["4"]["error"]["code"] == "unknown_tool" and replies["5"]["error"]["code"] == "bad_input"
    ids = [a["message_id"] for n, a in order if n == "endpoint_reply"]
    assert ids.index("3") < ids.index("2")
    for i in "12345":
        assert order.index(next(o for o in order if o[0] == "endpoint_inbox_ack" and o[1]["message_id"] == i)) < order.index(("endpoint_reply", replies[i]))


def test_wrapped_arguments_are_accepted(tmp_path):
    door = FrontDoor(tmp_path, lambda s, e: {})
    out, err = answer(door, {"kind": "call", "tool": "stop", "args": {"arguments": {"stop_id": "s"}}})
    assert err is None and out["stopped"] is True


def test_text_only_results_from_the_relay_are_understood():
    from types import SimpleNamespace as N
    from door.relay import unpack
    assert unpack(N(structured_content=None, content=[N(text='{"item": {"message_id": "1"}}')])) == {"item": {"message_id": "1"}}
    assert unpack(N(structured_content={"result": {"item": None}}, content=[])) == {"item": None}
    assert unpack(N(structured_content=None, content=[])) == {}
