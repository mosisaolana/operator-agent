"""Reads the owner's pages: the brief, the evidence and the written rules.

Rules and evidence are written as numbered or named lines, so code copies them word for word. Only the products and prices
are read by a model, and those are checked against the text in owner.py. Seen in the practice market on 25 December 2026.
"""
from __future__ import annotations

import re

RULE = re.compile(r"^\s*(?:[-*]\s*)?R\d{1,2}[.:)]\s+(.{15,})$", re.M)
CLAIM = re.compile(r"^\s*[-*]\s*(ev-[a-z0-9._-]+)\s*[:\-]\s*(.{8,})$", re.M | re.I)
NOT_OURS = re.compile(r"[^.\n]*\b(?:do not|don't|cannot|never)\s+(?:claim|hold|offer|support|have|provide|promise)\b[^\n]*?(?:[.](?=\s|$)|$)", re.I | re.M)


def rules(text: str) -> list[str]:
    return [m.group(1).strip()[:400] for m in RULE.finditer(text)]


def claims(text: str) -> list[dict]:
    """Each evidence line with its id. What stands behind NOTE is a limit, so it is no claim."""
    out = []
    for ref, said in CLAIM.findall(text):
        said = re.split(r"\bNOTE\b", said)[0].strip()
        if len(said) > 8:
            out.append({"text": said, "ref": ref})
    return out


def limits(text: str) -> list[str]:
    """What the owner says he does not have. Taken from the evidence page only: a written rule is no product limit."""
    return [re.sub(r"^\s*(?:[-*]\s*)?(?:NOTE:?)?\s*", "", m.group(0)).strip()[:300] for m in NOT_OURS.finditer(text)]


_PLAIN = set("claim hold offer support have provide promise dedicated deployment customer managed type high level sla target note does not never cannot".split())


def missing_things(limit_lines: list[str], have: str) -> list[str]:
    """The names in those limits: FedRAMP, HIPAA, air-gapped, HSM, 99.99%. A name that the proven claims also use is left out."""
    out, ours = [], have.lower()
    for line in limit_lines:
        for w in re.findall(r"\d[\d.]*%|[A-Za-z][A-Za-z0-9]*(?:-[A-Za-z0-9]+)+|\bType I{2,3}\b|\b[A-Za-z]*[A-Z][A-Za-z]*[A-Z][A-Za-z]*\b", line):
            low = w.lower()
            if low not in _PLAIN and low not in ours and w not in ("DO", "NOT", "NOTE", "DO NOT", "II") and low not in (x.lower() for x in out):
                out.append(w)
    return out


def asked_for(text: str, things: list[str]) -> list[str]:
    """Which of them a customer's message names. "air gapped" and "air-gapped" are the same word."""
    flat = lambda s: re.sub(r"[-\s]+", " ", s.lower())
    return [t for t in things if re.search(rf"(?<![\w.]){re.escape(flat(t))}(?!\w)", flat(text))]
