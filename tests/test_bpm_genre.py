"""Fix wrong BPMs: setting a track's genre there, and checking it again."""
import os
from unittest import mock

from mutagen.id3 import TBPM, TCON

from sortero import bpmfix, library
from sortero.screens import tidy
from sortero.tagio import Track
from tests.test_mikbpm import mp3
from tests.test_tagio import TempDir


def rec(root, path, genre, bpm):
    return library.Rec(path=path, rel=os.path.relpath(path, root), ext=".mp3",
                       artist="Art.ic", title="Relax", genre=genre, bpm=bpm)


class SettingTheGenre(TempDir):
    def setUp(self):
        super().setUp()
        self.root = self.path("coll")
        self.file = mp3(os.path.join(self.root, "a.mp3"),
                        TCON(encoding=3, text=["Electro"]), TBPM(encoding=3, text=["145"]))
        self.rec = rec(self.root, self.file, "Electro", "145")

    def test_writes_the_tag_and_checks_against_the_new_genre(self):
        seen = []

        def plan(recs, use_mixxx=True, log=print, progress=None):
            seen.extend((r.genre, bpmfix.genre_range(r)) for r in recs)
            return [], {"unclear": 0}

        with mock.patch.object(bpmfix, "plan", plan):
            failed, fixes, unclear = tidy.regenre(self.root, [self.rec], "Techno (Hypnotic)",
                                                  log=lambda m: None)
        self.assertEqual((failed, fixes, unclear), (set(), [], 0))
        self.assertEqual(Track(self.file).get("genre"), "Techno (Hypnotic)")
        self.assertEqual(self.rec.genre, "Techno (Hypnotic)")
        # 145 sits inside hypnotic techno's range, so the track has nothing to fix
        self.assertEqual(seen, [("Techno (Hypnotic)", ("Techno (Hypnotic)", (115, 160)))])

    def test_a_file_that_cant_be_written_keeps_its_genre_and_isnt_checked(self):
        with mock.patch.object(bpmfix, "plan") as plan, \
                mock.patch.object(Track, "save", return_value=False):
            failed, fixes, _ = tidy.regenre(self.root, [self.rec], "Techno (Hypnotic)",
                                            log=lambda m: None)
        self.assertEqual(failed, {self.file})
        self.assertEqual(self.rec.genre, "Electro")
        plan.assert_not_called()

    def test_the_fine_genres_are_offered(self):
        got = tidy.genre_choices()
        for g in ("Techno (Hypnotic)", "Techno (Hard)", "House", "Dance & Pop"):
            self.assertIn(g, got)
        self.assertEqual(got, sorted(got))


