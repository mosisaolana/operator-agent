"""Builds what one agent sees, from the recipe in its registry record. Nothing else enters its context.

Sizes are estimated at three characters per token, which overestimates English text. Facts that do not fit are
left out oldest first. Commitments and owner rules are never cut: if they do not fit, the work goes to the owner.
"""
from __future__ import annotations

import json
import re

import yaml

from core.policy import MAIL
from core.quarantine import wrap_untrusted

NEVER_CUT = {"commitments", "owner_rules", "goal", "delivery_channel", "pilot_record", "offer", "products_fit"}


RULES_LIMIT = 1500


class ContextTooLarge(Exception):
    pass


def tokens(text: str) -> int:
    return len(text) // 3 + 1


def _y(obj) -> str:
    return yaml.safe_dump(obj, sort_keys=False, allow_unicode=True, width=10000).strip()     # one claim, one line


class ContextBuilder:
    def __init__(self, system, one_agent: bool = False):
        self.s, self.one_agent = system, one_agent

    def _everything(self, pid, product_id) -> tuple[str, list]:
        """For the comparison only: one agent that knows every role's instructions and sees every role's sources, each once."""
        roles, seen, about_product = self.s.reg.agents.values(), {}, {"pilot_record", "delivery_channel"}
        for r in roles:
            for src in r["context_recipe"]["sources"]:
                if pid is None and src["name"] in {"prospect_file", "sent_messages", "commitments", "thread_tail"} or product_id is None and src["name"] in about_product:
                    continue
                seen.setdefault(src["name"], src)
        return "You do the work of all these roles.\n" + "\n".join(f"{r['role']}: {r['goal']}. {r['instructions'].strip()}" for r in roles), list(seen.values())

    @property
    def rules_limit(self) -> int:
        return getattr(self.s, "rules_limit", RULES_LIMIT)           # another owner may have more rules than ours

    def check_rules_fit(self):
        """Run at start and after every registry change. Rules are never cut, so if they outgrow their space every
        agent would hand all its work to the owner. That has to be one clear error, not thirty quiet hand-overs."""
        for agent_id in self.s.reg.agents:
            for product in self.s.reg.products:
                n = tokens(self._owner_rules(agent_id, None, product, 0, {}))
                if n > self.rules_limit:
                    raise ContextTooLarge(f"owner rules for {agent_id} need {n} of {self.rules_limit} tokens: shorten them or raise the limit")

    def build(self, agent_id: str, pid: str | None, product_id: str | None, extra: dict | None = None) -> tuple[str, str, dict]:
        """(system prompt, user prompt, measured sizes)."""
        rec, base = self.s.reg.agents[agent_id], yaml.safe_load((self.s.reg.root / "agents" / "_base.yaml").read_text(encoding="utf-8"))
        owner = next(iter(self.s.reg.owners.values()))
        head = "\n".join([f"You are the {rec['role']}. Goal: {rec['goal']}.",
                          base["instructions"].replace("{owner_name}", owner["name"]).strip(),
                          rec["instructions"].strip(), f"Voice: {owner['voice']}", (extra or {}).get("format", "")])
        sources, blocks, sizes, limit = list(rec["context_recipe"]["sources"]), [], {}, rec["budget"]["context_tokens"]
        if self.one_agent:
            whole, sources = self._everything(pid, product_id)
            head, limit = head.replace(rec["instructions"].strip(), whole), 20000
        if not any(x["name"] == "owner_rules" for x in sources):
            sources.insert(0, {"name": "owner_rules", "max_tokens": self.rules_limit})
        if self.rules_limit > RULES_LIMIT:                   # another owner's longer rules, for every agent that reads rules
            sources = [{**x, "max_tokens": max(x["max_tokens"], self.rules_limit)} if x["name"] == "owner_rules" else x for x in sources]
        for src in sources:
            text = getattr(self, "_" + src["name"])(agent_id, pid, product_id, src["max_tokens"], extra or {})
            if tokens(text) > src["max_tokens"] and src["name"] in NEVER_CUT:
                raise ContextTooLarge(f"{src['name']} needs {tokens(text)} of {src['max_tokens']} tokens")
            sizes[src["name"]] = tokens(text)
            blocks.append(f"<{src['name']}>\n{text}\n</{src['name']}>")
        user = "\n\n".join(blocks)
        total = tokens(head) + tokens(user)
        if total > limit:
            raise ContextTooLarge(f"{agent_id} needs {total} of {limit} tokens")
        return head, user, {"sources": sizes, "total": total, "limit": limit}

    @staticmethod
    def _fit(items: list[str], limit: int, whole: int = 0) -> str:
        """Newest first until the budget is full, then shown oldest to newest. The last `whole` items are always kept."""
        kept, used = [], 0
        for it in reversed(items):
            if len(kept) >= whole and used + tokens(it) + 1 > limit:
                break
            kept.append(it); used += tokens(it) + 1
        return "\n".join(reversed(kept)) or "none"

    @staticmethod
    def names_of(rec: dict) -> list[str]:
        """Everything that would give this customer away in another customer's context."""
        p = rec.get("profile") or {}
        full = str(p.get("name") or "")
        mailbox = [w.capitalize() for a in rec.get("addresses", []) for w in re.split(r"[._+-]", a.split("@")[0]) if w not in {"info", "sales", "hello", "office", "contact", "team", "mail"}]
        return [str(n) for n in (rec.get("person_id"), full, *full.split(), p.get("company"), *rec.get("addresses", []), *mailbox) if n and len(str(n)) > 2]

    @staticmethod
    def any_of(names: list[str]) -> re.Pattern:
        """Written as a name, so that a customer called Will does not hide every "will"."""
        return re.compile("|".join(rf"(?<!\w){re.escape(n)}(?!\w)" for n in sorted(set(names), key=len, reverse=True)) or r"(?!)")

    # ---- one method per source name in the registry -------------------------------------------
    def _owner_rules(self, agent, pid, product, limit, extra):
        def applies(r):
            level, target = r["scope"]["level"], r["scope"]["target"]
            return level == "business" or target in (agent, product)
        return "\n".join(f"{r['number']}. {r['text']}" for r in self.s.reg.rules if applies(r))

    def _prospect_profile(self, agent, pid, product, limit, extra):
        return self._fit([f"{k}: {v}" for k, v in (extra.get("profile") or {}).items()], limit)

    def _prospect_file(self, agent, pid, product, limit, extra):
        facts = self.s.memory.current("prospect", pid)
        known = [f"- {k}: {v}" for k, v in ((self.s.pipeline.get(pid) or {}).get("profile") or {}).items()]
        return "\n".join(known + [""] * bool(known)) + self._fit([f"- {k}: {json.dumps(v['value'], ensure_ascii=False)} (source {v['source']}, {v['at'][:10]})" for k, v in facts.items()], limit - tokens("\n".join(known)))

    def _products_fit(self, agent, pid, product, limit, extra):
        def shown(d):
            return d if d["fit_signals"] else {**d, "fit_signals": "the owner named none, so being in the audience is enough"}
        return _y({i: {"delivers": shown(p["delivers"]), "limits": p["limits"]} for i, p in self.s.reg.products.items() if p["status"] == "live"})

    def _offer(self, agent, pid, product, limit, extra):
        if not product:
            return "none chosen yet"
        p = self.s.reg.product(product)
        kept = self.s.pipeline.honoured_quotes(pid, product, p["offer"].get("quote_valid_days", 0), self.s.clock.now())
        better = {k: f"USD {v:g}" for k, v in kept.items() if v < {"unit": p["offer"]["price_usd"], "pilot": p["offer"]["pilot"]["price_usd"]}[k]}
        return _y({"product_id": product, **({"use_this_price_for_this_person": better} if better else {}), "version": p["version"], "name": p["name"], "outcome": p["delivers"]["outcome"],
                   "price": {"per_" + p["offer"]["unit"].replace(" ", "_"): f"USD {p['offer']['price_usd']}",
                             "pilot": f"{p['offer']['pilot']['units']} for USD {p['offer']['pilot']['price_usd']}" if p["offer"]["pilot"].get("offered", True)
                             else "the owner named no trial or pilot, so do not offer one"},
                   "claims": {i: e["claim"] for i, e in self.s.reg.verified_claims(product).items()}, "limits": p["limits"]})

    def _commitments(self, agent, pid, product, limit, extra):
        rows = self.s.db.execute("SELECT text, due FROM commitments WHERE prospect_id=? AND open=1 ORDER BY commitment_id", (pid,))
        return "\n".join(f"- {r[0]}" + (f" (due {r[1]})" if r[1] else "") for r in rows) or "none"

    def _thread_tail(self, agent, pid, product, limit, extra):
        waiting = {e["event_id"] for e in self.s.inbox.unresolved(pid)}
        lines = [(r["event_id"] in waiting, r["received_at"], f"them ({r['received_at'][:16]}): " + wrap_untrusted(r["text"], r["event_id"])) for r in self.s.db.execute(
            "SELECT * FROM inbound_events WHERE person_id=?", (pid,))]
        marks = ",".join("?" * len(MAIL))
        lines += [(False, r["done_at"], f"us ({r['done_at'][:16]}): {json.loads(r['action_json'])['body']}") for r in self.s.db.execute(
            f"SELECT * FROM outbound_ledger WHERE prospect_id=? AND state='done' AND tool IN ({marks})", (pid, *sorted(MAIL)))]
        # Messages without an answer come last and are always whole; if they do not fit the prompt, build() refuses and the owner gets
        # them. An agent once answered a long letter it had never seen.
        return self._fit([x[-1] for x in sorted(lines, key=lambda x: x[:2])][-max(3, len(waiting)):], limit, whole=len(waiting))

    def _sent_messages(self, agent, pid, product, limit, extra):
        marks = ",".join("?" * len(MAIL))
        return self._fit([f"us ({r['done_at'][:10]}): {json.loads(r['action_json'])['body']}" for r in self.s.db.execute(
            f"SELECT * FROM outbound_ledger WHERE prospect_id=? AND state='done' AND tool IN ({marks}) ORDER BY done_at", (pid, *sorted(MAIL)))], limit)

    def _pipeline_summary(self, agent, pid, product, limit, extra):
        counts: dict = {}
        for r in self.s.pipeline.all():
            counts[r["stage"]] = counts.get(r["stage"], 0) + 1
        past = [r[0] for r in self.s.db.execute("SELECT what FROM proposals ORDER BY at DESC LIMIT 5")]
        mine = self.s.memory.current("own_work", "lead")
        seen = [json.loads(r["value"]) for r in self.s.memory.history("own_work", "lead", "forecast_result") if not r["forgotten"]][-4:]
        return _y({"today": self.s.clock.now()[:10], "weekly_review": "yes" if extra.get("review") else "no",
                   "past_forecasts": [{k: f[k] for k in ("expected", "happened")} for f in seen], "current_plan": (mine.get("plan") or {}).get("value"), "stages": counts, "already_proposed": past, "calls_booked": counts.get("call_booked", 0),
                   "waiting_for_owner": len(self.s.approvals.pending()), "follow_ups_due": extra.get("due", [])})

    def _lead_plan(self, agent, pid, product, limit, extra):
        return str((self.s.memory.current("own_work", "lead").get("plan") or {}).get("value") or "none yet")

    def _owner_feedback(self, agent, pid, product, limit, extra):
        """What the owner refused or rewrote, for any customer, so that a correction is needed only once. No customer is named."""
        rows = []
        for key, r in list(self.s.memory.current("business", "owner_feedback").items())[-3:]:
            item = self.s.approvals.get(int(key.split(":")[1]))
            names = self.names_of(self.s.pipeline.get(item["action"]["prospect_id"]) or {}) if item else []
            hide = lambda t: self.any_of(names).sub("[customer]", str(t or ""))
            rows.append({"value": {**r["value"], "note": hide(r["value"].get("note")), "edited": hide(r["value"].get("edited"))}})
        return self._fit([f"- the owner {r['value']['decision']} a draft" + (f": {r['value']['note']}" if r["value"].get("note") else "")
                          + (f". The owner's own wording: {r['value']['edited'][:300]}" if r["value"].get("edited") else "") for r in rows], limit)

    def _goal(self, agent, pid, product, limit, extra):
        return _y(next(iter(self.s.reg.owners.values()))["goal"])

    def _pilot_record(self, agent, pid, product, limit, extra):
        rec = self.s.pipeline.get(pid) or {}
        return _y({**({"order": extra["order"]} if extra.get("order") else {}), "stage": rec.get("stage"), "budget_holder_yes": rec.get("budget_holder_yes"), "pilot": self.s.reg.product(product)["offer"]["pilot"]})

    def _delivery_channel(self, agent, pid, product, limit, extra):
        p = self.s.reg.product(product)
        return _y({"channel": p["delivery_channel"], "capacity": p["capacity"]})
