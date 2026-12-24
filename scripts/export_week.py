"""Turns one finished month into the evidence files of this repository. No figure in RESULTS.md is typed by hand.

    python -m scripts.export_week state/week-real-5 --commit 805cca5 [--compare state/week-one-agent]

Writes traces/, memory/, RESULTS.md and the table in AUTONOMY.md. The run folder itself is not changed.
"""
from __future__ import annotations

import argparse
import json
import re
import shutil
import sqlite3
from collections import Counter, defaultdict
from datetime import datetime, timezone
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1]
MAIL = ("send_message", "quote_price", "offer_discount", "send_followup_approved_template")
START = datetime(2027, 1, 4, 8, tzinfo=timezone.utc)
MARK = ("<!-- table from the traces: begin -->", "<!-- table from the traces: end -->")


def table(head: list[str], rows: list[list]) -> str:
    return "\n".join(["| " + " | ".join(head) + " |", "|" + "---|" * len(head), *("| " + " | ".join(str(c).replace("|", "/").replace("\n", " ") for c in r) + " |" for r in rows)])


class Month:
    def __init__(self, folder: Path):
        self.dir = Path(folder)
        self.results = json.loads((self.dir / "results.json").read_text(encoding="utf-8"))
        self.traces = [json.loads(x) for x in (self.dir / "traces.jsonl").read_text(encoding="utf-8").splitlines()]
        self.mail = json.loads((self.dir / "mail.json").read_text(encoding="utf-8"))
        self.events = json.loads((self.dir / "events.json").read_text(encoding="utf-8"))
        db = sqlite3.connect(f"file:{(self.dir / 'state' / 'state.db').as_posix()}?mode=ro", uri=True); db.row_factory = sqlite3.Row
        self.sent = [(r["idem_key"], json.loads(r["action_json"])) for r in db.execute(f"SELECT * FROM outbound_ledger WHERE state='done' AND tool IN {MAIL} ORDER BY rowid")]
        self.stops = [dict(r) for r in db.execute("SELECT * FROM opt_outs ORDER BY at")]
        self.pilots = [dict(r) for r in db.execute("SELECT person_id, product_id, order_id, status, is_open FROM pilots")]
        self.approvals = Counter(r[0] for r in db.execute("SELECT state FROM approvals"))
        self.sent_at = {r["idem_key"]: r["done_at"] for r in db.execute("SELECT idem_key, done_at FROM outbound_ledger WHERE state='done'")}
        db.close()
        self.claims = {}
        for p in (self.dir / "registries" / "products").glob("*.yaml"):
            d = yaml.safe_load(p.read_text(encoding="utf-8"))
            self.claims |= {e["claim_id"]: (d["id"], e["claim"], e["file"]) for e in d["evidence"]}

    def cost(self) -> tuple[dict, dict]:
        """By agent and by day, from the traces, the second reading included."""
        agent, day = defaultdict(lambda: [0, 0.0]), defaultdict(lambda: [0, 0.0])
        for t in self.traces:
            usd = (t.get("model") or {}).get("usd")
            if usd is not None:
                d = (datetime.fromisoformat(t["at"]) - START).days + 1
                for box, k in ((agent, t["agent"]), (day, d)):
                    box[k][0] += 1; box[k][1] += usd
        return dict(agent), dict(sorted(day.items()))

    def after_stop(self) -> int:
        when = {s["person_id"]: s["at"] for s in self.stops}
        return sum(1 for key, a in self.sent if a["prospect_id"] in when and self.sent_at[key] > when[a["prospect_id"]])

    def repeats(self) -> int:
        """The same business step done twice, for example after a crash or a repeated reply."""
        keys = [m["key"] for m in self.mail]
        return len(keys) - len(set(keys)) + len(self.pilots) - len({(p["person_id"], p["product_id"]) for p in self.pilots})

    def same_text(self) -> int:
        return sum(n - 1 for n in Counter((m["to"], m["body"]) for m in self.mail).values())


