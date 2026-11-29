"""Where Gig prep's playlists come from: Sortero's own, or ones you already have.

Sortero's own playlists, the .m3u8 files in the collection's _Playlists folder,
are always listed. Others are added from Gig prep and remembered:

  * a playlist file (.m3u or .m3u8), as rekordbox, Traktor, Mixxx, VirtualDJ or
    Apple Music export them, wherever it lives
  * any playlist file inside the collection itself, found afresh each time
    (on unless turned off), apart from _Playlists and _Quarantine
  * a watched folder of playlist files: every .m3u or .m3u8 in it, or in the
    folders inside it, is listed each time Gig prep looks, so a new export
    turns up without being added
  * a folder of tracks, played in filename order ("01 ...", "02 ...")
  * a playlist from a rekordbox XML export (File > Export Collection in xml
    format), found by its place in rekordbox's playlist folders
  * a Mixxx playlist or crate, read straight from Mixxx's library
  * a playlist from the iTunes or Music library XML, smart playlists included,
    found by its persistent ID so a rename doesn't lose it
  * a Navidrome playlist, smart playlists included, asked of the server each
    time (gig/navidrome.py)

Each is read again whenever it's used, so a playlist changed in the app that
made it is picked up. Nothing here ever writes to any of them.
"""
import collections, hashlib, os, plistlib, re, sqlite3, sys, urllib.parse
import xml.parsers.expat
import xml.etree.ElementTree as ET
from dataclasses import dataclass

from .. import playlists, settings
from ..common import AUDIO_EXTS
from . import navidrome
from .cues import location_path

SORTERO, M3U, FOLDER, REKORDBOX, MIXXX = "sortero", "m3u", "folder", "rekordbox", "mixxx"
ITUNES, NAVIDROME = "itunes", "navidrome"
WATCHED, COLLECTION = "watched", "collection"
# Not searched for playlist files: Sortero's own (listed already) and set-asides
NOT_SEARCHED = {"_Playlists", "_Quarantine"}
PLAYLIST_EXTS = (".m3u", ".m3u8")
# rekordbox XML: playlist NODEs are Type 1 (Type 0 is a folder); a playlist's
# TRACK Keys are TrackIDs when KeyType is 0, Locations when it's 1.
RB_FOLDER, RB_PLAYLIST = "0", "1"
# Mixxx keeps Auto DJ's queue (1) and the history (2) as hidden playlists
# (PlaylistDAO::HiddenType in Mixxx's src/library/dao/playlistdao.h).
MIXXX_SHOWN = 0
# What a broken iTunes/Music library XML raises
PLIST_ERRORS = (plistlib.InvalidFileException, xml.parsers.expat.ExpatError, ValueError,
                KeyError, TypeError, AttributeError)


class SourceError(Exception):
    pass


@dataclass(frozen=True)
class Source:
    kind: str
    path: str               # playlist file, track folder, XML, or Mixxx database
    name: str               # the playlist's own name
    ref: tuple = ()         # rekordbox: folder names, then the playlist's;
                            # Mixxx: ("playlist" or "crate", id);
                            # iTunes: (persistent ID, then its folder names);
                            # Navidrome: (playlist ID, "smart" or "");
                            # watched: (the watched folder,)

    @property
    def key(self):
        """Stable and unique, for remembering what's ticked. Sortero's own
        playlists keep their bare names, as Gig prep stored them before."""
        if self.kind == SORTERO:
            return self.name
        return "\x1f".join([self.kind, self.path, *map(str, self.ref)])

    @property
    def where(self):
        """Where it comes from, in a few words."""
        if self.kind == REKORDBOX:
            folders = " › ".join(self.ref[:-1])
            return f"rekordbox{': ' + folders if folders else ''}"
        if self.kind == MIXXX:
            return "Mixxx crate" if self.ref[0] == "crate" else "Mixxx playlist"
        if self.kind == ITUNES:
            folders = " › ".join(self.ref[1:])
            return f"iTunes/Music{': ' + folders if folders else ''}"
        if self.kind == NAVIDROME:
            smart = len(self.ref) > 1 and self.ref[1] == "smart"
            host = urllib.parse.urlsplit(self.path).hostname or self.path
            return f"Navidrome{' smart playlist' if smart else ''} on {host.split('.')[0]}"
        if self.kind == SORTERO:
            return "Sortero"
        return self.path

    @property
    def folder(self):
        """The watched folder a watched playlist was found in."""
        return self.ref[0] if self.kind == WATCHED and self.ref else ""

    def to_dict(self):
        return {"kind": self.kind, "path": self.path, "name": self.name,
                "ref": list(self.ref)}

    @classmethod
    def from_dict(cls, d):
        return cls(d["kind"], d["path"], d["name"], tuple(d.get("ref") or ()))


