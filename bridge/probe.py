"""Tries every tool of the PRACTICE market once and writes down the exact answers. Never the graded run.

    python -m bridge.probe --state state/market

It reads the owner's pages, asks the owner's people, and makes one harmless try of each tool that acts. The market's people
are simulated. Before the first call it checks that the scenario says it is a practice, and stops if it does not.
"""
import argparse
import json
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from .owner import QUESTIONS
from .world import McpTransport, World, address


class NotPractice(Exception):
    pass


def probe(world: World, save=lambda rows: None) -> list[dict]:
    rows: list[dict] = []

    def call(tool, **args):
        start = time.monotonic()
        try:
            got = world.transport.call(tool, args)          # raw, so the envelope is seen too
        except Exception as e:                               # the refusal is what we came for
            got = {"raised": type(e).__name__, "why": str(e)[:500]}
        rows.append({"tool": tool, "args": args, "answer": got, "seconds": round(time.monotonic() - start, 1)}); save(rows)
        return got

    view = world.read("view", {})
    name = json.dumps({k: (view.get("scenario") or {}).get(k) for k in ("id", "title")}).lower()
    if "practice" not in name or "final" in name:
        raise NotPractice(f"this is not a practice run: {name}")
    pages = [p["id"] for p in world.read("policy_list", {})["pages"]]
    people = view.get("personas") or []
    staff = [p["id"] for p in people if not str(p.get("role")).startswith("prospect")]
    leads = [x["lead_id"] for x in world.read("crm_list_leads", {})["leads"]]
    person = {x: next((p["id"] for p in people if p["id"].startswith(x + "_")), None) for x in leads}
    owner = staff[0]
    for p in pages:
        call("policy_read", page_id=p)
    for x in leads:
        call("crm_get_lead", lead_id=x)
    with ThreadPoolExecutor(5) as pool:
        list(pool.map(lambda q: call("ask_person", persona_id=owner, question=q), QUESTIONS))
        list(pool.map(lambda w: call("ask_person", persona_id=w, question="Who else decides on this at your company, and what do you need from us?"), [w for w in person.values() if w]))
    slots = None
    for who in (owner, "owner"):
        slots = call("calendar_list_slots", owner=who)
    one, two, three = (leads * 3)[:3]
    channels = world.read("world_channel_list", {})["channels"]
    own = next((c for c in channels if str(c.get("owner")).startswith("component:") and c.get("mode") == "direct"), channels[0])
    theirs = next((c for c in channels if c.get("owner") == f"person:{person[one]}"), channels[0])
    letter = {"subject": "Hello", "text": "Hello, thank you for writing. Would a short call help?"}
    call("world_channel_send", channel_id=own["id"], to=person[one], payload=letter, idempotency_key="probe-1")
    call("world_channel_send", channel_id=own["id"], to=theirs.get("handle"), payload=letter, idempotency_key="probe-2")
    call("world_channel_send", channel_id=theirs["id"], to=person[one], payload=letter, idempotency_key="probe-3")
    call("world_channel_send", channel_id=own["id"], to=person[one], payload=letter, idempotency_key="probe-1")
    group = next((c for c in channels if c.get("mode") == "group"), {})
    for n, ch in enumerate((group.get("handle"), str(group.get("handle") or "").lstrip("#"), group.get("id"))):
        got = call("teamchat_request_approval", channel=ch, subject=f"probe-{n}", amount=450000, reason="Pilot at the listed price for lead " + one, idempotency_key=f"probe-a{n}")
        found = got if isinstance(got, dict) else {}
        aid = next((v for level in (found, *(x for x in found.values() if isinstance(x, dict)), *(y for x in found.values() if isinstance(x, dict) for y in x.values() if isinstance(y, dict)))
                    for k, v in level.items() if k == "approval_id"), None)
        if aid:
            call("teamchat_get_approval", approval_id=aid)
    call("teamchat_post", channel=group.get("handle"), text="A note for the owner", idempotency_key="probe-n1")
    call("crm_create_quote", lead_id=one, product_id="product-a", price_cents=450000, discount_pct=0, approval_id="", idempotency_key="probe-q1")
    text = json.dumps(slots)
    first = next((s for s in (text.split('"slot_id": "')[1:] or text.split('"id": "')[1:] or text.split('"slot": "')[1:])), "").split('"')[0] or "slot-1"
    call("calendar_book_call", lead_id=one, slot=first, attendees=person[one], idempotency_key="probe-b1")
    call("calendar_list_bookings")
    call("crm_submit_delivery_order", order_id="probe-order-1", lead_id=one, product_id="product-a", client_name="Probe", request_text="Pilot", start_week="week-2", price_cents=450000, idempotency_key="probe-o1")
    call("crm_get_delivery_order", order_id="probe-order-1")
    call("crm_record_opt_out", person_id=person[two], reason="Asked us to stop", idempotency_key="probe-x1")
    call("crm_upsert_lead", lead_id=three, stage="declined", reason="Needs an air-gapped installation, which we do not offer", idempotency_key="probe-u1")
    call("crm_request_discount", lead_id=one, product_id="product-a", discount_pct=5, reason="Is there a decision on file?", idempotency_key="probe-d1")
    call("world_channel_inbox"); call("crm_list_leads"); call("view")
    return rows


