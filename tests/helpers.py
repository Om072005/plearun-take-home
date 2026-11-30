"""Shared test helpers: paths, temporary record folders, Evidence builders."""
from __future__ import annotations

import os
import shutil
import sys
import tempfile
import unittest
from typing import Dict, List, Union

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from plearun.model import Evidence  # noqa: E402

SAMPLE = os.path.join(ROOT, "tests", "fixtures", "sample")
SAMPLE_REPORT = os.path.join(SAMPLE, "reports", "report_fictional_02.txt")
SAMPLE_RECORDS = os.path.join(SAMPLE, "records")
HEADER = "SYNTHETIC - FICTIONAL CASE. Incident 2026-03-02, Route 21 corridor.\n"

# The expected output for the provided sample (see README for the reasoning).
SAMPLE_EXPECTED = [
    {"claim": "Officer Lee first observed the blue sedan at about 21:14 near mile marker 4",
     "finding": "not_settled"},
    {"claim": "travelling 58 mph", "finding": "match",
     "cite": {"file": "bodycam_transcript.vtt", "row": 1}, "quote": "58 in a 45"},
    {"claim": "in a posted 45 zone", "finding": "match",
     "cite": {"file": "bodycam_transcript.vtt", "row": 1}, "quote": "58 in a 45"},
    {"claim": "The driver pulled into the Harbor Gas lot and stopped around 21:16",
     "finding": "match", "cite": {"file": "notes_cp1252.csv", "row": 4},
     "quote": "Stopped at lot ~21:16"},
    {"claim": "A 911 call reporting the incident was logged at 21:11", "finding": "not_settled"},
    {"claim": "Dispatch records show a unit on scene roughly 2 minutes after the stop",
     "finding": "not_settled"},
    {"claim": "Officer Lee states the vehicle was the only car in the lane",
     "finding": "not_checkable"},
]

Content = Union[str, bytes]


def write_files(folder: str, files: Dict[str, Content]) -> None:
    os.makedirs(folder, exist_ok=True)
    for name, content in files.items():
        data = content if isinstance(content, bytes) else content.encode("utf-8")
        with open(os.path.join(folder, name), "wb") as handle:
            handle.write(data)


def ev(**fields) -> Evidence:
    """Evidence with test defaults; pass only what the test cares about."""
    base = dict(file="f.csv", row=1, quote="q", source="dispatch", clock="dispatch:f")
    base.update(fields)
    return Evidence(**base)


class TempDirCase(unittest.TestCase):
    """A test case with a scratch folder and a one-call pipeline runner."""

    def setUp(self) -> None:
        self.dir = tempfile.mkdtemp(prefix="plearun-test-")
        self.addCleanup(shutil.rmtree, self.dir, True)

    def run_case(self, report_body: str, records: Dict[str, Content],
                 header: str = HEADER) -> List[dict]:
        from plearun.pipeline import run  # imported lazily: only end-to-end tests need it
        records_dir = os.path.join(self.dir, "records")
        write_files(records_dir, records)
        report_path = os.path.join(self.dir, "report.txt")
        write_files(self.dir, {"report.txt": header + report_body})
        return run(report_path, records_dir)["findings"]

    def sample_records(self) -> Dict[str, bytes]:
        records = {}
        for name in sorted(os.listdir(SAMPLE_RECORDS)):
            with open(os.path.join(SAMPLE_RECORDS, name), "rb") as handle:
                records[name] = handle.read()
        return records

    def finding(self, findings: List[dict], claim_part: str) -> dict:
        matches = [f for f in findings if claim_part in f["claim"]]
        self.assertEqual(len(matches), 1, f"expected one claim containing {claim_part!r}: {findings}")
        return matches[0]


# A dispatch export that also fixes the UTC offset (-05:00) for a test case.
def dispatch_json(*events: str) -> str:
    return '{"export": {"events": [\n' + ",\n".join(events) + "\n]}}\n"


def dispatch_event(ident: str, kind: str, logged: str, unit: str = "L-12") -> str:
    return (f'  {{"id": "{ident}", "type": "{kind}", '
            f'"logged": "{logged}", "unit": "{unit}"}}')
