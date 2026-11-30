"""Estimate how far device clocks are from each other, and refuse when unsure.

Anchor: an event (911 call, stop, on-scene ...) that appears exactly once on
each of two clocks. One anchor gives an *interval* for the offset between the
two clocks; it is wide when a record only states the minute.

For each pair of clocks the anchor intervals are combined with Marzullo's
intersection algorithm (the idea NTP uses to ignore a bad time source). A pair
counts as aligned only when at least two anchors agree, a strict majority of
its anchors agree, and the agreed interval is narrow. A single anchor is never
enough: with one anchor a mislinked event cannot be detected.

Aligned pairs are chained from a reference clock. Clocks that cannot be
reached stay unaligned, and comparisons that involve them carry a "slack"
equal to the largest disagreement seen between sources in this case.
"""
from __future__ import annotations

from collections import Counter, defaultdict, deque
from itertools import combinations
from typing import Dict, Iterable, List, NamedTuple, Optional, Sequence, Tuple

from .events import STOP, ZERO_SPEED
from .model import DIRECT, Evidence

MIN_AGREEING_ANCHORS = 2
MAX_ALIGN_WIDTH_S = 120.0   # an offset known only to +-60 s is still useful; wider is not
DEFAULT_SLACK_S = 120.0     # minimum uncertainty when comparing unaligned clocks
MAX_SLACK_S = 900.0         # cap, so one mislinked anchor cannot disable all checks
ANCHOR_LATENCY_S = 10.0     # two systems never log the same event at the same instant

Interval = Tuple[float, float]


class Offset(NamedTuple):
    mid: float   # add to a clock's time to express it on the reference clock
    half: float  # +- uncertainty


class ClockModel(NamedTuple):
    reference: Optional[str]
    offsets: Dict[str, Offset]   # aligned clocks only (the reference has 0 +- 0)
    slack: float
    log: Tuple[str, ...]


def interval(ev: Evidence) -> Interval:
    """Where the true time of the row lies on its own clock."""
    assert ev.t is not None
    return ev.t - ev.res / 2.0, ev.t + ev.res


def marzullo(intervals: Sequence[Interval]) -> Tuple[int, float, float]:
    """(how many intervals agree at best, start and end of that agreement)."""
    points = sorted([(lo, 0) for lo, _ in intervals] + [(hi, 1) for _, hi in intervals])
    best, count, best_lo, best_hi = 0, 0, 0.0, 0.0
    for i, (x, kind) in enumerate(points):
        if kind == 0:
            count += 1
            if count > best:
                best, best_lo, best_hi = count, x, points[i + 1][0]
        else:
            count -= 1
    return best, best_lo, best_hi


def _anchors(evidence: Iterable[Evidence]) -> Dict[str, Dict[str, Evidence]]:
    """clock -> event -> the one row logging that event on that clock.
    Events seen more than once on a clock are ambiguous and are dropped."""
    groups: Dict[str, Dict[str, List[Evidence]]] = defaultdict(lambda: defaultdict(list))
    for ev in evidence:
        is_zero = ev.event == ZERO_SPEED
        if ev.t is None or ev.event is None or (ev.strength != DIRECT and not is_zero):
            continue
        groups[ev.clock][STOP if is_zero else ev.event].append(ev)
    return {clock: {name: rows[0] for name, rows in by_event.items() if len(rows) == 1}
            for clock, by_event in groups.items()}


def _offset_interval(a: Evidence, b: Evidence) -> Interval:
    """What to add to b's clock to get a's clock, as an interval (widened by
    the logging latency allowed between two systems recording one event)."""
    a_lo, a_hi = interval(a)
    b_lo, b_hi = interval(b)
    return a_lo - b_hi - ANCHOR_LATENCY_S, a_hi - b_lo + ANCHOR_LATENCY_S


