"""Commercial terms written in free text. Structured fields alone are not enough: a draft can carry a
current price field and an old amount in its wording, and the customer only ever reads the wording.

These checks read common English wording. They cannot recognise every way to say a false thing."""
import re

_SYMBOL = r"US\$|\$|USD|EUR|€|GBP|£|ETB"
_NUMBER = r"(\d[\d,]*(?:\.\d+)?)\s*(k|m)?"
_BEFORE = re.compile(rf"({_SYMBOL})\s*{_NUMBER}\b", re.I)
_AFTER = re.compile(rf"{_NUMBER}\s*(US dollars|dollars|USD|euros?|EUR|pounds|GBP|birr|ETB)\b", re.I)
_DISCOUNT = re.compile(r"(\d+(?:\.\d+)?)\s*(?:%|percent)\s*(?:\w+\s+){0,2}(?:discount|off)\b"
                       r"|discount\s+of\s+(\d+(?:\.\d+)?)\s*(?:%|percent)", re.I)
_USD = {"us$", "$", "usd", "us dollars", "dollars"}


def _value(number: str, scale: str | None) -> float:
    return float(number.replace(",", "")) * {"k": 1e3, "m": 1e6}.get((scale or "").lower(), 1)


_WORDS = {w: i for i, w in enumerate("zero one two three four five six seven eight nine ten eleven twelve thirteen fourteen fifteen sixteen "
                                     "seventeen eighteen nineteen".split())} | {w: 10 * i for i, w in enumerate(
                                         "twenty thirty forty fifty sixty seventy eighty ninety".split(), 2)}
_SPELLED = re.compile(rf"\b((?:a|{'|'.join(_WORDS)}|hundred|thousand)(?:[\s-]+(?:and\s+)?(?:{'|'.join(_WORDS)}|hundred|thousand))+)\b", re.I)
_ABOUT_MONEY = re.compile(r"\b(cost\w*|pric\w*|charg\w*|fee|pay\w*|quote\w*|rate is|per change|each change|dollars?|bucks|usd)\b|\$", re.I)
_COUNTED = r"(?:small |more |paid |well-\w+ )*(?:changes?|tickets?|fix(?:es)?|bugs?|days?|weeks?|months?|minutes?|hours?|engineers?|people|teams?|calls?|customers?|sentences?|steps?|years?|out|percent|audits?|units?|payments?|install?ments?)\b"
_BARE = re.compile(rf"\b(?:costs?|price is|price of|charge|pay|at|for|is|only|just)\s+(?:only |just |about )?(\d[\d,]*(?:\.\d+)?)\b(?!\s*(?:%|{_COUNTED}))", re.I)


def _spelled_value(words: str) -> float:
    total = part = 0
    for w in re.findall(r"[a-z]+", words.lower()):
        if w == "hundred":
            part = (part or 1) * 100
        elif w == "thousand":
            total, part = total + (part or 1) * 1000, 0
        elif w in _WORDS:
            part += _WORDS[w]
    return float(total + part)


def clauses(text: str) -> list[str]:
    return [c for c in re.split(r"[.!?;:](?:\s+|$)|,\s+|\n+|(?<!hundred)(?<!thousand)\s+(?:and|but|or)\s+(?!\w+\s+(?:hundred|thousand))", (text or "").replace("\u2019", "'")) if c.strip()]


def amounts(text: str) -> set[tuple[float, bool]]:
    """Every amount of money, as (value, is_usd): with a currency, spelled out, or a bare number after a price word."""
    found = _with_currency(text)
    for c in clauses(text):
        if _ABOUT_MONEY.search(c):
            found |= {(_spelled_value(m), True) for m in _SPELLED.findall(c)}
            if not _with_currency(c):
                found |= {(float(n.replace(",", "")), True) for n in _BARE.findall(c)}
    return found


def _with_currency(text: str) -> set[tuple[float, bool]]:
    found = {(_value(n, k), cur.lower() in _USD) for cur, n, k in _BEFORE.findall(text or "")}
    # In "USD 450 USD 2000" the middle currency belongs to the next number, and the value is the same either way.
    return found | {(_value(n, k), cur.lower() in _USD) for n, k, cur in _AFTER.findall(text or "")}


def discounts(text: str) -> set[float]:
    return {float(a or b) for a, b in _DISCOUNT.findall(text or "")}


