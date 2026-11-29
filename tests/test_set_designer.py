"""Set designer, driven as you would: search, add, reorder, order, save, send to Gig prep."""
import os, shutil, tempfile, time, tkinter as tk, unittest
from unittest import mock

from mutagen.id3 import ID3, TBPM, TCON, TIT2, TKEY, TPE1, TXXX

from sortero import library, playlists
from sortero.gig import sources

# (artist, title, key, bpm, energy)
TRACKS = [("Ana Lusk", "Harbour", "8A", 124, 5),
          ("Ana Lusk", "Slow Tide", "8A", 124, 6),
          ("Dagny Holt", "Fracture Line", "9A", 125, 7),
          ("Halden Voss", "Subgrid", "2B", 138, 9),
          ("Juno Farrow", "Glasshouse", "8B", 124, 6),
          ("Kepler Vale", "Ninth Hour", "7A", 123, 4),
          ("Mira Sol", "Low Sun", "2A", 124, 5)]


def write(root, artist, title, key, bpm, energy):
    p = os.path.join(root, "Techno", f"{artist} - {title}.mp3")
    os.makedirs(os.path.dirname(p), exist_ok=True)
    t = ID3()
    for f in (TPE1(encoding=3, text=[artist]), TIT2(encoding=3, text=[title]),
              TKEY(encoding=3, text=[key]), TBPM(encoding=3, text=[str(bpm)]),
              TCON(encoding=3, text=["Techno"]),
              TXXX(encoding=3, desc="EnergyLevel", text=[str(energy)])):
        t.add(f)
    t.save(p)
    return p


