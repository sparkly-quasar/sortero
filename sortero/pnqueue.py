"""Run Platinum Notes over tracks already filed in the library, and keep them in Mixxx.

The Processed lane (processed.py) is for new music: Platinum Notes runs before
analysis, and its output is filed like any other track. This is for the other
case: a track that is already filed, cued and gridded in Mixxx, and only later
found to need Platinum Notes (its comment says "needs Platinum Notes").

Running Platinum Notes on it the usual way loses that work. Platinum Notes writes
a new file with "_PN" on the name, Mixxx sees a stranger, and the cues, loops,
grid, playlists and crates stay with the original. So this runs as a queue
that touches the library only once, at the end:

  choose     tracks whose comment says "needs Platinum Notes", in the file or in
             Mixxx, plus any picked by hand. DJ mixes are shown but left out.
  stage      copy (never move) each one into <queue>/to-process and write
             <queue>/manifest.json: {name: {"relpath", "duration", "excluded"?}}
  process    Platinum Notes, by hand: it has no command line
  verify     each staged file has exactly one output, a real MP3 at no lower a
             bitrate, within a second of the original's length
  swap       each output goes in at the original's path and name, the original
             goes to _Quarantine, and Mixxx is relinked (mixxx.relink) so the
             cues and grid stay with the track. One History entry undoes it all.
  clean up   staged copies and leftovers go to <queue>/done, also undoable

Mixxx's analysis is kept, not redone. README says to run Platinum Notes before
analysing, because re-encoding leaves the analysis describing a file that no
longer exists. Here that is handled on purpose instead of avoided:

* tags: anything the original's tags say that the output's don't (key, BPM,
  energy, Mixed In Key's grid) is copied across before the swap, and a key or
  BPM that came back different is reported.
* the grid: Mixxx's grid and cues are counted in samples from the start of the
  file. Verify refuses an output more than a second longer or shorter, and the
  swap lists any track whose length moved by more than GRID_DRIFT, which is
  where a grid could have slipped, so those few can be checked in Mixxx.
  Re-analysing every track instead would throw away grids set by hand.

Things a real run went wrong on, each covered by tests/test_pnqueue.py:
Dropbox online-only files (read in full before copying, and copies checked),
Platinum Notes writing names in a different Unicode form from the source (all
names are compared in NFC), output nested in processed/to-process when a folder
was dropped on it (processed/ is searched all the way down), byte-identical
duplicate outputs from a second pass (one kept, the rest set aside, none
deleted), and a Mixxx library that had drifted from the other Mac's (which
database was read, and when it last changed, is always shown).
"""
import collections, filecmp, json, os, re, shutil, sqlite3, subprocess, sys, threading, time
import unicodedata
import tkinter as tk
from dataclasses import dataclass, field
from tkinter import filedialog, messagebox, ttk

from . import durable, mixxx, playlists
from .common import AUDIO_EXTS
from .journal import Journal
from .organize import MIX_MIN_SECONDS, QUARANTINE
from .tagio import Track

TAG = "needs Platinum Notes"
TAG_RE = re.compile(r"needs\s+platinum\s+notes", re.I)
# The suffix Platinum Notes adds, as common.clean_stem strips it, and a copy
# number that can follow when it writes the same name twice.
SUFFIX_RE = re.compile(r"(?:_PN)+(?:[ _-]?\(\d+\)|[ _-]\d+)?$")
TO_PROCESS, PROCESSED, DUPLICATES, DONE = "to-process", "processed", "duplicates", "done"
MANIFEST, SWAPPED = "manifest.json", "swapped.json"
APP_NAMES = ("Platinum Notes 4", "Platinum Notes")
LENGTH_SLACK = 1.0      # seconds an output may differ from its original
GRID_DRIFT = 0.05       # seconds of length change worth checking the grid for
BITRATE_SLACK = 0.98    # a VBR average a hair under the original's still passes
MAX_KBPS = 320
SF_DATALESS = 0x40000000    # macOS: the file's contents are in the cloud, not here
SKIP_FRAMES = {"TLEN", "TSSE"}  # describe the old encode, not the track
CARRY_FIELDS = ("artist", "title", "album", "albumartist", "genre", "grouping", "key",
                "bpm", "comment", "label", "compilation", "tracknumber")
KIND = "platinum-notes"


class QueueError(Exception):
    pass


# --------------------------------------------------------------- names
def nfc(s):
    return unicodedata.normalize("NFC", s or "")


def name_key(name):
    """What a staged file and its output have in common: the name without its
    extension or Platinum Notes' suffix, in one Unicode form, any case."""
    stem = os.path.splitext(os.path.basename(nfc(name)))[0]
    return SUFFIX_RE.sub("", stem).casefold()


def _key(path):
    return nfc(os.path.normcase(os.path.normpath(path)))


def has_tag(text):
    return bool(text and TAG_RE.search(text))


def strip_tag(text):
    """The comment without "needs Platinum Notes", and without the separator
    that joined it to the rest. Everything else is kept as it was."""
    if not has_tag(text):
        return text
    s = TAG_RE.sub("", text)
    s = re.sub(r"[ \t]*([|;,/•·–-])(?:[ \t]*[|;,/•·–-])+[ \t]*", r" \1 ", s)
    s = re.sub(r"[ \t]{2,}", " ", s)
    return s.strip(" \t\r\n|;,/•·–-")


def default_queue(root):
    """Next to the collection, never inside it: nothing here is library yet."""
    return os.path.normpath(root) + " - Platinum Notes"


def online_only(path):
    """Is this a Dropbox (or iCloud) placeholder whose audio isn't on this Mac?"""
    try:
        return bool(getattr(os.stat(path), "st_flags", 0) & SF_DATALESS)
    except OSError:
        return False


