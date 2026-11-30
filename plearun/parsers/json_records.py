"""Nested JSON exports such as the CAD dispatch log.

The standard json module does not say where a value sits in the file, but the
tool has to cite a row and quote raw text. So a small parser walks the text and
records the character span of every value (using json's own decoder for each
string and number). Spans become physical line numbers for the citation.

Any object holding a recognisable time field is treated as an event, wherever
it is nested, so a different nesting layout still works. Concatenated or
line-delimited JSON (several top-level values) is accepted too.
"""
from __future__ import annotations

import json
import re
from typing import Any, Dict, Iterator, List, NamedTuple, Optional, Tuple

from .. import events
from ..model import DIRECT, Evidence
from ..textio import LineIndex
from ..timeparse import TimeContext, parse_timestamp

_WS = re.compile(r"[ \t\r\n]*")
_TIME_KEYS = ("logged", "logged_at", "timestamp", "time", "ts", "datetime", "date_time",
              "at", "occurred", "occurred_at", "created", "created_at", "event_time")
_TYPE_KEYS = ("type", "event", "event_type", "kind", "code", "status", "action", "description")


class _Node(NamedTuple):
    value: Any      # str/number/bool/None, Dict[str, _Node] or List[_Node]
    start: int      # offset of the value's first character
    end: int        # offset just past the value
    key_start: int  # offset of the owning key's opening quote, or -1


class _SpanParser:
    def __init__(self, text: str) -> None:
        self._text = text
        self._decoder = json.JSONDecoder()

    def parse_all(self) -> List[_Node]:
        nodes, index = [], self._skip(0)
        while index < len(self._text):
            node, index = self._value(index, -1)
            nodes.append(node)
            index = self._skip(index)
        return nodes

    def _skip(self, index: int) -> int:
        return _WS.match(self._text, index).end()

    def _expect(self, index: int, char: str) -> int:
        index = self._skip(index)
        if self._text[index:index + 1] != char:
            raise ValueError(f"expected {char!r} at offset {index}")
        return index + 1

    def _value(self, index: int, key_start: int) -> Tuple[_Node, int]:
        index = self._skip(index)
        char = self._text[index:index + 1]
        if char == "{":
            return self._object(index, key_start)
        if char == "[":
            return self._array(index, key_start)
        value, end = self._decoder.raw_decode(self._text, index)
        return _Node(value, index, end, key_start), end

    def _object(self, start: int, key_start: int) -> Tuple[_Node, int]:
        items: Dict[str, _Node] = {}
        index = self._skip(start + 1)
        if self._text[index:index + 1] == "}":
            return _Node(items, start, index + 1, key_start), index + 1
        while True:
            member = self._skip(index)
            key, index = self._decoder.raw_decode(self._text, member)
            if not isinstance(key, str):
                raise ValueError(f"object key must be a string at offset {member}")
            node, index = self._value(self._expect(index, ":"), member)
            items[key] = node
            index = self._skip(index)
            char, index = self._text[index:index + 1], index + 1
            if char == "}":
                return _Node(items, start, index, key_start), index
            if char != ",":
                raise ValueError(f"expected ',' or '}}' at offset {index - 1}")

    def _array(self, start: int, key_start: int) -> Tuple[_Node, int]:
        items: List[_Node] = []
        index = self._skip(start + 1)
        if self._text[index:index + 1] == "]":
            return _Node(items, start, index + 1, key_start), index + 1
        while True:
            node, index = self._value(index, -1)
            items.append(node)
            index = self._skip(index)
            char, index = self._text[index:index + 1], index + 1
            if char == "]":
                return _Node(items, start, index, key_start), index
            if char != ",":
                raise ValueError(f"expected ',' or ']' at offset {index - 1}")


def _objects(nodes: List[_Node]) -> Iterator[Dict[str, _Node]]:
    """Every JSON object in document order (iterative, so depth is not a risk here)."""
    stack = list(reversed(nodes))
    while stack:
        node = stack.pop()
        if isinstance(node.value, dict):
            yield node.value
            stack.extend(reversed(list(node.value.values())))
        elif isinstance(node.value, list):
            stack.extend(reversed(node.value))


def _scalar(fields: Dict[str, _Node], key: str) -> Optional[str]:
    node = fields.get(key)
    if node is None or isinstance(node.value, (dict, list)) or node.value is None:
        return None
    return str(node.value)


def _quote(text: str, node: _Node) -> str:
    """'"logged": "..."' when key and value share a line, else the raw value."""
    if node.key_start >= 0:
        span = text[node.key_start:node.end]
        if "\n" not in span and "\r" not in span:
            return span
    return text[node.start:node.end]


def _event(file: str, obj: Dict[str, _Node], text: str, lines: LineIndex,
           ctx: TimeContext) -> Optional[Evidence]:
    fields = {key.lower(): node for key, node in obj.items()}
    time_key = next((k for k in _TIME_KEYS
                     if k in fields and not isinstance(fields[k].value, (dict, list))), None)
    if time_key is None:
        return None
    node = fields[time_key]
    stamp = parse_timestamp(node.value, ctx.tz_for(file), ctx.midnight)
    if stamp is None:
        return None
    kind = next((_scalar(fields, k) for k in _TYPE_KEYS if _scalar(fields, k)), None)
    return Evidence(
        file=file, row=lines.line_of(node.start), quote=_quote(text, node),
        source="dispatch", clock="dispatch:" + file, t=stamp.epoch, res=stamp.res,
        event=events.classify(kind), ident=_scalar(fields, "id"),
        unit=_scalar(fields, "unit"), strength=DIRECT)


def parse_json(file: str, text: str, ctx: TimeContext) -> List[Evidence]:
    nodes = _SpanParser(text).parse_all()
    lines = LineIndex(text)
    found = []
    for obj in _objects(nodes):
        evidence = _event(file, obj, text, lines, ctx)
        if evidence is not None:
            found.append(evidence)
    return found
