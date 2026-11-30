"""Find the quantities the tool checks: clock times, speeds, speed limits,
durations and counts. Shared by the report reader and the record parsers so
both sides read numbers the same way."""
from __future__ import annotations

import re
from typing import List, NamedTuple, Optional, Tuple

from .timeparse import clock_seconds

TIME, SPEED, LIMIT, SHORTHAND, DURATION, COUNT = (
    "TIME", "SPEED", "LIMIT", "SHORTHAND", "DURATION", "COUNT")
UNIT = "UNIT"
CALLS = "CALL_911"

_WORD_NUMBERS = {
    "one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7,
    "eight": 8, "nine": 9, "ten": 10, "eleven": 11, "twelve": 12, "fifteen": 15,
    "twenty": 20, "thirty": 30, "forty": 40, "forty-five": 45, "sixty": 60,
}
_ARTICLES = {"a": 1, "an": 1}
_WORDS = "|".join(sorted(_WORD_NUMBERS, key=len, reverse=True))

_HEDGE = re.compile(
    r"(?:\babout|\baround|\broughly|\bapproximately|\bapprox\.?|\bcirca|\bnearly"
    r"|\balmost|\bsome|~)\s*(?:at\s+)?$", re.IGNORECASE)
_TIME = re.compile(
    r"(?<![\d:.])([01]?\d|2[0-3]):([0-5]\d)(?::([0-5]\d))?(?![\d:])"
    r"(?:\s*([ap])\.?\s?m\b\.?)?", re.IGNORECASE)
_SPEED = re.compile(
    r"(?<![\d.])(\d{1,3})\s*(?:mph|miles\s+(?:per|an)\s+hour|mi/h)\b"
    r"(?!\s*(?:speed\s+)?(?:zone|limit))", re.IGNORECASE)
_LIMITS = (
    re.compile(r"\bposted\s+(?:speed\s+)?(?:limit\s+(?:of\s+|is\s+|was\s+)?)?(\d{1,3})"
               r"(?:\s*mph)?(?:\s+(?:mph\s+)?zone)?", re.IGNORECASE),
    re.compile(r"(?<![\d.])(\d{1,3})(?:\s*mph)?[\s-]+(?:mph\s+)?(?:speed\s+)?zone\b",
               re.IGNORECASE),
    re.compile(r"\blimit\s+(?:is\s+|was\s+|of\s+|=\s*|:\s*)?(\d{1,3})(?:\s*mph)?",
               re.IGNORECASE),
)
# "N mph" right after limit/zone/posted words describes the road, not the car.
_LIMIT_CONTEXT = re.compile(r"\b(?:limit|zone|posted)\b[^.;,\d]{0,20}$", re.IGNORECASE)
_SHORTHAND = re.compile(  # officer radio shorthand: "58 in a 45"
    r"(?<![\d.:])(\d{1,3})\s+in\s+an?\s+(\d{1,3})\b(?!\s*(?:min|sec|hour|hr))",
    re.IGNORECASE)
_DURATION = re.compile(
    r"(?<![\d.:])(\d+(?:\.\d+)?|\b(?:" + _WORDS + r"|an|a)\b)\s*"
    r"(seconds?|secs?|minutes?|mins?|hours?|hrs?)\b", re.IGNORECASE)
_DIRECTION = re.compile(
    r"\s*(after|later\s+than|following|before|prior\s+to|earlier\s+than)\b", re.IGNORECASE)
_COUNT = re.compile(
    r"(?<![\d.:])(\d{1,2}(?!\d)|\b(?:" + _WORDS + r")\b)\s+(?:separate\s+|different\s+)?"
    r"(911\s+calls?|calls?|units?|patrol\s+cars?)\b", re.IGNORECASE)

_PRIORITY = {LIMIT: 0, SHORTHAND: 1, SPEED: 2, DURATION: 3, COUNT: 4, TIME: 5}
_UNIT_SECONDS = {"s": 1, "m": 60, "h": 3600}


