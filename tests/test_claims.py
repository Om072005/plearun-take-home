import unittest

import helpers
from plearun.claims import extract_claims


def summary(claims):
    return [(c.text, c.kind, c.value, c.hedged, c.event) for c in claims]


class SampleReport(unittest.TestCase):
    def test_claims_from_sample(self):
        with open(helpers.SAMPLE_REPORT, encoding="utf-8") as handle:
            report = handle.read()
        claims, date = extract_claims(report)
        self.assertEqual(date, "2026-03-02")
        self.assertEqual(summary(claims), [
            ("Officer Lee first observed the blue sedan at about 21:14 near mile marker 4",
             "TIME", 76440.0, True, "OBSERVED"),
            ("travelling 58 mph", "SPEED", 58.0, False, None),
            ("in a posted 45 zone", "LIMIT", 45.0, False, None),
            ("The driver pulled into the Harbor Gas lot and stopped around 21:16",
             "TIME", 76560.0, True, "STOP"),
            ("A 911 call reporting the incident was logged at 21:11", "TIME", 76260.0, False, "CALL_911"),
            ("Dispatch records show a unit on scene roughly 2 minutes after the stop",
             "DURATION", 120.0, True, "ON_SCENE"),
            ("Officer Lee states the vehicle was the only car in the lane", "NONE", 0.0, False, None),
        ])
        self.assertEqual(claims[5].ref_event, "STOP")
        for claim in claims:
            self.assertIn(claim.text, report)

    def test_header_is_not_a_claim(self):
        claims, _ = extract_claims(helpers.HEADER + "Nothing else.")
        self.assertEqual(summary(claims), [("Nothing else", "NONE", 0.0, False, None)])


class Phrasings(unittest.TestCase):
    def claims(self, body):
        return extract_claims(helpers.HEADER + body)[0]

    def test_abbreviation_does_not_end_sentence(self):
        claims = self.claims("Unit arrived at approx. 21:20 on scene.")
        self.assertEqual(len(claims), 1)
        self.assertTrue(claims[0].hedged)
        self.assertEqual(claims[0].event, "ON_SCENE")

    def test_duration_before_and_number_words(self):
        claim = self.claims("The call came in two minutes before the stop.")[0]
        self.assertEqual((claim.kind, claim.value, claim.sign, claim.event, claim.ref_event),
                         ("DURATION", 120.0, -1, "CALL_911", "STOP"))

    def test_counts_but_not_the_911_in_a_911_call(self):
        kinds = [(c.kind, c.value, c.event) for c in self.claims("Two 911 calls were logged. A 911 call came in.")]
        self.assertEqual(kinds, [("COUNT", 2.0, "CALL_911"), ("NONE", 0.0, None)])

    def test_shorthand_gives_speed_and_limit(self):
        kinds = [(c.kind, c.value) for c in self.claims("He was doing 70 in a 55.")]
        self.assertEqual(kinds, [("SPEED", 70.0), ("LIMIT", 55.0)])

    def test_pm_times_and_mph_zone_is_a_limit(self):
        kinds = [(c.kind, c.value) for c in self.claims("At 9:14 p.m. the car was in a 45 mph zone.")]
        self.assertEqual(kinds, [("TIME", 76440.0), ("LIMIT", 45.0)])

    def test_limit_phrasings_are_not_speeds(self):
        for body in ("The zone limit is 45 mph.", "The limit was 45 mph.", "Posted at 45 mph zone."):
            self.assertEqual([c.kind for c in self.claims(body)], ["LIMIT"], body)

    def test_incident_date_preferred_over_other_dates(self):
        _, date = extract_claims("Filed 2026-03-05 by records.\nIncident date 2026-03-02. Stop at 21:16.")
        self.assertEqual(date, "2026-03-02")

    def test_unit_count_remembers_the_event(self):
        claim = self.claims("One unit was on scene.")[0]
        self.assertEqual((claim.kind, claim.event, claim.ref_event), ("COUNT", "UNIT", "ON_SCENE"))

    def test_report_without_header(self):
        claims, date = extract_claims("Vehicle stopped at 21:16.")
        self.assertEqual((claims[0].kind, claims[0].event, date), ("TIME", "STOP", None))


if __name__ == "__main__":
    unittest.main()