class SetDesigner(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.mkdtemp(prefix="sortero-sets-")
        # Sortero's settings and journals go here, not to the real ones
        cls.base = mock.patch("sortero.paths._base",
                              lambda kind: os.path.join(cls.tmp, "app-" + kind))
        cls.base.start()
        cls.root = os.path.join(cls.tmp, "DJ Collection")
        cls.paths = {(a, t): write(cls.root, a, t, k, b, e) for a, t, k, b, e in TRACKS}
        from sortero import settings
        for key, value in (("root", cls.root), ("setup_complete", True),
                           ("check_updates_on_launch", False)):
            settings.set(key, value)
        from sortero.app import Sortero
        try:
            cls.app = Sortero()
        except tk.TclError as e:                  # no display to open a window on
            cls.base.stop()
            shutil.rmtree(cls.tmp, ignore_errors=True)
            raise unittest.SkipTest(f"Tk can't open a window here ({e})")
        cls.app.withdraw()
        cls.app.recs = library.scan(cls.root)
        cls.app.health = library.health(cls.app.recs)

    @classmethod
    def tearDownClass(cls):
        cls.app.destroy()
        cls.base.stop()
        shutil.rmtree(cls.tmp, ignore_errors=True)

    def setUp(self):
        self.wait()         # a re-read of the collection a test started, say
        # Playlists count as history, so one test's saved set mustn't lift another's
        shutil.rmtree(playlists.playlist_dir(self.root), ignore_errors=True)
        self.sd = self.app.screens["sets"]
        self.app.show("sets")
        self.sd.set = []
        self.sd.search_var.set("")
        self.sd.direction.set("any")
        self.sd.history = None
        self.sd.player.clear()
        self.sd.listening = None
        self.sd.light_keys.set(False)
        self.sd.journey_on.set(False)
        self.sd.stages = None
        self.sd.shown_var.set(15)
        self.sd.open_tab("lists")
        self.sd._changed(keep_undo=False)

    # ---------------------------------------------------------- helpers
    def rec(self, artist, title):
        p = os.path.normcase(self.paths[(artist, title)])
        return next(r for r in self.app.recs if os.path.normcase(r.path) == p)

    def titles(self):
        return [r.title for r in self.sd.set]

    def suggested(self):
        return [self.sd.rows[i][0].title for i in self.sd.next_tv.get_children()]

    def search(self, text):
        self.sd.search_var.set(text)
        self.sd.refresh_next()          # what the debounce would run

    def wait(self):
        while self.app.task.running:
            self.app.update()
            time.sleep(0.01)
        self.app.update()

    # ---------------------------------------------------------- tests
    def test_an_empty_set_says_how_to_start(self):
        self.assertEqual(self.suggested(), [])
        self.assertIn("Search for a track to start", self.sd.why.cget("text"))
        self.assertEqual(str(self.sd.bar.primary.cget("state")), "disabled")

    def test_search_then_add_starts_the_set_and_suggestions_follow(self):
        self.search("harbour")
        self.assertEqual(self.suggested(), ["Harbour"])
        self.sd.add_selected(first=True)
        self.assertEqual(self.titles(), ["Harbour"])
        self.assertEqual(self.sd.search_var.get(), "")
        got = self.suggested()
        # Same key and tempo first; the clashing 2B at 138 is left out; Harbour isn't
        # suggested after itself.
        self.assertEqual(got[0], "Slow Tide")
        self.assertNotIn("Subgrid", got)
        self.assertNotIn("Harbour", got)
        self.assertIn("What fits after “Ana Lusk - Harbour”", self.sd.next_label.cget("text"))

    def test_search_ranks_by_fit_after_the_last_track(self):
        self.sd.add(self.rec("Ana Lusk", "Harbour"))
        self.search("a")            # matches nearly everything
        got = self.suggested()
        self.assertEqual(got[0], "Slow Tide")
        self.assertEqual(got[-1], "Subgrid")
        self.assertNotIn("Harbour", got)

    def test_show_more_adds_the_next_lot(self):
        self.sd.add(self.rec("Ana Lusk", "Harbour"))
        all_of_them = len(self.suggested())         # under 15 in this small collection
        self.assertGreater(all_of_them, 2)
        self.sd.shown_var.set(1)                     # a small lot, to see it page
        self.sd._shown_changed()
        self.assertEqual(len(self.suggested()), 1)
        self.assertEqual(self.sd.more_link.winfo_manager(), "pack")
        self.sd.show_more()
        self.assertEqual(len(self.suggested()), 2)
        self.sd._select_quietly(self.sd.next_tv, "1")
        self.sd.show_more()
        self.assertEqual(len(self.suggested()), 3)
        self.assertEqual(self.sd.next_tv.selection(), ("1",))     # your place is kept
        while self.sd.more_link.winfo_manager():
            self.sd.show_more()
        self.assertEqual(len(self.suggested()), all_of_them)
        # another track selected starts again from the first lot
        self.sd.add(self.rec("Ana Lusk", "Slow Tide"))
        self.assertEqual(len(self.suggested()), 1)

    def test_how_many_show_is_remembered(self):
        from sortero import settings
        self.sd.add(self.rec("Ana Lusk", "Harbour"))
        self.sd.shown_var.set(30)
        self.sd._shown_changed()
        self.assertEqual(settings.get("set_designer")["shown"], 30)
        self.assertEqual(self.sd.more_link.winfo_manager(), "")    # all of them fit
        self.sd.shown_var.set(15)
        self.sd._shown_changed()

    def test_the_energy_direction_changes_the_order(self):
        self.sd.add(self.rec("Ana Lusk", "Slow Tide"))      # 8A, energy 6
        self.sd.direction.set("build")
        self.sd.refresh_next()
        build = self.suggested()
        self.sd.direction.set("drop")
        self.sd.refresh_next()
        drop = self.suggested()
        self.assertLess(build.index("Fracture Line"), build.index("Harbour"))
        self.assertLess(drop.index("Harbour"), drop.index("Fracture Line"))

    def test_add_goes_after_the_selected_track(self):
        for t in (("Ana Lusk", "Harbour"), ("Dagny Holt", "Fracture Line")):
            self.sd.add(self.rec(*t))
        self.sd.set_tv.selection_set("0")
        self.sd.refresh_next()
        self.assertIn("after “Ana Lusk - Harbour”", self.sd.next_label.cget("text"))
        first = self.suggested()[0]
        self.sd.add_selected()
        self.assertEqual(self.titles(), ["Harbour", first, "Fracture Line"])

    def test_a_track_goes_in_once(self):
        r = self.rec("Ana Lusk", "Harbour")
        self.sd.add(r)
        self.sd.add(r)
        self.assertEqual(self.titles(), ["Harbour"])
        self.assertIn("already in your set", self.sd.why.cget("text"))

    def test_move_and_remove(self):
        for t in (("Ana Lusk", "Harbour"), ("Ana Lusk", "Slow Tide"), ("Juno Farrow", "Glasshouse")):
            self.sd.add(self.rec(*t))
        self.sd.set_tv.selection_set("2")
        self.sd.move(-1)
        self.assertEqual(self.titles(), ["Harbour", "Glasshouse", "Slow Tide"])
        self.assertEqual(self.sd.set_tv.selection(), ("1",))
        self.sd.remove()
        self.assertEqual(self.titles(), ["Harbour", "Slow Tide"])

    def test_blends_are_marked(self):
        for t in (("Ana Lusk", "Harbour"), ("Ana Lusk", "Slow Tide"), ("Halden Voss", "Subgrid")):
            self.sd.add(self.rec(*t))
        words = [self.sd.set_tv.set(i, "blend") for i in self.sd.set_tv.get_children()]
        self.assertEqual(words, ["", "Smooth", "Clash"])
        self.assertIn("1 rough blend", self.sd.set_label.cget("text"))

    def test_the_arc_marks_the_same_blends_as_the_list(self):
        for t in (("Ana Lusk", "Harbour"), ("Ana Lusk", "Slow Tide"), ("Halden Voss", "Subgrid")):
            self.sd.add(self.rec(*t))
        self.assertEqual([r.title for r in self.sd.arc.recs], self.titles())
        self.assertEqual(self.sd.arc.words, ["Smooth", "Clash"])
        # Key matters less changes the arc with the list
        self.sd.light_keys.set(True)
        self.sd._style_changed()
        words = [self.sd.set_tv.set(i, "blend") for i in self.sd.set_tv.get_children()]
        self.assertEqual(self.sd.arc.words, words[1:])

    def test_dragging_a_block_moves_the_track(self):
        for t in (("Ana Lusk", "Harbour"), ("Ana Lusk", "Slow Tide"), ("Halden Voss", "Subgrid")):
            self.sd.add(self.rec(*t))
        self.sd.move_to(0, 2)                   # what dropping block #1 after #3 does
        self.assertEqual(self.titles(), ["Slow Tide", "Subgrid", "Harbour"])
        self.assertEqual(self.sd.set_tv.selection(), ("2",))
        self.assertEqual([r.title for r in self.sd.arc.recs], self.titles())
        self.assertEqual(self.sd.arc.words, [self.sd.set_tv.set(i, "blend")
                                             for i in ("1", "2")])
        self.sd.move_to(2, 2)                   # dropped where it was
        self.assertEqual(self.titles(), ["Slow Tide", "Subgrid", "Harbour"])

    def test_the_arc_has_its_own_tab(self):
        for t in (("Ana Lusk", "Harbour"), ("Halden Voss", "Subgrid")):
            self.sd.add(self.rec(*t))
        self.sd.open_tab("arc")
        self.app.update()
        self.assertTrue(self.sd.arc_page.winfo_ismapped() or
                        self.sd.arc_page.winfo_manager() == "pack")
        self.assertEqual(self.sd.lists_page.winfo_manager(), "")
        self.assertIn("2 tracks", self.sd.arc_label.cget("text"))
        self.sd._arc_pick(1)
        self.app.update()
        self.assertIn("Into #2 from #1: Clash", self.sd.arc_note.cget("text"))
        self.assertEqual(str(self.sd.earlier_btn.cget("state")), "normal")
        self.assertEqual(str(self.sd.later_btn.cget("state")), "disabled")
        self.sd.open_tab("lists")
        self.assertEqual(self.sd.arc_page.winfo_manager(), "")

    def test_colours_tk_knows_come_back_as_hex(self):
        from sortero import ui
        self.assertEqual(ui.hex_of(self.app, "#1d1d1f"), "#1d1d1f")
        self.assertEqual(ui.hex_of(self.app, "white"), "#ffffff")
        self.assertRegex(ui.hex_of(self.app, ui.c("card")), r"^#[0-9a-f]{6}$")

    def test_clicking_a_block_selects_the_track(self):
        for t in (("Ana Lusk", "Harbour"), ("Halden Voss", "Subgrid")):
            self.sd.add(self.rec(*t))
        self.sd._arc_pick(1)
        self.app.update()
        self.assertEqual(self.sd.set_tv.selection(), ("1",))
        self.assertEqual(self.sd.arc.selected, {1})
        self.assertIn("Into #2 from #1: Clash", self.sd.blend_note.cget("text"))
        self.assertEqual(self.loaded(), "Halden Voss - Subgrid.mp3")
        self.assertEqual(self.titles(), ["Harbour", "Subgrid"])      # it only shows

    def test_order_then_undo(self):
        for t in (("Kepler Vale", "Ninth Hour"), ("Dagny Holt", "Fracture Line"),
                  ("Ana Lusk", "Harbour"), ("Ana Lusk", "Slow Tide")):
            self.sd.add(self.rec(*t))
        before = self.titles()
        self.sd.shape_var.set("Build up")
        self.sd.keep_first.set(False)
        self.sd.order_set()
        self.wait()
        energies = [r.energy for r in self.sd.set]
        self.assertEqual(energies, sorted(energies))
        self.assertEqual(str(self.sd.undo_btn.cget("state")), "normal")
        self.sd.undo_order()
        self.assertEqual(self.titles(), before)

    def test_keep_the_opener(self):
        for t in (("Halden Voss", "Subgrid"), ("Ana Lusk", "Harbour"),
                  ("Ana Lusk", "Slow Tide"), ("Dagny Holt", "Fracture Line")):
            self.sd.add(self.rec(*t))
        self.sd.shape_var.set("Build up")
        self.sd.keep_first.set(True)
        self.sd.order_set()
        self.wait()
        self.assertEqual(self.titles()[0], "Subgrid")

    def test_save_as_playlist_and_replace(self):
        for t in (("Ana Lusk", "Harbour"), ("Ana Lusk", "Slow Tide")):
            self.sd.add(self.rec(*t))
        with mock.patch("sortero.screens.set_designer.simpledialog.askstring",
                        return_value="Friday warmup") as asked:
            self.assertEqual(self.sd.save(), "Friday warmup")
        # it says where the playlist goes, and where it went, with Show
        folder = playlists.playlist_dir(self.root)
        self.assertIn(os.path.basename(folder), asked.call_args[0][1])
        self.assertIn("_Playlists", self.sd.order_note.cget("text"))
        self.assertEqual(self.sd.saved_link.winfo_manager(), "pack")
        self.assertEqual(self.sd.saved_path,
                         os.path.join(folder, "Friday warmup.m3u8"))
        with mock.patch("sortero.screens.set_designer.paths.reveal") as reveal:
            self.sd.show_saved()
        reveal.assert_called_once_with(self.sd.saved_path)
        got = playlists.entries(self.root, "Friday warmup")
        self.assertEqual([os.path.normcase(p) for p in got],
                         [os.path.normcase(r.path) for r in self.sd.set])
        self.sd.add(self.rec("Juno Farrow", "Glasshouse"))
        self.assertEqual(self.sd.saved_link.winfo_manager(), "")     # the set changed since
        with mock.patch("sortero.screens.set_designer.simpledialog.askstring",
                        return_value="Friday warmup"), \
                mock.patch("sortero.screens.set_designer.messagebox.askyesno",
                           return_value=True) as ask:
            self.sd.save()
        self.assertIn("Replace it", ask.call_args[0][1])
        self.assertEqual(len(playlists.entries(self.root, "Friday warmup")), 3)

    def test_saved_playlists_count_as_history(self):
        a, b = self.rec("Ana Lusk", "Harbour"), self.rec("Halden Voss", "Subgrid")
        playlists.write(self.root, "Odd pair", [a.path, b.path])
        self.sd.history = None
        self.sd.add(a)
        self.assertIn("Subgrid", self.suggested())      # a clash, but you've paired them

    def test_send_to_gig_prep_saves_and_adds(self):
        self.sd.add(self.rec("Ana Lusk", "Harbour"))
        picker = self.app.screens["gig"].picker
        with mock.patch("sortero.screens.set_designer.simpledialog.askstring",
                        return_value="For the gig"), \
                mock.patch("sortero.screens.set_designer.messagebox.askyesno",
                           return_value=False), \
                mock.patch.object(picker, "take", return_value=True) as take:
            self.sd.send_to_gig()
        src = take.call_args[0][0]
        self.assertEqual((src.kind, src.name), (sources.SORTERO, "For the gig"))

    def test_start_from_a_playlist(self):
        a, b = self.rec("Ana Lusk", "Harbour"), self.rec("Dagny Holt", "Fracture Line")
        gone = os.path.join(self.root, "Techno", "Nobody - Gone.mp3")
        playlists.write(self.root, "Peak", [a.path, gone, b.path])
        src = sources.Source(sources.SORTERO, playlists.playlist_dir(self.root), "Peak")
        self.sd._take_playlist(src, replace=True)
        self.assertEqual(self.titles(), ["Harbour", "Fracture Line"])
        self.assertIn("1 not in your collection", self.sd.order_note.cget("text"))
        self.sd._take_playlist(src, replace=False)          # nothing twice
        self.assertEqual(self.titles(), ["Harbour", "Fracture Line"])

    # ---------------------------------------------------------- listening
    def pick(self, tv, iid):
        """Select a row as you would: by hand, not by the list itself."""
        self.sd._by_hand(tv)
        tv.selection_set(iid)
        self.app.update()

    def loaded(self):
        return os.path.basename(self.sd.player.path) if self.sd.player.path else None

    def test_picking_a_suggestion_loads_it_from_the_body(self):
        r = self.rec("Ana Lusk", "Harbour")
        for x in self.app.recs:
            x.duration = 300.0
        self.sd.add(r)
        self.app.update()
        first = self.sd.rows["0"][0]
        # The list selected its first row by itself: nothing changes in the player
        self.assertIsNone(self.loaded())
        self.pick(self.sd.next_tv, "1")
        second = self.sd.rows["1"][0]
        self.assertEqual(self.sd.player.path, second.path)
        self.assertIn(f"Listening to {second.display}", self.sd.listen_label.cget("text"))
        self.assertAlmostEqual(self.sd.player.pos.get(), 90.0)    # 30% in: past the intro
        self.pick(self.sd.next_tv, "0")
        self.assertEqual(self.sd.player.path, first.path)

    def test_picking_a_track_in_the_set_loads_it(self):
        for t in (("Ana Lusk", "Harbour"), ("Dagny Holt", "Fracture Line")):
            self.sd.add(self.rec(*t))
        self.app.update()
        self.pick(self.sd.set_tv, "0")
        self.assertEqual(self.loaded(), "Ana Lusk - Harbour.mp3")
        # the suggestions follow the new track, but don't take the player
        self.assertIn("after “Ana Lusk - Harbour”", self.sd.next_label.cget("text"))
        self.assertEqual(self.loaded(), "Ana Lusk - Harbour.mp3")

    def test_adding_what_you_hear_keeps_it_playing(self):
        self.sd.add(self.rec("Ana Lusk", "Harbour"))
        self.app.update()
        self.pick(self.sd.next_tv, "0")
        heard = self.sd.player.path
        with mock.patch.object(self.sd.player, "load") as load:
            self.sd.add_selected()
            self.app.update()
        load.assert_not_called()
        self.assertEqual(self.sd.player.path, heard)

    def test_jumps_to_intro_body_and_outro(self):
        r = self.rec("Ana Lusk", "Harbour")
        r.duration = 400.0
        with mock.patch("sortero.preview.can_seek", return_value=True):
            self.sd.listen_to(r)
        for where, at in (("outro", 340.0), ("intro", 0.0), ("body", 120.0)):
            with self.subTest(where=where):
                self.sd.jump_to(where)
                self.assertAlmostEqual(self.sd.player.pos.get(), at)

    def test_space_plays_and_pauses(self):
        self.sd.listen_to(self.rec("Ana Lusk", "Harbour"))
        with mock.patch.object(self.sd.player, "toggle") as toggle:
            for tv in (self.sd.set_tv, self.sd.next_tv):
                self.assertEqual(self.sd.play_pause(), "break")
        self.assertEqual(toggle.call_count, 2)
        self.assertIn("<Key-space>", self.sd.next_tv.bind())

    def test_leaving_the_screen_stops_playing(self):
        self.sd.listen_to(self.rec("Ana Lusk", "Harbour"))
        with mock.patch.object(self.sd.player, "stop") as stop:
            self.app.show("library")
        stop.assert_called()
        self.app.show("sets")

    def test_the_set_is_remembered(self):
        for t in (("Ana Lusk", "Harbour"), ("Juno Farrow", "Glasshouse")):
            self.sd.add(self.rec(*t))
        self.sd.set = []
        self.sd._loaded_for = None          # as after a restart
        self.sd.shown()
        self.assertEqual(self.titles(), ["Harbour", "Glasshouse"])

    def test_selecting_a_track_says_why_its_blend_is_rough(self):
        for t in (("Ana Lusk", "Harbour"), ("Halden Voss", "Subgrid")):
            self.sd.add(self.rec(*t))
        self.sd.set_tv.selection_set("1")
        self.app.update()
        note = self.sd.blend_note.cget("text")
        self.assertIn("Into #2 from #1: Clash", note)
        self.assertIn("Key clash (8A → 2B)", note)
        self.assertIn("Tempo jump (124 → 138 BPM)", note)
        self.assertIn("Find a bridge", note)
        self.assertIn("1 key clash, 1 tempo jump", self.sd.set_label.cget("text"))

    def test_key_matters_less(self):
        for t in (("Ana Lusk", "Harbour"), ("Mira Sol", "Low Sun")):
            self.sd.add(self.rec(*t))
        # 8A -> 2A is a key clash, at the same tempo
        self.assertEqual(self.sd.set_tv.set("1", "blend"), "Clash")
        self.sd.light_keys.set(True)
        self.sd._style_changed()
        self.assertNotEqual(self.sd.set_tv.set("1", "blend"), "Clash")

    def test_find_a_bridge_and_add_it(self):
        for t in (("Kepler Vale", "Ninth Hour"), ("Dagny Holt", "Fracture Line")):
            self.sd.add(self.rec(*t))
        # 7A -> 9A: two steps. Harbour or Slow Tide (8A) sit between.
        self.sd.set_tv.selection_set("1")
        self.app.update()
        self.sd.find_bridge()
        self.wait()
        self.assertEqual(self.sd.bridging, 1)
        self.assertIn("Bridges from #1 to #2", self.sd.next_label.cget("text"))
        first = self.sd.rows["0"][0].tracks[0].title
        self.assertIn(first, ("Harbour", "Slow Tide"))
        self.sd.add_selected()
        self.assertEqual(self.titles(), ["Ninth Hour", first, "Fracture Line"])
        self.assertIsNone(self.sd.bridging)

    def test_genre_journey_is_shown_and_remembered(self):
        for t in (("Ana Lusk", "Harbour"), ("Juno Farrow", "Glasshouse")):
            self.sd.add(self.rec(*t))
        self.sd.journey_on.set(True)
        self.sd._style_changed()
        self.assertIn("Techno · 2", self.sd.journey_label.cget("text"))
        self.sd._set_stages(None)
        self.sd.set, self.sd._loaded_for = [], None
        self.sd.journey_on.set(False)
        self.sd.shown()
        self.assertTrue(self.sd.journey_on.get())

    def test_undo_order_keeps_later_edits(self):
        for t in (("Kepler Vale", "Ninth Hour"), ("Dagny Holt", "Fracture Line"),
                  ("Ana Lusk", "Harbour"), ("Ana Lusk", "Slow Tide")):
            self.sd.add(self.rec(*t))
        before = self.titles()
        self.sd.shape_var.set("Build up")
        self.sd.keep_first.set(False)
        self.sd.order_set()
        self.wait()
        self.sd.add(self.rec("Juno Farrow", "Glasshouse"))      # after Fracture Line, last
        self.assertEqual(str(self.sd.undo_btn.cget("state")), "normal")
        self.sd.undo_order()
        # Back in the old order, Glasshouse still after the track it followed
        self.assertEqual(self.titles(), ["Ninth Hour", "Fracture Line", "Glasshouse",
                                         "Harbour", "Slow Tide"])
        self.assertEqual(str(self.sd.undo_btn.cget("state")), "disabled")


if __name__ == "__main__":
    unittest.main()
