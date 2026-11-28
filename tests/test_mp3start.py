"""Where rekordbox, ffmpeg and macOS's decoder (Mixxx, Mixed In Key) start an MP3."""
from sortero.gig import mp3start as M
from tests.audio import mp3_start
from tests.test_tagio import TempDir

FRAME, RATE = 1152, 44100


class Header(TempDir):
    def mp3(self, name, **kw):
        p = self.path(name)
        with open(p, "wb") as fh:
            fh.write(b"ID3\x03\x00\x00\x00\x00\x00\x0a" + bytes(10) + mp3_start(**kw))
        return p

    def test_reads_the_lame_tag_after_an_id3_tag(self):
        h = M.read(self.mp3("a.mp3", encoder=b"LAME3.100"))
        self.assertEqual((h.rate, h.frame, h.tag_frame, h.encoder, h.delay, h.crc_ok),
                         (44100, 1152, True, b"LAME3.100", 576, True))
        self.assertFalse(M.read(self.mp3("b.mp3", crc_ok=False)).crc_ok)
        self.assertFalse(M.read(self.mp3("c.mp3", tag=False)).tag_frame)

    def test_not_an_mp3(self):
        p = self.path("x.mp3")
        with open(p, "wb") as fh:
            fh.write(bytes(4000))
        self.assertIsNone(M.read(p))
        self.assertEqual(M.rekordbox_lag(p), 0.0)
        self.assertEqual(M.rekordbox_lag(self.path("missing.mp3")), 0.0)

    def test_rekordbox_lag_matches_what_rekordbox_did(self):
        # Measured against rekordbox 7's own waveforms: 51 ms on a LAME file,
        # 25 ms on an ffmpeg one (good CRC or not), 12 ms with no encoder
        # delay, nothing without a tag.
        cases = [(dict(encoder=b"LAME3.100"), FRAME + 576 + 529),
                 (dict(encoder=b"Lavf58.76"), 576 + 529),
                 (dict(encoder=b"Lavf58.76", crc_ok=False), 576 + 529),
                 (dict(encoder=b"Lavf58.76", delay=0), 529),
                 (dict(tag=False), 0)]
        for i, (kw, samples) in enumerate(cases):
            with self.subTest(**kw):
                self.assertAlmostEqual(M.rekordbox_lag(self.mp3(f"{i}.mp3", **kw)),
                                       samples / RATE)

    def test_mixxx_and_mik_times_to_rekordbox(self):
        # rekordbox minus Mixxx's grids, measured on 600 tracks: 50, 23 and 10 ms
        cases = [(dict(encoder=b"LAME3.100"), FRAME + 576 + 529),
                 (dict(encoder=b"Lavc60.3"), 576 + 529),
                 (dict(encoder=b"Lavf58.76", crc_ok=False), 529),
                 (dict(tag=False), 529)]
        for i, (kw, samples) in enumerate(cases):
            p = self.mp3(f"{i}.mp3", **kw)
            for source in ("Mixxx", "Mixed In Key"):
                with self.subTest(source=source, **kw):
                    self.assertAlmostEqual(M.to_rekordbox(p, p, source), samples / RATE)
            self.assertEqual(M.to_rekordbox(p, p, "rekordbox"), 0.0)

    def test_copies(self):
        flac, copy = self.path("a.flac"), self.mp3("a.mp3", encoder=b"Lavc62.28")
        self.assertAlmostEqual(M.to_rekordbox(flac, copy, "Mixxx"), 1105 / RATE)
        self.assertAlmostEqual(M.to_rekordbox(flac, copy, "rekordbox"), 1105 / RATE)
        self.assertEqual(M.to_rekordbox(flac, flac, "Mixxx"), 0.0)
        # An MP3 decoded to AIFF by ffmpeg: from macOS's timeline to ffmpeg's
        mp3 = self.mp3("b.mp3", encoder=b"Lavf58.76", crc_ok=False)
        self.assertAlmostEqual(M.to_rekordbox(mp3, self.path("b.aiff"), "Mixxx"),
                               -576 / RATE)
