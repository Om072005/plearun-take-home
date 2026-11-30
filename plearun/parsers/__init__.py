"""Record parsers. Each turns one file's text into Evidence rows.

The parser is chosen from the file's content first and its extension second,
so a renamed file is still read correctly.
"""
from __future__ import annotations

import sys
from typing import List

from ..model import Evidence
from ..timeparse import TimeContext
from .csv_records import parse_csv
from .json_records import parse_json
from .vtt_records import parse_vtt

_JSON_EXTENSIONS = (".json", ".jsonl", ".ndjson")


def parse_record(name: str, text: str, ctx: TimeContext) -> List[Evidence]:
    """Parse one record file. A file that cannot be read yields no evidence
    and a warning on stderr; it never stops the run."""
    head = text.lstrip("﻿ \t\r\n")[:16]
    if head.startswith("WEBVTT"):
        parser = parse_vtt
    elif name.lower().endswith(_JSON_EXTENSIONS) or (head and head[0] in "{["):
        parser = parse_json
    else:
        parser = parse_csv
    try:
        return parser(name, text, ctx)
    except Exception as exc:  # robustness boundary: one bad file must not end the run
        sys.stderr.write(f"warning: skipped {name}: {type(exc).__name__}: {exc}\n")
        return []
