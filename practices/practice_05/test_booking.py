import unittest
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from booking import Table


class BookingTests(unittest.TestCase):
    def setUp(self):
        self.now = datetime(2026, 12, 25, 17)
        self.table = Table(lambda: self.now)

    def test_preparation(self):
        code, message = self.table.reserve("18:00", 2, "one")
        self.assertEqual(code, "OK")
        self.assertNotIn("19:30", self.table.available(2))
        self.assertIn("19:30", message)
        self.assertIn("20:00", message)
        self.assertEqual(self.table.reserve("19:30", 2, "two")[0], "TAKEN")
        self.assertEqual(self.table.reserve("20:00", 2, "three")[0], "OK")

    def test_reverse(self):
        self.table.reserve("20:00", 2, "one")
        self.assertNotIn("18:30", self.table.available(1))
        self.assertIn("18:00", self.table.available(1))

    def test_closing(self):
        self.assertEqual(self.table.available(4)[-1], "21:00")
        self.assertEqual(self.table.reserve("21:30", 4, "late")[0], "TIME")
        self.assertIn("23:00", self.table.reserve("21:00", 4, "end")[1])

    def test_every_pair(self):
        self.now = self.now.replace(hour=10)
        starts = [f"{m//60:02}:{m%60:02}" for m in range(720, 1261, 30)]
        for i, start in enumerate(starts):
            shop = Table(lambda: self.now)
            shop.reserve(start, 1, "initial")
            expected = [s for j, s in enumerate(starts) if abs(i-j) >= 4]
            self.assertEqual(shop.available(4), expected)
            for other in starts:
                probe = Table(lambda: self.now)
                probe.reserve(start, 1, "initial")
                self.assertEqual(probe.reserve(other, 4, "next")[0] == "OK", other in expected)

    def test_bounds(self):
        for size in (0, 5, True, 1.5):
            self.assertEqual(self.table.reserve("18:00", size, str(size))[0], "SIZE")
        for start in ("17:00", "16:30", "18:15"):
            self.assertEqual(self.table.reserve(start, 1, start)[0], "TIME")

    def test_retry(self):
        reply = self.table.reserve("18:00", 4, "a")
        self.assertEqual(reply, self.table.reserve("18:00", 4, "a"))
        self.assertEqual(self.table.reserve("20:00", 4, "a")[0], "KEY")
        self.assertIn("20:00", self.table.available(4))

    def test_race(self):
        def attempt(key):
            return self.table.reserve("18:00", 2, key)[0]
        with ThreadPoolExecutor(2) as pool:
            self.assertCountEqual(pool.map(attempt, ["a", "b"]), ["OK", "TAKEN"])

    def test_day(self):
        self.table.reserve("18:00", 2, "a")
        self.now = self.now.replace(hour=22)
        self.assertEqual(self.table.available(2), [])
        self.now = self.now.replace(day=26, hour=10)
        self.assertIn("18:00", self.table.available(2))