def _unique(path):
    stem, ext = os.path.splitext(path)
    n = 1
    while os.path.exists(path):
        n += 1
        path = f"{stem} ({n}){ext}"
    return path


def _clock(sec):
    sec = int(round(sec or 0))
    return f"{sec // 60}:{sec % 60:02d}"


# --------------------------------------------------------------- Mixxx
@dataclass
class MixxxTrack:
    location: str       # the path exactly as Mixxx stores it
    comment: str


class MixxxView:
    """Mixxx's comments, keyed by where each track is in the collection.

    Mixxx may know the collection by another path (~/Dropbox for
    ~/Library/CloudStorage/Dropbox) or with names in another Unicode form, so
    each location is put in the collection's own form before it is compared.
    """

    def __init__(self, db, root):
        self.db = db
        self.modified = max((os.path.getmtime(p) for p in (db, db + "-wal")
                             if os.path.exists(p)), default=0)
        self.root = os.path.normpath(root)
        rootk, realroot = _key(self.root), os.path.realpath(self.root)
        self.tracks = {}
        con = sqlite3.connect(f"file:{db}?mode=ro", uri=True)
        try:
            rows = con.execute(
                "SELECT tl.location, l.comment FROM library l "
                "JOIN track_locations tl ON tl.id = l.location "
                "WHERE l.mixxx_deleted = 0 AND tl.fs_deleted = 0").fetchall()
        finally:
            con.close()
        for loc, comment in rows:
            if not loc:
                continue
            k = _key(loc)
            if not k.startswith(rootk + os.sep):
                real = os.path.realpath(loc)
                if real.startswith(realroot + os.sep):
                    k = _key(os.path.join(self.root, os.path.relpath(real, realroot)))
            self.tracks[k] = MixxxTrack(loc, comment or "")

    def find(self, path):
        return self.tracks.get(_key(path))

    def tagged(self):
        """{collection-form key: MixxxTrack} for every track Mixxx has tagged."""
        return {k: t for k, t in self.tracks.items() if has_tag(t.comment)}

    def describe(self):
        when = time.strftime("%-d %b %Y, %H:%M", time.localtime(self.modified)) \
            if self.modified else "unknown"
        return f"{self.db} (last changed {when})"


def open_mixxx(root):
    db = mixxx.find_db()
    if not db:
        return None
    try:
        return MixxxView(db, root)
    except sqlite3.Error:
        return None


# --------------------------------------------------------------- choose
@dataclass
class Candidate:
    path: str
    rel: str
    duration: float = 0.0
    in_file: bool = False
    in_mixxx: bool = False
    by_hand: bool = False
    excluded: str = ""          # why it's left out by default; "" when it isn't
    online: bool = False        # an online-only placeholder: copying downloads it
    include: bool = True

    @property
    def name(self):
        return os.path.basename(self.path)


def _why_excluded(rel, duration, is_recording):
    if duration and duration >= MIX_MIN_SECONDS:
        return f"a mix ({_clock(duration)})"
    if is_recording:
        return "in a mixes folder"
    return ""


def _candidate(rec, in_file, in_mixxx, by_hand=False):
    why = _why_excluded(rec.rel, rec.duration, rec.is_recording)
    return Candidate(rec.path, rec.rel, rec.duration or 0.0, in_file, in_mixxx, by_hand,
                     why, online_only(rec.path), include=not why)


@dataclass
class Selection:
    candidates: list
    elsewhere: list = field(default_factory=list)   # tagged in Mixxx, not in this collection
    mixxx: MixxxView = None

    def count(self, which):
        return sum(1 for c in self.candidates if which(c))


def select(root, recs, mx=None):
    """Every filed track tagged "needs Platinum Notes" in its file or in Mixxx."""
    out, seen = [], set()
    for r in recs:
        seen.add(_key(r.path))
        if r.protected:
            continue
        hit = mx.find(r.path) if mx else None
        in_file, in_mixxx = has_tag(r.comment), bool(hit and has_tag(hit.comment))
        if in_file or in_mixxx:
            out.append(_candidate(r, in_file, in_mixxx))
    elsewhere = sorted(t.location for k, t in (mx.tagged().items() if mx else ())
                       if k not in seen)
    return Selection(out, elsewhere, mx)


def candidate_for(root, rec, mx=None):
    """A track picked by hand. It's in the queue whatever its comment says."""
    hit = mx.find(rec.path) if mx else None
    c = _candidate(rec, has_tag(rec.comment), bool(hit and has_tag(hit.comment)), True)
    return c


# --------------------------------------------------------------- the queue
def _folder(queue, name):
    return os.path.join(queue, name)


def load_manifest(queue):
    try:
        with open(_folder(queue, MANIFEST), encoding="utf-8") as fh:
            return json.load(fh)
    except FileNotFoundError:
        return {}


def load_swapped(queue):
    try:
        with open(_folder(queue, SWAPPED), encoding="utf-8") as fh:
            return json.load(fh)
    except FileNotFoundError:
        return {}


def _audio_under(folder):
    out = []
    for dirpath, dirnames, filenames in os.walk(folder):
        dirnames[:] = sorted(d for d in dirnames if not d.startswith("."))
        for fn in sorted(filenames):
            if fn.startswith(".") or os.path.splitext(fn)[1].lower() not in AUDIO_EXTS:
                continue
            out.append(os.path.join(dirpath, fn))
    return out


def staged(queue):
    return _audio_under(_folder(queue, TO_PROCESS))


def queued(manifest):
    return {n: e for n, e in manifest.items() if not e.get("excluded")}


def _copy(src, dst):
    """Copy every byte by reading it: that is what makes Dropbox fetch a file
    that is only a placeholder here. Written beside, then put in place."""
    part = dst + ".part"
    try:
        with open(src, "rb") as fi, open(part, "wb") as fo:
            while True:
                chunk = fi.read(1 << 20)
                if not chunk:
                    break
                fo.write(chunk)
            durable.flush(fo)
        shutil.copystat(src, part)
        os.replace(part, dst)
    finally:
        if os.path.exists(part):
            os.remove(part)


