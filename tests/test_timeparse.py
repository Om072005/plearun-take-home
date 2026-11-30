import unittest

import helpers  # noqa: F401
from plearun.timeparse import (MINUTE, format_local, infer_context, midnight_epoch,
                               parse_timestamp)

TZ = -5 * 3600
MIDNIGHT = midnight_epoch("2026-03-02", TZ)
EXPECTED = "2026-03-02 21:14:00"


def local(value, tz=TZ):
    stamp = parse_timestamp(value, tz, MIDNIGHT)
    return None if stamp is None else format_local(stamp.epoch, TZ)


class ParseTimestamp(unittest.TestCase):
    def test_epoch_in_every_unit(self):
        for value in (1772504040, 1772504040000, "1772504040000", 1772504040000000,
                      1772504040000000000):
            self.assertEqual(local(value), EXPECTED, value)

    def test_iso_with_offset_ignores_file_offset(self):
        self.assertEqual(local("2026-03-02T21:14:00-05:00", tz=0), EXPECTED)

    def test_iso_z_and_fraction(self):
        self.assertEqual(local("2026-03-03T02:14:00.250Z"), EXPECTED)

    def test_naive_uses_file_offset(self):
        self.assertEqual(local("2026-03-02 21:14:00"), EXPECTED)

    def test_us_format_with_pm(self):
        self.assertEqual(local("03/02/2026 9:14:00 PM"), EXPECTED)

    def test_clock_time_has_minute_resolution(self):
        stamp = parse_timestamp("21:14", TZ, MIDNIGHT)
        self.assertEqual(format_local(stamp.epoch, TZ), EXPECTED)
        self.assertEqual(stamp.res, MINUTE)
        self.assertEqual(parse_timestamp("21:14:00", TZ, MIDNIGHT).res, 0.0)

    def test_clock_time_needs_a_date(self):
        self.assertIsNone(parse_timestamp("21:14", TZ, None))

    def test_rejects_garbage_and_impossible_values(self):
        for value in ("bogus", "", None, True, "2026-02-30T10:00:00Z", "25:61", 12, "99/99/2026 10:00"):
            self.assertIsNone(parse_timestamp(value, TZ, MIDNIGHT), value)


class InferContext(unittest.TestCase):
    def test_offset_and_date_from_iso_stamps(self):
        ctx = infer_context({"a.csv": "2026-03-02T20:00:00-05:00\n2026-03-02T20:01:00-05:00",
                             "b.json": '"2026-03-02T22:00:00Z"'}, None)
        self.assertEqual(ctx.default_tz, TZ)
        self.assertEqual(ctx.tz_for("b.json"), 0)
        self.assertEqual(ctx.tz_for("unknown.csv"), TZ)
        self.assertEqual(ctx.date, "2026-03-02")
        self.assertEqual(ctx.midnight, MIDNIGHT)

    def test_report_date_wins(self):
        self.assertEqual(infer_context({"a": "2026-03-02T20:00:00Z"}, "2026-03-05").date, "2026-03-05")

    def test_no_information_means_utc_and_no_date(self):
        ctx = infer_context({"a.csv": "1772504040000,CAM,1,2"}, None)
        self.assertEqual((ctx.default_tz, ctx.date, ctx.midnight), (0, None, None))


if __name__ == "__main__":
    unittest.main()
