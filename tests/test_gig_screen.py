"""Gig prep's stick steps: the Eject and Format buttons, in a real (hidden) window."""
import os, shutil, tempfile, tkinter as tk, unittest
from unittest import mock

from sortero import settings
from sortero.gig import convert as C, disks
from tests.test_checklist import item


class GigWindow(unittest.TestCase):
    """Gig prep in a real (hidden) window, with one checked track that's ready."""
    @classmethod
    def setUpClass(cls):
        cls.root = tempfile.mkdtemp(prefix="sortero-gig-")
        for key, value in (("root", cls.root), ("setup_complete", True),
                           ("check_updates_on_launch", False)):
            settings.set(key, value)
        from sortero.app import Sortero
        try:
            cls.app = Sortero()
        except tk.TclError as e:                  # no display to open a window on
            raise unittest.SkipTest(f"Tk can't open a window here ({e})")
        cls.app.withdraw()
        cls.gig = cls.app.screens["gig"]
        cls.gig.state.items = [item(C.READY)]
        cls.gig.state.copied = True

    @classmethod
    def tearDownClass(cls):
        app = getattr(cls, "app", None)
        if app:
            app.destroy()
        shutil.rmtree(cls.root, ignore_errors=True)


class StickTools(GigWindow):
    def setUp(self):
        patch = mock.patch.object(self.gig, "_stick_status", return_value=(True, "“GIG”."))
        patch.start()
        self.addCleanup(patch.stop)

    def tools(self, which):
        self.gig.open(which)
        self.app.update_idletasks()
        w = getattr(self.gig, f"{which}_w")
        return {k: w[k].cget("text") for k in ("eject", "format", "quick")
                if w[k].winfo_manager()}

    def test_both_stick_steps_can_eject_and_format(self):
        from sortero.gig import formatting
        for which in ("main", "backup"):
            shown = self.tools(which)
            self.assertEqual(shown["eject"], "Eject a stick…", which)
            if formatting.available():
                self.assertEqual(shown["format"], "Format a stick as FAT32…", which)

    def test_the_steps_own_stick_is_named_when_its_plugged_in(self):
        with mock.patch.object(self.gig, "_mount", return_value="/Volumes/GIG"):
            self.assertEqual(self.tools("backup")["eject"], "Eject “GIG”")
            with mock.patch.object(disks, "eject", return_value="") as eject:
                self.gig.eject_stick("backup")
            eject.assert_called_once_with("/Volumes/GIG")

    def test_not_while_sortero_is_writing(self):
        with mock.patch.object(self.gig, "_mount", return_value="/Volumes/GIG"), \
                mock.patch.object(self.app.task, "running", True), \
                mock.patch("sortero.screens.gig.messagebox") as box, \
                mock.patch.object(disks, "eject") as eject:
            self.gig.eject_stick("main")
        eject.assert_not_called()
        box.showinfo.assert_called_once()

    def test_never_the_drive_with_the_music(self):
        music = disks.mount_point(self.root)
        with mock.patch.object(self.gig, "_mount", return_value=None), \
                mock.patch("sortero.screens.gig.filedialog.askdirectory",
                           return_value=os.path.join(self.root, "x")), \
                mock.patch("sortero.screens.gig.messagebox") as box, \
                mock.patch.object(disks, "eject") as eject:
            self.gig.eject_stick("main")
        eject.assert_not_called()
        self.assertIn("won't eject", box.showwarning.call_args[0][1])
        self.assertTrue(music)


class MainStickRoutes(GigWindow):
    """The main stick's ways to make it say what each means, for the players chosen."""

    def setUp(self):
        # A set is chosen, so steps 2 and 3 aren't waiting for one
        for patch in (mock.patch.object(self.gig.picker, "names", return_value=["Warmup"]),
                      # and the stick is in (step 1), so the main stick isn't waiting
                      mock.patch.object(self.gig, "_stick_status",
                                        return_value=(True, "“GIG”: FAT32."))):
            patch.start()
            self.addCleanup(patch.stop)

    def players(self, profile):
        from sortero.screens.gig import _profile_label
        before = self.gig.profile_var.get()
        self.addCleanup(self.gig.profile_var.set, before)
        self.gig.profile_var.set(_profile_label(profile))
        self.gig.open("main")
        self.app.update_idletasks()
        return {key: (radio.cget("text"), label.cget("text"))
                for key, (radio, label) in self.gig.route_text.items()}

    def test_pioneer_and_denon_players_get_both_libraries(self):
        from sortero.gig import profiles
        why = self.players(profiles.EVERY)["sortero"][1]
        self.assertTrue(why.startswith("rekordbox and Engine DJ libraries, for every "
                                       "Pioneer or Denon player."), why)
        self.assertIn("hasn't been tried", why)

    def test_pioneer_players_get_rekordbox_only(self):
        from sortero.gig import profiles
        why = self.players(profiles.UNIVERSAL)["sortero"][1]
        self.assertTrue(why.startswith("rekordbox libraries, for every Pioneer player."), why)
        self.assertNotIn("Engine DJ", why)

    def test_exporting_it_yourself_names_the_apps_for_the_players(self):
        from sortero.gig import profiles
        self.assertEqual(self.players(profiles.EVERY)["app"][0],
                         "Export it yourself from rekordbox (Pioneer) or Engine DJ (Denon)")
        self.assertEqual(self.players(profiles.UNIVERSAL)["app"][0],
                         "Export it yourself from rekordbox")
        choice, why = self.players(profiles.ANY_DENON)["app"]
        self.assertEqual(choice, "Export it yourself from Engine DJ")
        self.assertIn("checks the stick", why)

    def test_change_players_opens_step_2s_choice(self):
        self.gig.options.pack_forget()
        self.gig.open("main")
        self.gig.change_players()
        self.app.update_idletasks()
        self.assertEqual(self.gig.open_key, "tracks")
        self.assertTrue(self.gig.options.winfo_manager())
        self.gig.change_players()           # already open: stays open
        self.assertTrue(self.gig.options.winfo_manager())


