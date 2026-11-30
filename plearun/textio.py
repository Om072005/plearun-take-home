"""Read record files whatever their encoding, and split them into physical lines.

Physical lines are what the tool cites as "row" for CSV and JSON files, so the
splitting rule is deliberately simple: CRLF, CR or LF and nothing else.
(str.splitlines() would also split on form feeds and U+2028, which a hostile
record could use to shift row numbers.)
"""
from __future__ import annotations

import codecs
import re
from bisect import bisect_right
from typing import List, Tuple

_LINE_BREAK = re.compile(r"\r\n|\r|\n")
_C1_ERRORS = "plearun-c1-passthrough"


def _c1_passthrough(error: UnicodeError) -> Tuple[str, int]:
    """cp1252 leaves bytes 0x81, 0x8D, 0x8F, 0x90 and 0x9D undefined and Python's
    strict codec raises on them. Map each to the C1 control character with the
    same number (what browsers do) so one odd byte cannot sink a whole file."""
    if not isinstance(error, UnicodeDecodeError):
        raise error
    return chr(error.object[error.start]), error.start + 1


codecs.register_error(_C1_ERRORS, _c1_passthrough)


def decode_bytes(data: bytes) -> Tuple[str, str]:
    """Return (text, encoding used). Never raises on bad bytes."""
    if data.startswith(codecs.BOM_UTF8):
        body = data[len(codecs.BOM_UTF8):]
        return body.decode("utf-8", errors="replace"), "utf-8-sig"
    if data.startswith((codecs.BOM_UTF16_LE, codecs.BOM_UTF16_BE)):
        return data.decode("utf-16", errors="replace"), "utf-16"
    try:
        return data.decode("utf-8"), "utf-8"
    except UnicodeDecodeError:
        return data.decode("cp1252", errors=_C1_ERRORS), "cp1252"


def read_text(path: str) -> str:
    with open(path, "rb") as handle:
        return decode_bytes(handle.read())[0]


def split_lines(text: str) -> List[str]:
    """Physical lines without their line breaks. A final newline does not
    create an extra empty line."""
    lines = _LINE_BREAK.split(text)
    if len(lines) > 1 and lines[-1] == "":
        return lines[:-1]
    return lines


class LineIndex:
    """Maps a character offset in a text to its 1-based physical line number,
    using exactly the same line-break rule as split_lines()."""

    def __init__(self, text: str) -> None:
        self._starts = [0] + [m.end() for m in _LINE_BREAK.finditer(text)]

    def line_of(self, offset: int) -> int:
        return bisect_right(self._starts, offset)
