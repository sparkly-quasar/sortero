"""A rekordbox XML of the gig: the playlists, in set order, pointing at gig-safe files.

rekordbox reads it as its "rekordbox xml" library; from there the playlists
are dragged into rekordbox and exported to the stick (HOW_TO). The layout
follows rekordbox's own xml_format_list.pdf
(https://cdn.rekordbox.com/files/20200410160904/xml_format_list.pdf):

  DJ_PLAYLISTS
    PRODUCT
    COLLECTION Entries=n
      TRACK TrackID Name Artist ... Location AverageBpm Tonality
        TEMPO Inizio Bpm Metro Battito
        POSITION_MARK Name Type Start End Num
    PLAYLISTS
      NODE Type=0 Name=ROOT
        NODE Type=0 Name=<the gig>
          NODE Type=1 Name="01 Warmup" KeyType=0 Entries=n
            TRACK Key=<TrackID>

Locations are file://localhost URIs. Numbers use a dot, whatever the locale.

Times are rekordbox's, as its own XML export has them: on an MP3 rekordbox
starts 25 or 51 ms later than Mixxx and Mixed In Key do, so their cues and
grids move by that much (mp3start has the measurements). rekordbox keeps a
BPM to two decimals, so a grid whose tempo has more is written as several
TEMPO rows, re-anchored every few bars before it drifts off the beat.
"""
import math, os, time, urllib.parse
import xml.etree.ElementTree as ET

from . import cues, mp3start
from ..tagio import Track
from ..version import __version__

FILE_NAME = "Sortero gig.xml"
DRIFT = 0.001                   # seconds a two-decimal BPM may drift before a new TEMPO


def location(path):
    """A local path as rekordbox writes it: file://localhost/... with %-escapes."""
    p = os.path.abspath(path).replace("\\", "/")
    if not p.startswith("/"):                 # C:/Music/... on Windows
        p = "/" + p
    return "file://localhost" + urllib.parse.quote(p, safe="/:")


def _num(x, places=2):
    return f"{x:.{places}f}"


def _bpm(value):
    try:
        bpm = float(str(value).replace(",", "."))
    except (TypeError, ValueError):
        return None
    return bpm if 20 <= bpm <= 400 else None


def _no_slash(value):
    """rekordbox names the stick's folders Contents/<Artist>/<Album>, so a "/" in
    either ("OFF / GRID") would make two folders, the first ending in a space that
    FAT32 drops. It becomes "-", as on the backup stick."""
    return value.replace("/", "-")


def _track_attrs(track_id, path, info):
    t = Track(path)
    get = (lambda f: (t.get(f) or "").strip()) if t.ok else (lambda f: "")
    attrs = {"TrackID": str(track_id), "Name": get("title") or os.path.splitext(
                 os.path.basename(path))[0],
             "Artist": _no_slash(get("artist")), "Album": _no_slash(get("album")), "Genre": get("genre"),
             "Grouping": get("grouping"), "Comments": get("comment"),
             "Tonality": get("key"), "Location": location(path)}
    try:
        attrs["Size"] = str(os.path.getsize(path))
    except OSError:
        pass
    if info is not None:
        duration = info.extras.get("duration") or 0
        if duration:
            attrs["TotalTime"] = str(int(duration))
        if info.rate:
            attrs["SampleRate"] = str(info.rate)
        if info.kbps:
            attrs["BitRate"] = str(info.kbps)
    bpm = _bpm(get("bpm"))
    if bpm:
        attrs["AverageBpm"] = _num(bpm)
    return {k: v for k, v in attrs.items() if v != ""}


def _bar(meter):
    try:
        return max(1, int(str(meter).split("/")[0]))
    except ValueError:
        return 4


