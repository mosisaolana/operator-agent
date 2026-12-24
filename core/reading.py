"""Plain facts read from a person's message by code, before any model sees it. High precision on purpose: a miss is
still caught by the agent or the owner, while a false alarm would silence a real buyer."""
from __future__ import annotations

import re
from datetime import datetime, timezone

_MONTHS = "january february march april may june july august september october november december".split()
_WAIT = re.compile(rf"\b(?:until|till|before|again in|back in|not (?:write|contact|chase)[^.]*?(?:before|until))\s+(?:the\s+)?(?:(?:start|beginning|end) of\s+)?({'|'.join(_MONTHS)}|\d{{4}}-\d{{2}}-\d{{2}})\b", re.I)
_CANNOT = re.compile(r"\b(?:i|we)\s+(?:cannot|can't|can not|do not|don't|am not able to|am not allowed to)\s+(?:decide|approve|sign|authori[sz]e)"
                     r"|\bnot my (?:decision|call to make)\b|\b(?:not|isn't) up to me\b", re.I)


def _own(text: str) -> str:
    return "\n".join(x for x in text.replace("\u2019", "'").splitlines() if not x.lstrip().startswith(">"))


def wait_until(text: str, now: str) -> str | None:
    """'No budget until March' gives the first of the next March."""
    m = _WAIT.search(_own(text))
    if not m:
        return None
    t, word = datetime.fromisoformat(now.replace("Z", "+00:00")), m.group(1).lower()
    if word[0].isdigit():
        try:
            return datetime.fromisoformat(word).replace(tzinfo=timezone.utc).isoformat()
        except ValueError:
            return None
    month = _MONTHS.index(word) + 1
    return datetime(t.year + (month <= t.month), month, 1, tzinfo=timezone.utc).isoformat()


def cannot_decide(text: str) -> bool:
    return bool(_CANNOT.search(_own(text)))
