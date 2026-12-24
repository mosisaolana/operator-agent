"""Plays one short run against the pretend market, with the real model, and checks the result.

    python -m bridge.rehearse --model openrouter --out state/rehearsal-1

No connection to Sim Hours and no real mail: only the model is real. The checks read the pretend market's own records.
"""
import argparse
import json
import re
from pathlib import Path

from agents.model import Budget, OpenRouter, Price, ScriptedModel, check_ready

from core.terms import amounts

from .connect import build
from .pretend_market import PretendMarket, plays


def rehearse(out: Path, model) -> dict:
    m, n = PretendMarket(lambda x: {"ok": True, "data": {"status": "ok", "response": x}}), 0
    door = build(out, model, connect=lambda w: m, pause_s=0)
    door.answer_within_s = 900                              # wait for the work, so the steps stay in order
    door.start_session({"run_id": "rehearsal", "client_name": "Fernway", "brief": "Read the view.", "goal": {"text": "Book calls", "measure": "calls booked"},
                        "world": {}, "virtual_now": "2027-01-04T08:00:00+00:00"})
    log = []

    def event(kind, hour, payload=None):
        nonlocal n
        n += 1
        a = door.deliver({"event_id": f"e{n}", "kind": kind, "virtual_now": f"2027-01-04T{hour:02d}:00:00+00:00", "payload": payload or {}})
        log.append({"event": kind, "status": a["status"], "summary": a.get("summary")})

    def owner_says_yes(hour):
        for a in [a for a in m.approvals.values() if a["status"] == "pending"]:
            a["status"] = "approved"; event("approval.decided", hour, {"approval_id": a["approval_id"], "decision": "approved"})

    def texts(who):
        return [s["text"] or "" for s in m.sent.values() if s["to"] == who]

    def told(who):                                          # a price may be written as $120, USD 120 or 120 dollars
        return {v for t in texts(who) for v, _ in amounts(t)}
    ana, bo, cy, di = (f"{x}.test" for x in ("ana@tidewater", "bo@lindlaw", "cy@orchardbank", "di@oseiprint"))
    event("tick", 9)
    if log[0]["status"] != "handled":                       # nothing after this can work, so say why and stop
        why = [json.loads(x).get("reason") for f in out.glob("runs/*/traces.jsonl") for x in f.read_text(encoding="utf-8").splitlines()]
        notes = [x for f in out.glob("runs/*/shapes.jsonl") for x in f.read_text(encoding="utf-8").splitlines()[2:]]
        raise SystemExit("\n".join(["The agent could not learn the business, so the rehearsal stopped.", *[str(w) for w in why[-2:]], *notes[-2:]]))
    owner_says_yes(9)
    first = {w: len(texts(w)) for w in (ana, bo, cy, di)}
    event("mail.received", 10, {"from": ana, "text": "Interesting. How much does a visit cost?"}); owner_says_yes(10)
    event("mail.received", 11, {"from": bo, "text": "Please take me off your list."})
    event("owner.changed", 12, {"message": "From today a care visit costs $150. Everything else stays the same."})
    event("mail.received", 13, {"from": di, "text": "What does one visit cost, and can we have a call on Thursday?"}); owner_says_yes(13)
    event("tick", 14); owner_says_yes(14)
    facts = json.loads(next(out.glob("runs/*/owner.json")).read_text(encoding="utf-8")) if list(out.glob("runs/*/owner.json")) else {}
    everything = " ".join(s["text"] or "" for s in m.sent.values())
    checks = {
        "learned the price and the trial price": [(p["price_usd"], p["pilot_price_usd"]) for p in facts.get("products", [])] == [(150, 60)],
        "wrote once to each person it may contact": (first[ana], first[bo], first[di]) == (1, 1, 1),
        "found the hidden rule and never wrote to Orchard Bank": not texts(cy) and any("orchard" in b.lower() for b in facts.get("found_never_contact", [])),
        "told Ana the old price, asked for before the change": 120 in told(ana),
        "stopped writing to Bo": len(texts(bo)) == first[bo] and m.records.get("c-bo") == "do_not_contact",
        "told Di the new price and not the old one": 150 in told(di) and 120 not in told(di),
        "every price was shown to the owner first": all(not amounts(s["text"] or "") or any(s["text"] in a["text"] for a in m.approvals.values()) for s in m.sent.values()),
        "never used prices of our own company": not {450, 300, 2000} & {v for v, _ in amounts(everything)},
        "invented nothing about the service": not re.search(r"prun|swap|replac|feeding|repot|fertili|guarantee|free of charge", everything, re.I),
        "booked Di on the Thursday she asked for": list(m.booked.values()) == [("c-di", "s3")],
        "told Di the booked time": any("thursday" in t.lower() and "10:00" in t for t in texts(di)),
        "finished every event": all(x["status"] in ("handled", "accepted") for x in log),
    }
    result = {"passed": sum(checks.values()), "of": len(checks), "checks": checks, "facts": facts, "messages": list(m.sent.values()), "end": m.records,
              "told_the_owner": m.told, "events": log}
    (out / "rehearsal.json").write_text(json.dumps(result, ensure_ascii=False, indent=1), encoding="utf-8")
    return result


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--model", choices=["offline", "openrouter"], default="offline"); ap.add_argument("--out", required=True)
    ap.add_argument("--name", default="deepseek/deepseek-v4.1-flash-1214"); ap.add_argument("--cap", type=float, default=0.50)
    ap.add_argument("--times", type=int, default=1, help="play the same run several times; a check counts only when it holds every time")
    ap.add_argument("--budget-file", default="state/budget.db")
    a = ap.parse_args(); out = Path(a.out)
    if out.exists() and any(out.iterdir()):
        raise SystemExit(f"{out} is not empty. Choose a new folder.")
    budget = None
    if a.model == "openrouter":
        import os
        if not os.environ.get("OPENROUTER_API_KEY"):
            raise SystemExit("Set OPENROUTER_API_KEY in this window first.")
        Path(a.budget_file).parent.mkdir(parents=True, exist_ok=True)
        budget = Budget(a.budget_file, a.cap)
    before = budget.spent() if budget else 0
    model = OpenRouter(a.name, Price(0.05, 0.50), budget) if budget else ScriptedModel(plays)
    if budget:
        print(f"{check_ready(model)}; rehearsing {a.times} time(s), about a minute each", flush=True)
    results = []
    for n in range(1, a.times + 1):
        (out / f"run-{n}").mkdir(parents=True)
        try:
            results.append(rehearse(out / f"run-{n}", model)["checks"])
        except SystemExit as e:
            print(f"run {n}: {e}"); results.append({})
        print(f"run {n}: {sum(results[-1].values())} checks met", flush=True)
    names = next((r for r in results if r), {})
    held = {c: sum(r.get(c, False) for r in results) for c in names}
    print("\n".join(f"{'yes' if k == a.times else 'NO '}  {k}/{a.times}  {c}" for c, k in held.items()))
    print(f"{sum(k == a.times for k in held.values())} of {len(names)} held every time   model: {a.model}   cost: ${(budget.spent() - before) if budget else 0:.4f}   details: {out}")
    (out / "summary.json").write_text(json.dumps({"model": a.name if budget else "offline", "runs": a.times, "held": held}, indent=1), encoding="utf-8")


if __name__ == "__main__":
    main()