# ------------------------------------------------------------- remembering
def added():
    """The playlists added from elsewhere, in the order they were added."""
    out = []
    for d in settings.get("gig_sources") or []:
        try:
            out.append(Source.from_dict(d))
        except (KeyError, TypeError):
            continue
    return out


def remember(new):
    """Add these to the remembered list, skipping any already there. Returns
    the ones that were new."""
    have = added()
    keys = {s.key for s in have}
    fresh = []
    for s in new:
        if s.key not in keys:
            keys.add(s.key)
            fresh.append(s)
    settings.set("gig_sources", [s.to_dict() for s in have + fresh])
    return fresh


def forget(key):
    settings.set("gig_sources", [s.to_dict() for s in added() if s.key != key])


def watched():
    """The folders of playlist files Gig prep watches, in the order added."""
    return [f for f in settings.get("gig_watch_folders") or [] if isinstance(f, str)]


def watch(folder):
    """Start watching a folder. Returns False if it was already watched."""
    folder = os.path.abspath(folder)
    have = watched()
    if folder in have:
        return False
    settings.set("gig_watch_folders", have + [folder])
    return True


def unwatch(folder):
    settings.set("gig_watch_folders", [f for f in watched() if f != folder])


def watched_sources(skip=()):
    """Every playlist file in the watched folders, found afresh. A folder that
    isn't there (a drive that's unplugged) contributes nothing. `skip` holds
    playlist files already listed some other way."""
    out, seen = [], set(skip)
    for folder in watched():
        if not os.path.isdir(folder):
            continue
        for p in find_m3u(folder):
            if p in seen:
                continue
            seen.add(p)
            out.append(Source(WATCHED, p, os.path.splitext(os.path.basename(p))[0],
                              (folder,)))
    return out


def searching_collection():
    return settings.get("gig_search_collection") is not False


def collection_sources(root, skip=(), force=False):
    """Every playlist file inside the collection, found afresh. Only when Gig
    prep is set to look for them there, unless `force`."""
    if not root or not os.path.isdir(root) or not (force or searching_collection()):
        return []
    seen = set(skip)
    out = []
    for p in find_m3u(root, skip_top=NOT_SEARCHED):
        if p not in seen:
            seen.add(p)
            out.append(Source(COLLECTION, p, os.path.splitext(os.path.basename(p))[0],
                              (root,)))
    return out