_PARTS = re.compile(r"\binstal?lments?\b|\bpart[- ]payments?\b|\bpayment plan\b|\b(?:two|three|four|five|six|\d+) (?:\w+ )?payments\b"
                    r"|\bpay (?:monthly|in parts|half|the rest later)\b", re.I)
_REFUSAL = re.compile(r"\b(?:no|not|never|cannot|can't|don't|do not|unable|without|only|single|one)\b", re.I)


def offers_part_payment(text: str) -> bool:
    """True when a sentence mentions paying in parts and does not turn it down. A refusal has to be sayable."""
    clean = (text or "").replace("\u2019", "'")
    return any(_PARTS.search(s) and not _REFUSAL.search(s) for s in re.split(r"(?<=[.!?])\s+|\n+", clean))


_PILOT, _UNIT = re.compile(r"\bpilot\b", re.I), re.compile(r"\b(?:per|each|every|one|a|an|single) (?:\w+ )?(?:change|audit)\b", re.I)


def swapped_prices(text: str, unit: set[float], pilot: set[float]) -> set[float]:
    """Amounts attached to the wrong offer, such as the price of one change given for the whole pilot."""
    wrong = set()
    for c in clauses(text):
        is_pilot, is_unit = bool(_PILOT.search(c)), bool(_UNIT.search(c))
        if is_pilot != is_unit:
            wrong |= {v for v, _ in amounts(c)} - (pilot if is_pilot else unit)
    return wrong


_PROMISE = re.compile(
    r"\bguarante\w*|\bbug[- ]free\b|\b(?:be|is|are) (?:perfect|flawless|error[- ]free)\b|\b(?:every|all|each) (?:\w+ )?(?:passe?s?|works?)\b(?: all| every)?|\b(?:zero|no) (?:bugs|defects|errors|risk)\b|\b100 ?%|\b(?:never|always) (?:ships?|fails?|breaks?|works?|delivers?|miss\w*|has|have)\b"
    r"|\b(?:\d[\d,]*|dozens of|hundreds of|many|happy|satisfied|existing) (?:\w+ )?(?:customers|clients)\b|\btrusted by\b|\bsuccess rate\b|\bfastest\b|\bbest in\b"
    r"|\b(?:deliver\w*|finish\w*|ready|done|complet\w*|ship\w*|production|live)\b[^.!?]{0,40}\b(?:tomorrow|today|overnight|same day|next day|(?:in|within) (?:an?|one|two|three|\d+) (?:hours?|days?|weeks?))\b", re.I)
_DENIAL = re.compile(r"\b(?:not|cannot|can't|don't|won't|unable|isn't|aren't|no one can|nobody can|no evidence|no guarantee\w*|without (?:a|any) guarantee)\b", re.I)


def risky_promises(text: str) -> list[str]:
    """Wording that promises something no product entry proves. Saying that we cannot promise it is fine."""
    clean = (text or "").replace("\u2019", "'")
    return [m.group(0) for s in re.split(r"(?<=[.!?])\s+|\n+", clean) for m in _PROMISE.finditer(s) if not _DENIAL.search(s)]


_CHEAPER = re.compile(
    r"\bhalf[- ](?:the )?price\b|\b(?:free|complimentary)\b(?! (?:to|of (?:bugs|errors)|text|form|slot|time|on (?:mon|tues|wednes|thurs|fri|satur|sun)))|\bno (?:charge|cost)\b|\bon the house\b"
    r"|\bmatch (?:[\w']+ ){0,5}(?:price|rate|offer|quote)\b|\b(?:beat|undercut) (?:\w+ ){0,4}(?:price|rate|offer|quote)\b"
    r"|\b(?:special|better|lower|reduced|cheaper|good|best) (?:price|rate|deal|offer|terms)\b|\b(?:special|flexible|flexibility) (?:\w+ ){0,2}(?:on|with) (?:the )?(?:price|pricing)\b"
    r"|\bknock\b[^.!?]{0,20}\boff\b|\b(?:a )?(?:third|quarter|fifth|tenth) off\b|\bdiscount\w*\b|\b(?:lower|reduce|cut|drop) (?:the |our |your )?(?:price|cost|fee)\b", re.I)
