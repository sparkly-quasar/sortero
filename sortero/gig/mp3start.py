"""Where each program's time zero falls in an MP3, so a beat grid made by one
lands on the kick in another.

An MP3 starts with silence that isn't in the music: the encoder's delay (576
samples from LAME) plus the decoder's own 529. A gapless decoder trims it,
reading the delay from the LAME tag in the first frame, and some decoders
also treat that tag frame (1152 samples of silence) as audio. Programs differ
in all three, so a beat at 10.000 s in one program can be at 10.051 s in
another. Measured on a real collection (macOS, 2026-11):

  rekordbox 7     trims nothing, and plays the tag frame as silence when it's
                  a LAME tag with a good CRC. Its own beat grids and waveforms
                  sit 51 ms (LAME) or 25 ms (ffmpeg's Lavf/Lavc tag) after a
                  gapless decode, and on time for an MP3 without a tag.
                  Pioneer players read rekordbox's grids, so share this.
  ffmpeg          trims encoder delay + 529 whenever the tag says LAME, Lavf
                  or Lavc, even with a bad CRC; nothing without a tag. Sortero's
                  copies are made with it, so their audio is ffmpeg's timeline.
  Mixxx, Mixed    (macOS's decoder, which both use) trims encoder delay + 529
  In Key          when the tag is LAME/Lavf/Lavc with a good CRC, and 529
                  otherwise. Their grids agreed within 2 ms of each other in
                  every kind of file.

Checked on 604 MP3s Mixxx and rekordbox had both analysed: with no correction
21 had Mixxx's grid within 8 ms of rekordbox's; with it, 485 (the rest is the
two beat trackers disagreeing). Each "origin" below is the sample where that
program's time zero falls, counting from the first sample of the first frame.
"""
import struct
from dataclasses import dataclass

RATES = {3: (44100, 48000, 32000), 2: (22050, 24000, 16000), 0: (11025, 12000, 8000)}
DECODER_DELAY = 529
GAPLESS_TAGS = (b"LAME", b"Lavf", b"Lavc")

REKORDBOX, MAC, FFMPEG = "rekordbox", "mac", "ffmpeg"
# which decoder each cue source's times were measured with (cues.Marks.source)
SOURCE_DECODER = {"rekordbox": REKORDBOX, "Mixed In Key": MAC, "Mixxx": MAC}


@dataclass
class Header:
    rate: int
    frame: int                  # samples per frame: 1152, or 576 for MPEG-2/2.5
    tag_frame: bool = False     # the first frame is a Xing/Info tag, not audio
    encoder: bytes = b""        # "LAME3.100", "Lavc62.28"...
    delay: int = 0              # encoder delay from the LAME tag
    crc_ok: bool = False        # the LAME tag's own CRC matches


def _crc16(data):
    crc = 0
    for b in data:
        crc ^= b
        for _ in range(8):
            crc = (crc >> 1) ^ 0xA001 if crc & 1 else crc >> 1
    return crc


def _frame_at(d, i):
    """(version, rate, mono, protected) if a Layer III frame header starts at i."""
    if i + 4 > len(d) or d[i] != 0xFF or d[i + 1] & 0xE0 != 0xE0:
        return None
    version, layer = (d[i + 1] >> 3) & 3, (d[i + 1] >> 1) & 3
    bitrate, rate = d[i + 2] >> 4, (d[i + 2] >> 2) & 3
    if version not in RATES or layer != 1 or bitrate in (0, 15) or rate == 3:
        return None
    return version, RATES[version][rate], d[i + 3] >> 6 == 3, not d[i + 1] & 1


def read(path, limit=1 << 16):
    """The first frame's facts, or None if this isn't an MP3 that can be read."""
    try:
        with open(path, "rb") as fh:
            d = fh.read(10)
            start = 0
            if d[:3] == b"ID3" and len(d) == 10:
                size = (d[6] << 21) | (d[7] << 14) | (d[8] << 7) | d[9]
                start = 10 + size + (10 if d[5] & 0x10 else 0)
            fh.seek(start)
            d = fh.read(limit)
    except OSError:
        return None
    i = next((j for j in range(len(d) - 3) if _frame_at(d, j)), None)
    if i is None:
        return None
    version, rate, mono, protected = _frame_at(d, i)
    h = Header(rate, 1152 if version == 3 else 576)
    side = (17 if mono else 32) if version == 3 else (9 if mono else 17)
    x = i + 4 + side + (2 if protected else 0)
    if d[x:x + 4] not in (b"Xing", b"Info") or x + 8 > len(d):
        return h
    h.tag_frame = True
    flags = struct.unpack(">I", d[x + 4:x + 8])[0]
    o = x + 8
    for bit, size in ((1, 4), (2, 4), (4, 100), (8, 4)):
        if flags & bit:
            o += size
    if o + 36 > len(d):
        return h
    h.encoder = d[o:o + 9].rstrip(b"\0 ")
    if h.encoder[:4] in GAPLESS_TAGS:
        h.delay = (d[o + 21] << 4) | (d[o + 22] >> 4)
        h.crc_ok = _crc16(d[i:o + 34]) == struct.unpack(">H", d[o + 34:o + 36])[0]
    return h


def origin(h, decoder):
    """Where `decoder`'s time zero is, in samples from the start of the first frame."""
    lead = h.frame if h.tag_frame else 0
    gapless = h.encoder[:4] in GAPLESS_TAGS
    if decoder == REKORDBOX:
        return 0 if gapless and h.encoder[:4] == b"LAME" and h.crc_ok else lead
    if decoder == FFMPEG:
        return lead + (h.delay + DECODER_DELAY if gapless else 0)
    if decoder == MAC:
        return lead + (h.delay if gapless and h.crc_ok else 0) + DECODER_DELAY
    raise ValueError(decoder)


def _offset(path, a, b, header=read):
    """Seconds to add to a time in decoder a's timeline to get decoder b's."""
    h = header(path) if path.lower().endswith(".mp3") else None
    if h is None:
        return 0.0
    return (origin(h, a) - origin(h, b)) / h.rate


def rekordbox_lag(path, header=read):
    """How much later rekordbox (and a Pioneer player) puts the same beat than a
    gapless decode of this file does. 0 for anything but MP3."""
    return _offset(path, FFMPEG, REKORDBOX, header)


def to_rekordbox(original, played, source, header=read):
    """Seconds to add to a time `source` measured on `original` for rekordbox
    playing `played` (the original itself, or Sortero's copy of it).

    A copy is ffmpeg's decode of the original, so a time goes from the
    source's timeline to ffmpeg's on the original, then from ffmpeg's to
    rekordbox's on the copy."""
    decoder = SOURCE_DECODER.get(source, MAC)
    return (_offset(original, decoder, FFMPEG, header)
            + _offset(played, FFMPEG, REKORDBOX, header))
