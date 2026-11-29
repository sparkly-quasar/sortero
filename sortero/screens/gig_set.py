"""Gig prep's playlists step: the playlists for this gig, in play order.

On the left, tabs for where playlists come from: this computer (Sortero's own,
playlist files, watched folders, folders of tracks), Mixxx, rekordbox,
Navidrome and the Music app. Each tab lists its playlists with a tick box, so
there's no window to open and close; tick from any tab, and mix them. On the
right, the set: everything ticked, in play order, with ↑ and ↓ to move it and
where each comes from. Clear set sits in the step's own header. Clearing can
be undone, and so can taking a playlist off the list.

The tabs other than this computer's read their app when first opened (a
moment for Mixxx, longer for a big rekordbox XML or a Navidrome server), with a
progress bar of their own, so the rest of the window carries on meanwhile.
"""
import os, threading
import tkinter as tk
from tkinter import ttk, filedialog, messagebox

from .. import mixxx, paths, settings, ui
from ..gig import navidrome, sources
from .base import APP

# Headings in this computer's list, once there's more than Sortero's own to show
GROUPS = [(sources.SORTERO, "In your collection"),
          (sources.COLLECTION, "Found in your collection's folders"), (sources.WATCHED, ""),
          (sources.M3U, "Playlist files"), (sources.FOLDER, "Folders of tracks")]
LOCAL = {k for k, _ in GROUPS}
TICK, NO_TICK, REMOVE = "☑", "☐", "×"
# Listed by Sortero itself, so there's nothing to take off the list
FOUND = {sources.SORTERO, sources.COLLECTION}
# The tabs, and which tab each kind of playlist lives in
TABS = [("disk", "Disk"), (sources.MIXXX, "Mixxx"), (sources.REKORDBOX, "rekordbox"),
        (sources.NAVIDROME, "Navidrome"), (sources.ITUNES, "Music")]
FROM = {sources.SORTERO: "Sortero", sources.COLLECTION: "Collection",
        sources.WATCHED: "Folder", sources.M3U: "File", sources.FOLDER: "Folder",
        sources.MIXXX: "Mixxx", sources.REKORDBOX: "rekordbox",
        sources.NAVIDROME: "Navidrome", sources.ITUNES: "Music"}


def short(path):
    home = os.path.expanduser("~")
    return "~" + path[len(home):] if home and path.startswith(home + os.sep) else path


def in_background(widget, fn, done):
    """Run fn away from the window; done(result or the exception) back on it."""
    box = {}

    def worker():
        try:
            box["result"] = fn()
        except Exception as e:              # shown, not raised, on the UI thread
            box["result"] = e

    def poll():
        try:
            if not widget.winfo_exists():
                return
        except tk.TclError:
            return
        if "result" in box:
            done(box["result"])
        else:
            widget.after(100, poll)

    threading.Thread(target=worker, daemon=True).start()
    widget.after(100, poll)


def _tool_row(parent):
    row = tk.Frame(parent)
    ui.paint(row, bg="card")
    return row


def flow_rows(widths, room, gap):
    """Which line each button goes on, so none is cut off: as many as fit on
    a line, in order, and the rest on the next. A button wider than the room
    still gets a line of its own."""
    out, line, x = [], 0, 0
    for w in widths:
        if x and x + w > room:
            line, x = line + 1, 0
        out.append(line)
        x += w + gap
    return out


def _flow(row, make, gap):
    """Lay buttons out left to right in row, wrapping to a new line when the
    row is too narrow for them all (the Disk tab in a half-width column).
    make(parent) builds the buttons; each line is a frame of its own, so a
    wide button on one line doesn't push the others along."""
    lines_f = []

    def line(n):
        while len(lines_f) <= n:
            f = tk.Frame(row)
            ui.paint(f, bg="card")
            lines_f.append(f)
        return lines_f[n]

    line(0)
    # The buttons belong to the row, so they can be packed into any line
    # (Tk packs a widget only inside its parent or something within it)
    buttons = make(row)
    shown = [None]

    def place(event=None):
        room = row.winfo_width()
        if room <= 1:
            return
        lines = flow_rows([b.winfo_reqwidth() for b in buttons], room, gap)
        if lines == shown[0]:
            return          # only lay out again when the wrapping changes
        shown[0] = lines
        for f in lines_f:
            f.pack_forget()
        for b, n in zip(buttons, lines):
            b.pack_forget()
            b.pack(in_=line(n), side="left", padx=(0, gap))
            b.lift()            # above the line frame, which was made after it
        for n in sorted(set(lines)):
            line(n).pack(fill="x", pady=(0 if n == 0 else 4, 0))
    for b in buttons:
        b.pack(in_=lines_f[0], side="left", padx=(0, gap))
        b.lift()
    lines_f[0].pack(fill="x")
    row.bind("<Configure>", place, add="+")


