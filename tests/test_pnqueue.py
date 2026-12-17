"""Platinum Notes over tracks already in the library: choose, stage, verify, swap, clean up.

Each pitfall from the first real run has a test here: online-only Dropbox
files, names in another Unicode form, nested output, duplicate output, and a
Mixxx library that isn't the one the other Mac has.
"""
import json, os, shutil, sqlite3, unicodedata, unittest
from unittest import mock

from mutagen.id3 import COMM, ID3, TKEY, TBPM, TIT2, TXXX

from sortero import journal, mixxx, pnqueue as Q
from sortero.common import clean_stem
from sortero.library import Rec
from tests import audio
from tests.test_convert import needs_ffmpeg, tone
from tests.test_tagio import TempDir

NFD = unicodedata.normalize("NFD", "pōnky - NOXY")
NFC = unicodedata.normalize("NFC", "pōnky - NOXY")


def mp3(path, comment=None, key=None, bpm=None, title=None, payload=b""):
    """A small MP3 with an ID3 tag. `payload` makes two files' bytes differ."""
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "wb") as fh:
        fh.write(audio.mp3_start(frames=3) + payload)
    tag = ID3()
    if comment:
        tag.add(COMM(encoding=3, lang="eng", desc="", text=[comment]))
    if key:
        tag.add(TKEY(encoding=3, text=[key]))
    if bpm:
        tag.add(TBPM(encoding=3, text=[bpm]))
    if title:
        tag.add(TIT2(encoding=3, text=[title]))
    tag.save(path, v2_version=3)
    return path


def snapshot(root):
    """Every file under root, with its size and modification time."""
    out = {}
    for dirpath, _, files in os.walk(root):
        for fn in files:
            p = os.path.join(dirpath, fn)
            st = os.stat(p)
            out[p] = (st.st_size, st.st_mtime_ns)
    return out


def fake_probe(table=None, default=None):
    """A stand-in for ffprobe: per file name, else an MP3 320 of 300 seconds."""
    table = table or {}
    base = {"codec": "mp3", "kbps": 320, "duration": 300.0, "rate": 44100}
    base.update(default or {})

    def probe(path):
        got = dict(base)
        for name, over in table.items():
            if unicodedata.normalize("NFC", os.path.basename(path)).startswith(
                    unicodedata.normalize("NFC", name)):
                got.update(over)
        return got
    return probe


class Comments(unittest.TestCase):
    def test_finds_the_tag_in_any_case(self):
        self.assertTrue(Q.has_tag("8A - Energy 6 | Needs platinum notes"))
        self.assertFalse(Q.has_tag("8A - Energy 6"))
        self.assertFalse(Q.has_tag(None))

    def test_strip_keeps_the_rest_of_the_comment(self):
        for before, after in (
                ("needs Platinum Notes", ""),
                ("8A - Energy 6 | needs Platinum Notes", "8A - Energy 6"),
                ("needs Platinum Notes; great opener", "great opener"),
                ("8A - needs Platinum Notes - Energy 6", "8A - Energy 6"),
                ("Lo-fi, needs Platinum Notes, warm", "Lo-fi , warm"),
                ("great opener", "great opener")):
            with self.subTest(before=before):
                self.assertEqual(Q.strip_tag(before), after)


class Names(unittest.TestCase):
    def test_unicode_forms_match(self):
        self.assertNotEqual(NFD, NFC)
        self.assertEqual(Q.name_key(NFD + ".mp3"), Q.name_key(NFC + "_PN.mp3"))

    def test_pn_suffix_and_copy_numbers(self):
        for out in ("Track_PN.mp3", "Track_PN (2).mp3", "Track_PN 2.mp3", "Track_PN_PN.mp3",
                    "Track.mp3", "track_PN.MP3"):
            with self.subTest(out=out):
                self.assertEqual(Q.name_key(out), Q.name_key("Track.flac"))
        self.assertNotEqual(Q.name_key("Track 2.mp3"), Q.name_key("Track.mp3"))

    def test_suffix_handling_matches_clean_stem(self):
        """The same file name reads the same here as everywhere else in Sortero."""
        for name in ("Artist - Title_PN.mp3", NFC + "_PN.mp3"):
            with self.subTest(name=name):
                stem = os.path.splitext(name)[0]
                self.assertEqual(Q.name_key(name), Q.SUFFIX_RE.sub("", stem).casefold())
                self.assertEqual(clean_stem(name).casefold(), Q.name_key(name))


