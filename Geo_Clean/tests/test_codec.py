"""Tcl codec behavior: escaping, value encoding, and request-file round-trips."""
from __future__ import annotations

import unittest
from pathlib import Path

from geom_clean.codec import hex_literal, tcl_value, tcl_word, write_request


class TclWordTests(unittest.TestCase):
    def test_escapes_every_tcl_metacharacter(self):
        cases = {
            "\\": '"\\\\"',
            '"': '"\\""',
            "$": '"\\$"',
            "[": '"\\["',
            "]": '"\\]"',
            "\n": '"\\n"',
            "\r": '"\\r"',
            "\t": '"\\t"',
            "plain": '"plain"',
            "a[b]c$d": '"a\\[b\\]c\\$d"',
        }
        for raw, expected in cases.items():
            self.assertEqual(tcl_word(raw), expected, raw)

    def test_rejects_nul(self):
        with self.assertRaises(ValueError):
            tcl_word("bad\0id")

    def test_escaped_word_round_trips_through_tcl_semantics(self):
        # A reader that unescapes \" \\ \[ \] \$ and control escapes recovers the input.
        raw = 'C:\\models\\a"b$c[1]'
        escaped = tcl_word(raw)[1:-1]
        unescaped = (
            escaped.replace("\\t", "\t").replace("\\r", "\r").replace("\\n", "\n")
            .replace('\\"', '"').replace("\\[", "[").replace("\\]", "]")
            .replace("\\$", "$").replace("\\\\", "\\")
        )
        self.assertEqual(unescaped, raw)


class TclValueTests(unittest.TestCase):
    def test_scalar_and_boolean_encoding(self):
        self.assertEqual(tcl_value(None), "")
        self.assertEqual(tcl_value(True), "1")
        self.assertEqual(tcl_value(False), "0")
        self.assertEqual(tcl_value(7), "7")
        self.assertEqual(tcl_value(-2.5), "-2.5")

    def test_rejects_non_finite_numbers(self):
        for value in (float("inf"), float("nan")):
            with self.assertRaises(ValueError):
                tcl_value(value)

    def test_containers_become_quoted_words(self):
        self.assertEqual(tcl_value(["a", 1]), '"a" "1"')
        self.assertEqual(tcl_value({"k": "v"}), '"k" "v"')
        # A nested container is encoded as one quoted word.
        self.assertEqual(tcl_value([["x"]]), '"\\"x\\""')

    def test_metacharacters_inside_containers_are_escaped(self):
        self.assertEqual(tcl_value(["a$b"]), '"a\\$b"')


class RequestFileTests(unittest.TestCase):
    def test_writes_hex_encoded_utf8_lines(self):
        import tempfile

        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "request.hex"
            write_request(path, {"operation": "scan", "model_path": "C:\\模型\\a.stp", "count": 3})
            lines = path.read_text(encoding="ascii").splitlines()
        self.assertEqual([line.split("=", 1)[0] for line in lines], ["operation", "model_path", "count"])
        values = dict(line.split("=", 1) for line in lines)
        self.assertEqual(bytes.fromhex(values["operation"]).decode("utf-8"), "scan")
        self.assertEqual(bytes.fromhex(values["model_path"]).decode("utf-8"), "C:\\模型\\a.stp")
        self.assertEqual(bytes.fromhex(values["count"]).decode("utf-8"), "3")

    def test_windows_path_with_spaces_and_metacharacters_round_trips(self):
        import tempfile

        raw = 'C:\\models\\a b$c[1]"d\\模型\\part.stp'
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "request.hex"
            write_request(path, {"model_path": raw})
            lines = path.read_text(encoding="ascii").splitlines()
        value = dict(line.split("=", 1) for line in lines)["model_path"]
        self.assertEqual(bytes.fromhex(value).decode("utf-8"), raw)

    def test_hex_literal_is_a_tcl_expression_that_decodes_utf8(self):
        literal = hex_literal("模型")
        self.assertTrue(literal.startswith("[encoding convertfrom utf-8 [binary format H* "))
        self.assertIn("模型".encode("utf-8").hex(), literal)


if __name__ == "__main__":
    unittest.main()
