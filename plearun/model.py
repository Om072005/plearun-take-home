"""Shared, immutable data types passed between the pipeline stages."""
from __future__ import annotations

from typing import NamedTuple, Optional

# How strongly a row is tied to the incident under review.
DIRECT = "direct"                  # CAD log entry, officer note, officer speech
CIRCUMSTANTIAL = "circumstantial"  # camera reading: *a* vehicle, not provably ours

# Where a piece of evidence came from. Also the tie-break order when several
# rows support the same finding (most authoritative first).
SOURCE_PRIORITY = {"dispatch": 0, "notes": 1, "cue": 2, "speech": 3, "camera": 4}


class Evidence(NamedTuple):
    """One fact read from one row of one record file."""

    file: str                    # record file name, as cited in the output
    row: int                     # physical line (CSV/JSON) or cue number (VTT)
    quote: str                   # exact text from that row supporting the fact
    source: str                  # dispatch | notes | cue | speech | camera
    clock: str                   # which device clock produced `t`
    t: Optional[float] = None    # epoch seconds, or media seconds if not absolute
    res: float = 0.0             # true time lies in [t - res/2, t + res]
    absolute: bool = True        # False for WebVTT cue offsets
    event: Optional[str] = None  # canonical event name, see events.py
    speed: Optional[int] = None
    limit: Optional[int] = None
    speaker: Optional[str] = None
    ident: Optional[str] = None  # record id (dispatch event id, note id)
    unit: Optional[str] = None   # responding unit or camera device
    strength: str = DIRECT
