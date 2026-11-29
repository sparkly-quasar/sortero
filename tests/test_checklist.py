"""The Gig prep checklist: what's done, what's next, and what the main button does."""
import time, unittest

from sortero.gig import checklist as K, convert as C
from sortero.gig.profiles import AudioInfo


def item(status, target=C.MP3, seconds=60):
    info = AudioInfo("flac", ".flac", 96000, depth=24, extras={"duration": seconds})
    return C.Item(f"/c/{status}.flac", f"{status}.flac", status, info, target)


def stick(ready, name="MAIN", summary="rekordbox library, 3 tracks"):
    return K.StickCheck(name, time.time(), ready,
                        "GIG READY" if ready else "Not ready yet: 1 thing to fix.",
                        summary, "" if ready else "exFAT isn't read by every player.")


def State(*a, **kw):
    """A gig whose stick (step 1) is in and fine, unless a test says otherwise."""
    kw.setdefault("stick_ok", True)
    return K.State(*a, **kw)


def statuses(st):
    return {s.key: s.status for s in K.steps(st)}


def step(st, key):
    return next(s for s in K.steps(st) if s.key == key)


class Steps(unittest.TestCase):
    def test_six_steps_in_gig_order(self):
        self.assertEqual([s.key for s in K.steps(State())], list(K.KEYS))
        self.assertEqual(K.KEYS[0], "stick")

    def test_the_stick_comes_first(self):
        st = K.State()
        self.assertEqual(statuses(st)["stick"], K.NEXT)
        self.assertEqual(K.current(K.steps(st)), "stick")
        self.assertIn("Plug in", step(st, "stick").text)

    def test_the_set_can_be_chosen_before_the_stick_is_in(self):
        st = K.State(["Warmup"], 2, items=[item(C.READY)])
        self.assertEqual(statuses(st)["set"], K.DONE)
        self.assertEqual(statuses(st)["tracks"], K.DONE)
        # but nothing's written without it
        self.assertEqual(statuses(st)["main"], K.WAITING)
        self.assertEqual(K.current(K.steps(st)), "stick")

    def test_a_stick_thats_in_says_so(self):
        st = K.State(stick_ok=True, stick_text="“GIG”: FAT32, MBR, one partition.")
        self.assertEqual(statuses(st)["stick"], K.DONE)
        self.assertEqual(step(st, "stick").text, "“GIG”: FAT32, MBR, one partition.")
        self.assertEqual(K.current(K.steps(st)), "set")

    def test_nothing_chosen_yet(self):
        st = State()
        self.assertEqual(statuses(st), {"stick": K.DONE, "set": K.NEXT, "tracks": K.WAITING,
                                        "main": K.WAITING, "backup": K.WAITING,
                                        "ready": K.WAITING})
        self.assertIsNone(K.next_step(K.steps(st)))
        self.assertEqual(K.current(K.steps(st)), "set")
        self.assertIn("play order", step(st, "set").text)

    def test_chosen_so_the_tracks_are_next(self):
        st = State(["Warmup", "Peak"], 40)
        nxt = K.next_step(K.steps(st))
        self.assertEqual((nxt.key, nxt.button), ("tracks", "Check the tracks"))
        self.assertEqual(step(st, "set").text, "Warmup → Peak · 40 tracks")

    def test_copies_needed(self):
        st = State(["Warmup"], 3, items=[item(C.READY), item(C.CONVERT), item(C.CONVERT)])
        nxt = K.next_step(K.steps(st))
        self.assertEqual((nxt.key, nxt.button), ("tracks", "Make 2 copies"))
        self.assertIn("2 need a copy", nxt.text)

    def test_nothing_needs_a_copy_goes_straight_to_the_main_stick(self):
        st = State(["Warmup"], 2, items=[item(C.READY), item(C.READY)],
                     apps="rekordbox and Engine DJ")
        self.assertEqual(statuses(st)["tracks"], K.DONE)
        nxt = K.next_step(K.steps(st))
        self.assertEqual((nxt.key, nxt.button),
                         ("main", "Save the set for rekordbox and Engine DJ"))
        self.assertEqual(nxt.title, "Main stick")
        # the backup can be done now, but the main stick comes first
        self.assertEqual(statuses(st)["backup"], K.NEXT)
        self.assertEqual(step(st, "backup").button, "Write the backup stick…")
        self.assertEqual(K.current(K.steps(st)), "main")

    def test_a_main_stick_that_fails_leaves_the_backup_open_to_write(self):
        st = State(["Warmup"], 2, items=[item(C.READY)], direct=True,
                     main=stick(False))
        self.assertEqual(statuses(st)["main"], K.NEXT)
        self.assertEqual(statuses(st)["backup"], K.NEXT)
        self.assertEqual(step(st, "backup").button, "Write the backup stick…")
        self.assertEqual(K.current(K.steps(st)), "main")

    def test_for_pioneer_players_sortero_writes_the_main_stick(self):
        st = State(["Warmup"], 2, items=[item(C.READY)], apps="rekordbox", direct=True)
        nxt = step(st, "main")
        self.assertEqual((nxt.status, nxt.button), (K.NEXT, "Write the main stick…"))
        self.assertEqual(nxt.title, "Main stick")
        self.assertIn("writes the library Pioneer players read", nxt.text)
        self.assertNotIn("Engine DJ", nxt.text)
        st.main = stick(True)
        self.assertEqual(step(st, "main").status, K.DONE)

    def test_for_denon_players_too_sortero_writes_both_libraries(self):
        st = State(["Warmup"], 2, items=[item(C.READY)], apps="rekordbox or Engine DJ",
                     direct=True)
        self.assertIn("writes the libraries Pioneer and Denon players read",
                      step(st, "main").text)
        st.apps = "Engine DJ"
        self.assertIn("writes the library Denon players read", step(st, "main").text)

    def test_a_backup_from_an_earlier_session_still_leaves_the_main_stick_to_write(self):
        st = State(["Warmup"], 2, direct=True, earlier=time.time() - 60,
                     backup_check=stick(True, "BACKUP"))
        self.assertEqual(step(st, "main").button, "Write the main stick…")

    def test_after_making_the_xml_check_the_main_stick(self):
        st = State(["Warmup"], 2, items=[item(C.READY)], xml_path="/lib/x.xml")
        nxt = K.next_step(K.steps(st))
        self.assertEqual((nxt.key, nxt.button), ("main", "Check the main stick…"))

    def test_a_main_stick_that_fails_says_so_calmly(self):
        st = State(["Warmup"], 2, items=[item(C.READY)], xml_path="/x", main=stick(False))
        main = step(st, "main")
        self.assertEqual(main.status, K.NEXT)
        self.assertTrue(main.text.startswith("Not ready yet: 1 thing to fix."))
        self.assertIn("exFAT", main.text)
        self.assertEqual(statuses(st)["ready"], K.WAITING)
        self.assertNotIn("NOT", main.text)

    def test_main_stick_passes_so_gig_ready_opens_and_the_backup_is_optional(self):
        st = State(["Warmup"], 2, items=[item(C.READY)], xml_path="/x", main=stick(True))
        self.assertEqual(statuses(st)["main"], K.DONE)
        self.assertEqual(statuses(st)["ready"], K.DONE)
        self.assertTrue(K.ready(st))
        ready = step(st, "ready").text
        self.assertTrue(ready.startswith("GIG READY."))
        self.assertIn("“MAIN” checked", ready)
        self.assertIn("A backup stick is optional: step 6.", ready)
        self.assertEqual(K.next_step(K.steps(st)).key, "backup")
        self.assertEqual(K.current(K.steps(st)), "ready")
        self.assertEqual(step(st, "backup").title, "Backup stick (optional)")

    def test_both_sticks_checked(self):
        st = State(["Warmup"], 2, items=[item(C.READY)], xml_path="/x", main=stick(True),
                     backup_check=stick(True, "BACKUP", "3 tracks in 1 folder"))
        self.assertEqual(set(statuses(st).values()), {K.DONE})
        self.assertIsNone(K.next_step(K.steps(st)))
        self.assertEqual(K.current(K.steps(st)), "ready")
        self.assertIn("Backup “BACKUP” checked", step(st, "ready").text)
        self.assertIn("Eject both sticks", step(st, "ready").text)

    def test_a_backup_check_that_fails(self):
        st = State(["Warmup"], 2, items=[item(C.READY)], main=stick(True),
                     backup_check=stick(False, "BACKUP"))
        b = step(st, "backup")
        self.assertEqual((b.status, b.button), (K.NEXT, "Write the backup again…"))
        self.assertEqual(statuses(st)["ready"], K.DONE)      # the backup isn't required

    def test_skipping_the_main_stick_makes_the_folders_stick_the_one(self):
        st = State(["Warmup"], 2, items=[item(C.READY)], direct=True, skip_main=True)
        main = step(st, "main")
        self.assertEqual((main.status, main.button), (K.DONE, None))
        self.assertIn("Skipped", main.text)
        b = step(st, "backup")
        self.assertEqual((b.status, b.title, b.button),
                         (K.NEXT, "Folders stick", "Write the folders stick…"))
        self.assertEqual(statuses(st)["ready"], K.WAITING)
        self.assertFalse(K.ready(st))
        self.assertEqual(K.current(K.steps(st)), "backup")

    def test_a_folders_stick_alone_is_gig_ready(self):
        st = State(["Warmup"], 2, items=[item(C.READY)], skip_main=True,
                     backup_check=stick(True, "BACKUP", "3 tracks in 1 folder"))
        self.assertTrue(K.ready(st))
        self.assertEqual(K.current(K.steps(st)), "ready")
        ready = step(st, "ready").text
        self.assertTrue(ready.startswith("GIG READY."))
        self.assertIn("Folders stick “BACKUP” checked", ready)
        self.assertIn("no playlists, cue points or beat grids", ready)
        self.assertIn("Folders stick “BACKUP”", step(st, "backup").text)

    def test_a_failed_folders_stick_isnt_ready(self):
        st = State(["Warmup"], 2, items=[item(C.READY)], skip_main=True,
                     backup_check=stick(False, "BACKUP"))
        self.assertFalse(K.ready(st))
        self.assertEqual(statuses(st)["ready"], K.WAITING)
        self.assertEqual(step(st, "backup").button, "Write the folders stick again…")

    def test_skipping_waits_for_the_tracks_like_everything_else(self):
        st = State(["Warmup"], 2, skip_main=True)
        self.assertEqual(statuses(st)["main"], K.WAITING)
        self.assertEqual(statuses(st)["backup"], K.WAITING)

    def test_checked_in_an_earlier_session(self):
        then = time.time() - 3600
        st = State(["Warmup"], 2, main=stick(True), earlier=then)
        self.assertEqual(statuses(st)["tracks"], K.DONE)
        self.assertIn("Done earlier", step(st, "tracks").text)
        self.assertEqual(statuses(st)["ready"], K.DONE)

    def test_copied_tracks_still_count_as_needing_a_copy(self):
        st = State(["Warmup"], 2, items=[item(C.READY), item(C.CONVERTED)], copied=True)
        tracks = step(st, "tracks")
        self.assertEqual(tracks.status, K.DONE)
        self.assertIn("1 needs a copy", tracks.text)
        self.assertIn("1 copy ready", tracks.text)

    def test_waiting_steps_are_just_a_title(self):
        for s in K.steps(State()):
            if s.status == K.WAITING:
                self.assertEqual(s.text, "", s.key)


