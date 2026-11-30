"""Last gate before output, and the exact output shape.

Rule 1 of the task: a match or conflict must cite a real row and its quote must
be an exact substring of that row's raw text, checked before the finding is
written. RowLookup re-reads the cited row straight from the file text (not from
the parser's own copy), so this is an independent check. A finding that fails
it is downgraded to not_settled.
"""
from __future__ import annotations

from typing import Dict, List, Optional

from .judge import CONFLICT, MATCH, NOT_SETTLED, Verdict
from .parsers.vtt_records import cue_blocks
from .textio import split_lines


class RowLookup:
    """Raw text of row N of a record file: physical line N for CSV / JSON,
    cue block N for WebVTT."""

    def __init__(self, texts: Dict[str, str]) -> None:
        self._texts = texts
        self._rows: Dict[str, Optional[List[str]]] = {}

    def _load(self, file: str) -> Optional[List[str]]:
        text = self._texts.get(file)
        if text is None:
            return None
        if text.lstrip("﻿").startswith("WEBVTT"):
            return [cue.raw for cue in cue_blocks(text)]
        return split_lines(text)

    def raw(self, file: str, row: int) -> Optional[str]:
        if file not in self._rows:
            self._rows[file] = self._load(file)  # memo: each file is split once
        rows = self._rows[file]
        if rows is None or not 1 <= row <= len(rows):
            return None
        return rows[row - 1]


def gate(verdict: Verdict, rows: RowLookup) -> Verdict:
    if verdict.finding not in (MATCH, CONFLICT):
        return verdict
    ev, quote = verdict.evidence, verdict.quote
    raw = rows.raw(ev.file, ev.row) if ev is not None else None
    if raw is not None and quote and quote.strip() and quote in raw:
        return verdict
    return verdict._replace(finding=NOT_SETTLED, evidence=None, quote=None,
                            reason="quote failed the exact-substring check, downgraded")


def to_json(verdict: Verdict) -> Dict[str, object]:
    item: Dict[str, object] = {"claim": verdict.claim.text, "finding": verdict.finding}
    if verdict.finding in (MATCH, CONFLICT) and verdict.evidence is not None:
        item["cite"] = {"file": verdict.evidence.file, "row": verdict.evidence.row}
        item["quote"] = verdict.quote
    return item