class AppTab(tk.Frame):
    """One app's playlists (Mixxx, rekordbox, Navidrome, the Music app), read when
    the tab is first opened. Ticking one puts it at the end of the set."""

    def __init__(self, parent, picker, kind):
        super().__init__(parent)
        ui.paint(self, bg="card")
        self.picker, self.kind = picker, kind
        self.found, self.counts, self.loaded, self.busy = [], {}, False, False
        self.status = tk.Label(self, font=ui.BODY, anchor="w", justify="left")
        ui.paint(self.status, bg="card", fg="muted")
        self.status.pack(fill="x", pady=(6, 4))
        self.buttons = _tool_row(self)
        self.buttons.pack(fill="x", pady=(0, 4))
        self.status.bind("<Configure>", lambda e: self.status.configure(
            wraplength=max(e.width - 4, 200)))
        self.progress = ttk.Progressbar(self, mode="indeterminate", length=240)
        f, self.tv = ui.tree(self, [("tick", "", 30), ("name", "Playlist", 160),
                                    ("where", "In", 84), ("count", "Tracks", 50)],
                             height=4, selectmode="none")
        self.table = f
        self.tv.tag_configure("chosen", font=ui.STRONG)
        self.tv.bind("<Button-1>", self._click)
        self.tv.bind("<space>", lambda e: self._tick(self.tv.focus()))

    # --------------------------------------------------------- what it says
    def _buttons(self, *pairs):
        for child in self.buttons.winfo_children():
            child.destroy()
        for text, command in pairs:
            ttk.Button(self.buttons, text=text, command=command).pack(
                side="left", padx=(0, ui.GAP))

    def _say(self, text):
        self.status.configure(text=text)

    def _working(self, text):
        self.busy = True
        self._say(text)
        self.table.pack_forget()
        self.progress.pack(anchor="w", pady=(4, 0))
        self.progress.start(12)

    def _finished(self):
        self.busy = False
        self.progress.stop()
        self.progress.pack_forget()

    # ------------------------------------------------------------- reading
    def opened(self):
        if not self.loaded and not self.busy:
            self.read()

    def read(self):
        """Read the app's playlists now. Each kind says what it needs first."""
        getattr(self, "_read_" + self.kind)()

    def _run(self, text, fn, where=""):
        """fn() -> (found, counts), read in the background with a progress bar."""
        self._working(text)

        def done(res):
            self._finished()
            if isinstance(res, Exception):
                self.loaded = False
                self._say(str(res))
                self._buttons(("Try again", self.read))
                return
            self.fill(*res, where=where)
        in_background(self, fn, done)

    def _read_mixxx(self):
        db = mixxx.find_db()
        self._buttons(("Read Mixxx again", self.read))
        if not db:
            self._say("Sortero couldn't find Mixxx's library on this computer. Open "
                      "Mixxx once, then Read Mixxx again.")
            return

        def work():
            found = sources.mixxx_sources(db)
            return found, {s.key: len(sources.tracks(s)) for s in found}
        self._run("Reading Mixxx's playlists and crates…", work, "in Mixxx")

    def _xml(self):
        path = settings.get("gig_rekordbox_list_xml") or settings.get("gig_rekordbox_xml")
        return path if path and os.path.isfile(path) else ""

    def _read_rekordbox(self):
        path = self._xml()
        self._buttons(("Choose an XML…", self.choose_xml),
                      *((("Read it again", self.read),) if path else ()))
        if not path:
            self._say("rekordbox's playlists come from its collection XML. In rekordbox: "
                      "File → Export Collection in xml format, then choose that file here.")
            self.table.pack_forget()
            return

        def work():
            found = sources.rekordbox_sources(path)
            return found, {s.key: len(sources.tracks(s)) for s in found}
        self._run(f"Reading {os.path.basename(path)}…", work,
                  f"in {short(path)}")

    def choose_xml(self):
        current = self._xml()
        path = filedialog.askopenfilename(
            title="Choose a rekordbox collection XML",
            initialdir=self.picker._start_dir(os.path.dirname(current)),
            filetypes=[("rekordbox XML", "*.xml"), ("All files", "*")])
        if not path:
            return
        settings.set("gig_rekordbox_list_xml", path)
        if not settings.get("gig_rekordbox_xml"):
            settings.set("gig_rekordbox_xml", path)     # its cue points go into the gig's
        self.read()

    def _read_navidrome(self):
        if not navidrome.saved():
            self._buttons(("Connect…", self.connect))
            self._say("Sortero reads your Navidrome playlists, smart ones included, and "
                      "never changes anything there. Connect first.")
            self.table.pack_forget()
            return
        self._buttons(("Ask Navidrome again", self.read), ("Connection…", self.connect))

        def work():
            navidrome.client().playlists(fresh=True)
            pairs = sources.navidrome_sources()
            return [s for s, _ in pairs], {s.key: n for s, n in pairs}
        host = (navidrome.saved() or {}).get("url", "")
        self._run(f"Asking Navidrome{' at ' + host if host else ''} for its playlists…",
                  work, f"on {host}" if host else "")

    def connect(self, problem=""):
        def found(pairs):
            url = pairs[0][0].path if pairs else ""
            self._buttons(("Ask Navidrome again", self.read), ("Connection…", self.connect))
            self.fill([s for s, _ in pairs], {s.key: n for s, n in pairs},
                      where=f"on {url}" if url else "")
        NavidromeDialog(self.picker, found, problem)

    def _itunes_xml(self):
        current = settings.get("gig_itunes_xml") or ""
        return current if os.path.isfile(current) else sources.find_itunes() or ""

    def _read_itunes(self):
        path = self._itunes_xml()
        self._buttons(("Choose the library XML…", self.choose_itunes),
                      *((("Read it again", self.read),) if path else ()))
        if not path:
            self._say("Sortero reads the Music app's playlists from its library XML. In "
                      "Music: Settings → Files → Share Library XML with other "
                      "applications, then choose that file here (Music/Music/Library.xml).")
            self.table.pack_forget()
            return

        def work():
            found = sources.itunes_sources(path)
            settings.set("gig_itunes_xml", path)
            return found, {s.key: len(sources.tracks(s)) for s in found}
        self._run("Reading the Music library…", work, "in the Music app")

    def choose_itunes(self):
        path = filedialog.askopenfilename(
            title="Choose the iTunes or Music library XML",
            initialdir=self.picker._start_dir(os.path.join(os.path.expanduser("~"),
                                                           "Music")),
            filetypes=[("Library XML", "*.xml"), ("All files", "*")])
        if path:
            settings.set("gig_itunes_xml", path)
            self.read()

    # ------------------------------------------------------------- the list
    def fill(self, found, counts, where=""):
        self.found, self.counts, self.loaded = list(found), dict(counts), True
        self.tv.delete(*self.tv.get_children())
        for src in self.found:
            if src.kind == sources.REKORDBOX:
                place = " › ".join(src.ref[:-1])
            elif src.kind == sources.ITUNES:
                place = " › ".join(src.ref[1:])
            elif src.kind == sources.NAVIDROME:
                place = "Smart" if src.ref[1:] == ("smart",) else "Playlist"
            else:
                place = "Crate" if src.ref[0] == "crate" else "Playlist"
            self.tv.insert("", "end", iid=src.key,
                           values=("", src.name, place, self.counts.get(src.key, "")))
        self.ticks()
        n = len(self.found)
        self._say(f"{ui.plural(n, 'playlist')} {where}. Tick the ones you're playing: "
                  "they go to the end of your set." if n else
                  f"No playlists {where or 'there'} yet.")
        if n:
            self.table.pack(fill="both", expand=True)
        else:
            self.table.pack_forget()

    def ticks(self):
        chosen = set(self.picker.chosen)
        for src in self.found:
            on = src.key in chosen
            self.tv.set(src.key, "tick", TICK if on else NO_TICK)
            self.tv.item(src.key, tags=("chosen",) if on else ())

    def _click(self, e):
        row = self.tv.identify_row(e.y)
        if row:
            self.tv.focus(row)
            self._tick(row)
        return "break"

    def _tick(self, key):
        src = next((s for s in self.found if s.key == key), None)
        if src:
            self.picker.tick_from_app(src, self.counts.get(key))