class Base(TempDir):
    def setUp(self):
        super().setUp()
        self.root = self.path("Music")
        self.queue = Q.default_queue(self.root)
        os.makedirs(self.root)

    def track(self, rel, comment="needs Platinum Notes", duration=300.0, **tags):
        p = mp3(os.path.join(self.root, rel), comment=comment, **tags)
        return Rec(path=p, rel=rel, comment=comment, duration=duration,
                   protected=rel.split(os.sep)[0] in ("To Be Processed", "_Quarantine"))

    def output(self, name, sub="", payload=b""):
        stem = os.path.splitext(name)[0]
        return mp3(os.path.join(self.queue, Q.PROCESSED, sub, stem + "_PN.mp3"),
                   payload=payload)


class Choose(Base):
    def test_tagged_tracks_and_mixes_shown_but_left_out(self):
        recs = [self.track("House/A.mp3"),
                self.track("House/B.mp3", comment="8A"),
                self.track("House/Long.mp3", duration=45 * 60),
                self.track("Mixes/Friday.mp3", duration=600),
                self.track("To Be Processed/C.mp3")]
        sel = Q.select(self.root, recs)
        names = {c.name: c for c in sel.candidates}
        self.assertEqual(set(names), {"A.mp3", "Long.mp3", "Friday.mp3"})
        self.assertTrue(names["A.mp3"].include)
        self.assertFalse(names["Long.mp3"].include)
        self.assertIn("mix", names["Long.mp3"].excluded)
        self.assertFalse(names["Friday.mp3"].include)


class MixxxDB(Base):
    def setUp(self):
        super().setUp()
        self.db = self.path("mixxxdb.sqlite")
        con = sqlite3.connect(self.db)
        con.executescript("""
            CREATE TABLE track_locations (id INTEGER PRIMARY KEY, location TEXT UNIQUE,
                filename TEXT, directory TEXT, filesize INTEGER, fs_deleted INTEGER DEFAULT 0);
            CREATE TABLE library (id INTEGER PRIMARY KEY, location INTEGER, samplerate INTEGER,
                bitrate INTEGER, bpm REAL, beats_version TEXT, beats BLOB, comment TEXT,
                mixxx_deleted INTEGER DEFAULT 0);
            CREATE TABLE cues (id INTEGER PRIMARY KEY, track_id INTEGER, type INTEGER,
                position REAL, length REAL, hotcue INTEGER);""")
        con.commit()
        con.close()
        p = mock.patch.object(mixxx, "running", return_value=False)
        p.start()
        self.addCleanup(p.stop)
        self.next_id = 1

    def know(self, path, comment="", cues=((1, 441000, 0, 0),)):
        tid = self.next_id
        self.next_id += 1
        con = sqlite3.connect(self.db)
        con.execute("INSERT INTO track_locations (id, location, filename, directory, filesize) "
                    "VALUES (?, ?, ?, ?, ?)", (tid, path, os.path.basename(path),
                                                os.path.dirname(path), 1))
        con.execute("INSERT INTO library (id, location, samplerate, bitrate, bpm, "
                    "beats_version, beats, comment) VALUES (?, ?, 44100, 320, 126.0, ?, ?, ?)",
                    (tid, tid, mixxx.GRID, mixxx.grid_blob(b"", 126.0, 1000), comment))
        for typ, pos, length, hot in cues:
            con.execute("INSERT INTO cues (track_id, type, position, length, hotcue) "
                        "VALUES (?, ?, ?, ?, ?)", (tid, typ, pos, length, hot))
        con.commit()
        con.close()
        return tid

    def row(self, tid):
        con = sqlite3.connect(self.db)
        try:
            loc = con.execute("SELECT tl.location, tl.filesize FROM track_locations tl "
                              "WHERE id = ?", (tid,)).fetchone()
            lib = con.execute("SELECT comment, samplerate, beats FROM library WHERE id = ?",
                              (tid,)).fetchone()
            cues = con.execute("SELECT position FROM cues WHERE track_id = ?",
                               (tid,)).fetchall()
        finally:
            con.close()
        return loc, lib, cues