class Quantity(NamedTuple):
    kind: str
    value: float
    start: int
    end: int
    hedged: bool
    extra: Optional[str] = None  # SHORTHAND: limit; COUNT: what; TIME: "s" if seconds given


def _number(token: str) -> float:
    token = token.lower()
    if token in _WORD_NUMBERS:
        return float(_WORD_NUMBERS[token])
    if token in _ARTICLES:
        return float(_ARTICLES[token])
    return float(token)


def is_hedged(text: str, start: int) -> bool:
    return bool(_HEDGE.search(text[max(0, start - 30):start]))


def _q(kind: str, value: float, m: "re.Match[str]", text: str, extra: Optional[str] = None) -> Quantity:
    return Quantity(kind, value, m.start(), m.end(), is_hedged(text, m.start()), extra)


def _times(text: str) -> List[Quantity]:
    found = []
    for m in _TIME.finditer(text):
        seconds = clock_seconds(int(m.group(1)), int(m.group(2)), int(m.group(3) or 0), m.group(4))
        if seconds is not None:
            found.append(_q(TIME, float(seconds), m, text, "s" if m.group(3) else None))
    return found


def _speeds_and_limits(text: str) -> List[Quantity]:
    found = [_q(SPEED, float(m.group(1)), m, text) for m in _SPEED.finditer(text)
             if not _LIMIT_CONTEXT.search(text[max(0, m.start() - 30):m.start()])]
    found += [_q(LIMIT, float(m.group(1)), m, text) for rx in _LIMITS for m in rx.finditer(text)]
    found += [_q(SHORTHAND, float(m.group(1)), m, text, m.group(2)) for m in _SHORTHAND.finditer(text)]
    return found


def _durations_and_counts(text: str) -> List[Quantity]:
    found = [_q(DURATION, _number(m.group(1)) * _UNIT_SECONDS[m.group(2)[0].lower()], m, text)
             for m in _DURATION.finditer(text)]
    for m in _COUNT.finditer(text):
        what = CALLS if "call" in m.group(2).lower() else UNIT
        found.append(_q(COUNT, _number(m.group(1)), m, text, what))
    return found


def find_quantities(text: str) -> List[Quantity]:
    """All quantities in the text, left to right. Where two patterns overlap
    the more specific one wins (e.g. "45 mph zone" is a limit, not a speed)."""
    candidates = _speeds_and_limits(text) + _durations_and_counts(text) + _times(text)
    candidates.sort(key=lambda q: (_PRIORITY[q.kind], q.start))
    kept: List[Quantity] = []
    for q in candidates:
        if all(q.end <= k.start or q.start >= k.end for k in kept):
            kept.append(q)
    return sorted(kept, key=lambda q: q.start)


def direction_after(text: str, end: int) -> Tuple[int, int]:
    """For "<duration> after|before <event>": (+1 | -1 | 0, index where the
    reference event text starts)."""
    m = _DIRECTION.match(text, end)
    if not m:
        return 0, end
    word = m.group(1).lower()
    return (-1 if word.startswith(("before", "prior", "earlier")) else 1), m.end()


class Statement(NamedTuple):
    speed: Optional[int]
    limit: Optional[int]
    start: int
    end: int


def stated_values(text: str) -> List[Statement]:
    """Every speed / limit stated in free text, each with the span to quote.
    All of them are returned, so a note that mentions two speeds cannot be
    read as if it only said the first one."""
    found = []
    for q in find_quantities(text):
        if q.kind == SHORTHAND:
            found.append(Statement(int(q.value), int(q.extra or 0), q.start, q.end))
        elif q.kind == SPEED:
            found.append(Statement(int(q.value), None, q.start, q.end))
        elif q.kind == LIMIT:
            found.append(Statement(None, int(q.value), q.start, q.end))
    return found