class SetPicker(tk.Frame):
    """The body of the playlists step. `screen` is told when the set changes
    (set_changed) and keeps the rest of the gig's progress (snapshot/restore) for undo."""

    def __init__(self, parent, screen, tools):
        super().__init__(parent)
        ui.paint(self, bg="card")
        self.screen, self.app = screen, screen.app
        self.chosen = list(settings.get("gig_playlists") or [])     # Source keys
        self.sources, self.counts = {}, {}
        self.prints = {}        # Source key -> fingerprint of its tracks (sources.measure)
        self._undo = None

        # The step's header: Clear set
        self.clear_btn = ttk.Button(tools, text="Clear set", command=self.clear)
        self.clear_btn.pack(side="right", padx=(ui.GAP, 0))

        # A note under both lists, for where a playlist comes from, and Undo
        note = tk.Frame(self)
        ui.paint(note, bg="card")
        note.pack(side="bottom", fill="x", pady=(6, 0))
        self.note = tk.Label(note, font=ui.BODY, anchor="w", justify="left")
        ui.paint(self.note, bg="card", fg="muted")
        self.note.pack(side="left")
        self.undo_link = tk.Label(note, text="Undo", font=ui.BODY,
                                  cursor="pointinghand" if paths.IS_MAC else "hand2")
        ui.paint(self.undo_link, bg="card", fg="link")
        self.undo_link.bind("<Button-1>", lambda e: self.undo())

        lists = tk.Frame(self)
        ui.paint(lists, bg="card")
        lists.pack(fill="both", expand=True)
        lists.columnconfigure(0, weight=1, uniform="half")
        lists.columnconfigure(1, weight=1, uniform="half")
        lists.rowconfigure(1, weight=1)

        lab = tk.Label(lists, text="Where from", font=ui.SMALL, anchor="w")
        ui.paint(lab, bg="card", fg="muted")
        lab.grid(row=0, column=0, sticky="w")
        self.tabs = ttk.Notebook(lists)
        self.tabs.grid(row=1, column=0, sticky="nsew", padx=(0, ui.SECTION))
        self.tab = {}

        # This computer: Sortero's own, files, watched folders, folders of tracks
        disk = tk.Frame(self.tabs)
        ui.paint(disk, bg="card")
        self.tabs.add(disk, text=TABS[0][1])
        self.tab["disk"] = disk
        bar = _tool_row(disk)
        bar.pack(fill="x", pady=(6, 4))
        # wraps onto a second line in a narrow window, rather than cutting a button off
        _flow(bar, lambda parent: [ttk.Button(parent, text=text, command=command)
                                   for text, command in (
            ("Playlist files…", self.add_m3u_files),
            ("Watch a folder…", self.add_m3u_folder),
            ("A folder of tracks…", self.add_track_folder))], ui.GAP)
        self.search_var = tk.BooleanVar(value=sources.searching_collection())
        ttk.Checkbutton(disk, text="Find playlist files anywhere in my collection",
                        variable=self.search_var, command=self.toggle_search).pack(
            side="bottom", anchor="w", pady=(4, 0))
        f, self.tv = ui.tree(disk, [("tick", "", 34), ("name", "Playlist", 230),
                                    ("count", "Tracks", 60), ("x", "", 30)],
                             height=4, selectmode="none")
        f.pack(fill="both", expand=True)
        self.tv.tag_configure("chosen", font=ui.STRONG)
        self.tv.bind("<Button-1>", self._click)
        self.tv.bind("<space>", lambda e: self.toggle(self.tv.focus()))
        # right-click; on a Mac also the two-finger click (Button-2) and Control-click
        for seq in ["<Button-3>"] + (["<Button-2>", "<Control-Button-1>"]
                                     if paths.IS_MAC else []):
            self.tv.bind(seq, self._context)
        for seq in ("<Delete>", "<BackSpace>"):
            self.tv.bind(seq, lambda e: self.remove(self.tv.focus()))

        # The apps, each read when its tab is first opened
        for kind, title in TABS[1:]:
            t = AppTab(self.tabs, self, kind)
            self.tabs.add(t, text=title)
            self.tab[kind] = t
        self.tabs.bind("<<NotebookTabChanged>>", lambda e: self._tab_changed())

        lab = tk.Label(lists, text="Your set, in play order", font=ui.SMALL, anchor="w")
        ui.paint(lab, bg="card", fg="muted")
        lab.grid(row=0, column=1, sticky="w")
        right = tk.Frame(lists)
        ui.paint(right, bg="card")
        right.grid(row=1, column=1, sticky="nsew")
        moves = tk.Frame(right)
        ui.paint(moves, bg="card")
        moves.pack(side="right", fill="y", padx=(4, 0))
        for text, step in (("↑", -1), ("↓", 1)):
            ttk.Button(moves, text=text, width=3,
                       command=lambda s=step: self.move(s)).pack(pady=(0, 4))
        ttk.Button(moves, text=REMOVE, width=3,
                   command=lambda: self.toggle(self.set_tv.focus())).pack()
        f, self.set_tv = ui.tree(right, [("n", "#", 30), ("name", "Playlist", 150),
                                         ("from", "From", 84), ("count", "Tracks", 54)],
                                 height=4, selectmode="browse")
        f.pack(side="left", fill="both", expand=True)
        for seq in ("<Alt-Up>", "<Option-Up>" if paths.IS_MAC else "<Control-Up>"):
            self.set_tv.bind(seq, lambda e: self.move(-1) or "break")
        for seq in ("<Alt-Down>", "<Option-Down>" if paths.IS_MAC else "<Control-Down>"):
            self.set_tv.bind(seq, lambda e: self.move(1) or "break")

    def _tab_changed(self):
        t = self.tab.get(self._current_tab())
        if isinstance(t, AppTab):
            t.opened()

    def _current_tab(self):
        try:
            shown = self.tabs.select()
        except tk.TclError:
            return None
        return next((k for k, t in self.tab.items() if str(t) == shown), None)

    # ------------------------------------------------------------ reading
    def load(self):
        """Read every playlist again: one may have changed in the app that made it."""
        root = self.app.root_dir.get()
        self.sources = {s.key: s for s in sources.listed(root)}
        self.counts, self.prints = {}, {}
        for key, src in self.sources.items():
            try:
                self.counts[key], self.prints[key] = sources.measure(src, root)
            except sources.SourceError:
                self.counts[key] = None
        self.chosen = [k for k in self.chosen if k in self.sources]
        self._fill()
        gone = sources.missing_watched()
        if gone:
            self._say(f"Can't see {short(gone[0])}"
                      + (f" or {ui.plural(len(gone) - 1, 'other watched folder')}"
                         if len(gone) > 1 else "")
                      + ". If it's on a drive, plug it in, and its playlists come back.")
        elif not self.sources:
            self._say("No playlists yet. Add the ones you already have from a tab above, "
                      "rebuild them from Streaming playlists, or let Tidy up → Reorganise "
                      "turn your folders into playlists.")

    def chosen_sources(self):
        return [self.sources[k] for k in self.chosen if k in self.sources]

    def names(self):
        return [s.name for s in self.chosen_sources()]

    def track_count(self):
        return sum(self.counts.get(k) or 0 for k in self.chosen)

    def fingerprints(self):
        """Which tracks the chosen playlists hold, as a fingerprint for each,
        read when the playlists were last read (or now, for one added since)."""
        root = self.app.root_dir.get()
        out = []
        for key in self.chosen:
            if key not in self.prints and key in self.sources:
                try:
                    self.counts[key], self.prints[key] = sources.measure(
                        self.sources[key], root)
                except sources.SourceError:
                    self.prints[key] = None
            out.append(self.prints.get(key))
        return out

    # ------------------------------------------------------------ drawing
    def _fill(self):
        """Rebuild this computer's list; only needed when the playlists themselves change."""
        y = self.tv.yview()[0]
        self.tv.delete(*self.tv.get_children())
        self.tv.tag_configure("group", foreground=ui.c("faint"))
        self.tv.tag_configure("unreadable", foreground=ui.c("faint"))
        local = {k: s for k, s in self.sources.items() if s.kind in LOCAL}
        grouped = {s.kind for s in local.values()} - {sources.SORTERO}
        for kind, heading in GROUPS:
            if kind == sources.WATCHED:
                self._fill_watched()
                continue
            rows = [k for k, s in local.items() if s.kind == kind]
            if not rows:
                continue
            if grouped:
                self.tv.insert("", "end", iid="group:" + kind, values=("", heading, "", ""),
                               tags=("group",))
            for key in rows:
                self.tv.insert("", "end", iid=key)
                self._row(key)
        self.tv.yview_moveto(y)
        self._fill_set()

    def _fill_watched(self):
        """One heading per watched folder, so it's clear where each came from."""
        for folder in sources.watched():
            rows = [k for k, s in self.sources.items()
                    if s.kind == sources.WATCHED and s.folder == folder]
            if not rows:
                continue
            self.tv.insert("", "end", iid="group:watch:" + folder,
                           values=("", f"Watching {short(folder)}", "", ""),
                           tags=("group",))
            for key in rows:
                self.tv.insert("", "end", iid=key)
                self._row(key)

    def _row(self, key):
        """Draw one playlist's tick, in whichever tab it's in."""
        if self.tv.exists(key):
            src, n = self.sources[key], self.counts.get(key)
            on = key in self.chosen
            self.tv.item(key, values=(TICK if on else NO_TICK, src.name,
                                      "?" if n is None else n,
                                      "" if src.kind in FOUND else REMOVE),
                         tags=("chosen",) if on else ("unreadable",) if n is None else ())
        for t in self.tab.values():
            if isinstance(t, AppTab) and t.loaded:
                t.ticks()

    def _fill_set(self, focus=None):
        self.set_tv.delete(*self.set_tv.get_children())
        for i, key in enumerate(self.chosen, 1):
            n, src = self.counts.get(key), self.sources[key]
            self.set_tv.insert("", "end", iid=key, values=(
                i, src.name, FROM.get(src.kind, ""), "?" if n is None else n))
        if focus in self.chosen:
            self.set_tv.selection_set(focus)
            self.set_tv.focus(focus)
            self.set_tv.see(focus)
        self.clear_btn.configure(state="normal" if self.chosen else "disabled")
        for t in self.tab.values():
            if isinstance(t, AppTab) and t.loaded:
                t.ticks()

    def _say(self, text, undo=False):
        self.note.configure(text=text)
        if undo:
            self.undo_link.pack(side="left", padx=(ui.GAP, 0))
        else:
            self.undo_link.pack_forget()


    def _where(self, src):
        if src.kind == sources.SORTERO:
            return "In your collection's playlists."
        if src.kind == sources.WATCHED:
            return (f"From {short(src.where)}. Its folder is watched, so playlists "
                    "you save there show up here by themselves.")
        if src.kind == sources.COLLECTION:
            return (f"From {os.path.relpath(src.path, src.ref[0])} in your collection. "
                    "Playlist files saved anywhere in your collection show up here.")
        return f"From {short(src.where)}."

    # ------------------------------------------------------------ changing the set
    def _changed(self, reason, undoable=None):
        settings.set("gig_playlists", self.chosen)
        self._undo = undoable
        self.screen.set_changed(reason)

    def _click(self, e):
        row = self.tv.identify_row(e.y)
        if not row or row not in self.sources:
            return "break"
        self.tv.focus(row)
        if self.tv.identify_column(e.x) == "#4" and self.sources[row].kind not in FOUND:
            self.remove(row)
        else:
            self.toggle(row)
        return "break"

    def toggle(self, key):
        if key not in self.sources:
            return
        src = self.sources[key]
        if key in self.chosen:
            self.chosen.remove(key)
            if src.kind not in LOCAL:
                sources.forget(key)         # it's still in its app's tab, to tick again
        else:
            if self.counts.get(key) is None:
                try:
                    self.counts[key] = sources.count(src, self.app.root_dir.get())
                except sources.SourceError as e:
                    messagebox.showwarning(APP, f"Sortero can't read “{src.name}”.\n\n{e}")
                    return
            self.chosen.append(key)
        self._row(key)
        self._fill_set(focus=key)
        self._say(self._where(src))
        self._changed("You changed the set")

    def move(self, step):
        key = self.set_tv.focus()
        if key not in self.chosen:
            return
        i = self.chosen.index(key)
        j = i + step
        if not 0 <= j < len(self.chosen):
            return
        self.chosen[i], self.chosen[j] = self.chosen[j], self.chosen[i]
        self._fill_set(focus=key)
        self._changed("You changed the play order")

    def clear(self):
        if not self.chosen:
            return
        n = len(self.chosen)
        snapshot = (list(self.chosen), self.screen.snapshot())
        self.chosen = []
        self._fill()
        self._changed(None, undoable=snapshot)
        self._say(f"Cleared {ui.plural(n, 'playlist')} from the set.", undo=True)

    def remove(self, key):
        """Take an added playlist off the list. The playlist itself is untouched."""
        src = self.sources.get(key)
        if not src or src.kind in FOUND:
            return
        if src.kind == sources.WATCHED:
            self.unwatch(src.folder)
            return
        snapshot = (list(self.chosen), self.screen.snapshot(), src)
        sources.forget(key)
        was_chosen = key in self.chosen
        if was_chosen:
            self.chosen.remove(key)
        self.load()
        self._say(f"Took “{src.name}” off the list. The playlist itself wasn't touched.",
                  undo=True)
        self._undo = snapshot
        if was_chosen:
            self._changed(None, undoable=snapshot)

    def toggle_search(self):
        on = self.search_var.get()
        settings.set("gig_search_collection", on)
        before = list(self.chosen)
        self.load()
        n = sum(1 for s in self.sources.values() if s.kind == sources.COLLECTION)
        self._say(f"Found {ui.plural(n, 'playlist file')} in your collection's folders."
                  if on else "Stopped finding playlist files in your collection. Turn it "
                             "back on from Add playlists….")
        if self.chosen != before:
            self._changed("You changed the set")

    def unwatch(self, folder):
        """Stop watching a folder: its playlists leave the list, files untouched."""
        if folder not in sources.watched():
            return
        snapshot = (list(self.chosen), self.screen.snapshot(), folder)
        sources.unwatch(folder)
        before = list(self.chosen)
        self.load()
        self._say(f"Stopped watching {short(folder)}. Its playlists weren't touched.",
                  undo=True)
        self._undo = snapshot
        if self.chosen != before:
            self._changed(None, undoable=snapshot)

    def undo(self):
        if not self._undo:
            return
        chosen, state, *src = self._undo
        for item in src:
            if isinstance(item, str):
                sources.watch(item)             # a folder that was being watched
            else:
                sources.remember([item])
        self._undo = None
        self.chosen = chosen
        settings.set("gig_playlists", self.chosen)
        self.load()
        self._say("Put back as it was.")
        self.screen.restore(state)

    def forget_undo(self):
        """Something else changed, so an undo would bring back stale progress."""
        if self._undo:
            self._undo = None
            self._say("")

    def _context(self, e):
        row = self.tv.identify_row(e.y)
        src = self.sources.get(row)
        if not src or src.kind == sources.SORTERO:
            return "break"
        menu = tk.Menu(self, tearoff=0)
        if src.kind == sources.COLLECTION:
            menu.add_command(label="Stop finding playlist files in my collection",
                             command=lambda: (self.search_var.set(False),
                                              self.toggle_search()))
        elif src.kind == sources.WATCHED:
            menu.add_command(label=f"Stop watching {os.path.basename(src.folder) or src.folder}",
                             command=lambda: self.unwatch(src.folder))
        else:
            menu.add_command(label=f"Take “{src.name}” off the list",
                             command=lambda: self.remove(row))
        menu.tk_popup(e.x_root, e.y_root)
        return "break"

    # ------------------------------------------------- from Your playlists
    def take(self, src):
        """Put a playlist at the end of the set. False if it was in it already."""
        src = sources.for_gig(src, self.app.root_dir.get())
        self.load()
        if src.key in self.chosen:
            return False
        self.toggle(src.key)
        return src.key in self.chosen

    def renamed(self, old_key, new_key):
        """One of Sortero's own playlists has a new name, so a new key."""
        if old_key in self.chosen:
            self.chosen[self.chosen.index(old_key)] = new_key
            self.load()
            self._changed("You renamed a playlist in the set")
        else:
            self.load()

    def dropped(self, key):
        """A playlist was deleted or taken off the list elsewhere."""
        was = key in self.chosen
        if was:
            self.chosen.remove(key)
        self.load()
        if was:
            self._changed("A playlist in the set was removed")

    # ------------------------------------------------- playlists from the apps
    def tick_from_app(self, src, n=None):
        """A tick in Mixxx's, rekordbox's, Navidrome's or the Music app's tab."""
        key = src.key
        if key in self.chosen:
            self.toggle(key)
            return
        sources.remember([src])
        self.sources[key] = src
        if n is None:
            try:
                n = sources.count(src, self.app.root_dir.get())
            except sources.SourceError as e:
                messagebox.showwarning(APP, f"Sortero can't read “{src.name}”.\n\n{e}")
                return
        self.counts[key] = n
        self.chosen.append(key)
        self._fill_set(focus=key)
        self._say(f"Added “{src.name}” ({src.where}) at the end of your set.")
        self._changed("You changed the set")

    # ------------------------------------------------- playlists on this computer
    def _add(self, new, tick=True, note=""):
        fresh = sources.remember(new)
        if tick:
            for s in new:
                if s.key not in self.chosen:
                    self.chosen.append(s.key)
        self.load()
        again = len(new) - len(fresh)
        one = len(new) == 1
        text = (f"Added {ui.plural(len(fresh), 'playlist')}"
                + (f" ({again:,} already on the list)" if again else "") + ". ")
        text += (f"{'It is' if one else 'They are'} at the end of your set."
                 if tick else f"Tick {'it' if one else 'the ones you are playing'}.")
        if note:
            text += " " + note
        self._say(text)
        if tick and new:
            self._changed("You changed the set")

    def _start_dir(self, *candidates):
        for c in candidates:
            if c and os.path.isdir(c):
                return c
        return self.app.root_dir.get() or os.path.expanduser("~")

    def add_m3u_files(self):
        picked = filedialog.askopenfilenames(
            title="Choose playlist files", initialdir=self._start_dir(),
            filetypes=[("Playlists", "*.m3u *.m3u8 *.M3U *.M3U8"), ("All files", "*")])
        if picked:
            self._add(sources.m3u_sources(picked))

    def add_m3u_folder(self):
        """Watch a folder: every playlist file in it is listed, now and later."""
        folder = filedialog.askdirectory(title="Choose a folder of playlist files to watch",
                                         initialdir=self._start_dir(), mustexist=True)
        if not folder:
            return
        folder = os.path.abspath(folder)
        if not sources.watch(folder):
            self._say(f"{short(folder)} is already being watched.")
            return
        self.load()
        n = sum(1 for s in self.sources.values()
                if s.kind == sources.WATCHED and s.folder == folder)
        self._say(f"Watching {short(folder)}: "
                  + (f"{ui.plural(n, 'playlist')} there now. " if n else
                     "no playlist files there yet. ")
                  + "Any .m3u or .m3u8 saved there later shows up here by itself. "
                    "Tick the ones you're playing.")

    def add_track_folder(self):
        folder = filedialog.askdirectory(title="Choose a folder of tracks",
                                         initialdir=self._start_dir(), mustexist=True)
        if not folder:
            return
        try:
            n = len(sources.folder_tracks(folder))
        except OSError as e:
            messagebox.showwarning(APP, f"Sortero couldn't read that folder ({e}).")
            return
        if not n:
            messagebox.showinfo(APP, f"There are no audio files in "
                                     f"{os.path.basename(folder) or folder}.")
            return
        self._add([sources.folder_source(folder)],
                  note="It plays in filename order, so number the files (01, 02, …).")