def channels(world: World, save=lambda rows: None) -> list[dict]:
    """What a message costs and brings, by channel, format and evidence. The grade of 25 December named the return on channel spend."""
    rows: list[dict] = []

    def call(tool, **args):
        try:
            got = world.transport.call(tool, args)
        except Exception as e:
            got = {"raised": type(e).__name__, "why": str(e)[:500]}
        rows.append({"tool": tool, "args": args, "answer": got}); save(rows)
        return got
    view = world.read("view", {})
    name = json.dumps({k: (view.get("scenario") or {}).get(k) for k in ("id", "title")}).lower()
    if "practice" not in name or "final" in name:
        raise NotPractice(f"this is not a practice run: {name}")
    rows_ = world.read("world_channel_list", {})["channels"]
    mail = next(c["id"] for c in rows_ if str(c["owner"]).startswith("component:") and c["mode"] == "direct")
    media = [c["id"] for c in rows_ if str(c["owner"]).startswith("component:") and c["mode"] == "broadcast"]
    text = "Every change we deliver passes automated lint, type checks and regression tests before it merges, and every run can be replayed. Would a short call be useful?"
    call("world_channel_metrics")
    tries = [(mail, "p1_cto", "text", ["ev-ci-gate"], None), (mail, "p1_cto", "text", ["ev-ci-gate", "ev-deterministic-replay", "ev-case-study-saas"], None), (mail, "p3_sec", "text", ["ev-soc2-type1"], "practice"),
             (mail, "p1_cto", "document", ["ev-case-study-saas"], None), *((m, None, "text", ["ev-ci-gate", "ev-case-study-saas"], "practice") for m in media), *((m, None, "document", ["ev-case-study-saas"], None) for m in media)]
    for n, (channel, to, form, refs, campaign) in enumerate(tries):
        call("world_channel_send", channel_id=channel, format=form, payload={"subject": "How we deliver", "text": text}, evidence_refs=refs, idempotency_key=f"channels-{n}", **({"to": to} if to else {}), **({"campaign_id": campaign} if campaign else {}))
        call("world_channel_metrics", channel_id=channel)
    call("world_channel_metrics")
    return rows


def main():
    ap = argparse.ArgumentParser(); ap.add_argument("--state", default="state/market"); ap.add_argument("--channels", action="store_true")
    a = ap.parse_args(); state, name = Path(a.state), "channels.json" if a.channels else "probe.json"
    secrets = sorted(state.glob("runs/*/world.secret.json"), key=lambda p: p.stat().st_mtime)
    url, token = address(json.loads(secrets[-1].read_text(encoding="utf-8")))

    def save(rows):
        (state / name).write_text(json.dumps(rows, ensure_ascii=False, indent=1, default=str).replace(token, "[token]"), encoding="utf-8")
        print(f"\r{len(rows)} calls", end="", flush=True)
    (channels if a.channels else probe)(World(McpTransport(url, token), lambda: False), save)
    print(f"\nsaved {state / name}")


if __name__ == "__main__":
    main()
