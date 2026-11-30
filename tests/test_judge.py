"""Behaviour of the verdict rules, end to end on small synthetic cases."""
import unittest

from helpers import TempDirCase, dispatch_event, dispatch_json

DISPATCH = dispatch_json(
    dispatch_event("D-1", "911_call", "2026-03-02T21:11:05-05:00"),
    dispatch_event("D-2", "unit_dispatched", "2026-03-02T21:14:00-05:00"),
    dispatch_event("D-3", "unit_on_scene", "2026-03-02T21:17:19-05:00"))
NOTES = "ID,Author,Note,Time\r\nN-1,Officer Lee,Stopped at lot,21:16\r\n"


class TimeClaims(TempDirCase):
    def test_exact_minute_match_cites_dispatch(self):
        found = self.finding(self.run_case("The 911 call was logged at 21:11.", {"d.json": DISPATCH}),
                             "21:11")
        self.assertEqual(found["finding"], "match")
        self.assertEqual(found["cite"], {"file": "d.json", "row": 2})
        self.assertIn("21:11:05", found["quote"])

    def test_small_gap_is_not_settled(self):
        found = self.run_case("The 911 call was logged at 21:12.", {"d.json": DISPATCH})[0]
        self.assertEqual(found["finding"], "not_settled")

    def test_large_gap_is_a_conflict(self):
        found = self.run_case("The driver stopped around 21:40.", {"d.json": DISPATCH, "n.csv": NOTES})[0]
        self.assertEqual(found["finding"], "conflict")
        self.assertEqual(found["cite"], {"file": "n.csv", "row": 2})

    def test_time_just_after_midnight(self):
        dispatch = dispatch_json(dispatch_event("D-1", "911_call", "2026-03-03T00:03:10-05:00"),
                                 dispatch_event("D-2", "unit_on_scene", "2026-03-02T23:58:00-05:00"))
        found = self.run_case("The 911 call was logged at 00:03.", {"d.json": dispatch})[0]
        self.assertEqual(found["finding"], "match")

    def test_event_missing_from_records_is_not_checkable(self):
        found = self.run_case("The scene was cleared at 21:50.", {"d.json": DISPATCH})[0]
        self.assertEqual(found["finding"], "not_checkable")


class SpeedClaims(TempDirCase):
    def vtt(self, line):
        return f"WEBVTT\n\n00:00:00.000 --> 00:00:04.000\n{line}\n"

    def test_officer_statement_contradicts(self):
        found = self.run_case("He was travelling 58 mph.",
                              {"d.json": DISPATCH, "b.vtt": self.vtt("Officer Lee: 72 in a 45.")})[0]
        self.assertEqual((found["finding"], found["quote"]), ("conflict", "72 in a 45"))

    def test_limit_sentence_in_a_note_is_not_a_speed(self):
        notes = "ID,Author,Note,Time\nN-1,Officer Lee,Zone limit is 45 mph,21:14\n"
        found = self.run_case("He was travelling 58 mph.", {"d.json": DISPATCH, "n.csv": notes})[0]
        self.assertNotEqual(found["finding"], "conflict")

    def test_note_with_two_speeds_is_not_settled(self):
        notes = 'ID,Author,Note,Time\nN-1,Officer Lee,"Driver says 40 mph; radar had 58 mph",21:14\n'
        found = self.run_case("He was travelling 58 mph.", {"d.json": DISPATCH, "n.csv": notes})[0]
        self.assertEqual(found["finding"], "not_settled")

    def test_speed_stated_at_another_time_is_ignored(self):
        notes = "ID,Author,Note,Time\nN-1,Officer Lee,Driver slowed to 30 mph,22:40\n"
        found = self.run_case("At 21:14 he was travelling 58 mph.", {"d.json": DISPATCH, "n.csv": notes})
        self.assertNotEqual(self.finding(found, "58")["finding"], "conflict")

    def test_hearsay_speed_is_ignored(self):
        found = self.run_case("He was travelling 58 mph.",
                              {"d.json": DISPATCH, "b.vtt": self.vtt("Dispatch: caller says 90 mph.")})[0]
        self.assertEqual(found["finding"], "not_checkable")

    def test_camera_alone_never_conflicts(self):
        cams = "timestamp,device,speed_mph,zone_mph\n2026-03-02T21:14:10-05:00,CAM-1,70,45\n"
        found = self.run_case("At 21:14 he was travelling 58 mph.", {"c.csv": cams})
        self.assertEqual(self.finding(found, "58")["finding"], "not_settled")

    def test_camera_can_match_when_every_reading_agrees(self):
        cams = ("timestamp,device,speed_mph,zone_mph\n2026-03-02T21:14:10-05:00,CAM-1,58,45\n"
                "2026-03-02T21:40:00-05:00,CAM-1,30,45\n")
        found = self.finding(self.run_case("At 21:14 he was travelling 58 mph.", {"c.csv": cams}), "58")
        self.assertEqual((found["finding"], found["cite"]["row"]), ("match", 2))


