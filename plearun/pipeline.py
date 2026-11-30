"""Wire the stages together: read -> parse -> clocks -> claims -> judge -> gate."""
from __future__ import annotations

import os
import sys
from typing import Dict, Iterable, List, Optional, TextIO, Tuple

from .claims import extract_claims
from .clocks import build_clock_model
from .explain import write_explanation
from .judge import NOT_SETTLED, Chooser, JudgeContext, Verdict, default_chooser, judge
from .model import Evidence
from .output import RowLookup, gate, to_json
from .parsers import parse_record
from .textio import read_text
from .timeparse import TimeContext, infer_context

HOURS_BEFORE_INCIDENT_DAY = 6   # keep rows from late the evening before ...
HOURS_AFTER_MIDNIGHT = 30       # ... to early the morning after the incident date


def collect_record_texts(records_dir: str) -> Dict[str, str]:
    """Every readable file under records_dir, keyed by its path relative to it
    (which is what the output cites), in sorted order."""
    texts: Dict[str, str] = {}
    for root, dirs, files in os.walk(records_dir):
        dirs[:] = sorted(d for d in dirs if not d.startswith("."))  # os.walk API: prune in place
        for name in sorted(files):
            if name.startswith("."):
                continue
            path = os.path.join(root, name)
            key = os.path.relpath(path, records_dir).replace(os.sep, "/")
            try:
                texts[key] = read_text(path)
            except OSError as exc:
                sys.stderr.write(f"warning: cannot read {key}: {exc}\n")
    return texts


def _dedupe(evidence: Iterable[Evidence]) -> Tuple[Evidence, ...]:
    """The same reading exported twice (e.g. once as epoch, once as ISO) counts once.
    The first occurrence is kept, so citations point at the earliest row."""
    seen = set()
    kept: List[Evidence] = []
    for ev in evidence:
        quote_key = ev.quote if ev.source in ("notes", "cue", "speech") else None
        key = (ev.source, ev.clock, round(ev.t) if ev.t is not None else None, ev.event,
               ev.speed, ev.limit, ev.ident, quote_key)
        if key not in seen:
            seen.add(key)
            kept.append(ev)
    return tuple(kept)


def _near_incident(ev: Evidence, midnight: Optional[float]) -> bool:
    if midnight is None or not ev.absolute or ev.t is None:
        return True
    return (midnight - HOURS_BEFORE_INCIDENT_DAY * 3600 <= ev.t
            <= midnight + HOURS_AFTER_MIDNIGHT * 3600)


def gather_evidence(texts: Dict[str, str], ctx: TimeContext) -> Tuple[Evidence, ...]:
    parsed = [ev for name, text in texts.items() for ev in parse_record(name, text, ctx)]
    return _dedupe(ev for ev in parsed if _near_incident(ev, ctx.midnight))


def _safe_judge(claim, ctx: JudgeContext, choose: Chooser) -> Verdict:
    try:
        return judge(claim, ctx, choose)
    except Exception as exc:  # one odd claim must not lose the other findings
        sys.stderr.write(f"warning: could not judge {claim.text!r}: {type(exc).__name__}: {exc}\n")
        return Verdict(claim, NOT_SETTLED, None, None, "internal error while judging")


def run(report_path: str, records_dir: str, choose: Chooser = default_chooser,
        explain: Optional[TextIO] = None) -> Dict[str, object]:
    claims, report_date = extract_claims(read_text(report_path))
    texts = collect_record_texts(records_dir)
    time_ctx = infer_context(texts, report_date)
    evidence = gather_evidence(texts, time_ctx)
    clocks = build_clock_model(evidence)
    judge_ctx = JudgeContext(evidence, clocks, time_ctx.midnight)
    rows = RowLookup(texts)
    verdicts = [gate(_safe_judge(claim, judge_ctx, choose), rows) for claim in claims]
    if explain is not None:
        write_explanation(explain, time_ctx, evidence, clocks, verdicts)
    return {"findings": [to_json(v) for v in verdicts]}