def _tell_apart(found):
    """Playlist files Sortero found by itself are named after the file, so two
    can share a name - often one playlist saved as both .m3u and .m3u8. Those
    get their folder when they're in different ones, and the file type when
    that still isn't enough: "Peak (Sets)", "Peak (.m3u8)", "Peak (Inbox, .m3u)"."""
    def clashing(labels):
        n = collections.Counter(" ".join(x).casefold() for x in labels)
        return [n[" ".join(x).casefold()] > 1 for x in labels]

    names = [src.name for src in found]
    dirs = collections.defaultdict(set)
    for src in found:
        dirs[src.name.casefold()].add(os.path.dirname(src.path))
    # [folder, file type]: each added only where the name alone clashes
    extra = [[] for _ in found]
    for i, (src, clash) in enumerate(zip(found, clashing([[n] for n in names]))):
        if clash and len(dirs[src.name.casefold()]) > 1:
            extra[i].append(os.path.basename(os.path.dirname(src.path)))
    for i, (src, clash) in enumerate(zip(found, clashing(
            [[n] + e for n, e in zip(names, extra)]))):
        if clash:
            extra[i].append(os.path.splitext(src.path)[1].lower())
    return [Source(src.kind, src.path, f"{src.name} ({', '.join(e)})", src.ref) if e
            else src for src, e in zip(found, extra)]


def missing_watched():
    return [f for f in watched() if not os.path.isdir(f)]


def listed(root):
    """Every playlist Gig prep offers: Sortero's own first, then the watched
    folders' playlists, then the added ones."""
    own = []
    if root and os.path.isdir(root):
        own = [Source(SORTERO, playlists.playlist_dir(root), n)
               for n in playlists.existing(root)]
    extra = added()
    # Sortero's own playlists, or a file added by hand, aren't listed twice
    # just because they sit in a watched folder too.
    skip = {s.path for s in extra if s.kind == M3U}
    if root:
        skip |= {os.path.join(playlists.playlist_dir(root), n + ".m3u8")
                 for n in playlists.existing(root)}
    watch = watched_sources(skip)
    found = collection_sources(root, skip | {s.path for s in watch})
    return own + _tell_apart(found + watch) + extra


def everywhere(root):
    """Every playlist Sortero can see, for Your playlists: what Gig prep lists,
    plus the collection's own playlist files even when Gig prep isn't looking
    for them there."""
    found = listed(root)
    if searching_collection():
        return found
    have = {s.path for s in found if s.kind != SORTERO}
    if root:
        have |= {os.path.join(playlists.playlist_dir(root), n + ".m3u8")
                 for n in playlists.existing(root)}
    return found + _tell_apart(collection_sources(root, have, force=True))


def survey(root, progress=None):
    """[(Source, tracks or None if it can't be read, how many of those are missing)]
    for every playlist Sortero can see."""
    out = []
    found = everywhere(root)
    for i, src in enumerate(found, 1):
        try:
            paths = tracks(src, root)
            out.append((src, len(paths), sum(not os.path.exists(p) for p in paths)))
        except SourceError:
            out.append((src, None, 0))
        if progress:
            progress(i, len(found))
    return out


def for_gig(src, root):
    """The Source Gig prep lists for this playlist, remembering it first if Gig
    prep wouldn't otherwise see it: a playlist file in the collection while
    Gig prep isn't looking there is added as a playlist file."""
    if src.key in {s.key for s in listed(root)}:
        return src
    if src.kind == COLLECTION:
        src = m3u_sources([src.path])[0]
    remember([src])
    return src


def removable(src):
    """Can this be taken off the list? Only what was added to it: Sortero's own
    and the collection's are found by themselves, and a watched folder's go
    when the folder stops being watched."""
    return src.kind not in (SORTERO, COLLECTION, WATCHED)


def file_of(src):
    """The file to show in Finder or Explorer for this playlist."""
    if src.kind == SORTERO:
        return os.path.join(src.path, src.name + ".m3u8")
    return src.path