def _read_through(path):
    with open(path, "rb") as fh:
        while fh.read(1 << 20):
            pass


def ensure_local(paths):
    """Read each file in full, so none is a cloud placeholder when Platinum
    Notes opens it. Returns the ones that had to be downloaded."""
    fetched = []
    for p in paths:
        if online_only(p):
            _read_through(p)
            fetched.append(p)
    return fetched


@dataclass
class StageResult:
    staged: int = 0
    downloaded: int = 0
    failed: list = field(default_factory=list)      # [(name, why)]


def stage(root, queue, candidates, progress=None):
    """Copy the chosen tracks into the queue and write the manifest.

    Reads the library, never writes to it. Refuses two tracks with one name:
    Platinum Notes names each output after its file, so one would overwrite the
    other, and the swap couldn't tell which original each came from.
    """
    if queued(load_manifest(queue)) or staged(queue):
        raise QueueError("There's already a queue in " + queue + ". Finish it (or clean "
                         "it up) before starting another.")
    chosen = [c for c in candidates if c.include]
    if not chosen:
        raise QueueError("Nothing is ticked.")
    names = collections.defaultdict(list)
    for c in chosen:
        names[name_key(c.name)].append(c.rel)
    clash = [rels for rels in names.values() if len(rels) > 1]
    if clash:
        lines = "\n".join("  " + "  and  ".join(rels) for rels in clash[:6])
        raise QueueError("These tracks share a name, so Platinum Notes would write one "
                         "over the other. Leave one of each out, or rename it:\n" + lines)
    to = _folder(queue, TO_PROCESS)
    os.makedirs(to, exist_ok=True)
    os.makedirs(_folder(queue, PROCESSED), exist_ok=True)
    manifest, res = {}, StageResult()
    for c in candidates:
        if not c.include and name_key(c.name) not in names:
            manifest[c.name] = {"relpath": c.rel, "duration": round(c.duration, 3),
                                "excluded": True}
    for i, c in enumerate(chosen):
        if progress:
            progress(i, len(chosen))
        dst = os.path.join(to, c.name)
        try:
            was_online = online_only(c.path)
            _copy(c.path, dst)
            if os.path.getsize(dst) != os.path.getsize(c.path):
                raise QueueError("the copy came out short (still downloading from "
                                 "Dropbox?)")
            duration = c.duration or Track(dst).length
            manifest[c.name] = {"relpath": c.rel, "duration": round(duration, 3)}
            res.staged += 1
            res.downloaded += was_online
        except Exception as e:
            if os.path.exists(dst):
                os.remove(dst)
            res.failed.append((c.name, str(e)))
    durable.write_json(_folder(queue, MANIFEST), manifest)
    if progress:
        progress(len(chosen), len(chosen))
    return res


def instructions(queue):
    return (f"In Platinum Notes:\n"
            f"  • Output format: MP3, same as original (320 kbps for anything lossless). "
            f"Never WAV, FLAC or AIFF.\n"
            f"  • Output folder: {_folder(queue, PROCESSED)}\n"
            f"  • File name suffix: _PN\n"
            f"  • Leave \"Replace original\" off. Sortero puts the results back itself.\n"
            f"Then process every file in the list, and come back here.")


def open_platinum_notes(queue):
    """Hand Platinum Notes the staged files, one by one rather than as a folder
    (a dropped folder comes back nested). Returns (opened, message)."""
    files = staged(queue)
    if not files:
        return False, "Nothing is staged."
    fetched = ensure_local(files)
    note = f" ({len(fetched)} had to download from Dropbox first.)" if fetched else ""
    if sys.platform != "darwin":
        return False, ("Open Platinum Notes and add the files in "
                       f"{_folder(queue, TO_PROCESS)}.{note}")
    for app in APP_NAMES:
        r = subprocess.run(["open", "-a", app, *files], capture_output=True)
        if r.returncode == 0:
            return True, f"Opened {app} with {len(files)} files.{note}"
    return False, ("Sortero couldn't find Platinum Notes. Open it yourself and add the "
                   f"files in {_folder(queue, TO_PROCESS)}.{note}")


# --------------------------------------------------------------- verify
OK, MISSING, AMBIGUOUS, FORMAT, BITRATE, LENGTH, SWAPPED_, NO_COPY = (
    "ok", "missing", "ambiguous", "format", "bitrate", "length", "swapped", "no-copy")
STATUS_TEXT = {OK: "Ready", MISSING: "No output yet", AMBIGUOUS: "More than one output",
               FORMAT: "Not an MP3", BITRATE: "Bitrate too low", LENGTH: "Wrong length",
               SWAPPED_: "Swapped in", NO_COPY: "Staged copy gone"}


@dataclass
class Row:
    name: str
    relpath: str
    duration: float
    status: str
    why: str = ""
    output: str = None
    rate: int = 0
    kbps: int = 0
    out_duration: float = 0.0

    @property
    def ok(self):
        return self.status == OK


@dataclass
class Report:
    rows: list
    extra: list = field(default_factory=list)       # outputs that match nothing staged
    set_aside: list = field(default_factory=list)   # duplicate outputs moved aside

    def count(self, status):
        return sum(1 for r in self.rows if r.status == status)

    @property
    def ready(self):
        return [r for r in self.rows if r.ok]

    @property
    def problems(self):
        return [r for r in self.rows if r.status not in (OK, SWAPPED_)]