class StickStep(GigWindow):
    """Step 1: the stick is found when it's plugged in, and used once you say so."""

    def setUp(self):
        self.gig.sticks.pop("main", None)
        self.gig.stick_states.pop("main", None)
        self.gig.stick_errors.pop("main", None)
        self.gig.found_sticks = {}
        self.addCleanup(setattr, self.gig, "found_sticks", {})
        self.addCleanup(self.gig.sticks.pop, "main", None)

    def plug_in(self, mount="/Volumes/GIG", **kw):
        vol = disks.Volume(mount, bus="USB", size=32_000_000_000, removable=True, **kw)
        self.gig.found_sticks[mount] = vol
        return vol

    def test_nothing_plugged_in_asks_for_the_stick(self):
        ok, text = self.gig._stick_status()
        self.assertFalse(ok)
        self.assertEqual(text, "Plug in the USB stick you're playing from.")
        self.assertEqual(self.gig._stick_button(), (None, None))

    def test_a_stick_plugged_in_is_offered_not_taken(self):
        self.plug_in()
        ok, text = self.gig._stick_status()
        self.assertFalse(ok)
        self.assertIn("Found 1 stick", text)
        button, command = self.gig._stick_button()
        self.assertEqual(button, "Use “GIG”")
        with mock.patch.object(self.gig, "look_at_stick") as look:
            command()
        look.assert_called_once_with("main")
        self.assertEqual(self.gig.sticks["main"], "/Volumes/GIG")
        self.assertEqual(settings.get("gig_last_stick"), "GIG")

    def test_a_disk_image_isnt_a_stick(self):
        self.plug_in("/Volumes/Installer", ).bus = "Disk Image"
        self.assertEqual(self.gig._candidates(), [])

    def test_the_drive_with_the_music_isnt_offered(self):
        self.plug_in(disks.mount_point(self.root))
        self.assertEqual(self.gig._candidates(), [])

    def test_the_stick_used_last_time_is_taken_up_by_itself(self):
        settings.set("gig_last_stick", "GIG")
        self.plug_in()
        with mock.patch.object(self.gig, "look_at_stick") as look:
            self.gig._sticks_changed()
        look.assert_called_once_with("main")
        self.assertEqual(self.gig.sticks["main"], "/Volumes/GIG")


class PlaylistTabs(GigWindow):
    """Playlists from any tab go into one set, each saying where it's from."""

    def test_ticking_in_two_apps_mixes_them(self):
        from sortero.gig import sources
        picker = self.gig.picker
        before = list(picker.chosen)
        self.addCleanup(lambda: (setattr(picker, "chosen", before),
                                 settings.set("gig_playlists", before)))
        mix = sources.Source(sources.MIXXX, "/m/mixxxdb.sqlite", "Warmup", ("crate", 3))
        rb = sources.Source(sources.REKORDBOX, "/r/rb.xml", "Peak", ("Gigs", "Peak"))
        tab = picker.tab[sources.MIXXX]
        tab.fill([mix], {mix.key: 12}, where="in Mixxx")
        tab._tick(mix.key)
        picker.tick_from_app(rb, 20)
        self.assertEqual(picker.chosen[-2:], [mix.key, rb.key])
        self.assertEqual([picker.set_tv.set(k, "from") for k in picker.chosen[-2:]],
                         ["Mixxx", "rekordbox"])
        self.assertEqual(tab.tv.set(mix.key, "tick"), "☑")
        # ticked again, it leaves the set, and its tab shows it unticked
        tab._tick(mix.key)
        self.assertNotIn(mix.key, picker.chosen)
        self.assertEqual(tab.tv.set(mix.key, "tick"), "☐")
        self.assertNotIn(mix.key, {s.key for s in sources.added()})


class EarlierChecks(GigWindow):
    """A stick checked in an earlier session only counts for the same tracks."""

    def test_a_swapped_song_isnt_the_same_set(self):
        from sortero import playlists
        from sortero.gig import sources
        picker = self.gig.picker
        before = list(picker.chosen)
        self.addCleanup(lambda: (setattr(picker, "chosen", before),
                                 settings.set("gig_playlists", before)))
        a, b, c = (os.path.join(self.root, f"{x}.mp3") for x in "abc")
        for p in (a, b, c):
            open(p, "wb").close()
        playlists.write(self.root, "Tonight", [a, b])
        self.addCleanup(lambda: os.remove(os.path.join(
            playlists.playlist_dir(self.root), "Tonight.m3u8")))
        picker.load()
        key = sources.Source(sources.SORTERO, playlists.playlist_dir(self.root),
                             "Tonight").key
        picker.chosen = [key]
        same = self.gig._signature()
        picker.load()
        self.assertEqual(self.gig._signature(), same)      # read again, nothing changed
        playlists.write(self.root, "Tonight", [a, c])       # one song swapped
        picker.load()
        self.assertEqual(picker.track_count(), 2)
        self.assertNotEqual(self.gig._signature(), same)


if __name__ == "__main__":
    unittest.main()