class StaleMixxx(MixxxDB):
    """Mixxx's library doesn't travel with the music: say which one was read."""

    def test_either_source_counts_and_the_difference_shows(self):
        a = self.track("House/A.mp3")                       # tagged in both
        b = self.track("House/B.mp3", comment="")           # tagged in Mixxx only
        c = self.track("House/C.mp3")                       # tagged in the file only
        self.know(a.path, "needs Platinum Notes")
        self.know(b.path, "8A | needs Platinum Notes")
        self.know(c.path, "8A")
        self.know("/Other Mac/House/D.mp3", "needs Platinum Notes")
        mx = Q.MixxxView(self.db, self.root)
        sel = Q.select(self.root, [a, b, c], mx)
        got = {x.name: (x.in_file, x.in_mixxx) for x in sel.candidates}
        self.assertEqual(got, {"A.mp3": (True, True), "B.mp3": (False, True),
                               "C.mp3": (True, False)})
        self.assertEqual(sel.elsewhere, ["/Other Mac/House/D.mp3"])
        self.assertIn(self.db, mx.describe())
        self.assertIn("last changed", mx.describe())

    def test_mixxx_knows_the_collection_by_another_path_and_form(self):
        real = self.path("CloudStorage")
        os.makedirs(real)
        link = self.path("Dropbox")
        os.symlink(real, link)
        rel = os.path.join("House", NFC + ".mp3")
        mp3(os.path.join(real, rel))
        self.know(os.path.join(link, "House", NFD + ".mp3"), "needs Platinum Notes")
        mx = Q.MixxxView(self.db, real)
        self.assertIsNotNone(mx.find(os.path.join(real, rel)))


class Stage(Base):
    def test_copies_without_touching_the_library(self):
        recs = [self.track("House/A.mp3"), self.track("Mixes/Set.mp3", duration=3600)]
        before = snapshot(self.root)
        sel = Q.select(self.root, recs)
        res = Q.stage(self.root, self.queue, sel.candidates)
        self.assertEqual((res.staged, res.failed), (1, []))
        self.assertEqual(snapshot(self.root), before)
        with open(os.path.join(self.queue, Q.MANIFEST)) as fh:
            manifest = json.load(fh)
        self.assertEqual(manifest, {
            "A.mp3": {"relpath": os.path.join("House", "A.mp3"), "duration": 300.0},
            "Set.mp3": {"relpath": os.path.join("Mixes", "Set.mp3"), "duration": 3600.0,
                        "excluded": True}})
        self.assertEqual(audio.read(os.path.join(self.queue, Q.TO_PROCESS, "A.mp3")),
                         audio.read(recs[0].path))

    def test_refuses_two_tracks_with_one_name(self):
        recs = [self.track("House/A.mp3"), self.track("Techno/A.mp3")]
        with self.assertRaises(Q.QueueError) as e:
            Q.stage(self.root, self.queue, Q.select(self.root, recs).candidates)
        self.assertIn("share a name", str(e.exception))
        self.assertFalse(os.path.exists(os.path.join(self.queue, Q.MANIFEST)))

    def test_refuses_a_second_queue(self):
        recs = [self.track("House/A.mp3")]
        Q.stage(self.root, self.queue, Q.select(self.root, recs).candidates)
        with self.assertRaises(Q.QueueError):
            Q.stage(self.root, self.queue, Q.select(self.root, recs).candidates)

    def test_online_only_files_are_downloaded_by_the_copy(self):
        recs = [self.track("House/A.mp3"), self.track("House/B.mp3")]
        a = recs[0].path
        with mock.patch.object(Q, "online_only", side_effect=lambda p: p == a):
            sel = Q.select(self.root, recs)
            self.assertEqual([c.online for c in sel.candidates], [True, False])
            res = Q.stage(self.root, self.queue, sel.candidates)
        self.assertEqual((res.staged, res.downloaded), (2, 1))

    def test_a_copy_that_comes_out_short_is_refused(self):
        recs = [self.track("House/A.mp3")]

        def short(src, dst):
            with open(src, "rb") as fh, open(dst, "wb") as out:
                out.write(fh.read()[:10])
        with mock.patch.object(Q, "_copy", side_effect=short):
            res = Q.stage(self.root, self.queue, Q.select(self.root, recs).candidates)
        self.assertEqual(res.staged, 0)
        self.assertIn("short", res.failed[0][1])
        self.assertFalse(os.listdir(os.path.join(self.queue, Q.TO_PROCESS)))
        self.assertEqual(Q.load_manifest(self.queue), {})

    def test_placeholders_are_fetched_before_platinum_notes(self):
        recs = [self.track("House/A.mp3")]
        Q.stage(self.root, self.queue, Q.select(self.root, recs).candidates)
        staged = Q.staged(self.queue)
        with mock.patch.object(Q, "online_only", return_value=True), \
                mock.patch.object(Q, "_read_through") as read:
            self.assertEqual(Q.ensure_local(staged), staged)
        read.assert_called_once_with(staged[0])


