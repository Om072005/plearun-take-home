"""Turn the many timestamp spellings found in records into epoch seconds.

Supported: epoch seconds / ms / us / ns (as numbers or digit strings), ISO 8601
with or without an offset (T or space separator, optional fraction, Z), US style
MM/DD/YYYY HH:MM[:SS] [AM|PM], and bare clock times HH:MM[:SS] [AM|PM].

A timestamp without an offset is read in the file's own UTC offset, inferred
from the ISO stamps that do carry one (epoch values are UTC by definition, so
they never need it). Bare clock times are placed on the incident date.
"""
from __future__ import annotations

import calendar
import re
import time
from collections import Counter
from datetime import datetime
from typing import Dict, NamedTuple, Optional, Union

MINUTE = 60.0
_EPOCH_MIN, _EPOCH_MAX = 631152000.0, 4102444800.0  # 1990-01-01 .. 2100-01-01

_EPOCH = re.compile(r"^\d{9,19}(?:\.\d+)?$")
_ISO = re.compile(
    r"^(\d{4})-(\d{1,2})-(\d{1,2})[T ]+(\d{1,2}):(\d{2})(?::(\d{2})(?:[.,]\d+)?)?"
    r"\s*(Z|UTC|[+-]\d{2}:?\d{2})?$", re.IGNORECASE)
_US = re.compile(
    r"^(\d{1,2})/(\d{1,2})/(\d{4})[T ]+(\d{1,2}):(\d{2})(?::(\d{2}))?"
    r"\s*(?:([ap])\.?\s?m\.?)?$", re.IGNORECASE)
_CLOCK = re.compile(
    r"^~?\s*(\d{1,2}):(\d{2})(?::(\d{2}))?\s*(?:([ap])\.?\s?m\.?)?$", re.IGNORECASE)
_OFFSET_SCAN = re.compile(
    r"(\d{4}-\d{2}-\d{2})[T ]\d{1,2}:\d{2}(?::\d{2}(?:[.,]\d+)?)?(Z|[+-]\d{2}:?\d{2})(?![\d:])")
_DATE_SCAN = re.compile(r"(?<!\d)(\d{4})-(\d{2})-(\d{2})[T ]\d{1,2}:\d{2}")
_DATE = re.compile(r"^(\d{4})-(\d{2})-(\d{2})$")


class Stamp(NamedTuple):
    epoch: float
    res: float  # 0 = exact to the second, MINUTE = only the minute is known


class TimeContext(NamedTuple):
    default_tz: int             # seconds east of UTC, used when a file has none
    file_tz: Dict[str, int]     # per-file offset inferred from its own ISO stamps
    date: Optional[str]         # incident date YYYY-MM-DD (local)
    midnight: Optional[float]   # epoch of local midnight on `date`

    def tz_for(self, file: str) -> int:
        return self.file_tz.get(file, self.default_tz)


def parse_offset(text: str) -> int:
    """'-05:00' -> -18000 seconds; 'Z' -> 0."""
    if text.upper() in ("Z", "UTC"):
        return 0
    sign = -1 if text[0] == "-" else 1
    digits = text[1:].replace(":", "")
    return sign * (int(digits[:2]) * 3600 + int(digits[2:4]) * 60)


def epoch_from_number(value: float) -> Optional[float]:
    """Accept epoch seconds, milliseconds, microseconds or nanoseconds."""
    for scale in (1.0, 1e3, 1e6, 1e9):
        seconds = value / scale
        if _EPOCH_MIN <= seconds <= _EPOCH_MAX:
            return seconds
    return None


def _hour24(hour: int, ampm: Optional[str]) -> int:
    if not ampm:
        return hour
    hour %= 12
    return hour + 12 if ampm.lower() == "p" else hour


def civil_to_epoch(y: int, mo: int, d: int, h: int, mi: int, s: int, offset: int) -> Optional[float]:
    try:
        datetime(y, mo, d, h, mi, s)  # validates the calendar fields
    except ValueError:
        return None
    return float(calendar.timegm((y, mo, d, h, mi, s, 0, 0, 0)) - offset)