# ------------------------------------------------------------------ tracks
def tracks(src, root=None):
    """The paths a playlist points at, in order, whether or not they exist.

    Raises SourceError when the playlist itself can't be read.
    """
    try:
        if src.kind == SORTERO:
            return playlists.entries(root, src.name)
        if src.kind in (M3U, WATCHED, COLLECTION):
            return read_m3u(src.path)
        if src.kind == FOLDER:
            return folder_tracks(src.path)
        if src.kind == REKORDBOX:
            return _rekordbox(src.path).tracks(src.ref)
        if src.kind == MIXXX:
            return _mixxx_tracks(src.path, *src.ref)
        if src.kind == ITUNES:
            return _itunes(src.path).tracks(src.ref[0], src.name)
        if src.kind == NAVIDROME:
            return _navidrome_tracks(src, root)
    except navidrome.NavidromeError as e:
        raise SourceError(str(e)) from e
    except (OSError, ET.ParseError, sqlite3.Error, *PLIST_ERRORS) as e:
        raise SourceError(_why(src, e)) from e
    raise SourceError(f"Sortero doesn't know how to read “{src.name}”.")


def _why(src, e):
    if isinstance(e, FileNotFoundError):
        return f"{src.path} isn't there any more."
    if isinstance(e, ET.ParseError):
        return f"{os.path.basename(src.path)} isn't a rekordbox XML Sortero can read ({e})."
    if isinstance(e, sqlite3.Error):
        return f"Mixxx's library couldn't be read ({e})."
    if src.kind == ITUNES and not isinstance(e, OSError):
        return (f"{os.path.basename(src.path)} isn't an iTunes or Music library XML "
                f"Sortero can read ({e}).")
    return f"{src.path} couldn't be read ({e.strerror or e})."


def resolve(chosen, root, log=print):
    """[(name, [paths])] for these Sources, in order. One that can't be read
    is logged and left out, so the rest of the gig still goes ahead."""
    sets = []
    for src in chosen:
        try:
            sets.append((src.name, tracks(src, root)))
        except SourceError as e:
            log(f"Couldn't read the playlist “{src.name}”: {e}")
    return sets


# -------------------------------------------------------------------- m3u
def _decode(raw, ext):
    if raw.startswith(b"\xef\xbb\xbf"):
        return raw[3:].decode("utf-8", "replace")
    try:
        return raw.decode("utf-8")
    except UnicodeDecodeError:
        # .m3u from older apps (iTunes, Winamp) is in the system's code page;
        # on the machines DJs use, that's nearly always Windows-1252.
        return raw.decode("utf-8" if ext == ".m3u8" else "cp1252", "replace")


_WINDOWS_ABS = re.compile(r"^[A-Za-z]:[\\/]|^\\\\")


def _entry_path(line, base):
    if line.lower().startswith("file:"):
        return location_path(line)
    if re.match(r"^[a-z][a-z0-9+.-]*://", line, re.I):
        return None                                 # a stream URL, not a file
    if os.sep == "/" and "\\" in line:
        if _WINDOWS_ABS.match(line):
            return line                             # C:\... on a Mac: can't be here
        line = line.replace("\\", "/")
    p = os.path.expanduser(line)
    return os.path.normpath(p if os.path.isabs(p) else os.path.join(base, p))


def read_m3u(path):
    """The tracks an .m3u or .m3u8 lists, in order. Relative paths are taken
    from the playlist's own folder; #EXTINF and other comments are skipped."""
    with open(path, "rb") as fh:
        text = _decode(fh.read(), os.path.splitext(path)[1].lower())
    base = os.path.dirname(os.path.abspath(path))
    out = []
    for line in text.splitlines():     # also splits Apple Music's bare \r endings
        s = line.strip()
        if s and not s.startswith("#"):
            p = _entry_path(s, base)
            if p:
                out.append(p)
    return out


def m3u_sources(paths):
    return [Source(M3U, os.path.abspath(p), os.path.splitext(os.path.basename(p))[0])
            for p in paths]


def find_m3u(folder, skip_top=()):
    """Every playlist file in this folder and the folders inside it, by name.
    Folders named in `skip_top`, directly inside `folder`, aren't looked in."""
    found = []
    for dp, dns, fns in os.walk(folder):
        dns[:] = sorted(d for d in dns if not d.startswith(".")
                        and not (dp == folder and d in skip_top))
        found += [os.path.join(dp, f) for f in fns
                  if f.lower().endswith(PLAYLIST_EXTS) and not f.startswith("._")]
    return sorted(found, key=lambda p: natural(os.path.relpath(p, folder)))