def tempo_rows(grids, duration=0):
    """[cues.Grid] as TEMPO rows: BPM to two decimals, as rekordbox keeps it.

    The first beat moves back (or forward) by whole beats to the first one at or
    after 0, as rekordbox's own grids start, with its beat of the bar to match.
    Where rounding the BPM would let the grid slip more than DRIFT by the next
    stretch or the end, a new row starts on the bar where the exact grid has
    it, every so many bars."""
    grids = sorted((g for g in grids if g.bpm > 0), key=lambda g: g.start)
    rows = []
    for i, g in enumerate(grids):
        period, bar = 60.0 / g.bpm, _bar(g.meter)
        start, beat = g.start, (int(g.beat) - 1) % bar
        end = grids[i + 1].start if i + 1 < len(grids) else duration
        if i == 0:
            back = math.floor(start / period + 1e-9)
            start, beat = start - back * period, (beat - back) % bar
        written = round(g.bpm, 2)
        slip = abs(60.0 / written - period)
        step = (max(1, int(DRIFT / slip) // bar) * bar
                if slip > 1e-12 and end - start > DRIFT / slip * period else 0)
        n = 0
        while True:
            rows.append(cues.Grid(start + n * period, written, g.meter, beat + 1))
            n += step
            if not step or start + n * period >= end - 1e-6:
                break
    return rows


def build(items, sets, gig_name, finder=None, progress=None):
    """The XML tree, and how many tracks got cues and grids from where (cues.tally).

    `sets` is [(playlist name, [original paths in order])]; `items` the
    checked tracks, which say what file plays for each original. Reading each
    track's cues means opening it, so `progress(i, total, what)` hears of each.
    """
    by_src = _usable(items)
    total = len({cues.key(src) for _, originals in sets for src in originals
                 if cues.key(src) in by_src})
    root = ET.Element("DJ_PLAYLISTS", Version="1.0.0")
    ET.SubElement(root, "PRODUCT", Name="Sortero", Version=__version__, Company="Sortero")
    collection = ET.SubElement(root, "COLLECTION")
    ids, counts = {}, {"cues": {}, "grids": {}}

    def track_id(it):
        k = cues.key(it.playable)
        if k in ids:
            return ids[k]
        tid = len(ids) + 1
        ids[k] = tid
        if progress:
            progress(tid, total, "reading cue points and beat grids")
        el = ET.SubElement(collection, "TRACK", _track_attrs(tid, it.playable, it.info))
        marks = finder.find(it.src) if finder else None
        if marks:
            marks = marks.shifted(
                mp3start.to_rekordbox(it.src, it.playable, marks.source),
                mp3start.to_rekordbox(it.src, it.playable, marks.grid_from))
            cues.tally(counts, marks)
            if marks.grids and "AverageBpm" not in el.attrib:
                el.set("AverageBpm", _num(marks.grids[0].bpm))
            duration = (it.info.extras.get("duration") or 0) if it.info else 0
            for g in tempo_rows(marks.grids, duration):
                ET.SubElement(el, "TEMPO", Inizio=_num(g.start, 3), Bpm=_num(g.bpm),
                              Metro=g.meter, Battito=str(g.beat))
            for m in marks.marks:
                attrs = {"Name": m.name, "Type": str(m.type), "Start": _num(m.start, 3),
                         "Num": str(m.num)}
                if m.end is not None:
                    attrs["End"] = _num(m.end, 3)
                ET.SubElement(el, "POSITION_MARK", attrs)
        return tid

    playlists = ET.SubElement(root, "PLAYLISTS")
    top = ET.SubElement(playlists, "NODE", Type="0", Name="ROOT", Count="1")
    folder = ET.SubElement(top, "NODE", Type="0", Name=gig_name, Count=str(len(sets)))
    for name, (_, originals) in zip(playlist_names(sets), sets):
        keys = [track_id(by_src[cues.key(src)]) for src in originals
                if cues.key(src) in by_src]
        node = ET.SubElement(folder, "NODE", Type="1", Name=name,
                             KeyType="0", Entries=str(len(keys)))
        for tid in keys:
            ET.SubElement(node, "TRACK", Key=str(tid))
    collection.set("Entries", str(len(ids)))
    return ET.ElementTree(root), counts


def _usable(items):
    """The checked tracks that have something to play, by their original's path."""
    return {cues.key(it.src): it for it in items if it.playable}


def short(items, sets):
    """[(playlist name, tracks that can go in, tracks it lists)] for each playlist
    the playlists file would leave tracks out of, in set order."""
    by_src = _usable(items)
    out = []
    for name, originals in sets:
        have = sum(1 for src in originals if cues.key(src) in by_src)
        if have < len(originals):
            out.append((name, have, len(originals)))
    return out


def playlist_names(sets):
    """The playlists' names in the XML, numbered in set order: "01 Warmup"."""
    width = max(2, len(str(len(sets))))
    return [f"{i:0{width}d} {name}" for i, (name, _) in enumerate(sets, 1)]


def write(path, tree):
    """Write it, replacing the last one only once the new one is complete."""
    ET.indent(tree, space="  ")
    tmp = path + ".tmp"
    tree.write(tmp, encoding="UTF-8", xml_declaration=True)
    os.replace(tmp, path)
    return path


def gig_name():
    return time.strftime("Sortero gig %Y-%m-%d")


def how_to(xml_path):
    """Steps for rekordbox, from its 7.2.18 manual (pp. 19, 46, 108 and 246:
    https://cdn.rekordbox.com/files/20260807093645/rekordbox7.2.18_manual_EN.pdf)
    and AlphaTheta's USB notice (profiles.LIBRARY_NOTICE). Short enough to
    follow with rekordbox open beside Sortero."""
    return [
        "In rekordbox (once):",
        "  1. Preferences > View > Layout: tick “rekordbox xml” under Media Browser.",
        "  2. Preferences > Advanced > Database > rekordbox xml > Imported Library:",
        f"     choose {xml_path}",
        "",
        "Each gig:",
        "  3. In the tree view, double-click “rekordbox xml”, then “Playlists”.",
        "     (Click the refresh icon if it shows an older gig.)",
        "  4. Drag this gig's playlists onto “Playlists”. rekordbox adds the tracks",
        "     and analyses any it hasn't seen.",
        "  5. Drag those playlists onto the stick under “Devices”. Use rekordbox",
        "     7.2.11 or later: it writes both the Device Library older players read",
        "     and the OneLibrary the newest ones (CDJ-3000X, OPUS-QUAD) read.",
        "  6. Come back here and check the stick.",
    ]


def engine_how_to(xml_path):
    """Steps for Engine DJ, for Denon players, from the Engine DJ User Guide
    v5.0.0 pp. 4, 18 and 30-33 (see docs/research/denon-engine-dj.md). Engine
    DJ reads the same rekordbox XML, cue points, loops and beat grids included."""
    return [
        "In Engine DJ (once):",
        "  1. In the Library preferences, set Rekordbox Library Integration to On.",
        "",
        "Each gig:",
        "  2. Click Import in the toolbar, then Rekordbox.",
        f"  3. Click Select XML and choose {xml_path}",
        "  4. Click Manually Select, then right-click each of this gig's playlists",
        "     and choose Import as Playlist. If Engine DJ asks, choose whether",
        "     memory cues come in as memory cues or hot cues.",
        "  5. Plug in the stick. Click Export in the toolbar to open Sync Manager,",
        "     choose the stick, tick this gig's playlists and click Export to Drive.",
        "     Leave about 500 MB free for Engine's library.",
        "  6. Come back here and check the stick.",
        "",
        "Engine DJ 5 writes a library that players on Engine OS 4.3.4 or older may",
        "show without artwork. On MP3s the file's times are rekordbox's, as in an",
        "XML rekordbox exports itself.",
    ]
