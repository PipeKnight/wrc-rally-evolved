from unittest import TestCase
from measure_fields import measure


def sample(field, stamp, shapes, pid=1):
    return f"{stamp}  {pid}  37 I PS2Pilot: frame {field} shapes {shapes}\n"


class FieldTest(TestCase):
    def setUp(self):
        self.a = sample(100, "12-19 23:59:58.000", 100)
        self.b = sample(200, "12-20 00:00:00.500", 110)
        self.c = sample(300, "12-20 00:00:03.000", 140)

    def test_window(self):
        result = measure(["header", self.a, self.b, self.c], 100, 300, 50)
        self.assertEqual(result["fields_per_second"], 40)
        self.assertEqual(result["percent_of_target"], 80)
        self.assertEqual(result["shapes"], 40)
        self.assertEqual(measure([self.a, self.b, self.c], 200, 300, 60)["shapes"], 30)

    def test_reject_bad_evidence(self):
        for rows in ([self.a, self.c], [self.a, self.b, self.b, self.c],
                     [self.a, self.b, sample(300, "12-20 00:00:03.000", 140, 2)],
                     [self.a, self.b, sample(300, "12-20 00:00:03.000", 110)],
                     [self.a, self.b, sample(300, "12-20 00:00:00.000", 140)]):
            with self.assertRaises(ValueError):
                measure(rows, 100, 300, 60)
