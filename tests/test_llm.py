import json
import unittest

import helpers
from plearun.claims import Claim
from plearun.judge import default_chooser
from plearun.llm_select import load_provider, make_chooser, parse_selection
from plearun.pipeline import run

ALLOWED = ["a.csv#2", "b.vtt#3"]
CLAIM = Claim("stopped around 21:16", "TIME")
CANDIDATES = [helpers.ev(file="a.csv", row=2, source="notes"),
              helpers.ev(file="b.vtt", row=3, source="speech")]


def reply(ids, quote=None, reason="ok"):
    return json.dumps({"selected_row_ids": ids, "quote": quote, "reason": reason})


class ParseSelection(unittest.TestCase):
    def test_valid_single_allowed_id(self):
        self.assertEqual(parse_selection(reply(["b.vtt#3"]), ALLOWED), "b.vtt#3")

    def test_invalid_replies_are_rejected(self):
        bad = ["not json", reply([]), reply(["a.csv#2", "b.vtt#3"]), reply(["evil.csv#1"]),
               reply(["a.csv#2"], reason="x" * 281), reply(["a.csv#2"], quote=5),
               json.dumps({"selected_row_ids": ["a.csv#2"], "quote": None, "reason": "", "x": 1}),
               json.dumps(["a.csv#2"])]
        for text in bad:
            self.assertIsNone(parse_selection(text, ALLOWED), text)


class Chooser(unittest.TestCase):
    def test_mock_provider_falls_back_to_default(self):
        provider = load_provider()
        if provider is None:
            self.skipTest("the provided mock_llm.py needs Python 3.9+")
        choose = make_chooser(provider)
        self.assertEqual(choose(CLAIM, CANDIDATES), default_chooser(CLAIM, CANDIDATES))

    def test_missing_provider_is_reported_not_raised(self):
        self.assertIsNone(load_provider("no_such_provider_module"))

    def test_provider_may_pick_another_supporting_row(self):
        choose = make_chooser(lambda prompt, ids: reply([ids[1]]))
        self.assertEqual(choose(CLAIM, CANDIDATES).file, "b.vtt")

    def test_failing_provider_falls_back(self):
        def broken(prompt, ids):
            raise RuntimeError("offline")
        self.assertEqual(make_chooser(broken)(CLAIM, CANDIDATES).file, "a.csv")

    def test_llm_cannot_change_any_verdict(self):
        picky = make_chooser(lambda prompt, ids: reply([i for i in ids if i.endswith(".vtt#3")]))
        with_llm = run(helpers.SAMPLE_REPORT, helpers.SAMPLE_RECORDS, picky)["findings"]
        self.assertEqual([f["finding"] for f in with_llm],
                         [f["finding"] for f in helpers.SAMPLE_EXPECTED])
        stop = [f for f in with_llm if "21:16" in f["claim"]][0]
        self.assertEqual(stop["cite"], {"file": "bodycam_transcript.vtt", "row": 3})


if __name__ == "__main__":
    unittest.main()