class When(unittest.TestCase):
    def test_today_yesterday_and_earlier(self):
        now = time.mktime((2026, 10, 14, 21, 30, 0, 0, 0, -1))
        self.assertEqual(K.when(now - 600, now), "9:20 PM")
        self.assertEqual(K.when(now - 86400, now), "yesterday 9:30 PM")
        self.assertEqual(K.when(now - 5 * 86400, now), "9 Oct 9:30 PM")
        self.assertEqual(K.when(now - 21.5 * 3600, now), "12:00 AM")

    def test_stick_check_round_trip(self):
        chk = stick(True)
        self.assertEqual(K.StickCheck.from_dict(chk.to_dict()), chk)
        self.assertEqual(K.StickCheck.from_dict({**chk.to_dict(), "new": 1}), chk)


class Estimates(unittest.TestCase):
    def test_space_a_copy_takes(self):
        self.assertEqual(K.estimate_bytes([item(C.CONVERT, C.MP3, 60)]), 60 * 40000)
        self.assertEqual(K.estimate_bytes([item(C.CONVERT, C.AIFF, 60)]), 60 * 176400)
        self.assertEqual(K.estimate_bytes([item(C.READY)]), 0)

    def test_check_text(self):
        text = K.check_text([item(C.READY), item(C.CONVERT, seconds=300), item(C.FAILED)])
        self.assertTrue(text.startswith("1 track already plays as it is."), text)
        self.assertIn("1 needs a copy, about 11.4 MB", text)


