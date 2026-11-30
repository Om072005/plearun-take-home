import os
import unittest

import helpers
from plearun.parsers import parse_record
from plearun.parsers.vtt_records import cue_blocks, split_speaker
from plearun.textio import read_text, split_lines
from plearun.timeparse import format_local, midnight_epoch, TimeContext

TZ = -5 * 3600
CTX = TimeContext(TZ, {}, "2026-03-02", midnight_epoch("2026-03-02", TZ))


def sample(name):
    return read_text(os.path.join(helpers.SAMPLE_RECORDS, name))


def assert_quotes_in_rows(case, rows, text):
    lines = split_lines(text)
    for ev in rows:
        case.assertIn(ev.quote, lines[ev.row - 1], ev)


class CameraCsv(unittest.TestCase):
    def test_sample_rows_cite_physical_lines(self):
        text = sample("camera_log.csv")
        rows = parse_record("camera_log.csv", text, CTX)
        self.assertEqual(len(rows), 34)
        self.assertEqual((rows[0].row, rows[0].speed, rows[0].clock), (3, 42, "camera:CAM-07"))
        self.assertEqual(format_local(rows[0].t, TZ), "2026-03-02 20:49:39")
        assert_quotes_in_rows(self, rows, text)

    def test_markers_repeated_headers_and_bad_rows_are_skipped(self):
        text = ("#marker\nspeed_mph,device,timestamp,zone_mph\n"
                "50,CAM-1,2026-03-02T21:00:00-05:00,45\n"
                "#another marker\n\nspeed_mph,device,timestamp,zone_mph\n"
                "fast,CAM-1,2026-03-02T21:01:00-05:00,45\n"
                "51,CAM-1,not-a-time,45\n"
                '"unterminated,CAM-1\n'
                "52,CAM-1,1772503320000,45\n")
        rows = parse_record("cams.csv", text, CTX)
        self.assertEqual([(r.row, r.speed) for r in rows], [(3, 50), (10, 52)])

    def test_zero_speed_is_marked_but_circumstantial(self):
        rows = parse_record("c.csv", "timestamp,device,speed_mph\n1772504118000,CAM-03,0\n", CTX)
        self.assertEqual((rows[0].event, rows[0].strength), ("ZERO_SPEED", "circumstantial"))


class NotesCsv(unittest.TestCase):
    def test_sample_notes(self):
        text = sample("notes_cp1252.csv")
        rows = parse_record("notes_cp1252.csv", text, CTX)
        self.assertEqual([(r.row, r.event, r.speaker) for r in rows],
                         [(2, "OBSERVED", "Officer Lee"), (3, "CALL_911", "Dispatch"),
                          (4, "STOP", "Officer Lee")])
        self.assertEqual(rows[0].quote, "Vehicle observed, plate unknown")
        assert_quotes_in_rows(self, rows, text)

    def test_cp1252_text_and_stated_speed(self):
        raw = b'ID,Author,Note,Time\r\nN-9,Officer Lee,"Clocked \x9358 in a 45\x94",21:15\r\n'
        rows = parse_record("n.csv", read_text_bytes(raw), CTX)
        self.assertEqual((rows[0].speed, rows[0].limit, rows[0].quote), (58, 45, "58 in a 45"))

    def test_every_stated_speed_is_kept(self):
        text = ('ID,Author,Note,Time\nN-1,Officer Lee,"Driver says 40 mph; radar had 58 mph",21:14\n'
                "N-2,Officer Lee,Zone limit is 45 mph,21:14\n")
        rows = parse_record("n.csv", text, CTX)
        self.assertEqual([(r.speed, r.limit) for r in rows], [(40, None), (58, None), (None, 45)])

    def test_very_long_note_is_not_dropped(self):
        text = "ID,Author,Note,Time\nN-1,Officer Lee,\"" + "x" * 200_000 + ' stopped",21:16\n'
        self.assertEqual(parse_record("n.csv", text, CTX)[0].event, "STOP")

    def test_multiline_quoted_note_cites_first_line(self):
        text = 'ID,Author,Note,Time\nN-1,Officer Lee,"Stopped at lot\nsecond line",21:16\nN-2,X,Arrived on scene,21:17\n'
        rows = parse_record("n.csv", text, CTX)
        self.assertEqual([r.row for r in rows], [2, 4])


