import json
import sys
import unittest
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import i2c_addresses as ia


def sample(**opts):
    data = dict(ref="U13", mpn="LSM6DS3TR-C", bus="I2C3", source="ST table 13",
                allowed7=["0x6A", "0x6B"], selected7="0x6A", selection_source="fixture SA0=0",
                observation="synthetic example", form="addr7", value="0x6A")
    data.update(opts)
    return data


def codes(*rows):
    return [i["code"] for i in ia.check(list(rows))["issues"]]


class I2C(unittest.TestCase):
    def test_both_straps_both_directions(self):
        for n in (0x6A, 0x6B):
            for form, value in (("addr7", n), ("write8", 2*n), ("read8", 2*n+1)):
                row = sample(selected7=n, selection_source=f"fixture SA0={n&1}", form=form, value=value)
                self.assertEqual(codes(row), [])
                self.assertEqual(ia.check([row])["records"][0]["decoded7"], hex(n).upper().replace("X","x"))

    def test_no_silent_shift(self):
        row = sample(value="0xD2", selected7=None)
        self.assertEqual(codes(row), ["selection_unresolved", "not_7bit"])
        self.assertIsNone(ia.check([row])["records"][0]["decoded7"])
        self.assertEqual(codes(sample(value="0xD4")), ["not_7bit"])

    def test_invalid_even_if_write(self):
        row = sample(form="write8", value="0xD2")
        self.assertEqual(codes(row), ["address_mismatch"])
        self.assertEqual(ia.check([row])["records"][0]["decoded7"], "0x69")

    def test_direction(self):
        self.assertEqual(codes(sample(form="read8", value="0xD4")), ["wrong_rw"])
        self.assertEqual(codes(sample(form="write8", value="0xD5")), ["wrong_rw"])

    def test_mismatched_actual(self):
        self.assertEqual(codes(sample(value="0x6b")), ["address_mismatch"])
        self.assertEqual(codes(sample(selected7=None)), ["selection_unresolved"])

    def test_same_segment(self):
        self.assertEqual(codes(sample(value="0xD2"), sample(ref="U2")), ["not_7bit", "collision"])
        self.assertEqual(codes(sample(selected7=None), sample(ref="U2")),
                         ["selection_unresolved", "possible_collision"])
        self.assertEqual(codes(sample(), sample(ref="U2", bus="I2C4")), [])

    def test_reserved_and_edges(self):
        for n in [0, 7, 120, 127]:
            self.assertIn("reserved", codes(sample(value=n)))
            with self.assertRaises(ValueError):
                codes(sample(allowed7=[n], selected7=None))
        for n in [8, 119]:
            self.assertEqual(codes(sample(allowed7=[n], selected7=None, value=n)), [])

    def test_bad_literals_and_unknown_forms(self):
        for v in ("106", "6A", -1, True, 2.0, "0x100", 256, None):
            with self.assertRaises(ValueError):
                codes(sample(value=v))
        for v in ("auto", "read", "addr10"):
            with self.assertRaises(ValueError):
                codes(sample(form=v))

    def test_missing_evidence(self):
        for key in sample():
            row = sample()
            del row[key]
            with self.assertRaises(ValueError):
                codes(row)
        for opts in [dict(allowed7=[]), dict(selected7=0x65), dict(allowed7=[106, "0x6A"]),
                     dict(bus=" "), dict(source="")]:
            with self.assertRaises(ValueError):
                codes(sample(**opts))

    def test_bad_inputs(self):
        for rows in [None, [], [None], [sample(), sample()]]:
            with self.assertRaises(ValueError):
                ia.check(rows)
        with self.assertRaises(ValueError):
            json.loads('{"ref":"U1","ref":"U2"}', object_pairs_hook=ia.unique)