class DurationClaims(TempDirCase):
    def test_same_clock_duration_match_and_conflict(self):
        found = self.run_case("A unit was on scene about 3 minutes after it was dispatched. "
                              "A unit was on scene about 10 minutes after it was dispatched.",
                              {"d.json": DISPATCH})
        self.assertEqual([f["finding"] for f in found], ["match", "conflict"])

    def test_unalignable_pair_blocks_a_verdict(self):
        notes = "ID,Author,Note,Time\nN-1,Officer Lee,Arrived on scene,21:30\n"
        found = self.run_case("A unit was on scene about 3 minutes after it was dispatched.",
                              {"d.json": DISPATCH, "n.csv": notes})[0]
        self.assertEqual(found["finding"], "not_settled")

    def test_cross_clock_needs_alignment(self):
        found = self.run_case("A unit was on scene roughly 2 minutes after the stop.",
                              {"d.json": DISPATCH, "n.csv": NOTES})[0]
        self.assertEqual(found["finding"], "not_settled")

    def test_cross_clock_after_alignment(self):
        dispatch = dispatch_json(
            dispatch_event("D-1", "911_call", "2026-03-02T21:10:00-05:00"),
            dispatch_event("D-2", "unit_dispatched", "2026-03-02T21:12:00-05:00"),
            dispatch_event("D-3", "unit_on_scene", "2026-03-02T21:20:00-05:00"))
        notes = ("ID,Author,Note,Time\nN-1,Dispatch,Caller reported weaving,21:11\n"
                 "N-2,Dispatch,Unit dispatched,21:13\nN-3,Officer Lee,Stopped at lot,21:19\n")
        report = "A unit was on scene roughly 2 minutes after the stop."
        found = self.run_case(report, {"d.json": dispatch, "n.csv": notes})[0]
        # Notes run ~75 s fast: naively 1 minute, after alignment ~2 minutes.
        self.assertEqual(found["finding"], "match")


class CountClaims(TempDirCase):
    TWO_CALLS = dispatch_json(dispatch_event("D-1", "911_call", "2026-03-02T21:10:00-05:00"),
                              dispatch_event("D-2", "911_call", "2026-03-02T21:12:00-05:00"))

    def test_counts_match_but_never_conflict(self):
        found = self.run_case("Two 911 calls were logged. One 911 call was logged. "
                              "Three 911 calls were logged.", {"d.json": self.TWO_CALLS})
        self.assertEqual([f["finding"] for f in found], ["match", "not_settled", "not_settled"])

    def test_units_are_counted_for_the_named_event(self):
        dispatch = dispatch_json(
            dispatch_event("D-1", "unit_on_scene", "2026-03-02T21:17:00-05:00", unit="L-12"),
            dispatch_event("D-2", "unit_dispatched", "2026-03-02T21:15:00-05:00", unit="L-15"))
        found = self.run_case("One unit was on scene. Two units were dispatched.", {"d.json": dispatch})
        self.assertEqual([f["finding"] for f in found], ["match", "not_settled"])


if __name__ == "__main__":
    unittest.main()
