"""Check the factual claims in an incident report against machine records.

Usage:
    python3 plearun_cli.py REPORT RECORDS_DIR [--explain] [--llm] > findings.json

Works offline with the Python standard library only. --explain prints the
clock estimates and the reason for every finding to stderr. --llm lets the
provider in mock_llm.py choose which supporting row to cite (never the verdict).
"""
from __future__ import annotations

import argparse
import json
import os
import sys
from typing import List, Optional

from plearun.judge import default_chooser
from plearun.llm_select import load_provider, make_chooser
from plearun.pipeline import run


def _parse_args(argv: Optional[List[str]]) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Check incident-report claims against records.")
    parser.add_argument("report", help="incident report text file")
    parser.add_argument("records_dir", help="directory of record files")
    parser.add_argument("--explain", action="store_true",
                        help="print clock estimates and per-claim reasoning to stderr")
    parser.add_argument("--llm", action="store_true",
                        help="let the provider in mock_llm.py pick among supporting rows")
    return parser.parse_args(argv)


def main(argv: Optional[List[str]] = None) -> int:
    args = _parse_args(argv)
    if not os.path.isfile(args.report):
        sys.stderr.write(f"error: report not found: {args.report}\n")
        return 2
    if not os.path.isdir(args.records_dir):
        sys.stderr.write(f"error: records directory not found: {args.records_dir}\n")
        return 2
    provider = load_provider() if args.llm else None
    choose = make_chooser(provider) if provider is not None else default_chooser
    result = run(args.report, args.records_dir, choose,
                 explain=sys.stderr if args.explain else None)
    # ASCII-only JSON: exact after decoding, and safe on any console encoding.
    sys.stdout.write(json.dumps(result, indent=2, ensure_ascii=True) + "\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