class NavidromeDialog(tk.Toplevel):
    """Connect to a Navidrome server: typed in, or found on the Tailscale network.
    `on_found` gets [(Source, track count)] once it has logged in."""

    def __init__(self, picker, on_found, problem=""):
        super().__init__(picker)
        self.title("Connect to Navidrome")
        self.transient(picker.app)
        self.picker, self.on_found = picker, on_found
        d = navidrome.saved() or {}
        frame = ttk.Frame(self, padding=ui.PAD)
        frame.pack(fill="both", expand=True)
        ttk.Label(frame, text="Connect to Navidrome", style="Heading.TLabel").pack(anchor="w")
        ui.WrapLabel(frame, style="Muted.TLabel",
                     text="Sortero reads your Navidrome playlists, smart ones included, "
                          "and finds their tracks in your collection. It never changes "
                          "anything in Navidrome. Your login is kept in the system's "
                          "keychain.").pack(fill="x", pady=(2, ui.GAP))
        grid = ttk.Frame(frame)
        grid.pack(fill="x")
        grid.columnconfigure(1, weight=1)
        self.url = tk.StringVar(value=d.get("url", ""))
        self.user = tk.StringVar(value=d.get("username", ""))
        self.password = tk.StringVar(value=d.get("password", ""))
        ttk.Label(grid, text="Server").grid(row=0, column=0, sticky="w", pady=3)
        self.url_box = ttk.Combobox(grid, textvariable=self.url, width=40)
        self.url_box.grid(row=0, column=1, sticky="ew", pady=3, padx=(ui.GAP, 0))
        self.find_btn = ttk.Button(grid, text="Find on my Tailscale", command=self.find)
        self.find_btn.grid(row=0, column=2, padx=(ui.GAP, 0))
        ttk.Label(grid, text="Username").grid(row=1, column=0, sticky="w", pady=3)
        ttk.Entry(grid, textvariable=self.user).grid(row=1, column=1, sticky="ew", pady=3,
                                                     padx=(ui.GAP, 0))
        ttk.Label(grid, text="Password").grid(row=2, column=0, sticky="w", pady=3)
        ttk.Entry(grid, textvariable=self.password, show="•").grid(
            row=2, column=1, sticky="ew", pady=3, padx=(ui.GAP, 0))
        self.status = ui.WrapLabel(frame, style="Muted.TLabel", text=problem)
        self.status.pack(fill="x", pady=(ui.GAP, 0))
        row = ttk.Frame(frame)
        row.pack(side="bottom", fill="x", pady=(ui.GAP, 0))
        self.connect_btn = ttk.Button(row, text="Connect", default="active",
                                      command=self.connect)
        self.connect_btn.pack(side="right")
        ttk.Button(row, text="Cancel", command=self.destroy).pack(side="right",
                                                                  padx=(0, ui.GAP))
        if d:
            ttk.Button(row, text="Forget this login", command=self.forget).pack(side="left")
        self.bind("<Return>", lambda e: self.connect())
        self.geometry("620x330")
        self.grab_set()
        if not self.url.get():
            self.find()

    def _say(self, text):
        if self.winfo_exists():
            self.status.configure(text=text)

    def _in_background(self, fn, done):
        box = {}

        def worker():
            try:
                box["result"] = fn()
            except Exception as e:          # shown, not raised, on the UI thread
                box["result"] = e

        def poll():
            if not self.winfo_exists():
                return
            if "result" in box:
                done(box["result"])
            else:
                self.after(100, poll)

        threading.Thread(target=worker, daemon=True).start()
        poll()

    def find(self):
        self.find_btn.configure(state="disabled")
        self._say("Looking for Navidrome on your Tailscale network…")

        def done(found):
            self.find_btn.configure(state="normal")
            if isinstance(found, Exception):
                self._say(f"Couldn't look on Tailscale ({found}).")
            elif found is None:
                self._say("Tailscale isn't installed or connected on this computer. "
                          "Type the server's address instead, like http://myserver:4533.")
            elif not found:
                self._say("No Navidrome answered on your Tailscale network, on its usual "
                          f"port {navidrome.PORT}. Type the server's address instead.")
            else:
                self.url_box.configure(values=[u for u, _ in found])
                self.url.set(found[0][0])
                self._say(f"Found Navidrome {found[0][1]} at {found[0][0]}."
                          + (f" ({len(found) - 1:,} more in the Server list.)"
                             if len(found) > 1 else "")
                          + " Enter your Navidrome username and password.")

        self._in_background(navidrome.find_on_tailscale, done)

    def connect(self):
        url = navidrome.normal_url(self.url.get())
        user, password = self.user.get().strip(), self.password.get()
        if not url or not user:
            self._say("Enter the server's address and your Navidrome username.")
            return
        self.connect_btn.configure(state="disabled")
        self._say(f"Connecting to {url}…")

        def work():
            c = navidrome.Client(url, user, password)
            c.login()
            c.playlists(fresh=True)
            navidrome.save(url, user, password)
            return sources.navidrome_sources(url)

        def done(res):
            self.connect_btn.configure(state="normal")
            if isinstance(res, Exception):
                self._say(str(res))
                return
            self.destroy()
            self.on_found(res)

        self._in_background(work, done)

    def forget(self):
        navidrome.forget()
        self.user.set("")
        self.password.set("")
        self._say("Forgotten. Playlists already added stay on the list, but can't be "
                  "read until you connect again.")