def _stamp(epoch: Optional[float], has_seconds: bool) -> Optional[Stamp]:
    if epoch is None:
        return None
    return Stamp(epoch, 0.0 if has_seconds else MINUTE)


def _parse_iso(text: str, tz: int) -> Optional[Stamp]:
    m = _ISO.match(text)
    if not m:
        return None
    y, mo, d, h, mi = (int(g) for g in m.group(1, 2, 3, 4, 5))
    offset = parse_offset(m.group(7)) if m.group(7) else tz
    epoch = civil_to_epoch(y, mo, d, h, mi, int(m.group(6) or 0), offset)
    return _stamp(epoch, m.group(6) is not None)


def _parse_us(text: str, tz: int) -> Optional[Stamp]:
    m = _US.match(text)
    if not m:
        return None
    mo, d, y, h, mi = (int(g) for g in m.group(1, 2, 3, 4, 5))
    epoch = civil_to_epoch(y, mo, d, _hour24(h, m.group(7)), mi, int(m.group(6) or 0), tz)
    return _stamp(epoch, m.group(6) is not None)


def clock_seconds(hour: int, minute: int, second: int, ampm: Optional[str]) -> Optional[int]:
    """Seconds after midnight for a wall-clock time, or None if invalid."""
    hour = _hour24(hour, ampm)
    if hour > 23 or minute > 59 or second > 59:
        return None
    return hour * 3600 + minute * 60 + second


def _parse_clock(text: str, midnight: Optional[float]) -> Optional[Stamp]:
    m = _CLOCK.match(text)
    if not m or midnight is None:
        return None
    seconds = clock_seconds(int(m.group(1)), int(m.group(2)), int(m.group(3) or 0), m.group(4))
    if seconds is None:
        return None
    return _stamp(midnight + seconds, m.group(3) is not None)


def parse_timestamp(value: Union[str, int, float, None], tz: int,
                    midnight: Optional[float]) -> Optional[Stamp]:
    """Parse any supported timestamp. Returns None rather than guessing."""
    if value is None or isinstance(value, bool):
        return None
    if isinstance(value, (int, float)):
        return _stamp(epoch_from_number(float(value)), True)
    text = str(value).strip()
    if _EPOCH.match(text):
        return _stamp(epoch_from_number(float(text)), True)
    return _parse_iso(text, tz) or _parse_us(text, tz) or _parse_clock(text, midnight)


def midnight_epoch(date: Optional[str], tz: int) -> Optional[float]:
    m = _DATE.match(date or "")
    if not m:
        return None
    return civil_to_epoch(int(m.group(1)), int(m.group(2)), int(m.group(3)), 0, 0, 0, tz)


def infer_context(texts: Dict[str, str], report_date: Optional[str]) -> TimeContext:
    """Infer each file's UTC offset and the incident date from explicit ISO
    stamps. Ties are broken by first appearance (files are read in sorted order)."""
    all_offsets: Counter = Counter()
    dates: Counter = Counter()
    file_tz: Dict[str, int] = {}
    for name, text in texts.items():
        offsets = Counter(parse_offset(m.group(2)) for m in _OFFSET_SCAN.finditer(text))
        if offsets:
            file_tz[name] = offsets.most_common(1)[0][0]
        all_offsets.update(offsets)
        dates.update("-".join(m.group(1, 2, 3)) for m in _DATE_SCAN.finditer(text))
    default_tz = all_offsets.most_common(1)[0][0] if all_offsets else 0
    date = report_date or (dates.most_common(1)[0][0] if dates else None)
    return TimeContext(default_tz, file_tz, date, midnight_epoch(date, default_tz))


def format_local(epoch: float, tz: int) -> str:
    return time.strftime("%Y-%m-%d %H:%M:%S", time.gmtime(epoch + tz))