class OnTheScreen(TempDir):
    """The Genre box and Set on Fix wrong BPMs, with the listening mocked out."""

    def setUp(self):
        super().setUp()
        import tkinter as tk
        self.base = mock.patch("sortero.paths._base",
                               lambda kind: os.path.join(self.path("app"), kind))
        self.base.start()
        self.addCleanup(self.base.stop)
        from sortero import settings
        self.root = self.path("coll")
        for key, value in (("root", self.root), ("setup_complete", True),
                           ("check_updates_on_launch", False)):
            settings.set(key, value)
        from sortero.app import Sortero
        try:
            self.app = Sortero()
        except tk.TclError as e:
            self.skipTest(f"Tk can't open a window here ({e})")
        self.addCleanup(self.app.destroy)
        self.app.withdraw()
        self.recs = [rec(self.root, mp3(os.path.join(self.root, f"{n}.mp3")), "House", "93")
                     for n in "abc"]
        self.app.recs = self.recs
        self.app.show("bpm")
        self.s = self.app.screens["bpm"]
        self.s.fixes = [self.fix(r, "House") for r in self.recs]
        self.s._show()

    @staticmethod
    def fix(r, genre):
        f = bpmfix.Fix(r, genre, 140.0)
        f.tag = ("93", "124", 4 / 3)
        return f

    def wait(self):
        import time
        while self.app.task.running:
            self.app.update()
            time.sleep(0.01)
        self.app.update()

    def test_set_is_off_until_a_row_is_picked_and_picking_one_shows_its_genre(self):
        self.app.update()
        self.assertEqual(str(self.s.genre_btn.cget("state")), "disabled")
        rows = self.s.tv.get_children()
        self.s.tv.selection_set(rows[1])
        self.app.update()
        self.assertEqual(str(self.s.genre_btn.cget("state")), "normal")
        self.assertEqual(self.s.genre_var.get(), "House")
        self.assertIn("Checked as House, where 112–135 BPM is usual.",
                      self.s.listen.cget("text"))

    def test_the_list_and_the_box_show_the_tag_not_sortero_s_name_for_it(self):
        for f in self.s.fixes:
            f.rec.genre, f.genre = "Dub Techno", "Techno (Hypnotic)"
        self.s._show()
        rows = self.s.tv.get_children()
        self.assertEqual(self.s.tv.set(rows[0], "genre"), "Dub Techno")
        self.s.tv.selection_set(rows[0])
        self.app.update()
        self.assertEqual(self.s.genre_var.get(), "Dub Techno")

    def test_setting_a_genre_sortero_files_elsewhere_says_so(self):
        c = self.recs[2]
        self.s.tv.selection_set(self.s.tv.get_children()[2])
        self.app.update()
        self.s.genre_var.set("Dub Techno")
        again = self.fix(c, "Techno (Hypnotic)")
        with mock.patch.object(tidy, "regenre", return_value=(set(), [again], 0)), \
                mock.patch("sortero.screens.tidy.messagebox.askyesno", return_value=True):
            self.s.set_genre()
            self.wait()
        self.assertIn("Dub Techno counts as Techno (Hypnotic) here, so it's checked "
                      "against 115–160 BPM", self.s.result.cget("text"))

    def test_tracks_fine_for_their_new_genre_leave_and_the_rest_are_rechecked(self):
        a, b, c = self.recs
        rows = self.s.tv.get_children()
        self.s.tv.selection_set(rows[0], rows[2])
        self.app.update()
        self.s.genre_var.set("Techno (Hypnotic)")
        again = self.fix(c, "Techno (Hypnotic)")
        with mock.patch.object(tidy, "regenre", return_value=(set(), [again], 0)) as rg, \
                mock.patch("sortero.screens.tidy.messagebox.askyesno", return_value=True):
            self.s.set_genre()
            self.wait()
        self.assertEqual(rg.call_args.args[1:3], ([a, c], "Techno (Hypnotic)"))
        # a was fine at hypnotic techno's tempos; b untouched; c found again, in place
        self.assertEqual([f.rec for f in self.s.fixes], [b, c])
        self.assertIs(self.s.fixes[1], again)
        self.assertEqual(len(self.s.tv.get_children()), 2)
        self.assertIn("1 track still to fix", self.s.result.cget("text"))
        self.assertIn("1 has a usual BPM", self.s.result.cget("text"))

    def test_a_track_that_couldnt_be_written_stays_as_it_was(self):
        a = self.recs[0]
        self.s.tv.selection_set(self.s.tv.get_children()[0])
        self.app.update()
        self.s.genre_var.set("Techno (Hypnotic)")
        before = self.s.fixes[0]
        with mock.patch.object(tidy, "regenre", return_value=({a.path}, [], 0)), \
                mock.patch("sortero.screens.tidy.messagebox.askyesno", return_value=True):
            self.s.set_genre()
            self.wait()
        self.assertIs(self.s.fixes[0], before)
        self.assertIn("1 file couldn't be written", self.s.result.cget("text"))


class WhatTheListSays(TempDir):
    def fix(self, genre_tag, category):
        r = rec(self.path("c"), self.path("c/a.mp3"), genre_tag, "110")
        return bpmfix.Fix(r, category, 140.0)

    def test_the_column_shows_the_tag_as_written(self):
        self.assertEqual(tidy.genre_shown(self.fix("Dub Techno", "Techno (Hypnotic)")),
                         "Dub Techno")

    def test_with_no_tag_it_says_the_genre_came_from_the_folder(self):
        self.assertEqual(tidy.genre_shown(self.fix(None, "Techno (Hypnotic)")),
                         "Techno (Hypnotic) (from its folder)")
        self.assertEqual(tidy.genre_shown(self.fix("  ", "Unsorted")), "no genre")

    def test_it_says_what_a_genre_is_checked_as(self):
        self.assertEqual(tidy.checked_as(self.fix("Dub Techno", "Techno (Hypnotic)")),
                         "Dub Techno is checked as Techno (Hypnotic), where 115–160 BPM "
                         "is usual.")
        self.assertEqual(tidy.checked_as(self.fix("Techno (Hypnotic)", "Techno (Hypnotic)")),
                         "Checked as Techno (Hypnotic), where 115–160 BPM is usual.")
        self.assertIn("from its folder", tidy.checked_as(self.fix(None, "House")))
