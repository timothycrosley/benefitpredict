import io
import unittest

from scripts.discovery_brookdale import candidate, complete_lines


class BrookdaleTest(unittest.TestCase):
    def setUp(self):
        self.r = [""] * 24
        self.r[3:7] = ["470", "MS-DRG", "", "inpatient"]
        self.r[13] = "100.01"
        self.r[20:23] = ["case rate", "40", "120"]

    def test_case(self):
        self.assertEqual(candidate(self.r), ("MS-DRG-470", 10001))
        for index, value in [
            (1, "009"),
            (5, "25"),
            (7, "optional"),
            (14, "0.7"),
            (15, "algorithm"),
            (23, "conditional"),
            (13, "121"),
            (13, "0.5"),
            (13, "99.999"),
            (21, ""),
            (22, "NaN"),
            (6, "both"),
        ]:
            with self.subTest(index=index, value=value):
                other = self.r.copy()
                other[index] = value
                self.assertIsNone(candidate(other))

    def test_fee_schedule(self):
        self.r[3:7] = ["71046", "CPT", "", "both"]
        self.r[20] = "fee schedule"
        self.assertIsNone(candidate(self.r))
        self.r[1:3] = ["00123", "CDM"]
        self.assertEqual(candidate(self.r), ("71046", 10001))

    def test_fragment(self):
        line = ",".join(self.r).encode()
        self.assertEqual(
            list(complete_lines(io.BytesIO(b"junk\n" + line + b"\ntail"))),
            [(2, self.r)],
        )
        with self.assertRaises(ValueError):
            list(complete_lines(io.BytesIO(b"junk\nshort,line\ntail")))
