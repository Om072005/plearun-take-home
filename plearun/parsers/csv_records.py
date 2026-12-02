"""CSV records: the traffic-camera export and the officer / dispatch notes.

Columns are found by header name, not position, so reordered or extra columns
still work. Marker lines (#...), blank lines, repeated header lines and rows
that do not parse are skipped. Every row keeps its physical line number,
which is what the output cites.
"""
from __future__ import annotations

import csv
import re
from typing import Dict, Iterator, List, Optional, Sequence, Tuple

from .. import events
from ..model import CIRCUMSTANTIAL, DIRECT, Evidence
from ..patterns import TIME, find_quantities, stated_values
from ..textio import split_lines
from ..timeparse import Stamp, TimeContext, parse_timestamp

csv.field_size_limit(2 ** 31 - 1)  # default 128 KB would silently drop a long note

_ROLES = {
    "time": ("timestamp", "time", "ts", "datetime", "date_time", "logged", "logged_at"),
    "device": ("device", "device_id", "camera", "camera_id", "cam"),
    "speed": ("speed_mph", "speed", "mph", "measured_mph"),
    "limit": ("zone_mph", "limit_mph", "speed_limit", "posted_mph", "zone", "limit"),
    "text": ("note", "notes", "text", "description", "remarks", "comment"),
    "author": ("author", "officer", "by", "written_by", "source"),
    "ident": ("id", "note_id", "row_id", "event_id"),
}
_MAX_RECORD_LINES = 50  # a quoted field may span lines, but not forever
_SMALL_INT = re.compile(r"^\s*(\d{1,3})(?:\.\d+)?\s*(?:mph)?\s*$", re.IGNORECASE)
_MAX_SPEED = 250

Columns = Dict[str, int]


def _normalise(name: str) -> str:
    return re.sub(r"[^a-z0-9]+", "_", name.strip().lower()).strip("_")


def _map_columns(header: Sequence[str]) -> Columns:
    names = [_normalise(h) for h in header]
    mapping: Columns = {}
    for role, aliases in _ROLES.items():
        found = next((names.index(a) for a in aliases if a in names), None)
        if found is not None:
            mapping[role] = found
    return mapping


def _cells(buffer: str) -> Optional[List[str]]:
    try:
        return next(csv.reader([buffer]), None)
    except csv.Error:
        return None


def _records(lines: List[str], first: int) -> Iterator[Tuple[int, str, Optional[List[str]]]]:
    """Yield (1-based line number, raw first line, cells) for each record.
    Lines are parsed one record at a time, so one broken row cannot corrupt
    the rows after it."""
    index = first
    while index < len(lines):
        start, buffer = index, lines[index]
        while buffer.count('"') % 2 and index + 1 < len(lines) and index - start < _MAX_RECORD_LINES:
            index += 1
            buffer = buffer + "\n" + lines[index]
        if buffer.count('"') % 2:  # a stray quote never closed: take the line alone
            index, buffer = start, lines[start]
        yield start + 1, lines[start], _cells(buffer)
        index += 1


def _find_header(lines: List[str]) -> Optional[int]:
    return next((i for i, line in enumerate(lines)
                 if line.strip() and not line.lstrip("﻿ ").startswith("#")), None)


def _cell(cells: Sequence[str], columns: Columns, role: str) -> Optional[str]:
    index = columns.get(role)
    if index is None or index >= len(cells):
        return None
    value = cells[index].strip()
    return value or None


def _as_speed(value: Optional[str]) -> Optional[int]:
    m = _SMALL_INT.match(value or "")
    if not m or int(m.group(1)) > _MAX_SPEED:
        return None
    return int(m.group(1))


def _camera_row(file: str, line_no: int, raw: str, cells: List[str],
                columns: Columns, ctx: TimeContext) -> Optional[Evidence]:
    stamp = parse_timestamp(_cell(cells, columns, "time"), ctx.tz_for(file), ctx.midnight)
    speed_text = _cell(cells, columns, "speed")
    speed = _as_speed(speed_text)
    limit = _as_speed(_cell(cells, columns, "limit"))
    if stamp is None or (speed_text is not None and speed is None):  # malformed row
        return None
    if speed is None and limit is None:
        return None
    device = _cell(cells, columns, "device") or file
    return Evidence(
        file=file, row=line_no, quote=raw.strip(), source="camera",
        clock="camera:" + device, t=stamp.epoch, res=stamp.res,
        event=events.ZERO_SPEED if speed == 0 else None, speed=speed, limit=limit,
        unit=device, strength=CIRCUMSTANTIAL)


def _note_time(cells: List[str], columns: Columns, text: str, file: str,
               ctx: TimeContext) -> Optional[Stamp]:
    stamp = parse_timestamp(_cell(cells, columns, "time"), ctx.tz_for(file), ctx.midnight)
    if stamp is not None or ctx.midnight is None:
        return stamp
    spoken = [q for q in find_quantities(text) if q.kind == TIME]  # time only in the text
    return parse_timestamp(text[spoken[0].start:spoken[0].end], 0, ctx.midnight) if spoken else None


def _note_rows(file: str, line_no: int, raw: str, cells: List[str],
               columns: Columns, ctx: TimeContext) -> List[Evidence]:
    """One evidence row for the event a note describes, plus one per speed or
    limit it states (so "driver said 40, radar had 58" yields two statements)."""
    text = _cell(cells, columns, "text") or ""
    stamp = _note_time(cells, columns, text, file, ctx)
    if stamp is None:
        return []
    base = Evidence(
        file=file, row=line_no, quote=text if text and text in raw else raw.strip(),
        source="notes", clock="notes:" + file, t=stamp.epoch, res=stamp.res,
        event=events.classify(text), speaker=_cell(cells, columns, "author"),
        ident=_cell(cells, columns, "ident"), strength=DIRECT)
    found = [base] if base.event else []
    for said in stated_values(text):
        quote = text[said.start:said.end]
        found.append(base._replace(event=None, speed=said.speed, limit=said.limit,
                                   quote=quote if quote in raw else base.quote))
    return found


def _camera_rows(file: str, line_no: int, raw: str, cells: List[str],
                 columns: Columns, ctx: TimeContext) -> List[Evidence]:
    row = _camera_row(file, line_no, raw, cells, columns, ctx)
    return [row] if row is not None else []


def _is_data(cells: Optional[List[str]], raw: str, header: List[str]) -> bool:
    if not cells or not any(c.strip() for c in cells):
        return False
    if raw.lstrip("﻿ ").startswith("#"):
        return False
    if not cells[0].strip()[:1].isalpha():  # fast path: data rows start with a time or id
        return True
    return [_normalise(c) for c in cells] != header  # a repeated header line


def parse_csv(file: str, text: str, ctx: TimeContext) -> List[Evidence]:
    lines = split_lines(text)
    header_index = _find_header(lines)
    if header_index is None:
        return []
    header = _cells(lines[header_index].lstrip("﻿")) or []
    columns = _map_columns(header)
    if "time" not in columns:
        return []
    build = _camera_rows if "speed" in columns else _note_rows if "text" in columns else None
    if build is None:
        return []
    header_norm = [_normalise(h) for h in header]
    found: List[Evidence] = []
    for line_no, raw, cells in _records(lines, header_index + 1):
        if _is_data(cells, raw, header_norm):
            found.extend(build(file, line_no, raw, cells, columns, ctx))
    return found
