import unittest

import helpers  # noqa: F401  (puts the repo root on sys.path)
from plearun.textio import LineIndex, decode_bytes, split_lines


class DecodeBytes(unittest.TestCase):
    def test_utf8_bom_is_removed(self):
        self.assertEqual(decode_bytes(b"\xef\xbb\xbfa,b"), ("a,b", "utf-8-sig"))

    def test_plain_utf8(self):
        self.assertEqual(decode_bytes("café".encode("utf-8"))[0], "café")

    def test_cp1252_smart_quotes(self):
        text, encoding = decode_bytes(b"\x93Stopped\x94 at lot \x96 21:16")
        self.assertEqual(encoding, "cp1252")
        self.assertEqual(text, "“Stopped” at lot – 21:16")

    def test_undefined_cp1252_bytes_do_not_crash(self):
        text, encoding = decode_bytes(b"note \x81\x8d\x8f\x90\x9d \x93ok\x94")
        self.assertEqual(encoding, "cp1252")
        self.assertIn("\x81", text)
        self.assertIn("“ok”", text)

    def test_utf16_with_bom(self):
        self.assertEqual(decode_bytes("ID,Time".encode("utf-16"))[0], "ID,Time")


class SplitLines(unittest.TestCase):
    def test_crlf_cr_and_lf(self):
        self.assertEqual(split_lines("a\r\nb\rc\nd"), ["a", "b", "c", "d"])

    def test_trailing_newline_adds_no_line(self):
        self.assertEqual(split_lines("a\nb\n"), ["a", "b"])

    def test_unicode_separators_do_not_split(self):
        self.assertEqual(split_lines("a b\x0cc"), ["a b\x0cc"])

    def test_line_index_agrees_with_split_lines(self):
        text = "one\r\ntwo\nthree"
        index = LineIndex(text)
        self.assertEqual(index.line_of(0), 1)
        self.assertEqual(index.line_of(text.index("two")), 2)
        self.assertEqual(index.line_of(text.index("three")), 3)


if __name__ == "__main__":
    unittest.main()