def read_text_bytes(data):
    from plearun.textio import decode_bytes
    return decode_bytes(data)[0]


class DispatchJson(unittest.TestCase):
    def test_sample_three_timestamp_formats(self):
        text = sample("dispatch.json")
        rows = parse_record("dispatch.json", text, CTX)
        got = [(r.row, r.event, format_local(r.t, TZ)[11:]) for r in rows]
        self.assertEqual(got, [(9, "CALL_911", "21:10:19"), (14, "ON_SCENE", "21:17:19"),
                               (20, "DISPATCHED", "21:14:00")])
        assert_quotes_in_rows(self, rows, text)

    def test_minified_and_differently_nested(self):
        text = '{"data":{"log":[{"time":1772504040000,"event":"unit_dispatched"},{"time":"2026-03-02T21:17:19-05:00","event":"unit arrived"}]}}'
        rows = parse_record("cad.json", text, CTX)
        self.assertEqual([(r.row, r.event) for r in rows], [(1, "DISPATCHED"), (1, "ON_SCENE")])
        self.assertTrue(all(r.quote in text for r in rows))

    def test_line_delimited_json(self):
        text = '{"type":"911_call","ts":"2026-03-02T21:10:19-05:00"}\n{"type":"unit_on_scene","ts":1772504239000}\n'
        self.assertEqual([r.row for r in parse_record("cad.ndjson", text, CTX)], [1, 2])

    def test_broken_json_yields_nothing(self):
        self.assertEqual(parse_record("bad.json", '{"events": [ {"logged": ', CTX), [])


class WebVtt(unittest.TestCase):
    def test_sample_cues(self):
        rows = parse_record("bodycam_transcript.vtt", sample("bodycam_transcript.vtt"), CTX)
        shorthand = rows[0]
        self.assertEqual((shorthand.row, shorthand.speed, shorthand.limit, shorthand.speaker),
                         (1, 58, 45, "Officer Lee"))
        self.assertFalse(shorthand.absolute)
        spoken = [r for r in rows if r.source == "speech"]
        self.assertEqual([(r.row, r.event) for r in spoken], [(3, "STOP")])

    def test_identifiers_notes_and_short_timestamps(self):
        text = ("﻿WEBVTT - bodycam\n\nNOTE this is not a cue\n\nintro\n00:01.000 --> 00:02.500 align:start\n"
                "<v Officer Lee>58 in a 45</v>\n\n00:00:03.000 --> 00:00:05.000\nsecond\nline\n")
        cues = cue_blocks(text)
        self.assertEqual([(c.number, c.start, c.end) for c in cues], [(1, 1.0, 2.5), (2, 3.0, 5.0)])
        self.assertTrue(cues[0].raw.startswith("intro\n00:01.000"))
        rows = parse_record("t.vtt", text, CTX)
        self.assertEqual((rows[0].speaker, rows[0].quote), ("Officer Lee", "58 in a 45"))

    def test_split_speaker(self):
        self.assertEqual(split_speaker("[SYNTHETIC] Officer Lee: 58 in a 45."),
                         ("Officer Lee", "58 in a 45."))
        self.assertEqual(split_speaker("no speaker here"), (None, "no speaker here"))

    def test_cue_id_starting_with_note_is_still_a_cue(self):
        text = "WEBVTT\n\nNOTE real comment\n\nNOTE-1\n00:00.000 --> 00:01.000\nhello\n"
        self.assertEqual([c.number for c in cue_blocks(text)], [1])

    def test_not_webvtt(self):
        self.assertEqual(cue_blocks("00:00.000 --> 00:01.000\nhello\n"), [])


if __name__ == "__main__":
    unittest.main()