class CuePoints(unittest.TestCase):
    def test_says_where_cues_will_come_from(self):
        self.assertEqual(K.cue_sources(None, True), "Cue points and beat grids come from "
                         "Mixed In Key's tags in each file, then Mixxx.")
        text = K.cue_sources("collection.xml", False)
        self.assertTrue(text.startswith("Cue points and beat grids come from your rekordbox "
                                        "collection (collection.xml), then Mixed In Key's"))
        self.assertIn("Mixxx's library isn't on this computer", text)

    def test_says_how_many_tracks_got_cues_and_grids_from_each_source(self):
        counts = {"cues": {"Mixxx": 2, "Mixed In Key": 5}, "grids": {"Mixed In Key": 9}}
        self.assertEqual(K.cue_summary(counts, 9),
                         "Cue points for 7 of 9 tracks: 5 from Mixed In Key, 2 from Mixxx. "
                         "Beat grids for all 9 tracks: 9 from Mixed In Key.")
        self.assertEqual(K.cue_summary({"cues": {"rekordbox": 1}, "grids": {}}, 1),
                         "Cue points for the track: 1 from rekordbox. "
                         "No beat grids found for the track.")

    def test_says_plainly_when_no_track_got_any(self):
        self.assertEqual(K.cue_summary({"cues": {}, "grids": {}}, 9),
                         "No cue points found for any of the 9 tracks. "
                         "No beat grids found for any of the 9 tracks.")
        self.assertEqual(K.cue_summary({}, 0), "")


if __name__ == "__main__":
    unittest.main()


class WrittenNotes(unittest.TestCase):
    def test_denon_limits_say_which_players_and_what_wont_show(self):
        from sortero.gig.usbexport import Result
        from sortero.screens.gig import written_notes
        r = Result(3, 1, onelibrary=True)
        r.engine_repeats = [("05 Deep", "Electro Machine")]
        r.engine_dropped_cues = [(f"T{i}", 8) for i in range(8)]
        [note] = written_notes(r)
        self.assertIn("On Denon players (Engine DJ)", note)
        self.assertIn("Pioneer players (rekordbox) have it all", note)
        self.assertIn("Electro Machine is in “05 Deep” twice", note)
        self.assertIn("T0: 8 cues won't show", note)
        self.assertIn("…and 2 more", note)      # 8 tracks over, 6 shown
        self.assertEqual(written_notes(Result(1, 1, onelibrary=True)), [])
