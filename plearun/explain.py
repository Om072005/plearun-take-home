"""Human-readable trace of a run (written to stderr with --explain)."""
from __future__ import annotations

from collections import Counter
from typing import Sequence, TextIO

from .clocks import ClockModel
from .judge import Verdict
from .model import Evidence
from .timeparse import TimeContext


def write_explanation(out: TextIO, ctx: TimeContext, evidence: Sequence[Evidence],
                      clocks: ClockModel, verdicts: Sequence[Verdict]) -> None:
    out.write(f"incident date: {ctx.date}  default UTC offset: {ctx.default_tz / 3600:+.1f}h\n")
    for file, count in sorted(Counter(ev.file for ev in evidence).items()):
        out.write(f"  {file}: {count} evidence rows\n")
    out.write("clock pairs:\n")
    for line in clocks.log or ("(no shared events between clocks)",):
        out.write(f"  {line}\n")
    aligned = ", ".join(sorted(clocks.offsets)) or "none"
    out.write(f"  reference: {clocks.reference}; aligned: {aligned}; "
              f"slack for unaligned comparisons: {clocks.slack:.0f}s\n")
    out.write("claims:\n")
    for v in verdicts:
        cite = f" -> {v.evidence.file} row {v.evidence.row}" if v.evidence else ""
        out.write(f"  [{v.finding}] {v.claim.text!r}{cite}\n      {v.reason}\n")