class Verify(Base):
    def staged(self, *rels):
        recs = [self.track(r) for r in rels]
        Q.stage(self.root, self.queue, Q.select(self.root, recs).candidates)
        return recs

    def test_nested_output_is_found(self):
        self.staged("House/A.mp3")
        self.output("A.mp3", sub="to-process")
        report = Q.verify(self.queue, probe=fake_probe())
        self.assertEqual([r.status for r in report.rows], [Q.OK])
        self.assertIn(os.path.join("processed", "to-process"), report.rows[0].output)

    def test_names_in_another_unicode_form_match(self):
        self.staged(os.path.join("House", NFD + ".mp3"), "House/B.mp3")
        self.output(NFC + ".mp3")
        self.output("B.mp3")
        report = Q.verify(self.queue, probe=fake_probe())
        self.assertEqual([r.status for r in report.rows], [Q.OK, Q.OK])
        self.assertEqual(report.extra, [])

    def test_identical_duplicates_are_set_aside_not_deleted(self):
        self.staged("House/A.mp3")
        keep = self.output("A.mp3")
        again = mp3(os.path.join(self.queue, Q.PROCESSED, "again", "A_PN.mp3"))
        report = Q.verify(self.queue, probe=fake_probe())
        self.assertEqual(report.rows[0].status, Q.OK)
        self.assertEqual(report.rows[0].output, keep)
        self.assertEqual(len(report.set_aside), 1)
        self.assertFalse(os.path.exists(again))
        self.assertTrue(os.path.exists(report.set_aside[0][1]))
        self.assertTrue(report.set_aside[0][1].startswith(
            os.path.join(self.queue, Q.DUPLICATES)))

    def test_different_outputs_are_reported_not_chosen(self):
        self.staged("House/A.mp3")
        self.output("A.mp3")
        self.output("A.mp3", sub="again", payload=b"different")
        report = Q.verify(self.queue, probe=fake_probe())
        self.assertEqual(report.rows[0].status, Q.AMBIGUOUS)
        self.assertEqual(report.set_aside, [])

    def test_each_problem_is_reported_by_itself(self):
        self.staged(*[f"House/{n}.mp3" for n in "ABCDE"])
        for n in "BCDE":
            self.output(n + ".mp3")
        mp3(os.path.join(self.queue, Q.PROCESSED, "Stranger_PN.mp3"))
        probe = fake_probe({"B_PN": {"codec": "pcm_s16le"}, "C_PN": {"kbps": 192},
                            "D_PN": {"duration": 302.5}})
        report = Q.verify(self.queue, probe=probe)
        self.assertEqual([r.status for r in report.rows],
                         [Q.MISSING, Q.FORMAT, Q.BITRATE, Q.LENGTH, Q.OK])
        self.assertEqual([os.path.basename(p) for p in report.extra], ["Stranger_PN.mp3"])

    def test_bitrate_is_measured_against_the_original_capped_at_320(self):
        self.staged("House/A.mp3", "House/B.mp3")
        self.output("A.mp3")
        self.output("B.mp3")
        probe = fake_probe({"A.mp3": {"kbps": 1411, "codec": "pcm_s16le"},
                            "A_PN": {"kbps": 320},
                            "B.mp3": {"kbps": 192}, "B_PN": {"kbps": 192}})
        report = Q.verify(self.queue, probe=probe)
        self.assertEqual([r.status for r in report.rows], [Q.OK, Q.OK])

    def test_verifying_never_writes_to_the_library(self):
        self.staged("House/A.mp3")
        self.output("A.mp3")
        before = snapshot(self.root)
        Q.verify(self.queue, probe=fake_probe())
        self.assertEqual(snapshot(self.root), before)


