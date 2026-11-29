"""Set designer's arc: block widths, and what pointing at a block or a join says."""
import unittest

from sortero import nextup
from sortero.library import Rec
from sortero.screens import set_arc as A


class Widths(unittest.TestCase):
    def test_by_length(self):
        self.assertEqual(A.widths([300, 600], 904, gap=4), [300.0, 600.0])

    def test_least(self):
        w = A.widths([10, 1000, 1000], 500, gap=0, least=56)
        self.assertEqual(w[0], 56)
        self.assertAlmostEqual(sum(w), 500)
        self.assertAlmostEqual(w[1], w[2])

    def test_unknown_length_takes_the_average(self):
        self.assertEqual(A.widths([300, None, 300], 900, gap=0), [300.0, 300.0, 300.0])
        self.assertEqual(A.widths([None, None], 200, gap=0), [100.0, 100.0])

    def test_too_many_to_fit_scrolls(self):
        self.assertEqual(A.widths([300] * 40, 800), [56.0] * 40)
        self.assertEqual(A.widths([], 800), [])


class Dropping(unittest.TestCase):
    XS = [(0, 100), (110, 210), (220, 320), (330, 430)]     # middles 50, 160, 270, 380

    def test_where_a_dragged_block_lands(self):
        self.assertEqual(A.drop_index(self.XS, 10, 2), 0)        # before the first
        self.assertEqual(A.drop_index(self.XS, 100, 2), 1)       # between #1 and #2
        self.assertEqual(A.drop_index(self.XS, 300, 0), 2)       # past #3, so 3rd
        self.assertEqual(A.drop_index(self.XS, 999, 0), 3)       # the end
        self.assertEqual(A.drop_index(self.XS, 265, 2), 2)       # where it was: stays

    def test_its_own_place_doesnt_count(self):
        # dragged right, it stays until past the next block's middle
        self.assertEqual(A.drop_index(self.XS, 260, 1), 1)
        self.assertEqual(A.drop_index(self.XS, 280, 1), 2)       # past the next middle


class Words(unittest.TestCase):
    def test_about_a_track(self):
        r = Rec("/c/a.mp3", "a.mp3", artist="Ana", title="Harbour", key="1B", bpm="120",
                energylevel="5", duration=372.0)
        self.assertEqual(A.about(2, r), "#3 Ana - Harbour  ·  1B  ·  120 BPM  ·  "
                                        "energy 5  ·  6:12")
        bare = Rec("/c/b.mp3", "b.mp3", title="Gone")
        self.assertIn("no key  ·  no BPM  ·  no energy rating", A.about(0, bare))

    def test_about_a_join(self):
        f = nextup.Fit(0.2, 0, 1, 1, reasons=["Key clash (8A → 2B)"])
        self.assertEqual(A.about_join(1, "Clash", f), "#1 into #2: Clash. Key clash (8A → 2B)")
        self.assertEqual(A.about_join(3, "Smooth", None), "#3 into #4: Smooth")

    def test_fit_text(self):
        class Font:             # a letter is 10 pixels
            measure = staticmethod(lambda s: 10 * len(s))
        self.assertEqual(A.fit_text("Harbour", Font, 100), "Harbour")
        self.assertEqual(A.fit_text("Harbour", Font, 40), "Har…")
        self.assertEqual(A.fit_text("Harbour", Font, 5), "")
        self.assertEqual(A.fit_text(None, Font, 100), "")


if __name__ == "__main__":
    unittest.main()
