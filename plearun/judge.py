"""Decide a finding for each claim.

One rule for every kind of claim:
    match       only if EVERY relevant row supports the claim,
    conflict    only if EVERY relevant row contradicts it by more than the
                tolerance plus the clock uncertainty,
    not_settled otherwise (mixed, borderline or unalignable evidence),
    not_checkable when no record speaks to this kind of fact at all.

Camera rows cannot say which vehicle they measured, so they can support a
match only when every reading in the time window agrees, and never create a
conflict on their own.
"""
from __future__ import annotations

import re
from typing import Callable, Dict, List, NamedTuple, Optional, Sequence, Tuple

from .claims import COUNT, DURATION, LIMIT, SPEED, TIME, Claim
from .clocks import ClockModel, absolute_interval, difference
from .events import CALL_911, DISPATCHED, ON_SCENE
from .model import DIRECT, SOURCE_PRIORITY, Evidence

MATCH, CONFLICT, NOT_SETTLED, NOT_CHECKABLE = "match", "conflict", "not_settled", "not_checkable"

HEDGED_TIME_TOL_S = 120.0     # "about 21:14" may be off by two minutes
SPEED_HEDGE_TOL_MPH = 2       # "about 58 mph"
SPEED_CONFLICT_MARGIN_MPH = 2
DURATION_HEDGE = (0.25, 30.0)  # "roughly 2 minutes": +-25 %, at least 30 s
DURATION_EXACT = (0.10, 10.0)
DURATION_CONFLICT_MARGIN_S = 30.0
MAX_DURATION_PAIRS = 10_000   # beyond this the endpoints are too ambiguous to judge
MINUTE = 60.0
DAY = 86400.0
DAY_SHIFTS = (0.0, DAY, -DAY)  # an HH:MM claim may fall on either side of midnight

_OFFICER = re.compile(r"\b(?:officer|ofc|trooper|deputy|sgt|sergeant|cpl|corporal|patrol)\b",
                      re.IGNORECASE)

Interval = Tuple[float, float]


class Verdict(NamedTuple):
    claim: Claim
    finding: str
    evidence: Optional[Evidence]
    quote: Optional[str]
    reason: str


class JudgeContext(NamedTuple):
    evidence: Tuple[Evidence, ...]
    clocks: ClockModel
    midnight: Optional[float]


Chooser = Callable[[Claim, Sequence[Evidence]], Evidence]


def default_chooser(claim: Claim, candidates: Sequence[Evidence]) -> Evidence:
    """Cite the most authoritative supporting row (dispatch > notes > ...)."""
    return min(candidates, key=lambda ev: (SOURCE_PRIORITY.get(ev.source, 9), ev.file, ev.row))


def _open(claim: Claim, finding: str, reason: str) -> Verdict:
    return Verdict(claim, finding, None, None, reason)


def _cited(claim: Claim, finding: str, rows: Sequence[Evidence], choose: Chooser,
           reason: str) -> Verdict:
    ev = choose(claim, rows)
    return Verdict(claim, finding, ev, ev.quote, reason)


def _decide(claim: Claim, supports: List[Evidence], contradicts: List[Evidence], total: int,
            choose: Chooser, what: str) -> Verdict:
    if supports and len(supports) == total:
        return _cited(claim, MATCH, supports, choose, f"all {total} {what} support it")
    if contradicts and len(contradicts) == total:
        return _cited(claim, CONFLICT, contradicts, choose,
                      f"all {total} {what} contradict it beyond tolerance and clock uncertainty")
    return _open(claim, NOT_SETTLED,
                 f"{len(supports)} of {total} {what} support it, {len(contradicts)} clearly contradict it")


def _gap(iv: Interval, window: Interval) -> float:
    return max(0.0, window[0] - iv[1], iv[0] - window[1])


def _point(ev: Evidence, iv: Interval) -> float:
    """The time a row states: its own stamp, or the middle of a moved interval."""
    return ev.t if ev.absolute and ev.t is not None else (iv[0] + iv[1]) / 2


