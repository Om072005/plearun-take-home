"""WebVTT body-camera transcripts.

Cue times are offsets from the start of the recording, not wall-clock times,
so cue evidence is marked `absolute=False` and only becomes usable for timing
if the clock model can align the transcript to another source.

A cue is cited by its number: its 1-based position among the cues in the file
(NOTE, STYLE and REGION blocks are not cues). The "raw text" of a cue is its
whole block: optional identifier line, timing line and payload lines.
"""
from __future__ import annotations

import re
from typing import List, NamedTuple, Optional, Tuple

from .. import events
from ..model import DIRECT, Evidence
from ..patterns import LIMIT, SHORTHAND, SPEED, TIME, find_quantities
from ..textio import split_lines
from ..timeparse import MINUTE, TimeContext

_TIMESTAMP = r"((?:\d+:)?\d{1,2}:\d{2}[.,]\d{1,3})"
_TIMING = re.compile(r"^\s*" + _TIMESTAMP + r"\s+-->\s+" + _TIMESTAMP + r"(?:\s.*)?$")
_TAGS = re.compile(r"\s*(?:\[[^\]]*\]\s*)*")             # "[SYNTHETIC] " etc.
_VOICE = re.compile(r"<v(?:\.[^\s>]*)?\s+([^>]+)>\s*")   # "<v Officer Lee>"
_LABEL = re.compile(r"([A-Z][A-Za-z0-9 .'\-]{0,40}?):\s+")  # "Officer Lee: "
_NON_CUE_BLOCK = re.compile(r"^(?:NOTE|STYLE|REGION)(?:\s|$)")  # not a cue id like "NOTE-1"


class Cue(NamedTuple):
    number: int
    start: float
    end: float
    raw: str
    payload: Tuple[str, ...]


def _media_seconds(stamp: str) -> float:
    parts = stamp.replace(",", ".").split(":")
    seconds = 0.0
    for part in parts:
        seconds = seconds * 60 + float(part)
    return seconds


def _blocks(lines: List[str]) -> List[List[str]]:
    """Group consecutive non-blank lines (lists are built locally, linear time)."""
    blocks: List[List[str]] = []
    current: List[str] = []
    for line in lines:
        if line.strip():
            current.append(line)
        elif current:
            blocks.append(current)
            current = []
    if current:
        blocks.append(current)
    return blocks


def _cue(block: List[str], number: int) -> Optional[Cue]:
    if _NON_CUE_BLOCK.match(block[0]):
        return None
    timing_at = next((i for i in range(min(2, len(block))) if "-->" in block[i]), None)
    if timing_at is None:
        return None
    m = _TIMING.match(block[timing_at])
    if not m:
        return None
    start, end = _media_seconds(m.group(1)), _media_seconds(m.group(2))
    return Cue(number, start, max(start, end), "\n".join(block), tuple(block[timing_at + 1:]))


def cue_blocks(text: str) -> List[Cue]:
    """All cues in file order. Returns [] if the text is not WebVTT."""
    lines = split_lines(text)
    if not lines or not lines[0].lstrip("﻿").startswith("WEBVTT"):
        return []
    cues: List[Cue] = []
    for block in _blocks(lines)[1:]:  # the first block is the WEBVTT header
        cue = _cue(block, len(cues) + 1)
        if cue is not None:
            cues.append(cue)
    return cues


def split_speaker(line: str) -> Tuple[Optional[str], str]:
    """'[SYNTHETIC] Officer Lee: 58 in a 45.' -> ('Officer Lee', '58 in a 45.')"""
    position = _TAGS.match(line).end()
    voice = _VOICE.match(line, position)
    if voice:
        content = line[voice.end():]
        return voice.group(1).strip(), content[:-4] if content.endswith("</v>") else content
    label = _LABEL.match(line, position)
    if label:
        return label.group(1).strip(), line[label.end():]
    return None, line[position:]


def _line_evidence(file: str, cue: Cue, line: str, ctx: TimeContext) -> List[Evidence]:
    speaker, content = split_speaker(line)
    if not content.strip():
        return []
    event = events.classify(content)
    common = dict(file=file, row=cue.number, speaker=speaker, strength=DIRECT)
    relative = dict(clock="transcript:" + file, t=cue.start, res=cue.end - cue.start,
                    absolute=False, source="cue")
    found = []
    if event:
        found.append(Evidence(quote=content.strip(), event=event, **relative, **common))
    for q in find_quantities(content):
        quote = content[q.start:q.end]
        if q.kind == SHORTHAND:
            found.append(Evidence(quote=quote, speed=int(q.value), limit=int(q.extra or 0),
                                  **relative, **common))
        elif q.kind in (SPEED, LIMIT):
            key = "speed" if q.kind == SPEED else "limit"
            found.append(Evidence(quote=quote, **{key: int(q.value)}, **relative, **common))
        elif q.kind == TIME and ctx.midnight is not None:  # a time said out loud
            found.append(Evidence(quote=content.strip(), source="speech", clock="speech:" + file,
                                  t=ctx.midnight + q.value, res=MINUTE, event=event, **common))
    return found


def parse_vtt(file: str, text: str, ctx: TimeContext) -> List[Evidence]:
    found: List[Evidence] = []
    for cue in cue_blocks(text):
        for line in cue.payload:
            found.extend(_line_evidence(file, cue, line, ctx))
    return found