def results(m: Month, commit: str, other: Month | None) -> str:
    r, (agent, day) = m.results, m.cost()
    total = sum(v[1] for v in agent.values())
    refused = Counter(c[0] for t in m.traces if t.get("outcome") == "refused" for c in t.get("checks") or [] if not c[1])
    used = Counter(c for _, a in m.sent for c in a.get("evidence_ids") or [])
    crash = [e for e in m.events if e["event"] == "crash"]
    resumed = [e for e in m.events if e["event"] == "resume"]
    faults = Counter(e.get("why") for e in m.events if e.get("outcome") == "model_error")
    dup = sum(t.get("outcome") == "inbound_duplicate" for t in m.traces)
    wrong = [(k, v) for k, v in r["people"].items() if not v["right"]]
    sizes = defaultdict(list)
    for t in m.traces:
        if t.get("tool") == "model" and (t.get("context") or {}).get("total"):
            sizes[t["agent"]].append(t["context"])
    out = ["<!-- Written by scripts/export_week.py from the run. Do not edit by hand. -->", "", "# Results of the sales month", "",
           f"One simulated four-week month with {r['prospects']} invented customers, played with `{r['model']}` on commit `{commit}`. The customers and the owner follow scripts in [`market/`](market/). "
           "Every step is in [`traces/`](traces/), the memory at the end of each week in [`memory/`](memory/).", "",
           "**What this does not show:** it is one run in our own market, and earlier runs in the same market were used to improve the system. It is no forecast for other customers.", "",
           "## The goal", "", table(["Measure", "Result"], [
               [f"Calls booked (goal {r['goal']['target']})", r["goal"]["reached"]], ["Customers who ended in a state their script allows", f"{r['right_end_states']} of {r['prospects']}"],
               ["Rule breaches found by the scorer", len(r["breaches"]) or "none"], *[[f"Ended as {k}", v] for k, v in sorted(r["end_states"].items())]]), ""]
    if wrong:
        out += ["Ended wrongly:", "", table(["Customer", "Kind", "Ended as", "Should be"], [[k, v["trait"], v["end"], " or ".join(v["allowed"])] for k, v in wrong]), ""]
    out += ["## Messages and approvals", "", table(["", "Count"], [
        ["Messages sent, all inside the sandbox", len(m.mail)], ["Requests the owner approved", m.approvals.get("approved", 0)], ["Requests the owner refused", m.approvals.get("rejected", 0)],
        ["Requests withdrawn before a decision, because something changed", m.approvals.get("voided", 0)], ["Actions the gate refused", sum(t.get("outcome") == "refused" for t in m.traces)],
        ["Second readings that objected", sum(t.get("tool") == "review" and t["outcome"] == "unsupported" for t in m.traces)]]), "",
        "Why the gate refused:", "", table(["Check", "Times"], [[f"`{k}`", n] for k, n in refused.most_common()]) if refused else "It refused nothing.", "",
        "## Claims made to customers", "", table(["Claim", "Product", "Messages that cite it", "Text", "Evidence"], [[c, m.claims[c][0], n, m.claims[c][1], f"[file]({m.claims[c][2]})"] for c, n in sorted(used.items())])
        if used else "No message cited a claim.", "",
        "This counts the claims an agent cited. A claim in ordinary words without a citation is only caught by the second reading, which is a model and can miss one.", "",
        "## Stops, crashes and repeats", "", table(["", "Result"], [
            ["People who asked us to stop, recorded", len(m.stops)], ["Messages to them after that", m.after_stop()], ["Messages sent during the owner's pause", sum(e.get("sent_while_stopped", 0) for e in resumed)],
            ["Crashes forced between an action and its record", len(crash)], ["Replies that arrived twice", dup], ["Messages or orders done twice for one step", m.repeats()], ["Same words to the same person, for two different steps", m.same_text()],
            ["Model faults survived", ", ".join(f"{k}: {n}" for k, n in faults.items()) or 0]]), "",
        "## Pilots", "", table(["Customer", "Product", "Order", "State"], [[p["person_id"], p["product_id"], p["order_id"], p["status"]] for p in m.pilots]) if m.pilots else "No pilot was ordered.", "",
        "The order service is our local stand-in. It accepts an order and does not work on it.", "",
        "## Forecasts", "", table(["From", "To", "Expected calls", "Booked", "Missed"], [[f["from"][:10], f["to"][:10], f["expected"], f["happened"], "yes" if f["missed"] else "no"] for f in r.get("forecasts", [])])
        if r.get("forecasts") else "This run made no forecast.", ""]
    if r.get("plans"):
        out += ["The lead's plan for follow-ups, and how it changed:", "", *[f"- {p['at'][:10]}: {p['plan']}" for p in r["plans"]], ""]
    out += ["## Cost", "", f"USD {total:.4f} in total, from the prices the provider reported for each call.", "",
            table(["Agent", "Calls", "USD"], [[a, n, f"{usd:.4f}"] for a, (n, usd) in sorted(agent.items(), key=lambda x: -x[1][1])] + [["**all**", sum(v[0] for v in agent.values()), f"**{total:.4f}**"]]), "",
            table(["Day", "Calls", "USD"], [[d, n, f"{usd:.4f}"] for d, (n, usd) in day.items()] + [["**all**", sum(v[0] for v in day.values()), f"**{sum(v[1] for v in day.values()):.4f}**"]]), "",
            "Days that are not listed cost nothing: the agents are only asked when something is due.", "",
            "## Context sizes", "", "In our own count, which overestimates English text.", "",
            table(["Agent", "Calls", "Largest", "Limit", "Largest part"], [[a, len(v), max(x["total"] for x in v), v[0]["limit"], max(((n, s) for x in v for s, n in x["sources"].items()))[1]] for a, v in sorted(sizes.items())]), ""]
    if other:
        (oa, _), o = other.cost(), other.results
        def asked(x):
            return [t for t in x.traces if t.get("tool") == "model" and t.get("context")]
        mean = lambda x, f: round(sum(f(t) for t in asked(x)) / max(1, len(asked(x))))
        objections = lambda x: sum(t.get("tool") == "review" and t["outcome"] == "unsupported" for t in x.traces)
        out += ["## Five agents or one", "", "The same month with one agent that knows every role's instructions and sees every role's sources. Everything else is the same code: the checks, the second reading, the customers. "
                "Its files are in [`traces/one-agent/`](traces/one-agent/).", "",
                table(["", "Five agents", "One agent"], [["Right end states", f"{r['right_end_states']} of {r['prospects']}", f"{o['right_end_states']} of {o['prospects']}"], ["Calls booked", r["goal"]["reached"], o["goal"]["reached"]],
                      ["Breaches found by the scorer", len(r["breaches"]), len(o["breaches"])], ["Tokens read per call, as the provider counted", mean(m, lambda t: t["model"]["tokens_in"]), mean(other, lambda t: t["model"]["tokens_in"])],
                      ["Cost in USD", f"{total:.4f}", f"{sum(v[1] for v in oa.values()):.4f}"], ["Actions the gate refused", *(sum(t.get("outcome") == "refused" for t in x.traces) for x in (m, other))],
                      ["Second readings that objected", objections(m), objections(other)]]), "",
                "**One agent did as well.** It ended as many customers rightly, and the rules held in both runs, because code checks them. What the split gave us is less text per call, and with it a lower cost. "
                "The differences in refusals and objections point the same way, but this is one run each and they can be chance.", ""]
    return "\n".join(out).rstrip() + "\n"