# ----------------------------------------------------------------- folders
def natural(s):
    """Sort key that puts "2 Intro" before "10 Outro"."""
    return [(0, int(t), "") if t.isdigit() else (1, 0, t.casefold())
            for t in re.split(r"(\d+)", s) if t]


def folder_tracks(folder):
    """The audio in a folder and the folders inside it, in filename order."""
    if not os.path.isdir(folder):
        raise FileNotFoundError(folder)
    found = []
    for dp, dns, fns in os.walk(folder):
        dns[:] = [d for d in dns if not d.startswith(".")]
        found += [os.path.join(dp, f) for f in fns
                  if os.path.splitext(f)[1].lower() in AUDIO_EXTS and not f.startswith(".")]
    return sorted(found, key=lambda p: natural(os.path.relpath(p, folder)))


def folder_source(folder):
    folder = os.path.abspath(folder)
    return Source(FOLDER, folder, os.path.basename(os.path.normpath(folder)) or folder)


# --------------------------------------------------------------- rekordbox
class _RekordboxXML:
    def __init__(self, path):
        self.path = path
        locations, self.playlists = {}, []         # [(ref, keytype, [keys])]
        stack = []
        for event, el in ET.iterparse(path, events=("start", "end")):
            if el.tag == "NODE":
                if event == "start":
                    stack.append(el.get("Name") or "")
                    continue
                kind, ref = el.get("Type"), tuple(stack[1:])   # [0] is ROOT
                stack.pop()
                if kind == RB_PLAYLIST:
                    keys = [t.get("Key") for t in el.findall("TRACK") if t.get("Key")]
                    self.playlists.append((ref, el.get("KeyType") or "0", keys))
                el.clear()
            elif event == "end" and el.tag == "TRACK" and el.get("Location"):
                if el.get("TrackID"):
                    locations[el.get("TrackID")] = el.get("Location")
                el.clear()
        self.locations = locations

    def sources(self):
        return [Source(REKORDBOX, self.path, ref[-1] if ref else "Untitled", ref)
                for ref, _, _ in self.playlists]

    def tracks(self, ref):
        for r, keytype, keys in self.playlists:
            if r == tuple(ref):
                locs = keys if keytype == "1" else [self.locations.get(k) for k in keys]
                return [location_path(l) for l in locs if l]
        raise SourceError(f"There's no playlist “{' › '.join(ref)}” in "
                          f"{os.path.basename(self.path)} any more.")


_xml_cache = {}


def _rekordbox(path):
    stamp = os.stat(path).st_mtime_ns
    hit = _xml_cache.get(path)
    if hit and hit[0] == stamp:
        return hit[1]
    xml = _RekordboxXML(path)
    _xml_cache.clear()          # one big XML at a time is plenty to hold on to
    _xml_cache[path] = (stamp, xml)
    return xml


def rekordbox_sources(xml_path):
    """Every playlist in a rekordbox XML, in rekordbox's own order."""
    try:
        return _rekordbox(xml_path).sources()
    except (OSError, ET.ParseError) as e:
        raise SourceError(_why(Source(REKORDBOX, xml_path, ""), e)) from e


# ---------------------------------------------------------- iTunes / Music
def itunes_candidates():
    """Where iTunes and the Music app write their library XML, once "Share
    Library XML with other applications" is on (rekordbox reads the same file)."""
    music = os.path.join(os.path.expanduser("~"), "Music")
    if sys.platform == "darwin":
        return [os.path.join(music, "Music", "Library.xml"),
                os.path.join(music, "iTunes", "iTunes Music Library.xml"),
                os.path.join(music, "iTunes", "iTunes Library.xml")]
    return [os.path.join(music, "iTunes", "iTunes Music Library.xml"),
            os.path.join(music, "iTunes", "iTunes Library.xml")]