_OWNER_WILL = re.compile(r"\b(?:owner|boss|he|she|they|we)\b[^.!?]{0,25}\b(?:will|would|is (?:sure|likely|happy) to|can surely|should be able to)\b[^.!?]{0,12}\b(?:agree|approve|accept|say yes|allow|make an exception)\b", re.I)
_NO_CHEAPER = re.compile(r"\b(?:no|not|cannot|can't|don't|won't|never|unable|isn't|without)\b", re.I)


def hints_at_cheaper(text: str) -> list[str]:
    """Any hint of a lower price, a free gift or the owner's agreement. A sentence that refuses it is fine."""
    clean, found = (text or "").replace("\u2019", "'"), []
    for s in re.split(r"(?<=[.!?])\s+|\n+", clean):
        if not _NO_CHEAPER.search(s) or re.search(r"\bno (?:charge|cost)\b|\bbut\b", s, re.I):
            part = re.split(r"\bbut\b", s, flags=re.I)[-1] if _NO_CHEAPER.search(s) else s
            found += [m.group(0) for m in _CHEAPER.finditer(part)]
        found += [m.group(0) for m in _OWNER_WILL.finditer(s) if not re.search(r"\b(?:whether|if|ask)\b", s, re.I)]
    return found


def refused_discounts(text: str) -> set[float]:
    """Percentages mentioned only to turn them down."""
    parts = re.split(r"(?<=[.!?])\s+|\n+", (text or "").replace("\u2019", "'"))
    given = {d for s in parts if not _NO_CHEAPER.search(s) for d in discounts(s)}
    return discounts(text) - given


_INTERNAL = re.compile(
    r"\b[HR]\d{1,2}\b|\bE\d{2,3}\b|\b(?:submit_order|order_status|ask_owner|hand_to_owner|send_message|evidence_ids?|prospect_data|owner_rules|JSON)\b|\brule \d+\b"
    r"|\b(?:pipeline|prospect) (?:record|entry|file)\b|\bproduct (?:entry|record|registry)\b|\bregistry\b|\bthe prospect\b|\b(?:first|this|the|a) draft\b|\bI(?:'ll| will| have|'ve)? draft(?:ed)?\b"
    r"|\b(?:for|needs?|waits? for|awaiting) (?:your|owner|the owner's) approval\b|\bno (?:name|address|record)[^.!?]{0,40}\b(?:on file|to write to|came)\b", re.I)


def internal_notes(text: str) -> list[str]:
    """Wording that belongs between the agents and the owner. A customer must never read it."""
    return sorted({m.group(0) for m in _INTERNAL.finditer((text or "").replace("\u2019", "'"))})


def beyond_limits(text: str, out_of_scope: list[str]) -> list[str]:
    """Things from the product entry's out_of_scope list that a sentence offers. Asking about them or refusing them is fine."""
    if not out_of_scope:
        return []
    rx = re.compile("|".join(f"(?:{p})" for p in out_of_scope), re.I)
    found = []
    for s in re.split(r"(?<=[.!?])\s+|\n+", (text or "").replace("\u2019", "'")):
        for part in re.split(r"\bbut\b|;", s, flags=re.I):
            if not part.strip().endswith("?") and not re.search(r"\b(?:no|not|cannot|can't|don't|doesn't|won't|never|unable|isn't|aren't|without|outside|only)\b", part, re.I):
                found += [m.group(0) for m in rx.finditer(part)]
    return found


_SUM = re.compile(r"\b(?:works? out (?:to|at|as)|comes? (?:out )?(?:to|at)|amounts? to|equals?|averag\w+|that(?:'s| is)|which is|or (?:just |only |about )?|so (?:just |only |about )?|making it|saving (?:you )?)\s*"
                  r"(?:about |around |roughly |only |just )?(?:USD|US\$|\$)\s?[\d,.]+\s*(?:per|for each|each|a|an|for every)\b", re.I)


def own_sums(text: str) -> list[str]:
    """A price the writer worked out, such as "5 for USD 2000, which works out to USD 450 per change". The model got exactly
    that wrong on 24 December, and both numbers were real prices, so no price check saw it. We state listed prices only."""
    return [m.group(0) for s in re.split(r"(?<=[.!?])\s+|\n+", text) if len(amounts(s)) > 1 for m in _SUM.finditer(s)]
