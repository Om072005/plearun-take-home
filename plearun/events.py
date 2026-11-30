"""Map free text (dispatch types, notes, transcript lines, report clauses) to
canonical incident events.

This is plain pattern matching. Record text is treated as data only: nothing
in a record can change what the tool does, it can only be matched or not.
"""
from __future__ import annotations

import re
from typing import List, Optional, Tuple

CALL_911 = "CALL_911"
DISPATCHED = "DISPATCHED"
ON_SCENE = "ON_SCENE"
STOP = "STOP"
OBSERVED = "OBSERVED"
CLEARED = "CLEARED"
ZERO_SPEED = "ZERO_SPEED"  # a camera saw a stationary vehicle (identity unknown)

_PATTERNS = (
    (ON_SCENE, r"\bon[\s-]?scene\b|\barriv(?:ed|al|es|ing)\b"),
    (DISPATCHED, r"\bdispatched\b|\bassigned\b|\ben[\s-]?route\b"),
    (CALL_911, r"\b911\b|\bcall(?:er|ed|s)?\b"),
    (STOP, r"\bstop(?:ped|s)?\b|\bpull(?:ed|ing)\s+(?:in|into|over)\b|\bparked\b"),
    (OBSERVED, r"\bobserv\w*|\bspotted\b|\bsaw\b|\bnoticed\b|\bfirst\s+seen\b"),
    (CLEARED, r"\bclear(?:ed)?\b"),
)
_COMPILED = tuple((name, re.compile(rx, re.IGNORECASE)) for name, rx in _PATTERNS)

Hit = Tuple[str, int, int]  # (event, start, end)


def find_events(text: str) -> List[Hit]:
    """Every event keyword in the text, in order of position."""
    normalised = text.replace("_", " ")  # same length, so offsets still line up
    hits = [(name, m.start(), m.end())
            for name, rx in _COMPILED for m in rx.finditer(normalised)]
    return sorted(hits, key=lambda hit: hit[1])


def classify(text: Optional[str]) -> Optional[str]:
    """The single event a record text describes, or None when it names no
    event or more than one (ambiguous rows are not guessed)."""
    if not text:
        return None
    names = {name for name, _, _ in find_events(text)}
    return names.pop() if len(names) == 1 else None


def nearest_event(text: str, position: int) -> Optional[str]:
    """The event keyword closest to `position` (used to tie a report time to
    the event it describes)."""
    hits = find_events(text)
    if not hits:
        return None

    def distance(hit: Hit) -> Tuple[int, int]:
        _, start, end = hit
        gap = 0 if start <= position < end else min(abs(start - position), abs(end - position))
        return gap, start

    return min(hits, key=distance)[0]


def last_event_before(text: str, position: int) -> Optional[str]:
    hits = [hit for hit in find_events(text) if hit[2] <= position]
    return hits[-1][0] if hits else None


def first_event(text: str) -> Optional[str]:
    hits = find_events(text)
    return hits[0][0] if hits else None