def _judge_time(claim: Claim, ctx: JudgeContext, choose: Chooser) -> Verdict:
    if ctx.midnight is None:
        return _open(claim, NOT_SETTLED, "incident date unknown, cannot place the time")
    if claim.event is None:
        return _open(claim, NOT_SETTLED, "could not tell which event the time refers to")
    rows = [(ev, iv) for ev in ctx.evidence if ev.event == claim.event and ev.strength == DIRECT
            for iv in [absolute_interval(ctx.clocks, ev)] if iv is not None]
    if not rows:
        return _open(claim, NOT_CHECKABLE, f"no record logs a {claim.event} event")
    margin = (HEDGED_TIME_TOL_S if claim.hedged else 0.0) + ctx.clocks.slack
    outcomes = []
    for shift in DAY_SHIFTS:  # match if any day fits; conflict only if every day contradicts
        start = ctx.midnight + shift + claim.value - claim.value % MINUTE
        window = (start, start + MINUTE)
        outcomes.append(([ev for ev, iv in rows if window[0] <= _point(ev, iv) < window[1]],
                         [ev for ev, iv in rows if _gap(iv, window) > margin]))
    what = f"{claim.event} rows"
    full_support = next((s for s, _ in outcomes if len(s) == len(rows)), [])
    if full_support:
        return _decide(claim, full_support, [], len(rows), choose, what)
    if all(len(c) == len(rows) for _, c in outcomes):
        return _decide(claim, [], outcomes[0][1], len(rows), choose, what)
    same_day_support, same_day_contra = outcomes[0]
    return _open(claim, NOT_SETTLED, f"{len(same_day_support)} of {len(rows)} {what} support it, "
                                     f"{len(same_day_contra)} clearly contradict it")


def _attributable(ev: Evidence) -> bool:
    """A speed or limit said or written by the officer about the stopped car."""
    if ev.strength != DIRECT:
        return False
    officer = bool(ev.speaker and _OFFICER.search(ev.speaker))
    return officer or (ev.source == "notes" and ev.speaker is None)


def _compare(claim: Claim, rows: List[Evidence], value_of: Callable[[Evidence], int],
             tol: float, choose: Chooser, what: str) -> Verdict:
    supports = [ev for ev in rows if abs(value_of(ev) - claim.value) <= tol]
    contradicts = [ev for ev in rows if abs(value_of(ev) - claim.value) > tol + SPEED_CONFLICT_MARGIN_MPH]
    return _decide(claim, supports, contradicts, len(rows), choose, what)


def _camera_support(claim: Claim, ctx: JudgeContext, choose: Chooser,
                    value_of: Callable[[Evidence], Optional[int]], tol: float,
                    timed: bool) -> Verdict:
    readings = [ev for ev in ctx.evidence if ev.source == "camera" and value_of(ev) is not None]
    if not readings:
        return _open(claim, NOT_CHECKABLE, "no record states this value")
    if timed:
        if claim.context_time is None or ctx.midnight is None:
            return _open(claim, NOT_SETTLED, "camera readings cannot be tied to a time")
        centre = ctx.midnight + claim.context_time
        reach = HEDGED_TIME_TOL_S + ctx.clocks.slack
        readings = [ev for ev in readings if centre - reach <= ev.t <= centre + MINUTE + reach]
    if readings and all(abs(value_of(ev) - claim.value) <= tol for ev in readings):
        return _cited(claim, MATCH, readings, choose,
                      f"all {len(readings)} camera readings in the window agree")
    return _open(claim, NOT_SETTLED,
                 "camera readings disagree or are absent; cameras cannot identify the vehicle")


def _near_claim_time(ev: Evidence, claim: Claim, ctx: JudgeContext) -> bool:
    """False only for a statement we can place on the wall clock and that is
    clearly far from the time the claim talks about (e.g. a later speed)."""
    if claim.context_time is None or ctx.midnight is None:
        return True
    iv = absolute_interval(ctx.clocks, ev)
    if iv is None:
        return True  # unaligned transcript: cannot place it, keep it
    reach = HEDGED_TIME_TOL_S + ctx.clocks.slack
    centre = ctx.midnight + claim.context_time
    return any(_gap(iv, (centre + d - reach, centre + d + MINUTE + reach)) == 0 for d in DAY_SHIFTS)


def _judge_speed(claim: Claim, ctx: JudgeContext, choose: Chooser) -> Verdict:
    tol = SPEED_HEDGE_TOL_MPH if claim.hedged else 0
    stated = [ev for ev in ctx.evidence
              if ev.speed is not None and _attributable(ev) and _near_claim_time(ev, claim, ctx)]
    if stated:
        return _compare(claim, stated, lambda ev: ev.speed, tol, choose, "officer speed statements")
    return _camera_support(claim, ctx, choose, lambda ev: ev.speed, tol, timed=True)