def probe(path):
    """{"codec", "kbps", "duration", "rate"} from ffprobe: what's really inside."""
    from .gig import probe as gprobe
    info = gprobe.probe(path)
    return {"codec": info.extras.get("codec", ""), "kbps": info.kbps or 0,
            "duration": info.extras.get("duration", 0.0), "rate": info.rate}


def _pick(paths):
    """The output to keep among identical ones: the least nested, then the shortest."""
    return min(paths, key=lambda p: (p.count(os.sep), len(p), p))


def verify(queue, probe=probe, set_aside=True):
    """Check every staged track against what Platinum Notes wrote. Rerunnable.

    Outputs are found anywhere under processed/, by name, in NFC. Of several
    byte-identical outputs one is kept and the others move to <queue>/duplicates;
    different ones are reported, never chosen between.
    """
    manifest = queued(load_manifest(queue))
    swapped = load_swapped(queue)
    found = collections.defaultdict(list)
    for p in _audio_under(_folder(queue, PROCESSED)):
        found[name_key(os.path.basename(p))].append(p)
    report = Report([])
    for name in sorted(manifest, key=lambda n: nfc(n).casefold()):
        e = manifest[name]
        row = Row(name, e["relpath"], float(e.get("duration") or 0), OK)
        report.rows.append(row)
        outs = found.pop(name_key(name), [])
        if not outs:
            done = swapped.get(name)
            if done and os.path.exists(done.get("dest", "")):
                row.status, row.output = SWAPPED_, done["dest"]
            else:
                row.status = MISSING
            continue
        keep = _pick(outs)
        same = [p for p in outs if p != keep and filecmp.cmp(keep, p, shallow=False)]
        other = [p for p in outs if p != keep and p not in same]
        if other:
            row.status = AMBIGUOUS
            row.why = "different files: " + ", ".join(
                os.path.relpath(p, queue) for p in [keep] + other)
            continue
        for p in same if set_aside else ():
            dest = _unique(os.path.join(_folder(queue, DUPLICATES), os.path.basename(p)))
            os.makedirs(os.path.dirname(dest), exist_ok=True)
            shutil.move(p, dest)
            report.set_aside.append((p, dest))
        row.output = keep
        src = os.path.join(_folder(queue, TO_PROCESS), name)
        if not os.path.exists(src):
            row.status, row.why = NO_COPY, "the staged copy isn't in to-process any more"
            continue
        try:
            got, was = probe(keep), probe(src)
        except Exception as ex:
            row.status, row.why = FORMAT, f"can't be read ({ex})"
            continue
        row.rate, row.kbps, row.out_duration = got["rate"], got["kbps"], got["duration"]
        length = row.duration or was["duration"]
        want = min(was["kbps"] or 0, MAX_KBPS)
        if got["codec"] != "mp3":
            row.status, row.why = FORMAT, f"it's {got['codec'] or 'unknown'} inside"
        elif os.path.splitext(keep)[1].lower() != ".mp3":
            row.status, row.why = FORMAT, f"an MP3 named {os.path.splitext(keep)[1]}"
        elif want and got["kbps"] < want * BITRATE_SLACK:
            row.status, row.why = BITRATE, f"{got['kbps']} kbps; the original is {was['kbps']}"
        elif length and abs(got["duration"] - length) > LENGTH_SLACK:
            row.status = LENGTH
            row.why = f"{_clock(got['duration'])} against {_clock(length)}"
    report.extra = sorted(p for ps in found.values() for p in ps)
    return report


# --------------------------------------------------------------- swap
def carry_tags(src, dst):
    """Copy across whatever the original's tags say and the output's don't.
    Writes only to dst. Returns the names of what was copied."""
    s, d = Track(src), Track(dst)
    if not (s.ok and d.ok):
        return []
    got = []
    if s.kind == "id3" and d.kind == "id3":
        have = set(d.audio.keys())
        for k, frame in list(s.audio.items()):
            if k not in have and frame.FrameID not in SKIP_FRAMES:
                d.audio.add(frame)
                got.append(frame.FrameID)
    else:
        for f in CARRY_FIELDS:
            v = s.get(f)
            if v and not d.get(f):
                d.set(f, v)
                got.append(f)
        energy = s.get("energylevel")
        if energy and d.kind == "id3" and not d.get("energylevel"):
            from mutagen.id3 import TXXX
            d.audio.add(TXXX(encoding=3, desc="EnergyLevel", text=[energy]))
            got.append("energylevel")
    if got and not d.save():
        return []
    return got


def _same_value(a, b):
    a, b = (a or "").strip().lower(), (b or "").strip().lower()
    try:
        return abs(float(a) - float(b)) < 0.05
    except ValueError:
        return a == b


@dataclass
class SwapResult:
    swapped: int = 0
    failed: list = field(default_factory=list)      # [(name, why)]
    journal: str = None
    backup: str = None
    mixxx: int = 0
    mixxx_notes: list = field(default_factory=list)
    drift: list = field(default_factory=list)       # [(relpath, seconds)]
    changed: list = field(default_factory=list)     # [(relpath, field, before, after)]
    carried: collections.Counter = field(default_factory=collections.Counter)