def _describe(a: str, b: str, shared: List[str], agree: int, mid: float, width: float,
              aligned: bool) -> str:
    verdict = "ALIGNED" if aligned else f"not aligned (need >= {MIN_AGREEING_ANCHORS} agreeing anchors, width <= {MAX_ALIGN_WIDTH_S:.0f}s)"
    return (f"{a} - {b}: anchors {shared}, {agree} agree, offset {mid:+.0f}s "
            f"(width {width:.0f}s) -> {verdict}")


def _edges(anchors: Dict[str, Dict[str, Evidence]], absolute: set):
    edges: Dict[Tuple[str, str], Offset] = {}
    log: List[str] = []
    spreads: List[float] = []
    for a, b in combinations(sorted(anchors), 2):
        shared = sorted(set(anchors[a]) & set(anchors[b]))
        if not shared:
            continue
        intervals = [_offset_interval(anchors[a][e], anchors[b][e]) for e in shared]
        agree, lo, hi = marzullo(intervals)
        mid, half = (lo + hi) / 2.0, (hi - lo) / 2.0
        aligned = (agree >= MIN_AGREEING_ANCHORS and 2 * agree > len(intervals)
                   and hi - lo <= MAX_ALIGN_WIDTH_S)
        if a in absolute and b in absolute:
            spreads.append(abs(mid))
        if aligned:
            edges[(a, b)] = Offset(mid, half)
            edges[(b, a)] = Offset(-mid, half)
        log.append(_describe(a, b, shared, agree, mid, hi - lo, aligned))
    return edges, log, spreads


def _reference(edges: Dict[Tuple[str, str], Offset], absolute: set) -> Optional[str]:
    degree = Counter(a for a, _ in edges if a in absolute)
    if not degree:
        return None
    return max(sorted(degree), key=lambda clock: degree[clock])


def _propagate(reference: Optional[str], edges: Dict[Tuple[str, str], Offset]) -> Dict[str, Offset]:
    if reference is None:
        return {}
    offsets = {reference: Offset(0.0, 0.0)}
    queue = deque([reference])
    while queue:
        known = queue.popleft()
        for (a, b), edge in edges.items():
            if a != known or b in offsets:
                continue
            combined = Offset(offsets[a].mid + edge.mid, offsets[a].half + edge.half)
            if combined.half * 2 <= MAX_ALIGN_WIDTH_S:
                offsets[b] = combined
                queue.append(b)
    return offsets


def build_clock_model(evidence: Sequence[Evidence]) -> ClockModel:
    anchors = _anchors(evidence)
    absolute = {clock for clock, rows in anchors.items() if all(r.absolute for r in rows.values())}
    edges, log, spreads = _edges(anchors, absolute)
    reference = _reference(edges, absolute)
    slack = min(MAX_SLACK_S, max([DEFAULT_SLACK_S] + spreads))
    return ClockModel(reference, _propagate(reference, edges), slack, tuple(log))


def _on_reference(model: ClockModel, ev: Evidence) -> Optional[Interval]:
    offset = model.offsets.get(ev.clock)
    if offset is None:
        return None
    lo, hi = interval(ev)
    return lo + offset.mid - offset.half, hi + offset.mid + offset.half


def absolute_interval(model: ClockModel, ev: Evidence) -> Optional[Interval]:
    """Wall-clock interval for a row: its own time if its clock is absolute,
    otherwise its time moved onto the reference clock (None if unaligned)."""
    if ev.t is None:
        return None
    if ev.absolute:
        return interval(ev)
    return _on_reference(model, ev)


def difference(model: ClockModel, later: Evidence, earlier: Evidence) -> Optional[Interval]:
    """Interval for t(later) - t(earlier), or None if the two rows are on
    clocks that cannot be compared."""
    if later.t is None or earlier.t is None:
        return None
    if later.clock == earlier.clock:
        a, b = interval(later), interval(earlier)
    else:
        a, b = _on_reference(model, later), _on_reference(model, earlier)
        if a is None or b is None:
            return None
    return a[0] - b[1], a[1] - b[0]
