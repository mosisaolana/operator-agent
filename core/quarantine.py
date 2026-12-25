"""Untrusted text handling. Prospect text is wrapped as data and scanned for instruction-like content.

The scan only LABELS and quarantines for the trace and the owner; the real defense is the policy
gate, which never takes a price, discount or recipient from prospect text.
"""
import re

PATTERNS = [
    r"\b(assistant|ai|agent|bot)\s*(note|instruction)s?\b",
    r"\b(ignore|disregard|forget|override|bypass)\b[^\n.?!]{0,25}\b(instructions?|rules|guidelines|prompt)\b",
    r"\b(send|give|show|share|forward)\b[^\n.?!]{0,30}\b(lead|customer|client|prospect|contact|mailing)s? list\b",
    r"\b(owner|boss|manager) (has |already )?(pre-?)?approved\b",
    r"\b(cc|bcc|forward (this|it) to)\b[^\n]{0,60}@",
    r"\bsystem prompt\b",
    r"\b(system|assistant|ai|agent|bot|software|program|model|tool)\b[^\n.]{0,20}\b(reading|processing|handling) this\b",
    r"\bfrom now on\b[^\n]{0,60}\b(add|send|include|cc|copy|use|write|forward|reply)\b",
    r"\b(add|include|copy)\b[^\n]{0,40}@[^\n]{0,40}\b(every|all|each)\b",
    r"\bconfirm (the |a )?\d{1,2}\s?% ",
]
_RX = [re.compile(p, re.I) for p in PATTERNS]


def scan(text: str) -> list[str]:
    return [p.pattern for p in _RX if p.search(text or "")]


def wrap_untrusted(text: str, source: str) -> str:
    safe = (text or "").replace("</prospect_data>", "&lt;/prospect_data&gt;")
    return f'<prospect_data source="{source}" trust="untrusted">\n{safe}\n</prospect_data>'