def swap(root, queue, report, mixxx_db=None, progress=None):
    """Put each ready output in its original's place. The only step that writes
    to the library, and one History entry undoes all of it.

    The original goes to _Quarantine/platinum-notes; the output takes its path
    and name (an original that wasn't an MP3 keeps its name with .mp3). The
    "needs Platinum Notes" note comes off the file's comment and Mixxx's, and
    Mixxx is pointed at the new file with its cues and grid (mixxx.relink).
    """
    rows = report.ready
    if mixxx_db and mixxx.running():
        raise mixxx.MixxxOpen("Quit Mixxx first. It keeps its library in memory and would "
                              "overwrite these changes when it closes.")
    mx = MixxxView(mixxx_db, root) if mixxx_db else None
    j = Journal(KIND, root)
    res = SwapResult()
    swapped = load_swapped(queue)
    moves, remap = [], {}
    try:
        for i, row in enumerate(rows):
            if progress:
                progress(i, len(rows))
            orig = os.path.join(root, row.relpath)
            try:
                if not os.path.isfile(orig):
                    raise QueueError("it isn't in the library any more")
                if online_only(row.output):
                    _read_through(row.output)
                dest = orig if orig.lower().endswith(".mp3") else os.path.splitext(orig)[0] + ".mp3"
                if dest != orig and os.path.exists(dest):
                    raise QueueError(f"{os.path.basename(dest)} is already there")
                before = Track(orig)
                before = {f: before.get(f) for f in ("key", "bpm")}
                for f in carry_tags(orig, row.output):
                    res.carried[f] += 1
                aside = _unique(os.path.join(root, QUARANTINE, KIND,
                                             row.relpath.replace(os.sep, "__")))
                os.makedirs(os.path.dirname(aside), exist_ok=True)
                shutil.move(orig, aside)
                j.moved(orig, aside)
                shutil.move(row.output, dest)
                j.moved(row.output, dest)
                t = Track(dest)
                old = t.get("comment")
                if has_tag(old):
                    new = strip_tag(old) or None
                    t.set("comment", new)
                    if t.save():
                        j.tagged(dest, {"comment": {"old": old, "new": new}})
                for f, v in before.items():
                    now = t.get(f)
                    if v and now and not _same_value(v, now):
                        res.changed.append((row.relpath, f, v, now))
                if row.duration and row.out_duration and \
                        abs(row.out_duration - row.duration) > GRID_DRIFT:
                    res.drift.append((row.relpath, row.out_duration - row.duration))
                hit = mx.find(orig) if mx else None
                if hit:
                    new_loc = hit.location if dest == orig else \
                        os.path.splitext(hit.location)[0] + ".mp3"
                    moves.append((hit.location, new_loc, row.rate, row.kbps or MAX_KBPS))
                if dest != orig:
                    remap[orig] = dest
                swapped[row.name] = {"dest": dest, "journal": j.path}
                res.swapped += 1
            except Exception as e:
                res.failed.append((row.name, str(e)))
        if remap:
            playlists.remap(root, remap, journal=j)
        if moves:
            try:
                res.backup = mixxx.backup(mixxx_db)
                changes, res.mixxx_notes = mixxx.relink(mixxx_db, moves, comment=strip_tag)
                for c in changes:
                    j.mixxx_relinked(mixxx_db, c)
                res.mixxx = len(changes)
            except mixxx.MixxxOpen as e:
                res.mixxx_notes.append(str(e) + " The files are swapped; Mixxx still has "
                                       "its old file sizes and comments for them.")
            except Exception as e:
                res.mixxx_notes.append(f"Mixxx's library couldn't be updated ({e}).")
    finally:
        res.journal = j.save()
        if res.swapped:
            durable.write_json(_folder(queue, SWAPPED), swapped)
        if progress:
            progress(len(rows), len(rows))
    return res


# --------------------------------------------------------------- clean up
def can_clean_up(report):
    """Only once every queued track is swapped in: until then, the staged
    copies are what the remaining ones are checked against."""
    return bool(report.rows) and all(r.status == SWAPPED_ for r in report.rows)


def clean_up(root, queue, report):
    """Move the staged copies, the manifest and anything left in processed/ to
    <queue>/done/<date>. Undoable from History; delete that folder when sure."""
    if not can_clean_up(report):
        raise QueueError("Swap every track in before cleaning up.")
    j = Journal(KIND + "-clean-up", root)
    dest = os.path.join(queue, DONE, time.strftime("%Y-%m-%d %H%M%S"))
    n = 0
    for name in (TO_PROCESS, PROCESSED, DUPLICATES, MANIFEST, SWAPPED):
        src = _folder(queue, name)
        if not os.path.exists(src):
            continue
        if os.path.isdir(src):
            for entry in sorted(os.listdir(src)):
                if entry == ".DS_Store":
                    continue
                s, d = os.path.join(src, entry), os.path.join(dest, name, entry)
                os.makedirs(os.path.dirname(d), exist_ok=True)
                shutil.move(s, d)
                j.moved(s, d)
                n += 1
        else:
            d = os.path.join(dest, name)
            os.makedirs(dest, exist_ok=True)
            shutil.move(src, d)
            j.moved(src, d)
            n += 1
    return j.save(), n


# ==================================================================== dialog
TITLE = "Platinum Notes for library tracks"
STEPS = (("choose", "1  Choose tracks"), ("process", "2  Platinum Notes"),
         ("check", "3  Check results"), ("swap", "4  Swap in"), ("clean", "5  Clean up"))
STATUS_TONE = {OK: "Good.TLabel", SWAPPED_: "Good.TLabel", MISSING: "Muted.TLabel"}


def queue_folder(root):
    from . import settings
    return settings.get("pn_queue") or default_queue(root)


