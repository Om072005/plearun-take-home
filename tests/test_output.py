import unittest

import helpers
from plearun.claims import Claim
from plearun.judge import MATCH, NOT_SETTLED, Verdict
from plearun.output import RowLookup, gate, to_json

TEXTS = {"c.csv": "#marker\nheader\n2026-03-02T21:15:18-05:00,CAM-03,0,45\n",
         "t.vtt": "WEBVTT\n\n00:00.000 --> 00:01.000\nOfficer Lee: 58 in a 45.\n"}
CLAIM = Claim("stopped around 21:15", "TIME")


def verdict(file, row, quote):
    return Verdict(CLAIM, MATCH, helpers.ev(file=file, row=row, quote=quote), quote, "test")


class Gate(unittest.TestCase):
    def setUp(self):
        self.rows = RowLookup(TEXTS)

    def test_real_quote_passes(self):
        self.assertEqual(gate(verdict("c.csv", 3, "CAM-03,0"), self.rows).finding, MATCH)
        self.assertEqual(gate(verdict("t.vtt", 1, "58 in a 45"), self.rows).finding, MATCH)

    def test_forged_or_misplaced_quote_is_downgraded(self):
        for file, row, quote in (("c.csv", 3, "CAM-07"), ("c.csv", 2, "CAM-03"), ("c.csv", 99, "x"),
                                 ("missing.csv", 1, "x"), ("c.csv", 3, "  "), ("t.vtt", 2, "58")):
            self.assertEqual(gate(verdict(file, row, quote), self.rows).finding, NOT_SETTLED,
                             (file, row, quote))

    def test_json_shape(self):
        matched = to_json(verdict("c.csv", 3, "CAM-03,0"))
        self.assertEqual(set(matched), {"claim", "finding", "cite", "quote"})
        unsettled = to_json(Verdict(CLAIM, NOT_SETTLED, None, None, "x"))
        self.assertEqual(unsettled, {"claim": "stopped around 21:15", "finding": NOT_SETTLED})


if __name__ == "__main__":
    unittest.main()