def _judge_limit(claim: Claim, ctx: JudgeContext, choose: Chooser) -> Verdict:
    stated = [ev for ev in ctx.evidence if ev.limit is not None and _attributable(ev)]
    if stated:
        return _compare(claim, stated, lambda ev: ev.limit, 0, choose, "officer limit statements")
    return _camera_support(claim, ctx, choose, lambda ev: ev.limit, 0, timed=False)


def _event_rows(ctx: JudgeContext, event: str) -> List[Evidence]:
    return [ev for ev in ctx.evidence if ev.event == event and ev.strength == DIRECT and ev.t is not None]


def _duration_window(claim: Claim) -> Interval:
    fraction, floor = DURATION_HEDGE if claim.hedged else DURATION_EXACT
    target = claim.sign * claim.value
    tol = max(floor, fraction * claim.value)
    return target - tol, target + tol


def _judge_duration(claim: Claim, ctx: JudgeContext, choose: Chooser) -> Verdict:
    if claim.event is None or claim.ref_event is None:
        return _open(claim, NOT_SETTLED, "could not tell which two events the duration links")
    later, earlier = _event_rows(ctx, claim.event), _event_rows(ctx, claim.ref_event)
    if not later or not earlier:
        return _open(claim, NOT_CHECKABLE,
                     f"records do not log both {claim.event} and {claim.ref_event}")
    total = len(later) * len(earlier)
    if total > MAX_DURATION_PAIRS:
        return _open(claim, NOT_SETTLED, f"{total} candidate endpoint pairs: too ambiguous")
    pairs = [(a, iv) for a in later for b in earlier
             for iv in [difference(ctx.clocks, a, b)] if iv is not None]
    if not pairs:
        return _open(claim, NOT_SETTLED,
                     f"{claim.event} and {claim.ref_event} are only on clocks that could not be aligned")
    window = _duration_window(claim)
    supports = [a for a, iv in pairs if window[0] <= (iv[0] + iv[1]) / 2 <= window[1]]
    contradicts = [a for a, iv in pairs if _gap(iv, window) > DURATION_CONFLICT_MARGIN_S]
    # `total`, not len(pairs): a pair on unalignable clocks is unknown, so it blocks "all agree".
    return _decide(claim, supports, contradicts, total, choose, "endpoint pairs")


def _distinct(logs: List[Evidence], claim: Claim) -> List[Evidence]:
    """Distinct 911 calls (by id), or distinct units with the event the claim
    names ("on scene"), defaulting to units dispatched or on scene."""
    unit_events = {claim.ref_event} if claim.ref_event else {DISPATCHED, ON_SCENE}
    seen: Dict[str, Evidence] = {}
    for ev in sorted(logs, key=lambda e: (e.file, e.row)):
        if claim.event == CALL_911 and ev.event == CALL_911:
            key = ev.ident or f"{ev.file}:{ev.row}"
        elif claim.event != CALL_911 and ev.unit and ev.event in unit_events:
            key = ev.unit
        else:
            continue
        seen.setdefault(key, ev)
    return list(seen.values())


def _judge_count(claim: Claim, ctx: JudgeContext, choose: Chooser) -> Verdict:
    """Counts can match but never conflict: a log may hold other incidents'
    calls or units, and an export may be partial."""
    logs = [ev for ev in ctx.evidence if ev.source == "dispatch"]
    if not logs:
        return _open(claim, NOT_CHECKABLE, "no dispatch log to count from")
    items, wanted = _distinct(logs, claim), int(claim.value)
    if items and len(items) == wanted:
        return _cited(claim, MATCH, items, choose, f"dispatch log shows exactly {wanted}")
    return _open(claim, NOT_SETTLED,
                 f"dispatch log shows {len(items)}, claim says {wanted}; logs can be partial "
                 "or include other incidents, so counts never conflict")


_HANDLERS = {TIME: _judge_time, SPEED: _judge_speed, LIMIT: _judge_limit,
             DURATION: _judge_duration, COUNT: _judge_count}


def judge(claim: Claim, ctx: JudgeContext, choose: Chooser = default_chooser) -> Verdict:
    handler = _HANDLERS.get(claim.kind)
    if handler is None:
        return _open(claim, NOT_CHECKABLE, "no time, speed, limit, duration or count to check")
    return handler(claim, ctx, choose)
