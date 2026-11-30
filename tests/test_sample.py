"""The provided sample, end to end, including the command line."""
import json
import os
import subprocess
import sys
import unittest

import helpers
from plearun.pipeline import run
from plearun.textio import read_text, split_lines

CLI = os.path.join(helpers.ROOT, "plearun_cli.py")


class SampleFindings(unittest.TestCase):
    def test_expected_findings(self):
        result = run(helpers.SAMPLE_REPORT, helpers.SAMPLE_RECORDS)
        self.assertEqual(result["findings"], helpers.SAMPLE_EXPECTED)

    def test_every_quote_is_in_the_cited_row(self):
        for finding in run(helpers.SAMPLE_REPORT, helpers.SAMPLE_RECORDS)["findings"]:
            if "cite" not in finding:
                continue
            text = read_text(os.path.join(helpers.SAMPLE_RECORDS, finding["cite"]["file"]))
            if text.startswith("WEBVTT"):
                blocks = [b for b in text.split("\n\n")[1:] if "-->" in b]
                row_text = blocks[finding["cite"]["row"] - 1]
            else:
                row_text = split_lines(text)[finding["cite"]["row"] - 1]
            self.assertIn(finding["quote"], row_text)

    def test_committed_findings_json_is_current(self):
        with open(os.path.join(helpers.ROOT, "findings.json"), encoding="utf-8") as handle:
            self.assertEqual(json.load(handle)["findings"], helpers.SAMPLE_EXPECTED)


class CommandLine(unittest.TestCase):
    def cli(self, *args):
        return subprocess.run([sys.executable, CLI, *args], capture_output=True, text=True,
                              cwd=helpers.ROOT, timeout=60)

    def test_cli_prints_json(self):
        done = self.cli(helpers.SAMPLE_REPORT, helpers.SAMPLE_RECORDS)
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertEqual(json.loads(done.stdout)["findings"], helpers.SAMPLE_EXPECTED)
        self.assertTrue(done.stdout.isascii())

    def test_explain_goes_to_stderr_only(self):
        done = self.cli(helpers.SAMPLE_REPORT, helpers.SAMPLE_RECORDS, "--explain")
        self.assertIn("clock pairs:", done.stderr)
        self.assertEqual(json.loads(done.stdout)["findings"], helpers.SAMPLE_EXPECTED)

    def test_llm_flag_with_mock_changes_nothing(self):
        done = self.cli(helpers.SAMPLE_REPORT, helpers.SAMPLE_RECORDS, "--llm")
        self.assertEqual(json.loads(done.stdout)["findings"], helpers.SAMPLE_EXPECTED)

    def test_bad_paths_exit_2(self):
        self.assertEqual(self.cli("nope.txt", helpers.SAMPLE_RECORDS).returncode, 2)
        self.assertEqual(self.cli(helpers.SAMPLE_REPORT, "no_such_dir").returncode, 2)


if __name__ == "__main__":
    unittest.main()
