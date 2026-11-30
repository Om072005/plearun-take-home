import unittest

from helpers import ev
from plearun.clocks import (DEFAULT_SLACK_S, MAX_SLACK_S, absolute_interval, build_clock_model,
                            difference, marzullo)

T0 = 1772500000.0


class Marzullo(unittest.TestCase):
    def test_best_overlap(self):
        self.assertEqual(marzullo([(0, 10), (5, 15), (20, 30)]), (2, 5, 10))

    def test_touching_intervals_agree(self):
        self.assertEqual(marzullo([(0, 5), (5, 9)])[0], 2)


def pair(event, t_a, t_b, clock_b="notes:n", res_b=0.0, absolute_b=True, source_b="notes"):
    return [ev(event=event, t=t_a, clock="dispatch:d"),
            ev(event=event, t=t_b, clock=clock_b, res=res_b, absolute=absolute_b, source=source_b)]


class ClockModelTests(unittest.TestCase):
    def test_two_agreeing_anchors_align(self):
        rows = pair("CALL_911", T0, T0 + 60) + pair("DISPATCHED", T0 + 300, T0 + 361)
        model = build_clock_model(rows)
        self.assertEqual(set(model.offsets), {"dispatch:d", "notes:n"})
        offset = model.offsets["notes:n"] if model.reference == "dispatch:d" else model.offsets["dispatch:d"]
        self.assertAlmostEqual(abs(offset.mid), 60.5)
        self.assertLessEqual(offset.half, 10.0)

    def test_single_anchor_is_not_enough(self):
        model = build_clock_model(pair("CALL_911", T0, T0 + 60))
        self.assertEqual((model.reference, model.offsets), (None, {}))

    def test_contradictory_anchors_do_not_align(self):
        rows = pair("CALL_911", T0, T0 + 60) + pair("STOP", T0 + 300, T0 + 600)
        self.assertEqual(build_clock_model(rows).offsets, {})

    def test_repeated_event_on_one_clock_is_not_an_anchor(self):
        rows = (pair("CALL_911", T0, T0 + 60) + pair("DISPATCHED", T0 + 300, T0 + 360)
                + [ev(event="CALL_911", t=T0 + 900, clock="notes:n")])
        model = build_clock_model(rows)
        self.assertEqual(model.offsets, {})

    def test_relative_transcript_can_be_placed_on_wall_clock(self):
        rows = (pair("CALL_911", T0, 10.0, "transcript:t", 2.0, False, "cue")
                + pair("STOP", T0 + 300, 310.0, "transcript:t", 2.0, False, "cue"))
        model = build_clock_model(rows)
        self.assertEqual(model.reference, "dispatch:d")
        cue = ev(t=110.0, clock="transcript:t", absolute=False, res=2.0, source="cue")
        lo, hi = absolute_interval(model, cue)
        self.assertLess(abs((lo + hi) / 2 - (T0 + 100)), 3)
        self.assertIsNone(absolute_interval(build_clock_model([]), cue))

    def test_difference_same_clock_and_unaligned(self):
        model = build_clock_model([])
        a, b = ev(t=T0 + 120), ev(t=T0)
        self.assertEqual(difference(model, a, b), (120.0, 120.0))
        self.assertIsNone(difference(model, a, ev(t=T0, clock="notes:n")))

    def test_slack_grows_with_disagreement_but_is_capped(self):
        self.assertEqual(build_clock_model(pair("CALL_911", T0, T0 + 30)).slack, DEFAULT_SLACK_S)
        self.assertEqual(build_clock_model(pair("CALL_911", T0, T0 + 400)).slack, 400.0)
        self.assertEqual(build_clock_model(pair("CALL_911", T0, T0 + 9999)).slack, MAX_SLACK_S)


if __name__ == "__main__":
    unittest.main()