def find_itunes():
    for p in itunes_candidates():
        if os.path.isfile(p):
            return p
    return None


class _ITunesLibrary:
    """The library XML, a plist: every track's Location under Tracks, and
    the playlists in order. A smart playlist lists the tracks its rules matched
    when the XML was last written, which Music does whenever the library changes."""

    def __init__(self, path):
        self.path = path
        with open(path, "rb") as fh:
            lib = plistlib.load(fh)
        self.locations = {str(t.get("Track ID", k)): t["Location"]
                          for k, t in (lib.get("Tracks") or {}).items()
                          if isinstance(t, dict) and t.get("Location")}
        pls = [p for p in lib.get("Playlists") or [] if isinstance(p, dict)]
        names = {p.get("Playlist Persistent ID"): (p.get("Name") or "Untitled",
                                                   p.get("Parent Persistent ID"))
                 for p in pls if p.get("Folder")}
        self.playlists = {}         # persistent ID: (name, folders, [track IDs])
        for p in pls:
            pid = p.get("Playlist Persistent ID")
            # the whole library, Music, Movies, Purchased and the like are
            # built in; a folder's tracks are its playlists' tracks
            if (not pid or p.get("Folder") or p.get("Master") or
                    p.get("Distinguished Kind") or p.get("Visible") is False):
                continue
            folders, parent = [], p.get("Parent Persistent ID")
            while parent in names and len(folders) < 50:
                folders.insert(0, names[parent][0])
                parent = names[parent][1]
            ids = [str(i["Track ID"]) for i in p.get("Playlist Items") or []
                   if isinstance(i, dict) and "Track ID" in i]
            self.playlists[pid] = (p.get("Name") or "Untitled", tuple(folders), ids)

    def sources(self):
        return [Source(ITUNES, self.path, name, (pid, *folders))
                for pid, (name, folders, _) in self.playlists.items()]

    def tracks(self, pid, name=""):
        if pid not in self.playlists:
            raise SourceError(f"There's no playlist “{name}” in "
                              f"{os.path.basename(self.path)} any more.")
        # a track with no Location is in the cloud only, so there's no file to play
        return [location_path(self.locations[i]) for i in self.playlists[pid][2]
                if i in self.locations]


_itunes_cache = {}


def _itunes(path):
    stamp = os.stat(path).st_mtime_ns
    hit = _itunes_cache.get(path)
    if hit and hit[0] == stamp:
        return hit[1]
    lib = _ITunesLibrary(path)
    _itunes_cache.clear()
    _itunes_cache[path] = (stamp, lib)
    return lib


def itunes_sources(xml_path):
    """Every playlist in the iTunes or Music library XML, in its own order."""
    try:
        return _itunes(xml_path).sources()
    except (OSError, *PLIST_ERRORS) as e:
        raise SourceError(_why(Source(ITUNES, xml_path, ""), e)) from e


# ------------------------------------------------------------------- Mixxx
def _connect(db):
    if not os.path.isfile(db):
        raise FileNotFoundError(db)
    # read-only, so Mixxx can stay open
    return sqlite3.connect(f"file:{urllib.parse.quote(db)}?mode=ro", uri=True)


def mixxx_sources(db):
    """Mixxx's playlists in its own order, then its crates by name."""
    try:
        con = _connect(db)
        try:
            pls = con.execute("SELECT id, name FROM Playlists WHERE hidden = ? "
                              "ORDER BY position, id", (MIXXX_SHOWN,)).fetchall()
            crates = con.execute("SELECT id, name FROM crates "
                                 "ORDER BY name COLLATE NOCASE").fetchall()
        finally:
            con.close()
    except (OSError, sqlite3.Error) as e:
        raise SourceError(_why(Source(MIXXX, db, ""), e)) from e
    return ([Source(MIXXX, db, n or "Untitled", ("playlist", i)) for i, n in pls] +
            [Source(MIXXX, db, n or "Untitled", ("crate", i)) for i, n in crates])