class Swap(MixxxDB):
    def ready(self, rel="House/A.mp3", comment="8A - Energy 6 | needs Platinum Notes",
              **tags):
        rec = self.track(rel, comment=comment, **tags)
        Q.stage(self.root, self.queue, Q.select(self.root, [rec]).candidates)
        self.output(os.path.basename(rel), payload=b"processed")
        report = Q.verify(self.queue, probe=fake_probe())
        self.assertEqual([r.status for r in report.rows], [Q.OK])
        return rec, report

    def test_swap_keeps_the_path_cues_and_the_rest_of_the_comment(self):
        rec, report = self.ready(key="8A", bpm="126")
        original = audio.read(rec.path)
        tid = self.know(rec.path, "8A - Energy 6 | needs Platinum Notes")
        res = Q.swap(self.root, self.queue, report, mixxx_db=self.db)
        self.assertEqual((res.swapped, res.failed, res.mixxx), (1, [], 1))
        self.assertIsNotNone(res.backup)

        # the output is at the original's path, with the original's key and BPM
        self.assertTrue(os.path.isfile(rec.path))
        self.assertNotEqual(audio.read(rec.path), original)
        tag = ID3(rec.path)
        self.assertEqual(str(tag["TKEY"]), "8A")
        self.assertEqual(tag.getall("COMM")[0].text[0], "8A - Energy 6")
        self.assertEqual(res.carried["TKEY"], 1)

        # the original waits in quarantine
        aside = os.path.join(self.root, "_Quarantine", "platinum-notes", "House__A.mp3")
        self.assertEqual(audio.read(aside), original)

        # Mixxx: same track, same cues, comment without the note
        loc, lib, cues = self.row(tid)
        self.assertEqual(loc[0], rec.path)
        self.assertEqual(lib[0], "8A - Energy 6")
        self.assertEqual(cues, [(441000,)])

        # and the queue now says it's done
        again = Q.verify(self.queue, probe=fake_probe())
        self.assertEqual([r.status for r in again.rows], [Q.SWAPPED_])
        self.assertTrue(Q.can_clean_up(again))

        # one History entry undoes all of it
        journal.revert(res.journal, log=lambda m: None)
        self.assertEqual(audio.read(rec.path), original)
        # back in the queue, still with the tags copied onto it, which is harmless
        self.assertTrue(audio.read(report.rows[0].output).endswith(b"processed"))
        self.assertFalse(os.path.exists(aside))
        loc, lib, cues = self.row(tid)
        self.assertEqual(lib[0], "8A - Energy 6 | needs Platinum Notes")
        self.assertEqual(Q.verify(self.queue, probe=fake_probe()).rows[0].status, Q.OK)

    def test_a_lossless_original_becomes_an_mp3_beside_it(self):
        rec = self.track("House/A.mp3")
        flac = os.path.join(self.root, "House", "A.flac")
        os.rename(rec.path, flac)
        rec = Rec(path=flac, rel=os.path.join("House", "A.flac"),
                  comment="needs Platinum Notes", duration=300.0)
        Q.stage(self.root, self.queue, Q.select(self.root, [rec]).candidates)
        self.output("A.flac")
        tid = self.know(flac, "needs Platinum Notes")
        report = Q.verify(self.queue, probe=fake_probe())
        res = Q.swap(self.root, self.queue, report, mixxx_db=self.db)
        self.assertEqual(res.swapped, 1)
        mp3_path = os.path.join(self.root, "House", "A.mp3")
        self.assertTrue(os.path.isfile(mp3_path))
        self.assertFalse(os.path.exists(flac))
        self.assertEqual(self.row(tid)[0][0], mp3_path)

    def test_a_changed_length_is_flagged_for_a_grid_check(self):
        rec = self.track("House/A.mp3")
        Q.stage(self.root, self.queue, Q.select(self.root, [rec]).candidates)
        self.output("A.mp3")
        report = Q.verify(self.queue, probe=fake_probe({"A_PN": {"duration": 300.4}}))
        res = Q.swap(self.root, self.queue, report)
        self.assertEqual(len(res.drift), 1)
        self.assertAlmostEqual(res.drift[0][1], 0.4)

    def test_mixxx_must_be_closed(self):
        rec, report = self.ready()
        before = snapshot(self.root)
        with mock.patch.object(mixxx, "running", return_value=True), \
                self.assertRaises(mixxx.MixxxOpen):
            Q.swap(self.root, self.queue, report, mixxx_db=self.db)
        self.assertEqual(snapshot(self.root), before)

    def test_clean_up_only_after_every_track_is_in(self):
        rec, report = self.ready()
        with self.assertRaises(Q.QueueError):
            Q.clean_up(self.root, self.queue, report)
        Q.swap(self.root, self.queue, report)
        report = Q.verify(self.queue, probe=fake_probe())
        path, n = Q.clean_up(self.root, self.queue, report)
        self.assertGreater(n, 0)
        self.assertEqual(Q.staged(self.queue), [])
        self.assertEqual(Q.load_manifest(self.queue), {})
        journal.revert(path, log=lambda m: None)
        self.assertEqual(len(Q.staged(self.queue)), 1)
        self.assertIn("A.mp3", Q.load_manifest(self.queue))


