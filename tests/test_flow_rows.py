"""Gig prep's Disk tab: its buttons wrap onto a new line instead of being cut off."""
import unittest

from sortero.screens.gig_set import flow_rows


class FlowRows(unittest.TestCase):
    def test_all_fit_on_one_line(self):
        self.assertEqual(flow_rows([120, 130, 150], 500, 8), [0, 0, 0])

    def test_the_last_wraps(self):
        # 120 + 8 + 130 + 8 = 266, and 150 more doesn't fit in 360
        self.assertEqual(flow_rows([120, 130, 150], 360, 8), [0, 0, 1])

    def test_each_on_its_own_line(self):
        self.assertEqual(flow_rows([200, 200, 200], 250, 8), [0, 1, 2])

    def test_too_wide_still_gets_a_line(self):
        self.assertEqual(flow_rows([400, 50], 300, 8), [0, 1])
        self.assertEqual(flow_rows([], 300, 8), [])


if __name__ == "__main__":
    unittest.main()
