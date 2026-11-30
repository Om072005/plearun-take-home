"""Split an incident report into checkable claims.

* The report's first line is a header when it carries the case marker
  (SYNTHETIC / FICTIONAL / "Incident ..."); it supplies the incident date and
  is not itself checked.
* Each sentence is split into clauses at commas and semicolons.
* Every quantity found (time, speed, limit, duration, count) becomes one
  claim. Its text is the shortest stretch of the clause around it, copied
  verbatim from the report.
* A sentence with no quantity becomes one `NONE` claim (reported as
  not_checkable).
"""
from __future__ import annotations

import re
from typing import List, NamedTuple, Optional, Tuple

from . import events
from .patterns import (COUNT, DURATION, LIMIT, SHORTHAND, SPEED, TIME, Quantity,
                       direction_after, find_quantities)

NONE = "NONE"

_HEADER = re.compile(r"SYNTHETIC|FICTIONAL|^\s*incident\b", re.IGNORECASE)
_DATE = re.compile(r"\b(\d{4}-\d{2}-\d{2})\b")
_INCIDENT_DATE = re.compile(r"\bincident\b[^\n]{0,40}?\b(\d{4}-\d{2}-\d{2})\b", re.IGNORECASE)
_BOUNDARY = re.compile(r"[.!?]+[\"')\]]*\s+(?=[A-Z0-9\"'(])")
_CLAUSE_BREAK = re.compile(r"[,;](?=\s)")
_ABBREVIATIONS = {"approx.", "mr.", "ms.", "mrs.", "dr.", "st.", "no.", "ofc.", "sgt.",
                  "lt.", "det.", "dept.", "vs.", "e.g.", "i.e.", "cpl.", "hwy.", "rte."}
_TRAILING = " \t\r\n.!?"

Span = Tuple[int, int]


class Claim(NamedTuple):
    text: str
    kind: str                         # TIME | SPEED | LIMIT | DURATION | COUNT | NONE
    value: float = 0.0
    hedged: bool = False
    event: Optional[str] = None       # TIME: event timed; DURATION: later event; COUNT: what
    ref_event: Optional[str] = None   # DURATION: event measured from; COUNT: units' event
    sign: int = 1                     # DURATION: +1 "after", -1 "before"
    context_time: Optional[float] = None  # seconds after midnight of a time in the sentence


def _trim(text: str, start: int, end: int) -> Span:
    while start < end and text[start].isspace():
        start += 1
    while end > start and text[end - 1] in _TRAILING:
        end -= 1
    return start, end


def _body_start(report: str) -> int:
    stripped = report.lstrip()
    first_line = stripped.split("\n", 1)[0]
    if not _HEADER.search(first_line):
        return 0
    return len(report) - len(stripped) + len(first_line)


def _sentences(text: str, start: int) -> List[Span]:
    spans, position = [], start
    for m in _BOUNDARY.finditer(text, start):
        words = text[position:m.end()].split()
        if words and words[-1].lower() in _ABBREVIATIONS:  # "approx. 21:14" is not a boundary
            continue
        spans.append(_trim(text, position, m.end()))
        position = m.end()
    spans.append(_trim(text, position, len(text)))
    return [span for span in spans if span[1] > span[0]]


def _clauses(text: str, start: int, end: int) -> List[Span]:
    cuts = [start] + [m.end() for m in _CLAUSE_BREAK.finditer(text, start, end)] + [end + 1]
    spans = [_trim(text, a, min(b - 1, end)) for a, b in zip(cuts, cuts[1:])]
    return [span for span in spans if span[1] > span[0]]


def _sub_spans(text: str, clause: Span, quantities: List[Quantity]) -> List[Span]:
    """One span per quantity: a clause with two quantities is cut just after
    the first one ("travelling 58 mph" | "in a posted 45 zone")."""
    spans = []
    for i, q in enumerate(quantities):
        start = clause[0] if i == 0 else quantities[i - 1].end
        end = clause[1] if i == len(quantities) - 1 else q.end
        spans.append(_trim(text, start, end))
    return spans


def _time_claim(text: str, span: Span, sentence: Span, q: Quantity, context: Optional[float]) -> Claim:
    event = (events.nearest_event(text[span[0]:span[1]], q.start - span[0])
             or events.nearest_event(text[sentence[0]:sentence[1]], q.start - sentence[0]))
    return Claim(text[span[0]:span[1]], TIME, q.value, q.hedged, event, context_time=context)


def _duration_claim(text: str, span: Span, clause: Span, q: Quantity) -> Claim:
    sign, ref_start = direction_after(text, q.end)
    ref_event = events.first_event(text[ref_start:clause[1]]) if sign else None
    later = events.last_event_before(text[clause[0]:q.start], q.start - clause[0])
    return Claim(text[span[0]:span[1]], DURATION, q.value, q.hedged, later, ref_event, sign or 1)


def _claims_for(text: str, span: Span, clause: Span, sentence: Span, q: Quantity,
                context: Optional[float]) -> List[Claim]:
    claim_text = text[span[0]:span[1]]
    if q.kind == TIME:
        return [_time_claim(text, span, sentence, q, context)]
    if q.kind == DURATION:
        return [_duration_claim(text, span, clause, q)]
    if q.kind == COUNT:
        named = {name for name, _, _ in events.find_events(text[clause[0]:clause[1]])}
        unit_event = next((e for e in (events.ON_SCENE, events.DISPATCHED) if e in named), None)
        return [Claim(claim_text, COUNT, q.value, q.hedged, q.extra, unit_event)]
    if q.kind == SHORTHAND:
        return [Claim(claim_text, SPEED, q.value, q.hedged, context_time=context),
                Claim(claim_text, LIMIT, float(q.extra or 0), q.hedged, context_time=context)]
    return [Claim(claim_text, q.kind, q.value, q.hedged, context_time=context)]


def _sentence_claims(text: str, sentence: Span) -> List[Claim]:
    start, end = sentence
    quantities = [q._replace(start=q.start + start, end=q.end + start)
                  for q in find_quantities(text[start:end])]
    if not quantities:
        return [Claim(text[start:end], NONE)]
    times = [q.value for q in quantities if q.kind == TIME]
    context = times[0] if times else None
    claims: List[Claim] = []
    for clause in _clauses(text, start, end):
        inside = [q for q in quantities if clause[0] <= q.start and q.end <= clause[1]]
        for span, q in zip(_sub_spans(text, clause, inside), inside):
            claims.extend(_claims_for(text, span, clause, sentence, q, context))
    return claims


def report_date(report: str) -> Optional[str]:
    """The incident date: from the header line, else next to the word
    "incident", else the first date in the report."""
    first_line = report.lstrip().split("\n", 1)[0]
    for m in (_DATE.search(first_line) if _HEADER.search(first_line) else None,
              _INCIDENT_DATE.search(report), _DATE.search(report)):
        if m:
            return m.group(1)
    return None


def extract_claims(report: str) -> Tuple[Tuple[Claim, ...], Optional[str]]:
    """Return (claims in report order, incident date YYYY-MM-DD or None)."""
    claims: List[Claim] = []
    for sentence in _sentences(report, _body_start(report)):
        claims.extend(_sentence_claims(report, sentence))
    return tuple(claims), report_date(report)


__all__ = ["Claim", "extract_claims", "NONE", "TIME", "SPEED", "LIMIT", "DURATION", "COUNT"]