def _mixxx_tracks(db, what, ident):
    con = _connect(db)
    try:
        if what == "playlist":
            if not con.execute("SELECT 1 FROM Playlists WHERE id = ?", (ident,)).fetchone():
                raise SourceError("That Mixxx playlist has been deleted.")
            rows = con.execute(
                "SELECT tl.location FROM PlaylistTracks pt "
                "JOIN library l ON l.id = pt.track_id "
                "JOIN track_locations tl ON tl.id = l.location "
                "WHERE pt.playlist_id = ? ORDER BY pt.position", (ident,)).fetchall()
        else:
            if not con.execute("SELECT 1 FROM crates WHERE id = ?", (ident,)).fetchone():
                raise SourceError("That Mixxx crate has been deleted.")
            # a crate has no order of its own, so it plays in filename order
            rows = con.execute(
                "SELECT tl.location FROM crate_tracks ct "
                "JOIN library l ON l.id = ct.track_id "
                "JOIN track_locations tl ON tl.id = l.location "
                "WHERE ct.crate_id = ?", (ident,)).fetchall()
            rows.sort(key=lambda r: natural(os.path.basename(r[0] or "")))
    finally:
        con.close()
    return [os.path.normpath(r[0]) for r in rows if r[0]]


# --------------------------------------------------------------- Navidrome
def navidrome_sources(url=None):
    """[(Source, track count)] for every playlist on the saved Navidrome, by name."""
    try:
        c = navidrome.client(url)
        return [(Source(NAVIDROME, c.url, p["name"], (p["id"], "smart" if p["smart"] else "")),
                 p["songCount"]) for p in c.playlists()]
    except navidrome.NavidromeError as e:
        raise SourceError(str(e)) from e


def count(src, root=None):
    """How many tracks a playlist has. For Navidrome that's from the list of
    playlists, one request for all of them, rather than one each."""
    if src.kind != NAVIDROME:
        return len(tracks(src, root))
    try:
        for p in navidrome.client(src.path).playlists():
            if p["id"] == src.ref[0]:
                return p["songCount"]
    except navidrome.NavidromeError as e:
        raise SourceError(str(e)) from e
    raise SourceError(f"“{src.name}” has been deleted from Navidrome.")


def measure(src, root=None):
    """(how many tracks, a fingerprint of which tracks) for a playlist. The
    fingerprint changes when its tracks do, even when the count doesn't (one
    song swapped for another), so a stick checked for the old tracks isn't
    taken as checked for the new. For Navidrome it comes from the list of
    playlists, as count() does: the count, total length and when the server
    last changed or worked out the playlist."""
    if src.kind == NAVIDROME:
        try:
            for p in navidrome.client(src.path).playlists():
                if p["id"] == src.ref[0]:
                    return p["songCount"], (f'{p["songCount"]}:{p.get("duration", 0)}:'
                                            f'{p.get("changed", "")}')
        except navidrome.NavidromeError as e:
            raise SourceError(str(e)) from e
        raise SourceError(f"“{src.name}” has been deleted from Navidrome.")
    found = tracks(src, root)
    return len(found), fingerprint(found)


def fingerprint(paths):
    """A short fingerprint of a list of paths, in order."""
    return hashlib.sha1("\n".join(paths).encode("utf-8", "surrogateescape")).hexdigest()[:16]


def _navidrome_tracks(src, root):
    found = navidrome.client(src.path).tracks(src.ref[0])
    if found is None:
        raise SourceError(f"“{src.name}” has been deleted from Navidrome.")
    if not root:
        raise SourceError("Choose your collection folder first: Navidrome's tracks "
                          "are found in it.")
    return navidrome.local_paths(found, root)