class RelinkInPlace(MixxxDB):
    """mixxx.relink with a file replaced at its own path (the swap's usual case)."""

    def test_same_path_is_not_mistaken_for_another_track(self):
        p = mp3(os.path.join(self.root, "A.mp3"))
        tid = self.know(p, "keep | needs Platinum Notes")
        changes, notes = mixxx.relink(self.db, [(p, p, 44100, 256)], comment=Q.strip_tag)
        self.assertEqual((len(changes), notes), (1, []))
        self.assertEqual(self.row(tid)[1][0], "keep")
        mixxx.unrelink(self.db, {"db": self.db, **changes[0]})
        self.assertEqual(self.row(tid)[1][0], "keep | needs Platinum Notes")


@needs_ffmpeg
class RealFiles(Base):
    """ffprobe, not the extension, decides what an output is."""

    def test_a_wav_named_mp3_is_caught(self):
        rec = self.track("House/A.mp3")
        rec2 = self.track("House/B.mp3")
        for r in (rec, rec2):
            tone(r.path, codec_args=("-b:a", "320k"), seconds=2)
        recs = [Rec(path=r.path, rel=r.rel, comment=r.comment, duration=0) for r in (rec, rec2)]
        Q.stage(self.root, self.queue, Q.select(self.root, recs).candidates)
        out = os.path.join(self.queue, Q.PROCESSED)
        os.makedirs(out, exist_ok=True)
        tone(os.path.join(out, "A_PN.mp3.wav"), seconds=2)
        os.rename(os.path.join(out, "A_PN.mp3.wav"), os.path.join(out, "A_PN.mp3"))
        tone(os.path.join(out, "B_PN.mp3"), codec_args=("-b:a", "320k"), seconds=2)
        report = Q.verify(self.queue)
        self.assertEqual([r.status for r in report.rows], [Q.FORMAT, Q.OK])
        self.assertIn("pcm", report.rows[0].why)


if __name__ == "__main__":
    unittest.main()
