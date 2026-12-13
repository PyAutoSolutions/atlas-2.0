"""Tests for the buggy example project. test_mean FAILS until the bug is fixed."""
import unittest

from stats import mean, total


class TestStats(unittest.TestCase):
    def test_total(self):
        self.assertEqual(total([1, 2, 3]), 6)

    def test_mean(self):
        self.assertEqual(mean([10, 20, 30]), 20.0)

    def test_mean_single(self):
        self.assertEqual(mean([5]), 5.0)

    def test_mean_empty_raises(self):
        with self.assertRaises(ValueError):
            mean([])


if __name__ == "__main__":
    unittest.main()