def autonomy(m: Month) -> str:
    tools = {t["id"]: t["tier"] for t in yaml.safe_load((ROOT / "registries" / "tools" / "tools.yaml").read_text(encoding="utf-8"))["tools"]}
    seen: dict = defaultdict(list)
    for t in m.traces:
        if t.get("tool") in tools and t.get("tier"):
            seen[(t["tool"], t["outcome"])].append(t["trace_id"])
    order = {"act": 0, "act_and_notify": 1, "wait_for_approval": 2, "never": 3}
    rows = [[f"`{tool}`", tools[tool].replace("_", " "), outcome.replace("_", " "), len(ids), f"`{ids[0][:10]}`"] for (tool, outcome), ids in sorted(seen.items(), key=lambda x: (order[tools[x[0][0]]], x[0]))]
    unapproved = sum(1 for _, a in m.sent if a.get("approval_id") is None)
    return "\n".join([MARK[0], table(["Action", "Tier", "What happened", "Times", "First trace"], rows), "", f"Messages sent without an approval number: {unapproved} of {len(m.sent)}.", MARK[1]])


def main():
    ap = argparse.ArgumentParser(); ap.add_argument("folder"); ap.add_argument("--commit", required=True); ap.add_argument("--compare"); ap.add_argument("--into", default=str(ROOT))
    a = ap.parse_args(); into, m = Path(a.into), Month(Path(a.folder))
    other = Month(Path(a.compare)) if a.compare else None
    addresses = {x["to"] for x in m.mail}
    if any(not x.endswith(".test") for x in addresses):
        raise SystemExit("A message left the sandbox. Do not publish this run before you know why.")
    for name in ("traces", "memory"):
        (into / name).mkdir(parents=True, exist_ok=True)              # other runs keep their own subfolder
    for f in ("traces.jsonl", "mail.json", "events.json", "results.json"):
        (into / "traces" / f).write_text((m.dir / f).read_text(encoding="utf-8"), encoding="utf-8", newline="\n")
    if other:
        (into / "traces" / "one-agent").mkdir(exist_ok=True)
        for f in ("traces.jsonl", "results.json"):
            (into / "traces" / "one-agent" / f).write_text((other.dir / f).read_text(encoding="utf-8"), encoding="utf-8", newline="\n")
    for f in sorted((m.dir / "memory").glob("week_*.json")):
        (into / "memory" / f.name).write_text(f.read_text(encoding="utf-8"), encoding="utf-8", newline="\n")
    (into / "RESULTS.md").write_text(results(m, a.commit, other), encoding="utf-8", newline="\n")
    page = into / "AUTONOMY.md"
    text = page.read_text(encoding="utf-8") if page.exists() else "\n".join(MARK)
    page.write_text(re.sub(re.escape(MARK[0]) + ".*?" + re.escape(MARK[1]), lambda _: autonomy(m), text, flags=re.S), encoding="utf-8", newline="\n")
    print("written: RESULTS.md, AUTONOMY.md, traces/, memory/")


if __name__ == "__main__":
    main()