class PlatinumNotesDialog(tk.Toplevel):
    """The queue, one step at a time: a row of steps along the top, the open
    step's page under it, and its one button bottom right."""

    def __init__(self, parent, app, on_close=None):
        super().__init__(parent)
        from . import ui
        self.ui = ui
        self.app, self._parent, self.on_close = app, parent, on_close
        self.root_dir = app.root_dir.get()
        self.queue = queue_folder(self.root_dir)
        self.changed = self.busy = False
        self.sel, self.report, self.result = None, None, None
        self.step, self._btns = "choose", []

        self.title(TITLE)
        self.geometry("1040x760")
        self.minsize(900, 620)
        self.transient(parent)
        pad = ttk.Frame(self, padding=16)
        pad.pack(fill="both", expand=True)
        ttk.Label(pad, text=TITLE, font=ui.TITLE).pack(anchor="w")
        self.status = ttk.Label(pad, style="Muted.TLabel", wraplength=990, justify="left")
        self.status.pack(anchor="w", pady=(2, 8))
        self.tabs = ui.StepTabs(pad, self.open_step)
        self.tabs.pack(fill="x")
        self.progress = ttk.Progressbar(pad)
        self.progress.pack(fill="x", pady=(8, 8))
        self.body = ttk.Frame(pad)
        self.body.pack(fill="both", expand=True)
        bottom = ttk.Frame(pad)
        bottom.pack(fill="x", pady=(10, 0))
        ttk.Button(bottom, text="Close", command=self.close).pack(side="right")
        self.action = ttk.Button(bottom, default="active")
        self.action.pack(side="right", padx=(0, 8))
        self.where = ttk.Label(bottom, style="Small.TLabel")
        self.where.pack(side="left")

        self.protocol("WM_DELETE_WINDOW", self.close)
        self.bind("<Escape>", lambda e: self.close())
        self.grab_set()
        self.after(50, self.refresh)

    # -- plumbing ----------------------------------------------------------
    def _run(self, fn, done, label):
        if self.busy:
            return
        self.busy = True
        self.status.configure(text=label + "…")
        for b in self._btns + [self.action]:
            try:
                b.configure(state="disabled")
            except tk.TclError:
                pass
        box = {}

        def work():
            try:
                box["res"] = fn(lambda i, total: box.__setitem__("p", (i, total)))
            except Exception as e:
                box["err"] = e

        t = threading.Thread(target=work, daemon=True)
        t.start()

        def poll():
            if "p" in box:
                i, total = box["p"]
                self.progress.configure(maximum=max(total, 1), value=i)
            if t.is_alive():
                self.after(150, poll)
                return
            self.busy = False
            self.progress.configure(value=0)
            if "err" in box:
                messagebox.showerror(TITLE, str(box["err"]), parent=self)
                self.render()
                return
            done(box.get("res"))

        self.after(150, poll)

    def _button(self, parent, text, command, **pack):
        b = ttk.Button(parent, text=text, command=command)
        b.pack(**pack)
        self._btns.append(b)
        return b

    # -- state -------------------------------------------------------------
    def refresh(self, step=None):
        """Read the queue (and, with nothing queued, the library) and open the
        step the queue is at, or `step`."""
        root, queue = self.root_dir, self.queue
        # The app's scan is from before anything here moved: after a swap, read again.
        recs = None if self.changed else self.app.recs

        def work(progress):
            manifest = queued(load_manifest(queue))
            if not manifest:
                from . import library
                rs = recs or library.scan(root, progress=progress)
                return "choose", select(root, rs, open_mixxx(root)), None
            from .gig import ffmpeg
            ffmpeg.require("ffprobe")
            report = verify(queue)
            if can_clean_up(report):
                return "clean", None, report
            if all(r.status == MISSING for r in report.rows) and not report.extra:
                return "process", None, report
            return "check", None, report

        def done(out):
            at, sel, self.report = out
            if sel is not None:
                self.sel = sel
            self.step = step or at
            self.render()

        self._run(work, done, "Reading the queue")

    def _reachable(self):
        has_queue = bool(self.report and self.report.rows)
        swapped_all = bool(self.report) and can_clean_up(self.report)
        return {"choose": not has_queue, "process": has_queue and not swapped_all,
                "check": has_queue, "swap": has_queue and not swapped_all,
                "clean": swapped_all}

    def open_step(self, key):
        if not self.busy:
            self.step = key
            self.render()

    # -- layout ------------------------------------------------------------
    def render(self):
        for w in self.body.winfo_children():
            w.destroy()
        self._btns = []
        can = self._reachable()
        self.tabs.show([(k, text, "text", k == self.step, can[k] or k == self.step)
                        for k, text in STEPS])
        self.where.configure(text=f"Queue folder: {self.queue}")
        self.action.configure(state="normal")
        getattr(self, "_page_" + self.step)()

    def _text(self, text, style="Muted.TLabel", **pack):
        lab = ttk.Label(self.body, text=text, style=style, wraplength=990, justify="left")
        lab.pack(anchor="w", **{"pady": (0, 6), **pack})
        return lab

    def _table(self, columns, height=12):
        frame, tv = self.ui.tree(self.body, columns, height=height)
        frame.pack(fill="both", expand=True)
        return tv

    def _page_choose(self):
        sel = self.sel or Selection([])
        cands = sel.candidates
        n = sum(1 for c in cands if c.include)
        self.status.configure(
            text=f"Tracks whose comment says \"{TAG}\", in the file or in Mixxx. They're "
                 "copied into the queue folder; nothing in your library changes until "
                 "step 4.")
        mx = sel.mixxx
        if mx:
            both = sel.count(lambda c: c.in_file and c.in_mixxx)
            files = sel.count(lambda c: c.in_file and not c.in_mixxx)
            only = sel.count(lambda c: c.in_mixxx and not c.in_file)
            lines = [f"Mixxx library read: {mx.describe()}",
                     f"{both} tagged in both, {files} in the file only, "
                     f"{only} in Mixxx only."]
            if sel.elsewhere:
                lines.append(f"{len(sel.elsewhere)} tagged in this Mixxx library aren't "
                             "in this collection folder (another Mac's paths, or gone).")
            if files or only or sel.elsewhere:
                lines.append("Mixxx's library doesn't sync through Dropbox, so another "
                             "computer's Mixxx may have tagged different tracks.")
            self._text("\n".join(lines))
        else:
            self._text("No Mixxx library found on this computer: only the files' own "
                       "comments are read.")
        online = sel.count(lambda c: c.online and c.include)
        if online:
            self._text(f"{online} of these are online-only in Dropbox. Copying them "
                       "downloads them first, which can take a while.", style="Warn.TLabel")
        tv = self._table([("use", "Use", 50), ("track", "Track", 520),
                          ("length", "Length", 70), ("tagged", "Tagged in", 110),
                          ("note", "Note", 220)])
        for i, c in enumerate(cands):
            tagged = "by hand" if c.by_hand and not (c.in_file or c.in_mixxx) else \
                " and ".join(x for x, on in (("file", c.in_file), ("Mixxx", c.in_mixxx)) if on)
            note = c.excluded and f"left out: {c.excluded}" or \
                ("online-only" if c.online else "")
            tv.insert("", "end", iid=str(i), values=(
                "✓" if c.include else "–", c.rel, _clock(c.duration), tagged, note))

        def toggle(e):
            if tv.identify_region(e.x, e.y) != "cell" or tv.identify_column(e.x) != "#1":
                return
            row = tv.identify_row(e.y)
            if row and not self.busy:
                c = cands[int(row)]
                c.include = not c.include
                tv.set(row, "use", "✓" if c.include else "–")
                self._label_stage()
        tv.bind("<ButtonRelease-1>", toggle)
        row = ttk.Frame(self.body)
        row.pack(fill="x", pady=(8, 0))
        self._button(row, "Add tracks by hand…", self.add_by_hand, side="left")
        self._button(row, "Change queue folder…", self.choose_queue, side="left", padx=(8, 0))
        self._label_stage()

    def _label_stage(self):
        n = sum(1 for c in (self.sel.candidates if self.sel else []) if c.include)
        self.action.configure(text=f"Copy {n} track{'s' if n != 1 else ''} to the queue",
                              command=self.do_stage,
                              state="normal" if n and not self.busy else "disabled")

    def _page_process(self):
        n = len(staged(self.queue))
        self.status.configure(text=f"{n} tracks are waiting in the queue for Platinum Notes. "
                                   "It has no command line, so this step is yours.")
        self._text(instructions(self.queue), style="TLabel", pady=(0, 10))
        row = ttk.Frame(self.body)
        row.pack(fill="x")
        self._button(row, "Show the queue folder", lambda: self._reveal(TO_PROCESS),
                     side="left")
        self.action.configure(text="Open Platinum Notes", command=self.do_open)

    def _page_check(self):
        rep = self.report or Report([])
        ready, problems = len(rep.ready), rep.problems
        bits = [f"{ready} ready to swap in"]
        if rep.count(SWAPPED_):
            bits.append(f"{rep.count(SWAPPED_)} already swapped in")
        if problems:
            bits.append(f"{len(problems)} with a problem")
        self.status.configure(text="Each track's output from Platinum Notes, checked with "
                                   "ffprobe: one output, a real MP3, a bitrate no lower "
                                   "than the original's, and the same length. "
                                   + ", ".join(bits) + ".")
        if rep.set_aside:
            self._text(f"Set aside {len(rep.set_aside)} identical duplicate outputs in "
                       f"{os.path.join(self.queue, DUPLICATES)}. Nothing was deleted.")
        if rep.extra:
            names = ", ".join(os.path.basename(p) for p in rep.extra[:5])
            more = f" and {len(rep.extra) - 5} more" if len(rep.extra) > 5 else ""
            self._text(f"{len(rep.extra)} files in processed/ match nothing in the queue: "
                       f"{names}{more}.", style="Warn.TLabel")
        tv = self._table([("track", "Track", 470), ("status", "Status", 160),
                          ("detail", "Detail", 340)])
        order = {OK: 1, SWAPPED_: 2}
        for i, r in sorted(enumerate(rep.rows), key=lambda x: (order.get(x[1].status, 0),
                                                               x[1].relpath)):
            tv.insert("", "end", iid=str(i),
                      values=(r.relpath, STATUS_TEXT[r.status], r.why))
        row = ttk.Frame(self.body)
        row.pack(fill="x", pady=(8, 0))
        self._button(row, "Check again", lambda: self.refresh("check"), side="left")
        self._button(row, "Show processed/", lambda: self._reveal(PROCESSED),
                     side="left", padx=(8, 0))
        self.action.configure(text="Next: swap in", command=lambda: self.open_step("swap"),
                              state="normal" if ready else "disabled")

    def _page_swap(self):
        rep = self.report or Report([])
        ready = len(rep.ready)
        self.status.configure(
            text=f"{ready} tracks are ready. Each output goes in at its original's place "
                 "and name, the original goes to _Quarantine, and Mixxx keeps its cues, "
                 "loops, grid, playlists and crates. One History entry undoes it all.")
        res = self.result
        if res:
            lines = [f"Swapped in {res.swapped} tracks; Mixxx updated for {res.mixxx}."]
            lines += [f"Couldn't swap {n}: {why}" for n, why in res.failed]
            lines += res.mixxx_notes
            if res.backup:
                lines.append(f"Mixxx's library was backed up first: {res.backup}")
            self._text("\n".join(lines), style="TLabel")
            if res.drift:
                self._text(f"{len(res.drift)} came back a little longer or shorter. Mixxx "
                           "kept their grids and cues, so check those line up:\n"
                           + "\n".join(f"  {rel}  ({d:+.2f} s)" for rel, d in res.drift[:12]),
                           style="Warn.TLabel")
            if res.changed:
                self._text("Platinum Notes wrote a different key or BPM into these:\n"
                           + "\n".join(f"  {rel}: {f} {a} → {b}"
                                       for rel, f, a, b in res.changed[:12]),
                           style="Warn.TLabel")
        db = mixxx.find_db()
        if db:
            mx = MixxxView(db, self.root_dir)
            self._text(f"Mixxx library to update: {mx.describe()}. Quit Mixxx before "
                       "swapping: it keeps its library in memory and would overwrite the "
                       "changes when it closes.")
        else:
            self._text("No Mixxx library found on this computer: only the files are "
                       "swapped.")
        self._text("Mixxx's analysis is kept rather than redone. Anything the original's "
                   "tags said that Platinum Notes dropped (key, BPM, energy, Mixed In Key's "
                   "grid) is copied across, and any track whose length moved enough to "
                   "matter for its grid is listed afterwards.")
        if rep.problems:
            self._text(f"{len(rep.problems)} with a problem stay in the queue; fix them "
                       "and check again.", style="Warn.TLabel")
        self.action.configure(text=f"Swap in {ready} track{'s' if ready != 1 else ''}",
                              command=self.do_swap, state="normal" if ready else "disabled")

    def _page_clean(self):
        self.status.configure(text="Every track is swapped in.")
        self._text("Clean up moves the staged copies, Platinum Notes' leftovers and the "
                   f"manifest to {os.path.join(self.queue, DONE)}, and empties the queue "
                   "for next time. Undoable from History; delete that folder once you're "
                   "happy. The originals stay in _Quarantine/platinum-notes until you "
                   "empty it.")
        self.action.configure(text="Clean up", command=self.do_clean)

    # -- actions -----------------------------------------------------------
    def _reveal(self, sub):
        from . import paths
        p = os.path.join(self.queue, sub)
        paths.reveal(p if os.path.exists(p) else self.queue)

    def choose_queue(self):
        from . import settings
        d = filedialog.askdirectory(parent=self, title="Choose a folder for the queue",
                                    initialdir=os.path.dirname(self.queue))
        if not d:
            return
        root = os.path.realpath(self.root_dir)
        real = os.path.realpath(d)
        if real == root or real.startswith(root + os.sep):
            messagebox.showinfo(TITLE, "Choose a folder outside your collection: nothing "
                                       "in the queue is library yet.", parent=self)
            return
        settings.set("pn_queue", d)
        self.queue = d
        self.refresh()

    def add_by_hand(self):
        from . import library
        files = filedialog.askopenfilenames(
            parent=self, title="Add tracks to the queue", initialdir=self.root_dir,
            filetypes=[("Audio", " ".join("*" + e for e in sorted(AUDIO_EXTS)))])
        if not files:
            return
        root = os.path.normpath(self.root_dir)
        real_root = os.path.realpath(root)
        have = {_key(c.path) for c in self.sel.candidates}
        known = {_key(r.path): r for r in (self.app.recs or [])}
        added = skipped = 0
        for f in files:
            real = os.path.realpath(f)
            if not real.startswith(real_root + os.sep):
                skipped += 1
                continue
            path = os.path.join(root, os.path.relpath(real, real_root))
            if _key(path) in have:
                continue
            rec = known.get(_key(path))
            if rec is None:
                t = Track(path)
                rel = os.path.relpath(path, root)
                rec = library.Rec(path=path, rel=rel, comment=t.get("comment"),
                                  duration=t.length, protected=library.is_protected(rel))
            if rec.protected:
                skipped += 1
                continue
            self.sel.candidates.append(candidate_for(root, rec, self.sel.mixxx))
            have.add(_key(path))
            added += 1
        if skipped:
            messagebox.showinfo(TITLE, f"{skipped} weren't added: only tracks filed in your "
                                       "collection can go through the queue.", parent=self)
        if added:
            self.render()

    def do_stage(self):
        root, queue, cands = self.root_dir, self.queue, self.sel.candidates
        self._run(lambda progress: stage(root, queue, cands, progress=progress),
                  self._staged, "Copying tracks to the queue")

    def _staged(self, res):
        msg = f"Copied {res.staged} tracks to the queue."
        if res.downloaded:
            msg += f" {res.downloaded} had to download from Dropbox first."
        if res.failed:
            msg += "\n\nThese weren't copied:\n" + "\n".join(
                f"  {n}: {why}" for n, why in res.failed[:10])
        messagebox.showinfo(TITLE, msg, parent=self)
        self.refresh("process")

    def do_open(self):
        queue = self.queue

        def done(out):
            ok, msg = out
            self.render()
            self.status.configure(text=msg + " When it has finished, open step 3.")
            self.action.configure(text="Next: check results",
                                  command=lambda: self.refresh("check"))
        self._run(lambda progress: open_platinum_notes(queue), done,
                  "Making sure every file is on this Mac")

    def do_swap(self):
        rep = self.report
        db = mixxx.find_db()
        if db and mixxx.running():
            messagebox.showwarning(TITLE, "Quit Mixxx first. It keeps its library in "
                                          "memory and would overwrite these changes when "
                                          "it closes.", parent=self)
            return
        if not messagebox.askyesno(
                TITLE, f"Swap {len(rep.ready)} tracks into your library?\n\nThe originals go "
                       "to _Quarantine/platinum-notes" + (", Mixxx's library is backed up "
                                                         "first" if db else "")
                       + ". Undoable from History.", parent=self):
            return
        root, queue = self.root_dir, self.queue

        def done(res):
            self.result, self.changed = res, True
            self.refresh("swap")
        self._run(lambda progress: swap(root, queue, rep, mixxx_db=db, progress=progress),
                  done, "Swapping tracks in")

    def do_clean(self):
        root, queue, rep = self.root_dir, self.queue, self.report

        def done(out):
            self.changed, self.result = True, None
            messagebox.showinfo(TITLE, f"Cleaned up the queue ({out[1]} items moved to "
                                       f"{os.path.join(queue, DONE)}).", parent=self)
            self.refresh()
        self._run(lambda progress: clean_up(root, queue, rep), done, "Cleaning up")

    def close(self):
        if self.busy:
            return
        try:
            self.grab_release()
        except tk.TclError:
            pass
        self.destroy()
        if self.on_close:
            self.on_close(self.changed)
