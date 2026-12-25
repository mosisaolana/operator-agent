"""Plain facts read from a person's message by code, before any model sees it. High precision on purpose: a miss is
still caught by the agent or the owner, while a false alarm would silence a real buyer."""
from __future__ import annotations

import re
from datetime import datetime, timedelta, timezone

_MONTHS = "january february march april may june july august september october november december".split()
_WAIT = re.compile(rf"\b(?:until|till|before|again in|back in|not (?:write|contact|chase)[^.]*?(?:before|until))\s+(?:the\s+)?(?:(?:start|beginning|end) of\s+)?({'|'.join(_MONTHS)}|\d{{4}}-\d{{2}}-\d{{2}})\b", re.I)
_MON = "|".join(m if m == "may" else f"{m[:3]}(?:{m[3:]})?" for m in _MONTHS)
# "until 18 January", "back on January 18th". Not "before 18 January": that is often a deadline for us, not a request to wait.
_DAY = re.compile(rf"\b(?:until|till|(?:back|return\w*)(?: (?:in the office|at work))?(?: on)?)\s+(?:the\s+)?(?:(?:mon|tues|wednes|thurs|fri|satur|sun)day,?\s+)?"
                  rf"(?:(\d{{1,2}})(?:st|nd|rd|th)?\s+(?:of\s+)?({_MON})|({_MON})\s+(\d{{1,2}})(?:st|nd|rd|th)?)\b", re.I)
# "might go quiet for a couple weeks", "back in three weeks". A stated pause, so nobody chases them meanwhile.
_PAUSE = re.compile(r"\b(?:quiet|away|offline|heads[- ]down|busy|back|unavailable|travell?ing|on leave|on holiday)\b[^.?!\n]{0,40}?\b(?:for|in|next)\s+(?:the\s+)?(?:next\s+|about\s+|around\s+)?"
                    r"(a\s+couple(?:\s+of)?|a\s+few|one|two|three|four|a|\d{1,2})\s+(day|week|month)s?\b", re.I)
_COUNT = {"a": 1, "one": 1, "two": 2, "three": 3, "four": 4}
_CANNOT = re.compile(r"\b(?:i|we)\s+(?:cannot|can't|can not|do not|don't|am not able to|am not allowed to)\s+(?:decide|approve|sign|authori[sz]e)"
                     r"|\bnot my (?:decision|call to make)\b|\b(?:not|isn't) up to me\b", re.I)


def _own(text: str) -> str:
    return "\n".join(x for x in text.replace("\u2019", "'").splitlines() if not x.lstrip().startswith(">"))


def wait_until(text: str, now: str) -> str | None:
    """'No budget until March' gives the first of the next March; 'out until 18 January' gives that day."""
    t = datetime.fromisoformat(now.replace("Z", "+00:00"))
    for d in _DAY.finditer(_own(text)):
        if re.match(r"[^.!?\n]*\?", _own(text)[d.end():]):    # "Is the price valid until 20 January?" asks, it does not wait
            continue
        name, month = (d.group(2) or d.group(3)).lower()[:3], 0
        month = next(i for i, x in enumerate(_MONTHS, 1) if x.startswith(name))
        try:
            date = datetime(t.year, month, int(d.group(1) or d.group(4)), tzinfo=timezone.utc)
            if t - date > timedelta(days=180):               # in December, "18 January" is next month
                date = date.replace(year=t.year + 1)
        except ValueError:
            continue
        return date.isoformat() if date > t else None        # a date that has passed asks for nothing
    m = _WAIT.search(_own(text))
    if not m:
        p = _PAUSE.search(_own(text))
        if not p:
            return None
        said = p.group(1).lower()
        n = int(said) if said.isdigit() else 2 if "couple" in said else 3 if "few" in said else _COUNT[said]
        return (t + timedelta(days=n * {"day": 1, "week": 7, "month": 30}[p.group(2).lower()])).isoformat()
    word = m.group(1).lower()
    if word[0].isdigit():
        try:
            return datetime.fromisoformat(word).replace(tzinfo=timezone.utc).isoformat()
        except ValueError:
            return None
    month = _MONTHS.index(word) + 1
    return datetime(t.year + (month <= t.month), month, 1, tzinfo=timezone.utc).isoformat()


def cannot_decide(text: str) -> bool:
    return bool(_CANNOT.search(_own(text)))
