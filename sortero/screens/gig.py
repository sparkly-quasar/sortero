"""Gig prep: a stick that plays on any Pioneer or Denon player, checked before you leave.

Six steps (gig/checklist.py) in a row across the top, and the open one's page
under it (gig_steps.py): the stick first, found as it's plugged in, then the
playlists, the tracks, writing the stick, and the backup. Each step's results
stay on its own page, and the row and the page's button never move.
"""
import dataclasses, hashlib, json, os, threading, time
import tkinter as tk
from tkinter import ttk, filedialog, messagebox

from .. import mixxx, ui, paths, settings
from ..common import human_size
from ..gig import (backup, checklist, convert, cues, disks, ffmpeg, profiles, rbxml,
                   onelibrary, stickstate, usbexport, verify)
from ..gig.checklist import DONE, NEXT, WAITING
from .base import Screen, APP
from .gig_set import SetPicker, short
from .gig_steps import StepPages

# The steps' names in the row across the top: short, so six fit a small window
SHORT = {"stick": "Stick", "set": "Playlists", "tracks": "Tracks", "main": "Write",
         "ready": "Ready", "backup": "Backup"}
WATCH_MS = 1500                 # how often Gig prep looks for a stick plugged in

TARGETS = [(convert.MP3, "MP3 320 kbps (smaller)"), (convert.AIFF, "AIFF 16-bit (lossless)")]
TONES = {DONE: "good", NEXT: "text", WAITING: "faint"}
# How a check's result reads in a step: calm marks, no shouting
MARK = {verify.FAIL: "✗", verify.WARN: "!", verify.PASS: "✓"}


# The ways to make the main stick: (key, choice, what it means). The first two
# follow the players chosen in step 3, so they're said when drawn (_route_text).
ROUTES = [("sortero", "Sortero writes it", ""),
          ("app", "", ""),
          ("skip", "No main stick",
           "Only the folders stick (step 6). Pioneer and Denon players browse it by "
           "folder, without playlists, cue points or beat grids. Good for a laptop "
           "running Serato or other DJ software too.")]


def _more(lines, shown, total):
    return lines + ([f"…and {total - shown} more"] if total > shown else [])


def written_notes(result):
    """What's worth knowing about a main stick just written, a paragraph each,
    saying which players it affects and what they'll show."""
    notes = []
    if result.missing:
        n = len(result.missing)
        notes.append("\n".join(_more(
            [f"{ui.plural(n, 'track')} in the set couldn't be found on this computer, so "
             f"{'it isn' if n == 1 else 'they aren'}'t on the stick:"]
            + [f"  • {t}" for t, _ in result.missing[:6]], min(n, 6), n)))
    if not result.onelibrary:
        m = onelibrary.MISSING
        notes.append(f"The stick has no OneLibrary ({m}). The newest Pioneer players "
                     "read the older rekordbox library on it instead.")
    repeats, dropped = result.engine_repeats, result.engine_dropped_cues
    if repeats or dropped:
        lines = ["On Denon players (Engine DJ) a few things won't show: Engine DJ lists a "
                 "track once per playlist, and holds 8 hot cues and 8 loops a track. "
                 "Pioneer players (rekordbox) have it all."]
        lines += [f"  • {title} is in “{name}” twice; Denon players list it once"
                  for name, title in repeats[:6]]
        lines += [f"  • {title}: {ui.plural(n, 'cue')} won't show"
                  for title, n in dropped[:6]]
        shown = min(len(repeats), 6) + min(len(dropped), 6)
        notes.append("\n".join(_more(lines, shown + 1, len(repeats) + len(dropped) + 1)))
    if result.no_waveform:
        n = len(result.no_waveform)
        notes.append("\n".join(_more(
            [f"{ui.plural(n, 'track')} couldn't be read for a waveform, so the players "
             f"show none for {'it' if n == 1 else 'them'}. Beat grids and cues are there:"]
            + [f"  • {t}: {why}" for t, why in result.no_waveform[:6]], min(n, 6), n)))
    return notes


def _profile_label(p):
    return f"{p.name} (safest)" if p.key == profiles.EVERY.key else p.name


class Findings(tk.Frame):
    """What a check found, problems first. Passes fold into one line with Show."""

    def __init__(self, parent, height=4):
        super().__init__(parent)
        ui.paint(self, bg="card")
        self.txt = tk.Text(self, height=height, font=ui.BODY, wrap="word", relief="flat",
                           highlightthickness=0, padx=0, pady=2, cursor="arrow")
        ui.paint(self.txt, bg="card", fg="text")
        sb = ttk.Scrollbar(self, orient="vertical", command=self.txt.yview)
        self.txt.configure(yscrollcommand=sb.set)
        sb.pack(side="right", fill="y")
        self.txt.pack(side="left", fill="both", expand=True)
        self.txt.tag_bind("link", "<Button-1>", lambda e: self._toggle())
        self.txt.tag_bind("link", "<Enter>", lambda e: self.txt.configure(cursor="hand2"))
        self.txt.tag_bind("link", "<Leave>", lambda e: self.txt.configure(cursor="arrow"))
        self.rows, self.open = [], False

    def show(self, rows):
        """rows: [(level, line, [details])], in any order."""
        rank = {verify.FAIL: 0, verify.WARN: 1, verify.PASS: 2}
        self.rows, self.open = sorted(rows, key=lambda r: rank[r[0]]), False
        self._draw()

    def show_report(self, report, extra=()):
        self.show([(c.level, f"{c.title}: {c.summary}", c.details[:verify.SHOWN])
                   for c in report.checks] + list(extra))

    def _toggle(self):
        self.open = not self.open
        self._draw()

    def _draw(self):
        t = self.txt
        for tag, role in (("fail", "warn"), ("warn", "muted"), ("pass", "good"),
                          ("detail", "muted"), ("link", "link")):
            t.tag_configure(tag, foreground=ui.c(role))     # follows light and dark
        t.configure(state="normal")
        t.delete("1.0", "end")
        passed = [r for r in self.rows if r[0] == verify.PASS]
        for level, line, details in self.rows:
            if level == verify.PASS and not self.open and len(passed) > 1:
                continue
            t.insert("end", f"{MARK[level]}  ", level)
            t.insert("end", line + "\n")
            for d in details:
                t.insert("end", f"     {d}\n", "detail")
        if len(passed) > 1:
            if not self.open:
                t.insert("end", f"{MARK[verify.PASS]}  ", verify.PASS)
                t.insert("end", f"{ui.plural(len(passed), 'check')} passed  ")
            t.insert("end", "Hide" if self.open else "Show", "link")
        t.configure(state="disabled")


def _links(parent):
    row = tk.Frame(parent)
    ui.paint(row, bg="card")
    return row


def _link(parent, text, command):
    lk = tk.Label(parent, text=text, font=ui.BODY,
                  cursor="pointinghand" if paths.IS_MAC else "hand2")
    ui.paint(lk, bg="card", fg="link")
    lk.bind("<Button-1>", lambda e: command())
    return lk


def _button(parent, text, command):
    """An action: a real button, so it can't be mistaken for a highlighted line."""
    return ttk.Button(parent, text=text, command=command)


def _heading(parent, text):
    """A small heading inside a step, so its parts read as groups."""
    return _label(parent, text, tone="text", font=ui.STRONG)


def _label(parent, text="", tone="muted", font=None):
    lab = tk.Label(parent, text=text, font=font or ui.BODY, anchor="w", justify="left")
    ui.paint(lab, bg="card", fg=tone)
    lab.bind("<Configure>", lambda e: lab.configure(wraplength=max(e.width - 4, 200)))
    return lab


class GigScreen(Screen):
    title = "Gig prep"
    summary = ("Get a USB stick that plays on any Pioneer or Denon player, and check it "
               "before you leave.")
    details = ("Six steps, one at a time. Plug in your stick, and Sortero finds it, checks "
               "the players can read it and formats it if they can't. Choose your set; "
               "Sortero checks every track "
               "against what Pioneer's and Denon's own manuals say the players read, and "
               "makes a gig-safe copy of any that won't play everywhere, in a folder next "
               "to your collection. Your originals are never changed.\n\n"
               "Then the main stick: Sortero writes the set to it (or rekordbox or Engine "
               "DJ does), and checks it: the file system, the library, every format, "
               "every track decoded from start to finish. A backup stick of plain folders "
               "is recommended. It ends with GIG READY.")

    def build(self):
        self.bar.pack_forget()          # each step carries its own button
        self.notice = ui.WrapLabel(self, style="Warn.TLabel", text="")
        # The row of steps stays put; only the page under it changes
        self.steps_view = StepPages(self, [(k, SHORT[k]) for k in checklist.KEYS],
                                    self.open)
        self.steps_view.pack(fill="both", expand=True)
        self.cards = self.steps_view.pages

        self._build_stick_step(self.cards["stick"].body)

        # Your set
        set_card = self.cards["set"]
        self.set_tools = tk.Frame(set_card.tools)
        ui.paint(self.set_tools, bg="card")
        self.set_tools.pack(side="right")
        self.picker = SetPicker(set_card.body, self, self.set_tools)
        self.picker.pack(fill="both", expand=True)

        self._build_tracks(self.cards["tracks"].body)
        self._build_stick(self.cards["main"].body, "main")
        self._build_stick(self.cards["backup"].body, "backup")
        self._build_ready(self.cards["ready"].body)

        self.state = checklist.State()
        self.open_key = None
        self.reports = {}               # "main" / "backup" -> the last verify.Report
        self.sticks = {}                # "main" / "backup" -> where that stick is mounted
        self.stick_states = {}          # "main" / "backup" -> stickstate.State, once looked at
        self.auto_checked = None        # the set the tracks were last checked for, unasked
        self.unreadable = []            # playlists that couldn't be read at the last check
        self.notice_text = ""
        self.loaded_root = None
        self.found_sticks = {}          # mount -> disks.Volume, for every stick plugged in
        self.stick_errors = {}          # "main" / "backup" -> why it couldn't be read
        self._mounts_seen = None
        self._classifying = False
        self.after(WATCH_MS, self._watch_sticks)

    # ------------------------------------------------------------ step bodies
    def _build_stick_step(self, body):
        """Step 1: the stick. Found as it's plugged in, used once you say so (that's
        when macOS asks whether Sortero may read it), looked at, and formatted if
        the players can't read it. Each of those is a line with a mark, so it's
        clear what's done and what Sortero is doing now."""
        w = self.stick_w = {}
        w["lines"] = tk.Frame(body)
        ui.paint(w["lines"], bg="card")
        w["lines"].pack(fill="x")
        w["found"] = _links(body)           # the sticks plugged in, each with Use
        w["progress"] = ttk.Progressbar(body, mode="indeterminate", length=260)
        w["what"] = _label(body)            # what's on it
        w["plan"] = _label(body, tone="text")   # what writing will do to it
        w["acts"] = _links(body)
        w["format"] = _button(w["acts"], "Format it as FAT32…", self.format_stick)
        w["eject"] = _button(w["acts"], "Eject it", lambda: self.eject_stick("main"))
        w["other"] = _link(w["acts"], "Choose another…", lambda: self.pick_stick("main"))
        w["again"] = _link(w["acts"], "Look again", lambda: self.look_at_stick("main"))
        w["anyway"] = _link(w["acts"], "Format it anyway…", self.format_stick)

    def _build_tracks(self, body):
        line = _links(body)
        line.pack(fill="x")
        self.for_label = _label(line)
        self.for_label.pack(side="left")
        _link(line, "Change", self._toggle_options).pack(side="left", padx=(ui.GAP, 0))

        self.options = _links(body)     # shown by Change
        ttk.Label(self.options, text="Players").pack(side="left", padx=(0, ui.GAP))
        self.profile_labels = {_profile_label(p): p.key for p in profiles.PROFILES.values()}
        self.profile_var = tk.StringVar(
            value=_profile_label(profiles.get(settings.get("gig_profile"))))
        box = ttk.Combobox(self.options, textvariable=self.profile_var, state="readonly",
                           width=34, values=list(self.profile_labels))
        box.pack(side="left", padx=(0, ui.SECTION))
        box.bind("<<ComboboxSelected>>", lambda e: self._options_changed())
        ttk.Label(self.options, text="Copies").pack(side="left", padx=(0, ui.GAP))
        self.target_labels = dict((label, key) for key, label in TARGETS)
        current = settings.get("gig_target")
        self.target_var = tk.StringVar(
            value=next((l for k, l in TARGETS if k == current), TARGETS[0][1]))
        box = ttk.Combobox(self.options, textvariable=self.target_var, state="readonly",
                           width=24, values=list(self.target_labels))
        box.pack(side="left")
        box.bind("<<ComboboxSelected>>", lambda e: self._options_changed())

        foot = _links(body)
        foot.pack(side="bottom", fill="x", pady=(6, 0))
        self.lib_label = _label(foot)
        self.lib_label.pack(side="left")
        _link(foot, "Show", self.show_library).pack(side="left", padx=(ui.GAP, 0))
        _link(foot, "Change…", self.choose_library).pack(side="left", padx=(ui.GAP, 0))
        f, self.track_tv = ui.tree(body, [("what", "", 120), ("track", "Track", 380),
                                          ("why", "Why", 360)], height=3, selectmode="none")
        self.track_box = f

    # ------------------------------------------------------------ step 1: the stick
    def _keep(self):
        """Drives never to treat as a stick: the music's, and Sortero's own files'."""
        root = self.app.root_dir.get()
        keep = [root, paths.data_dir()]
        if root:
            try:
                keep.append(convert.library_dir(root, settings.get("gig_library")))
            except convert.LibraryError:
                pass
        return keep

    def _candidates(self):
        """The sticks plugged in now, for step 1: not the drive with the music on it,
        nor the backup stick once it's been chosen."""
        keep, backup_stick = self._keep(), self.sticks.get("backup")
        return [m for m, v in self.found_sticks.items()
                if v.is_stick and m != backup_stick and not disks.ejectable(m, keep)]

    def _watch_sticks(self):
        """Every second or so, while Gig prep is showing: has a stick come or gone?"""
        try:
            if not self.winfo_exists():
                return
        except tk.TclError:
            return
        if self.winfo_ismapped() and not self._classifying:
            mounts = disks.mounted()
            if mounts != self._mounts_seen:
                self._mounts_seen = mounts
                self._classify(mounts)
        self.after(WATCH_MS, self._watch_sticks)

    def _classify(self, mounts):
        """Ask what each new volume is (diskutil and friends) away from the window."""
        new = [m for m in mounts if m not in self.found_sticks]
        box = {}
        self._classifying = True

        def work():
            box["vols"] = {m: disks.volume(m) for m in new}

        def poll():
            if t.is_alive():
                self.after(100, poll)
                return
            self._classifying = False
            found = {m: v for m, v in self.found_sticks.items() if m in mounts}
            found.update(box.get("vols", {}))
            self.found_sticks = found
            self._sticks_changed()

        t = threading.Thread(target=work, daemon=True)
        t.start()
        self.after(100, poll)

    def _sticks_changed(self):
        """A stick came or went. The one in use coming back is looked at again; one
        used before (by name) is taken up by itself; others wait for Use."""
        path = self.sticks.get("main")
        there = bool(path and os.path.isdir(path))
        if path and not there:
            self.stick_states.pop("main", None)
        if not there:
            last = settings.get("gig_last_stick")
            again = [m for m in self._candidates()
                     if last and os.path.basename(os.path.normpath(m)) == last]
            if again:
                self.use_stick(again[0])
                return
        elif "main" not in self.stick_states and "main" not in self.stick_errors:
            self.look_at_stick("main")
            return
        self.refresh()

    def use_stick(self, mount):
        """Step 1's stick is this one: read it now (macOS asks the first time)."""
        self.sticks["main"] = mount
        self.stick_errors.pop("main", None)
        settings.set("gig_last_stick", os.path.basename(os.path.normpath(mount)))
        self.open_key = "stick"
        self.look_at_stick("main")

    def _stick_name(self, path):
        return os.path.basename(os.path.normpath(path)) or path

    def _vol_words(self, mount):
        """'USB, 32 GB' for a stick plugged in, as far as the system says."""
        v = self.found_sticks.get(mount)
        if not v:
            return ""
        parts = [v.bus] if v.bus else []
        if v.size:
            parts.append(human_size(v.size))
        return ", ".join(parts)

    def _stick_status(self):
        """(ok, the step's line): what checklist.steps says about step 1."""
        path = self.sticks.get("main")
        state, error = self.stick_states.get("main"), self.stick_errors.get("main")
        if not path:
            n = len(self._candidates())
            if n:
                return False, (f"Found {ui.plural(n, 'stick')}. Choose the one you're "
                               "playing from.")
            return False, "Plug in the USB stick you're playing from."
        name = self._stick_name(path)
        if not os.path.isdir(path):
            return False, f"“{name}” was unplugged. Plug it back in and Sortero carries on."
        if error:
            return False, f"Sortero can't read “{name}” yet."
        if not state:
            return False, f"Looking at “{name}”…"
        if state.needs_format:
            return False, f"“{name}” needs formatting before the players can read it."
        free = f", {human_size(state.free)} free" if state.total else ""
        return True, f"“{name}”: {state.check.summary}{free}."

    def _draw_stick_step(self):
        from ..gig import formatting
        w = self.stick_w
        path = self.sticks.get("main")
        state, error = self.stick_states.get("main"), self.stick_errors.get("main")
        there = bool(path and os.path.isdir(path))
        name = self._stick_name(path) if path else ""
        lines = []                          # (mark, tone, text)
        offer = [m for m in self._candidates() if m != path]
        if not path:
            if offer:
                lines.append(("→", "text", f"Found {ui.plural(len(offer), 'stick')}. "
                              "Choose the one you're playing from. Sortero only reads it "
                              "for now; nothing is written until step 4."))
            else:
                lines.append(("○", "muted", "Plug in your USB stick. Sortero notices it "
                              "by itself, in a second or two."))
        elif not there:
            lines.append(("!", "warn", f"“{name}” was unplugged. Plug it back in and "
                          "Sortero carries on where it was."))
        else:
            words = self._vol_words(path)
            lines.append(("✓", "good", f"“{name}” is plugged in"
                          + (f" ({words})." if words else ".")))
            if error:
                lines.append(("✗", "warn", error))
            elif not state:
                lines.append(("…", "text", "Reading what's on it. If macOS asks whether "
                              "Sortero may use files on a removable volume, click Allow."))
            else:
                lines.append(("✓", "good", "Sortero can read it."))
                chk = state.check
                if state.needs_format:
                    lines.append(("✗", "warn", f"The players can't read it: {chk.summary}. "
                                  "Formatting it as FAT32 fixes that, and erases everything "
                                  "on it."))
                elif chk.level == verify.WARN:
                    lines.append(("!", "warn", f"The players may not read it: {chk.summary}."))
                else:
                    lines.append(("✓", "good", f"The players can read it: {chk.summary}."))
        for child in w["lines"].winfo_children():
            child.destroy()
        for mark, tone, text in lines:
            row = _links(w["lines"])
            row.pack(fill="x", pady=(0, 4))
            m = tk.Label(row, text=mark, font=ui.STRONG, width=2, anchor="nw")
            ui.paint(m, bg="card", fg=tone if tone != "text" else "link")
            m.pack(side="left", anchor="n")
            _label(row, text, tone="text" if tone == "good" else tone).pack(
                side="left", fill="x", expand=True)

        for child in w["found"].winfo_children():
            child.destroy()
        for part in (w["found"], w["progress"], w["what"], w["plan"], w["acts"]):
            part.pack_forget()
        if offer and (not path or not there or error):
            for m in offer:
                words = self._vol_words(m)
                _button(w["found"], f"Use “{self._stick_name(m)}”"
                        + (f" ({words})" if words else ""),
                        lambda m=m: self.use_stick(m)).pack(side="left", padx=(0, ui.GAP))
            w["found"].pack(fill="x", pady=(ui.GAP, 0))
        looking = there and not state and not error
        if looking:
            w["progress"].pack(anchor="w", pady=(ui.GAP, 0))
            w["progress"].start(12)
        else:
            w["progress"].stop()
        if state and there:
            w["what"].configure(text=" ".join(state.lines()))
            w["what"].pack(fill="x", pady=(ui.SECTION, 0))
            if not state.needs_format:
                w["plan"].configure(text=state.main_plan(profiles.reads_engine(self.profile)))
                w["plan"].pack(fill="x", pady=(4, 0))
        can_format = bool(formatting.available())
        shown = []
        if there and state and state.needs_format and can_format:
            shown.append(w["format"])
        if there:
            shown.append(w["eject"])
        w["other"].configure(text="Choose another…" if path else "Choose it yourself…")
        shown.append(w["other"])
        if there:
            shown.append(w["again"])
        if there and state and not state.needs_format and can_format:
            shown.append(w["anyway"])
        for b in (w["format"], w["eject"], w["other"], w["again"], w["anyway"]):
            b.pack_forget()
        for b in shown:
            b.pack(side="left", padx=(0, ui.SECTION if isinstance(b, tk.Label) else ui.GAP))
        w["acts"].pack(side="bottom", fill="x", pady=(ui.SECTION, 0))

    def _stick_button(self):
        """Step 1's own button: what to do next there."""
        path = self.sticks.get("main")
        state = self.stick_states.get("main")
        there = bool(path and os.path.isdir(path))
        if there and state and not state.needs_format:
            return "Next: choose the playlists", lambda: self.open("set")
        if there and state and state.needs_format:
            return "Format it as FAT32…", self.format_stick
        if there and self.stick_errors.get("main"):
            return "Look again", lambda: self.look_at_stick("main")
        offer = [m for m in self._candidates() if m != path]
        if len(offer) == 1 and (not there):
            return f"Use “{self._stick_name(offer[0])}”", lambda: self.use_stick(offer[0])
        return None, None

    def _build_stick_panel(self, body, which):
        """Which stick, what's on it, and what writing will do to it: before anything's
        written, so a stick that needs formatting or holds someone else's library
        is found out now, not after pressing Write."""
        w = {"row": _links(body)}
        head = _links(w["row"])
        head.pack(fill="x")
        _heading(head, "The stick").pack(side="left")
        w["name"] = _label(head, tone="text", font=ui.STRONG)
        w["name"].pack(side="left", padx=(ui.GAP, 0))
        w["choose"] = _link(head, "Choose…", lambda: self.pick_stick(which))
        w["choose"].pack(side="left", padx=(ui.GAP, 0))
        w["again"] = _link(head, "Look again", lambda: self.look_at_stick(which))
        w["what"] = _label(w["row"])
        w["what"].pack(fill="x", pady=(2, 0))
        w["plan"] = _label(w["row"], tone="text")
        w["acts"] = _links(w["row"])
        w["format"] = _button(w["acts"], "Format it as FAT32…", self.format_stick)
        if which == "main":
            w["replace"] = _button(w["acts"], "Replace it with tonight's set…",
                                   self.write_main)
        return w

    def _build_stick(self, body, which):
        self.stick_panel = getattr(self, "stick_panel", {})
        if which == "backup":           # the main stick is step 1's
            self.stick_panel[which] = self._build_stick_panel(body, which)
        top = _links(body)
        top.pack(fill="x")
        widgets = {"top": top}
        if which == "main":
            self.main_stick_line = _label(body, tone="text")
            self.xml_label = _label(top)
            self.xml_label.pack(side="left", fill="x", expand=True)
            self.copy_link = _button(top, "Copy the file's location", self._copy_xml)
            self.again_row = _links(body)
            _button(self.again_row, "Write the main stick again…",
                    self.write_main).pack(side="left")

            # How the stick gets made: one choice, and the step's button follows it
            self.route_box = _links(body)
            _heading(self.route_box, "How do you want to make it?").pack(fill="x")
            self.route_var = tk.StringVar(value=self._route())
            self.routes = {}
            self.route_text = {}            # key -> (its radio button, its line under it)
            for key, text, why in ROUTES:
                row = _links(self.route_box)
                tk_radio = tk.Radiobutton(row, text=text, value=key, variable=self.route_var,
                                          font=ui.BODY, anchor="w", bd=0,
                                          highlightthickness=0,
                                          command=self._route_changed)
                ui.paint(tk_radio, bg="card", fg="text", activebackground="card",
                         activeforeground="text", selectcolor="card")
                tk_radio.pack(fill="x")
                why_label = _label(row, why)
                why_label.pack(fill="x", padx=(26, 0))
                self.routes[key] = row
                self.route_text[key] = (tk_radio, why_label)
                if key == "sortero":
                    # The way to change the players both routes depend on
                    _link(row, "Change players", self.change_players).pack(
                        anchor="w", padx=(26, 0))

            self.cue_row = _links(body)
            self.cue_label = _label(self.cue_row)       # what was found, or where from
            self.cue_label.pack(side="left", fill="x", expand=True)
            _link(self.cue_row, "Change…", self.cue_options).pack(side="left", anchor="n",
                                                                 padx=(ui.GAP, 0))
            how = tk.Frame(body)
            ui.paint(how, bg="card")
            self.how_txt = tk.Text(how, height=5, font=ui.BODY, wrap="word", relief="flat",
                                   highlightthickness=0, padx=0)
            ui.paint(self.how_txt, bg="card", fg="text")
            self.how_txt.tag_configure("head", font=ui.HEADING)
            sb = ttk.Scrollbar(how, orient="vertical", command=self.how_txt.yview)
            self.how_txt.configure(yscrollcommand=sb.set)
            sb.pack(side="right", fill="y")
            self.how_txt.pack(side="left", fill="both", expand=True)
            self.how = how
            self.how_toggle = _link(top, "", self._toggle_how)
            self.how_open = True
        else:
            self.backup_label = _label(top)
            self.backup_label.pack(side="left")
            # One USB port, or a hub that's full: the main stick has to come out first.
            self.eject_row = _links(body)
            self.eject_label = _label(self.eject_row)
            self.eject_label.pack(side="left")
            _button(self.eject_row, "Eject the main stick", self.eject_main).pack(
                side="left", padx=(ui.GAP, 0))
        tools = _links(body)
        tools.pack(side="bottom", fill="x", pady=(6, 0))
        widgets["eject"] = _button(tools, "Eject a stick…", lambda: self.eject_stick(which))
        widgets["format"] = _button(tools, "Format a stick as FAT32…", self.format_stick)
        widgets["quick"] = _button(tools, "Faster check (doesn't play every track)…",
                                   lambda: self.check_main(decode=False) if which == "main"
                                   else self.check_backup(decode=False))
        widgets["findings"] = Findings(body, height=7)
        widgets["tools"] = tools
        setattr(self, f"{which}_w", widgets)

    def _build_ready(self, body):
        self.ready_big = tk.Label(body, text="GIG READY", font=ui.TITLE, anchor="w")
        ui.paint(self.ready_big, bg="card", fg="good")
        self.ready_big.pack(fill="x")
        self.ready_lines = _label(body, tone="text")
        self.ready_lines.pack(fill="x", pady=(4, 0))
        self.ready_notes = _label(body)             # the checks' warnings, if any
        links = _links(body)
        links.pack(fill="x", pady=(ui.GAP, 0))
        self.backup_open = _button(links, "Make a backup stick…",
                                   lambda: self.open("backup"))
        self.ready_check = _button(links, "Check the main stick again…", self.check_main)
        self.ready_clear = _button(links, "Clear the set for the next gig", self.picker.clear)

    # ------------------------------------------------------------ the set
    def shown(self):
        # Read every time: a playlist file, rekordbox export or Mixxx crate may
        # have changed in the app that made it since Gig prep last looked.
        self.loaded_root = self.app.root_dir.get()
        self.picker.load()
        self._recall()
        self.refresh()

    def invalidate(self):
        self.loaded_root = None

    def set_changed(self, reason):
        """The picker changed the set. Later steps start again, and say why."""
        had = self._has_progress()
        self._reset()
        self.notice_text = (f"{reason}, so later steps start again."
                            if reason and had else "")
        self.refresh()

    def snapshot(self):
        return dataclasses.replace(self.state), self.open_key, dict(self.reports)

    def restore(self, snap):
        self.state, self.open_key, self.reports = (dataclasses.replace(snap[0]), snap[1],
                                                   dict(snap[2]))
        self.notice_text = ""
        self.refresh()

    def _has_progress(self):
        st = self.state
        return bool(st.items is not None or st.main or st.backup_check or st.earlier
                    or st.skip_main)

    def _reset(self):
        st = self.state
        st.items, st.copied, st.sets, st.xml_path, st.xml_cues = None, False, None, "", {}
        st.xml_tracks = 0
        st.main, st.backup, st.backup_check, st.earlier = None, None, None, None
        st.skip_main = False
        self.reports = {}

    # --------------------------------------------- remembering a checked gig
    def _signature(self):
        # Which tracks, not only how many: a playlist with one song swapped for
        # another must not count a stick checked for the old one as done.
        key = json.dumps([self.picker.chosen, self.profile.key, self.target,
                          self.picker.track_count(), self.picker.fingerprints()])
        return hashlib.sha1(key.encode()).hexdigest()

    def _remember(self):
        st = self.state
        settings.set("gig_progress", {
            "sig": self._signature(), "when": time.time(),
            "main": st.main.to_dict() if st.main else None,
            "backup": st.backup_check.to_dict() if st.backup_check else None,
            "skip_main": st.skip_main})

    def _recall(self):
        """Sticks checked in an earlier session, for this same set, still count."""
        st = self.state
        if self._has_progress():
            return
        saved = settings.get("gig_progress") or {}
        if not saved or saved.get("sig") != self._signature():
            return
        if saved.get("main"):
            st.main = checklist.StickCheck.from_dict(saved["main"])
        if saved.get("backup"):
            st.backup_check = checklist.StickCheck.from_dict(saved["backup"])
        st.skip_main = bool(saved.get("skip_main"))
        if st.main or st.backup_check:
            st.earlier = saved.get("when")

    # ------------------------------------------------------------ options
    @property
    def profile(self):
        return profiles.get(self.profile_labels.get(self.profile_var.get()))

    @property
    def target(self):
        return self.target_labels.get(self.target_var.get(), convert.MP3)

    def _toggle_options(self):
        if self.options.winfo_ismapped():
            self.options.pack_forget()
        else:
            self._show_options()

    def _show_options(self):
        self.options.pack(fill="x", pady=(4, 0), after=self.for_label.master)

    def change_players(self):
        """From the main stick step: the players are chosen in step 3, so open it there."""
        self.open("tracks")
        self._show_options()

    def _options_changed(self):
        settings.set("gig_profile", self.profile.key)
        settings.set("gig_target", self.target)
        self.picker.forget_undo()
        self.set_changed("You changed the players or the copies")

    def _writes(self):
        """Can Sortero write a library the chosen players read? (rekordbox's or Engine DJ's)"""
        return profiles.reads_rekordbox(self.profile) or profiles.reads_engine(self.profile)

    def _route(self):
        """How the main stick gets made: "sortero", or "app" (rekordbox / Engine DJ),
        which is the only way when Sortero can't write what the chosen players read."""
        if not self._writes():
            return "app"
        return "app" if settings.get("gig_main_route") == "app" else "sortero"

    def _route_changed(self):
        choice = self.route_var.get()
        if choice != "skip":
            settings.set("gig_main_route", choice)
            if self.state.skip_main:
                self.state.skip_main = False
                self._remember()
        self.open_key = "main"
        self.refresh()

    def _libraries(self):
        """The libraries "Sortero writes it" puts on the main stick for these players.
        The rekordbox ones always; Engine DJ's when Denon players are among them."""
        if profiles.reads_engine(self.profile):
            return ("the rekordbox libraries Pioneer players read and the Engine DJ "
                    "library Denon players read")
        return "the rekordbox libraries Pioneer players read"

    def _sortero_why(self):
        """What "Sortero writes it" writes, and for which players (chosen in step 3)."""
        engine = profiles.reads_engine(self.profile)
        why = (f"{'rekordbox and Engine DJ libraries' if engine else 'rekordbox libraries'}"
               f", for {profiles.where(self.profile)}. No other app needed.")
        if engine:
            why += (" The Engine DJ library is new and hasn't been tried on a Denon "
                    "player yet.")
        return why

    def _app_names(self):
        """The DJ apps that make a library the chosen players read: ["rekordbox", ...]."""
        return [name for reads, name in ((profiles.reads_rekordbox, "rekordbox"),
                                         (profiles.reads_engine, "Engine DJ"))
                if reads(self.profile)] or ["rekordbox"]

    def _apps(self):
        """Where the main stick's library comes from: "rekordbox or Engine DJ"."""
        return " or ".join(self._app_names())

    def _app_route(self):
        """The choice to make the stick in rekordbox or Engine DJ, named for the players."""
        names = self._app_names()
        if len(names) > 1:
            who = {"rekordbox": "Pioneer", "Engine DJ": "Denon"}
            return "Export it yourself from " + " or ".join(f"{n} ({who[n]})" for n in names)
        return f"Export it yourself from {names[0]}"

    @staticmethod
    def _app_why():
        # One line: a longer one pushes the step's tools off a small window
        return ("The tried way while Sortero's libraries are new: Sortero saves the set to "
                "import, shows the steps, then checks the stick.")

    def _route_text(self):
        """The two routes' choices and lines, for the players chosen now."""
        return {"sortero": ("Sortero writes it", self._sortero_why()),
                "app": (self._app_route(), self._app_why())}

    # ------------------------------------------------------------ drawing
    def open(self, key):
        self._sync()
        steps = {s.key: s for s in checklist.steps(self.state)}
        if steps[key].status == WAITING:
            return
        self.open_key = key
        self.refresh()

    def _sync(self):
        """What the checklist needs to know from the window, as it is now."""
        st = self.state
        st.playlists, st.track_count = self.picker.names(), self.picker.track_count()
        st.apps = self._apps()
        st.direct = self._writes() and self._route() == "sortero"
        st.stick_ok, st.stick_text = self._stick_status()

    def refresh(self):
        st = self.state
        self._sync()
        if st.skip_main:
            self.route_var.set("skip")
        elif self.route_var.get() != "skip":       # "skip" is only a choice until it's made
            self.route_var.set(self._route())
        all_steps = checklist.steps(st)
        by_key = {s.key: s for s in all_steps}
        if self.open_key is None or by_key[self.open_key].status == WAITING:
            self.open_key = checklist.current(all_steps)
        if st.main:
            main_action = self.check_main
        elif st.direct:
            main_action = self.write_main
        else:
            main_action = self.check_main if st.xml_path or st.earlier else self.make_xml
        stick_button, stick_command = self._stick_button()
        actions = {"tracks": self.make_copies if st.items else self.check_tracks,
                   "main": main_action,
                   "backup": self.write_backup}
        for i, s in enumerate(all_steps, 1):
            card, is_open = self.cards[s.key], s.key == self.open_key
            text = s.text if s.status != WAITING else ""
            button, command, enabled = s.button, actions.get(s.key), True
            if s.key == "stick":
                button, command = stick_button, stick_command
            if s.key == "set":
                button, command = "Next: check the tracks", self.start_tracks
                enabled = bool(self.picker.chosen)
            if s.key == "ready":
                text = "" if is_open else text.split("\n")[0]
            chk = st.main if s.key == "main" else st.backup_check if s.key == "backup" else None
            if is_open and chk and s.key in self.reports and not chk.ready:
                text = chk.verdict
            if s.key == "set" and s.status == DONE:
                # the list on the page names them; the line just counts them
                text = (f"{ui.plural(len(st.playlists), 'playlist')} · "
                        f"{ui.plural(st.track_count, 'track')}")
            if s.key == "set" and (st.items is not None or st.earlier):
                button, command = "Done", self._advance
            if s.key == "ready" and s.status == DONE:
                mounts = self._ready_mounts()
                if mounts:
                    button = "Eject both sticks" if len(mounts) > 1 else "Eject the stick"
                    command = self.eject_sticks
            if (s.key == "main" and s.status == NEXT and not st.main
                    and self.route_var.get() == "skip"):
                text = "The folders stick in step 6 will be the only one."
                button, command = "Use only the folders stick", self.skip_main
            card.update(s.title, text,
                        tone=TONES[s.status],
                        text_tone="warn" if text.startswith("Not ready yet") else "muted",
                        button=button, command=command, open=is_open, enabled=enabled)
        self.steps_view.row.draw({s.key: s.status for s in all_steps}, checklist.MARKS,
                                 self.open_key)
        self._draw_stick_step()
        self._draw_tracks()
        self._draw_stick("main")
        self._draw_stick("backup")
        self._draw_ready(by_key["ready"])
        self.steps_view.show(self.open_key)
        if self.notice_text:
            self.notice.configure(text=self.notice_text)
            self.notice.pack(fill="x", pady=(0, ui.GAP), before=self.steps_view)
        else:
            self.notice.pack_forget()
        n = checklist.KEYS.index(self.open_key) + 1
        if checklist.ready(st):
            self.header.set_summary("Ready to leave." if not st.earlier else
                                    f"Ready to leave. Checked {checklist.when(st.earlier)}.")
        else:
            self.header.set_summary(f"Step {n} of {len(checklist.KEYS)}: "
                                    f"{by_key[self.open_key].title}.")
        self._maybe_auto_check()

    def _show_open(self):
        """The open step's page is always in view: nothing to scroll to."""

    def _draw_tracks(self):
        st = self.state
        self.for_label.configure(text=f"For {profiles.where(self.profile)} · copies as "
                                      f"{self.target_var.get().split(' (')[0]}")
        try:
            lib = convert.library_dir(self.app.root_dir.get(), settings.get("gig_library"))
            self.lib_label.configure(text=f"Copies go to {short(lib)}")
        except convert.LibraryError:
            self.lib_label.configure(text="")
        rows = []
        for it in st.items or []:
            if it.status == convert.CONVERT:
                rows.append(("Needs a copy", it.rel, it.why[0] if it.why else ""))
            elif it.status == convert.FAILED:
                rows.append(("Can't use", it.rel, " ".join(it.why)))
        rows += [("Can't read", "", u) for u in getattr(self, "unreadable", [])]
        self.track_tv.delete(*self.track_tv.get_children())
        for r in rows:
            self.track_tv.insert("", "end", values=r)
        if rows:
            self.track_box.pack(fill="both", expand=True, pady=(6, 0))
        else:
            self.track_box.pack_forget()

    def _draw_stick_panel(self, which):
        from ..gig import formatting
        p, path = self.stick_panel[which], self.sticks.get(which)
        state = self.stick_states.get(which)
        there = bool(path and os.path.isdir(path))
        for part in (p["again"], p["plan"], p["acts"], p["format"], p.get("replace")):
            if part is not None:
                part.pack_forget()
        if not path:
            p["name"].configure(text="none chosen yet")
            p["choose"].configure(text="Choose…")
            p["what"].configure(text="Choose the stick, and Sortero says what's on it and "
                                     "what writing will do, before anything is written.")
            return
        name = os.path.basename(os.path.normpath(path)) or path
        p["name"].configure(text=name)
        p["choose"].configure(text="Change…")
        if not there:
            p["what"].configure(text=f"“{name}” isn't plugged in. Plug it in, then Look "
                                     "again.")
            p["again"].pack(side="left", padx=(ui.GAP, 0))
            return
        p["again"].pack(side="left", padx=(ui.GAP, 0))
        if not state:
            p["what"].configure(text="Looking at what's on it…")
            return
        p["what"].configure(text=" ".join(state.lines()))
        engine = profiles.reads_engine(self.profile)
        p["plan"].configure(text=state.main_plan(engine) if which == "main"
                            else state.backup_plan())
        p["plan"].pack(fill="x", pady=(4, 0))
        shown = []
        if state.needs_format and formatting.available():
            shown.append(p["format"])
        elif which == "main" and state.foreign(engine):
            shown.append(p["replace"])
        for b in shown:
            b.pack(side="left", padx=(0, ui.GAP))
        if shown:
            p["acts"].pack(fill="x", pady=(ui.GAP, 0))

    def _draw_stick(self, which):
        if which == "backup":
            self._draw_stick_panel(which)
        st, w = self.state, getattr(self, f"{which}_w")
        report = self.reports.get(which)
        skipped = which == "main" and st.skip_main
        order = []                          # the body's parts, top to bottom: (part, shown)
        if which == "main":
            have_xml = bool(st.xml_path)
            app_route = not st.direct and not skipped
            choosing_skip = skipped or self.route_var.get() == "skip"
            self.xml_label.configure(text="Saved the set for "
                                          f"{st.apps}." if have_xml and app_route else "")
            src = settings.get("gig_rekordbox_xml")
            src = src if src and os.path.isfile(src) else None
            self.cue_label.configure(
                text=checklist.cue_summary(st.xml_cues, st.xml_tracks)    # once checked
                or checklist.cue_sources(os.path.basename(src) if src else None,
                                         mixxx.find_db() is not None))
            stick = self.sticks.get("main")
            self.main_stick_line.configure(
                text=(f"The stick: “{self._stick_name(stick)}”, from step 1." if stick else
                      "The stick: plug it in at step 1."))
            self._fill_how()
            has_how = app_route and (have_xml or st.earlier)
            show_how = has_how and (self.how_open or not report)
            if has_how:
                self.how_toggle.configure(text="Hide the steps" if show_how else
                                          "Show the steps")
                self.how_toggle.pack(side="right")
                self.copy_link.pack(side="right", padx=(0, ui.SECTION))
            else:
                self.how_toggle.pack_forget()
                self.copy_link.pack_forget()
            for key, (text, why) in self._route_text().items():
                radio, label = self.route_text[key]
                radio.configure(text=text)
                label.configure(text=why)
            # Sortero writing it is only a choice when the players read its library
            for key, row in self.routes.items():
                row.pack_forget()
                if key != "sortero" or self._writes():
                    row.pack(fill="x", pady=(4, 0))
            order += [(self.route_box, not (st.main and st.main.ready)),
                      (self.main_stick_line, not choosing_skip),
                      (w["top"], bool(self.xml_label.cget("text") or has_how)
                       and not choosing_skip),
                      (self.again_row, st.direct and bool(st.main) and not choosing_skip),
                      (self.how, show_how and not choosing_skip),
                      (self.cue_row, not choosing_skip)]
        else:
            mount = self._main_mount()
            if mount:
                name = os.path.basename(os.path.normpath(mount)) or mount
                self.eject_label.configure(text=f"The main stick “{name}” is still plugged "
                                                "in. Only one USB port?")
            b = st.backup
            self.backup_label.configure(text=(
                f"Written to {st.backup_check.name if st.backup_check else 'the stick'}: "
                f"{ui.plural(len(b.written) + len(b.unchanged), 'track')}." if b else
                "Each playlist becomes a numbered folder (01 Warmup/01 Artist - "
                "Title.mp3), so a Pioneer or Denon player browsing folders, or a laptop "
                "running Serato or other DJ software, finds the next track fast."))
            order += [(self.stick_panel["backup"]["row"], True),
                      (w["top"], True), (self.eject_row, bool(mount))]
        f = w["findings"]
        if report and not skipped:
            extra = []
            if which == "backup" and st.backup and st.backup.skipped:
                extra.append((verify.WARN, f"{ui.plural(len(st.backup.skipped), 'track')} "
                              "weren't written", [f"{a}: {b}" for a, b in
                                                  st.backup.skipped[:verify.SHOWN]]))
            f.show_report(report, extra)

        # The step's own button does the job; these are tools around it: eject the
        # stick (this step's, when it's plugged in, or one you choose), format one,
        # and a faster check for a stick that's been checked once already.
        from ..gig import formatting
        mount = self._mount(which)
        w["eject"].configure(text=f"Eject “{os.path.basename(os.path.normpath(mount))}”"
                             if mount else "Eject a stick…")
        show_format = bool(formatting.available()) and not skipped
        show_quick = bool(st.main if which == "main" else st.backup_check) and not skipped
        for button, shown, side in ((w["eject"], not skipped, "left"),
                                    (w["format"], show_format, "left"),
                                    (w["quick"], show_quick, "right")):
            button.pack_forget()
            if shown:
                button.pack(side=side, padx=(0, ui.GAP) if side == "left" else 0)
        order += [(f, bool(report) and not skipped),
                  (w["tools"], not skipped)]

        # Packed afresh in this order, so a part that comes back lands in its place
        # and the first one showing has no gap above it.
        for part, _ in order:
            part.pack_forget()
        if not any(shown for _, shown in order):
            # An emptied frame keeps its last size in Tk unless told otherwise
            w["top"].master.configure(height=1)
        first = True
        for part, shown in order:
            if not shown:
                continue
            gap = 0 if first else ui.SECTION
            first = False
            if part is w["tools"]:
                part.pack(side="bottom", fill="x", pady=(gap, 0))
            elif part is f:
                part.pack(fill="both", expand=True, pady=(gap, 0))
            elif which == "main" and part is self.how:
                part.pack(fill="both", expand=not report, pady=(gap, 0))
            else:
                part.pack(fill="x", pady=(gap, 0))

    def _fill_how(self):
        path = self._xml_path()
        t = self.how_txt
        t.configure(state="normal")
        t.delete("1.0", "end")
        if path:
            sections = []
            if profiles.reads_rekordbox(self.profile):
                sections.append(("rekordbox (Pioneer players)", rbxml.how_to(path)))
            if profiles.reads_engine(self.profile):
                sections.append(("Engine DJ (Denon players)", rbxml.engine_how_to(path)))
            for i, (head, lines) in enumerate(sections):
                if len(sections) > 1:
                    t.insert("end", ("\n" if i else "") + head + "\n", "head")
                t.insert("end", "\n".join(lines) + "\n")
        t.configure(state="disabled")

    def _copy_xml(self):
        self.clipboard_clear()
        self.clipboard_append(self._xml_path())
        self.copy_link.configure(text="Copied")
        self.after(2000, lambda: self.copy_link.configure(text="Copy the file's location"))

    def _toggle_how(self):
        self.how_open = not self.how_toggle.cget("text").startswith("Hide")
        self.refresh()

    def _draw_ready(self, step):
        lines = step.text.split("\n")
        self.ready_lines.configure(text="\n".join(lines[1:]))
        notes = [f"{MARK[verify.WARN]}  {c.title}: {c.summary}"
                 for role in ("main", "backup") if role in self.reports
                 for c in self.reports[role].checks if c.level == verify.WARN]
        if notes:
            self.ready_notes.configure(text="Worth a look:\n" + "\n".join(notes))
            self.ready_notes.pack(fill="x", pady=(ui.GAP, 0), after=self.ready_lines)
        else:
            self.ready_notes.pack_forget()
        b = self.state.backup_check
        shown = [(self.backup_open, not (b and b.ready)),
                 (self.ready_check, not self.state.skip_main), (self.ready_clear, True)]
        for button, _ in shown:
            button.pack_forget()
        for i, button in enumerate(button for button, show in shown if show):
            button.pack(side="left", padx=(ui.GAP if i else 0, 0))

    def _main_mount(self):
        """Where the main stick is mounted right now, or None."""
        return self._mount("main")

    def _mount(self, role):
        """Where the main or backup stick is mounted right now, or None."""
        report = self.reports.get(role)
        chk = self.state.main if role == "main" else self.state.backup_check
        path = report.stick if report else (os.path.join("/Volumes", chk.name)
                                            if paths.IS_MAC and chk else None)
        if not (path and os.path.ismount(path)):
            path = self.sticks.get(role)            # chosen, not checked yet
        return path if path and os.path.ismount(path) else None

    def _ready_mounts(self):
        """The checked sticks still plugged in, to eject before leaving."""
        mounts = [self._mount(role) for role in ("main", "backup")]
        return list(dict.fromkeys(m for m in mounts if m))

    def eject_sticks(self):
        ejected, failed = [], []
        for mount in self._ready_mounts():
            name = os.path.basename(os.path.normpath(mount)) or mount
            why = disks.eject(mount)
            if why:
                failed.append(f"Couldn't eject “{name}”: {why}")
            else:
                ejected.append(f"“{name}”")
        if failed:
            messagebox.showwarning(APP, "\n\n".join(failed))
        if ejected:
            self.app.set_status(f"Ejected {' and '.join(ejected)}. You can unplug "
                                f"{'it' if len(ejected) == 1 else 'them'} now.")
        self.refresh()

    def eject_stick(self, which):
        """Eject this step's stick if it's plugged in, otherwise one the user chooses."""
        if self.app.task.running:
            messagebox.showinfo(APP, "Sortero is still working. Wait for it to finish "
                                     "before you eject a stick.")
            return
        mount = self._mount(which)
        if not mount:
            start = "/Volumes" if paths.IS_MAC and os.path.isdir("/Volumes") else None
            chosen = filedialog.askdirectory(title="Choose the stick to eject",
                                             initialdir=start, mustexist=True)
            if not chosen:
                return
            mount = disks.mount_point(chosen)
        name = os.path.basename(os.path.normpath(mount)) or mount
        root = self.app.root_dir.get()
        keep = [root, paths.data_dir()]
        if root:
            try:
                keep.append(convert.library_dir(root, settings.get("gig_library")))
            except convert.LibraryError:
                pass
        why = disks.ejectable(mount, keep)
        if why:
            messagebox.showwarning(APP, f"Sortero won't eject “{name}”: {why}.")
            return
        why = disks.eject(mount)
        if why:
            messagebox.showwarning(APP, f"Couldn't eject “{name}”: {why}")
        else:
            self.app.set_status(f"Ejected “{name}”. You can unplug it now.")
        self.refresh()

    def eject_main(self):
        mount = self._main_mount()
        if not mount:
            self.refresh()
            return
        name = os.path.basename(os.path.normpath(mount)) or mount
        why = disks.eject(mount)
        if why:
            messagebox.showwarning(APP, f"Couldn't eject “{name}”: {why}")
        else:
            self.app.set_status(f"Ejected “{name}”. Unplug it and plug in the backup stick.")
        self.refresh()

    def _maybe_auto_check(self):
        """Opening the tracks step checks them straight away; nothing to decide there."""
        st = self.state
        sig = self._signature()
        if (self.open_key == "tracks" and st.items is None and not st.earlier
                and self.picker.chosen and not self.app.task.running
                and self.auto_checked != sig):
            self.auto_checked = sig
            self.after_idle(self.check_tracks)

    def _need_ffmpeg(self, e):
        messagebox.showwarning(APP, str(e))

    def _advance(self, keep_notice=False):
        """After an action: open whatever's next."""
        self.open_key = None
        if not keep_notice:
            self.notice_text = ""
        self.refresh()

    # ------------------------------------------------------------- actions
    def start_tracks(self):
        if not self.picker.chosen:
            return
        self.picker.forget_undo()
        self.state.earlier = None       # asked to check again, so check
        self.auto_checked = None
        self.open_key = "tracks"
        self.refresh()

    def check_tracks(self, then=None):
        """Check tonight's tracks; `then` runs once they're checked (write_main uses it)."""
        root = self.app.require_root()
        if not root:
            return
        if not self.picker.chosen:
            if then:
                messagebox.showinfo(APP, "Choose tonight's playlists in step 2 first.")
                self.open("set")
            return
        try:
            lib = convert.library_dir(root, settings.get("gig_library"))
            ffmpeg.require("ffprobe")
        except (convert.LibraryError, ffmpeg.Missing) as e:
            messagebox.showwarning(APP, str(e))
            return
        chosen = self.picker.chosen_sources()
        profile, target = self.profile, self.target
        survey = self._cue_survey()
        from ..gig import sources

        def work(progress, log):
            unreadable = []
            # Read once here, and every later step uses the same snapshot, so the
            # copies, the XML and the stick all match what was checked.
            sets = sources.resolve(chosen, root, log=unreadable.append)
            items = convert.plan(root, convert.playlist_paths(sets), lib, profile, target,
                                 progress)
            return sets, items, unreadable, survey(items, log)

        def done(res):
            st = self.state
            sets, items, self.unreadable, (st.xml_cues, st.xml_tracks) = res
            st.items, st.copied, st.sets, st.earlier = items, False, sets, None
            self._advance(keep_notice=True)     # this check ran by itself; say why
            if then:
                then()

        self.app.task.run(work, done, "Checking tracks")

    def make_copies(self, then=None):
        items = self.state.items
        if not items:
            return
        profile = self.profile
        try:
            ffmpeg.require("ffmpeg")
            if any(it.target == convert.MP3 for it in items
                   if it.status == convert.CONVERT) and not ffmpeg.has_lame():
                raise ffmpeg.Missing("This ffmpeg can't write MP3 (it was built without "
                                     "LAME). Choose AIFF copies, or install a full ffmpeg.")
        except ffmpeg.Missing as e:
            self._need_ffmpeg(e)
            return

        def work(progress, log):
            return convert.run(items, profile, progress=progress, log=log)

        def done(result):
            self.state.copied = True
            self._advance()
            if then and not convert.counts(items)[convert.CONVERT]:
                then()

        self.app.task.run(work, done, "Making gig-safe copies")

    # ----------------------------------------------------------- main stick
    def _xml_path(self):
        try:
            lib = convert.library_dir(self.app.root_dir.get(), settings.get("gig_library"))
        except convert.LibraryError:
            return ""
        return os.path.join(lib, rbxml.FILE_NAME)

    def make_xml(self):
        root = self.app.require_root()
        st = self.state
        if not root:
            return
        if st.items is None:                    # after a restart: check them first
            self.check_tracks(then=self.make_xml)
            return
        if not st.items:
            messagebox.showinfo(APP, "Tonight's playlists have no tracks Sortero can use. "
                                     "Check them in step 2.")
            return
        if convert.counts(st.items)[convert.CONVERT]:
            # A track waiting for its copy has nothing to play yet, and would be
            # left out of the file, so the copies come first, as for the stick.
            self.make_copies(then=self.make_xml)
            return
        work = self._xml_work(self._xml_path(), st.items, list(st.sets or []))

        def done(res):
            st.xml_path, st.xml_cues, st.xml_tracks = res
            self.how_open = True
            self.open_key = "main"
            self.notice_text = ""
            self.refresh()

        self.app.task.run(work, done, f"Saving the set for {st.apps}")

    @staticmethod
    def _cue_places():
        """(the chosen rekordbox XML if it's still there, Mixxx's library if found)."""
        source_xml = settings.get("gig_rekordbox_xml") or None
        if source_xml and not os.path.isfile(source_xml):
            source_xml = None
        return source_xml, mixxx.find_db()

    def _cue_survey(self):
        """A function for a task: (cues.survey counts, tracks) for these items."""
        source_xml, db = self._cue_places()

        def survey(items, log):
            originals = [it.src for it in items if it.status != convert.FAILED]
            finder = cues.Finder(source_xml, db, log=log)
            return cues.survey(originals, finder), len({cues.key(p) for p in originals})
        return survey

    def _recount_cues(self):
        items = self.state.items
        if not items:
            return
        survey = self._cue_survey()

        def done(res):
            self.state.xml_cues, self.state.xml_tracks = res
            self.refresh()
        self.app.task.run(lambda progress, log: survey(items, log), done,
                          "Looking for cue points")

    def _xml_work(self, path, items, sets):
        """A task that writes the playlists file: (path, cue sources, tracks in it)."""
        source_xml, db = self._cue_places()

        def work(progress, log):
            progress(0, 0, "getting the set ready")
            finder = cues.Finder(source_xml, db, log=log)
            tree, counts = rbxml.build(items, sets, rbxml.gig_name(), finder,
                                       progress=progress)
            progress(0, 0, "saving the playlists file")
            os.makedirs(os.path.dirname(path), exist_ok=True)
            total = int(tree.getroot().find("COLLECTION").get("Entries"))
            return rbxml.write(path, tree), counts, total
        return work

    def cue_options(self):
        from . import gig_cues

        def changed(recount):
            if self.state.xml_path:
                self.state.xml_path = ""        # made again with these cues
            self.refresh()
            if recount:
                self._recount_cues()
        gig_cues.open_for(self.app, changed)

    def _choose_stick(self, which):
        """The stick chosen for this step, if it's still plugged in, else ask. The
        main stick is step 1's: without it, step 1 opens to find it."""
        path = self.sticks.get(which)
        if path and os.path.isdir(path):
            return path
        if which == "main":
            self.open_key = "stick"
            self.refresh()
            return None
        if which == "backup" and self.state.skip_main:
            path = self.sticks.get("main")      # tonight's only stick is step 1's
            if path and os.path.isdir(path):
                self.sticks["backup"] = path
                return path
        return self._ask_stick(which)

    def _ask_stick(self, which):
        start = "/Volumes" if paths.IS_MAC and os.path.isdir("/Volumes") else None
        path = filedialog.askdirectory(title=f"Choose the {which} stick", initialdir=start,
                                       mustexist=True)
        if path:
            path = disks.mount_point(path)      # any folder on it means the stick
            self.sticks[which] = path
            self.stick_states.pop(which, None)
            self.stick_errors.pop(which, None)
            if which == "main":
                settings.set("gig_last_stick", self._stick_name(path))
        return path

    def pick_stick(self, which):
        if self._ask_stick(which):
            self.look_at_stick(which)

    def look_at_stick(self, which):
        """Read what's on the stick (a second or so: every file, both libraries)."""
        path = self.sticks.get(which)
        if not path or not os.path.isdir(path):
            self.refresh()
            return
        self.stick_states.pop(which, None)
        self.stick_errors.pop(which, None)
        self.refresh()
        profile, box = self.profile, {}

        # Its own thread, not the app's task: a quiet read that shouldn't wait for,
        # or get in the way of, a scan or a write
        def work():
            try:
                os.listdir(path)            # macOS asks for access here, the first time
                box["state"] = stickstate.read(path, profile)
            except PermissionError:
                box["error"] = ("Sortero isn't allowed to read it. In System Settings → "
                                "Privacy & Security → Files and Folders, turn on "
                                "Removable Volumes for Sortero, then Look again."
                                if paths.IS_MAC else
                                "Sortero isn't allowed to read it. Check the stick's "
                                "permissions, then Look again.")
            except Exception as e:          # pulled out part way, say
                box["error"] = f"Sortero couldn't read it ({e}). Look again."

        def poll():
            if t.is_alive():
                self.after(100, poll)
                return
            if self.sticks.get(which) == path:
                if "state" in box:
                    self.stick_states[which] = box["state"]
                elif os.path.isdir(path):
                    self.stick_errors[which] = box.get("error", "")
            self.refresh()

        t = threading.Thread(target=work, daemon=True)
        t.start()
        self.after(100, poll)

    def _stick_state_now(self, which, stick):
        """What's on the stick, read now unless it was just looked at."""
        state = self.stick_states.get(which)
        if not state or state.stick != stick:
            state = stickstate.read(stick, self.profile)
            self.stick_states[which] = state
        return state

    def _stick_usable(self, stick):
        """Before writing: a stick the players can't read at all is worth formatting
        now, not finding out after the copy. Anything less is left to the check."""
        chk = verify.check_stick(self.profile, disks.volume(stick))
        if chk.level != verify.FAIL:
            return True
        name = os.path.basename(os.path.normpath(stick)) or stick
        self._offer_format(f"The players can't read “{name}” as it is ({chk.summary}).\n\n"
                           + "\n".join(chk.details))
        return False

    def _offer_format(self, why):
        from ..gig import formatting
        from .format_stick import INSTRUCTIONS_ELSEWHERE
        if not formatting.available():
            messagebox.showwarning(APP, why + "\n\n" + INSTRUCTIONS_ELSEWHERE)
        elif messagebox.askyesno(APP, why + "\n\nFormat it as FAT32 now? Everything on "
                                      "it is erased. Then choose it again.",
                                 icon="warning", default="no"):
            self.format_stick()

    def check_main(self, decode=True):
        stick = self._choose_stick("main")
        if stick:
            sets = self.state.sets
            self._verify(stick, verify.MAIN, decode,
                         rbxml.playlist_names(sets) if sets else None)

    def write_main(self):
        """Write the main stick: copy the set and write its libraries (usbexport), then check it.

        The libraries are written from the playlists file, so it's made first if it
        isn't there yet."""
        st = self.state
        if not self.app.require_root():
            return
        if st.items is None:
            # After a restart only a summary of the last gig is kept, so check the
            # tracks again first, then carry on from here.
            self.check_tracks(then=self.write_main)
            return
        if not st.items:
            messagebox.showinfo(APP, "Tonight's playlists have no tracks Sortero can use. "
                                     "Check them in step 2.")
            return
        if convert.counts(st.items)[convert.CONVERT]:
            # After a restart the copies are usually made already: this finds and
            # reuses them in a moment (convert.run's cache), then carries on.
            self.make_copies(then=self.write_main)
            return
        sets = st.sets
        # Made again every time from the tracks as they are now: one made earlier
        # may predate copies made since, and leaves those tracks off the stick.
        path = self._xml_path() or st.xml_path
        make_xml = self._xml_work(path, st.items, sets or [])
        if not self._short_ok(sets or []):
            return
        stick = self._choose_stick("main")
        if not stick or not self._stick_usable(stick):
            return
        engine = profiles.reads_engine(self.profile)
        state = self._stick_state_now("main", stick)
        theirs = state.foreign(engine)
        if theirs:
            what = " and ".join(f"a {lib.app} library" for lib in theirs)
            if not messagebox.askyesno(
                    APP, f"“{state.name}” has {what} Sortero didn't write.\n\n"
                         + "\n".join(line for line in state.lines()
                                     if "didn't write" in line)
                         + f"\n\nReplace it with tonight's set? Doing so "
                           f"{stickstate.replace_summary(theirs)[5:]}\n\n"
                         f"To keep it, use another stick, or export from {theirs[0].app} "
                         "yourself (How do you want to make it?), which adds tonight's "
                         "playlists to it.", icon="warning", default="no"):
                return
        elif usbexport.foreign(stick, engine):
            # Something Sortero couldn't make sense of: leave it be
            self._offer_format(f"Sortero won't write to this stick: "
                               f"{usbexport.foreign(stick, engine)}.")
            return
        libraries = self._libraries()
        untried = ("This is new: the rekordbox libraries haven't been confirmed working on "
                   "a player yet, and the Engine DJ library hasn't been tried on a real "
                   "Denon player at all, so bring a second stick you trust." if engine else
                   "This is new: it hasn't been confirmed working on a player yet, so "
                   "bring a second stick you trust.")
        if not messagebox.askokcancel(
                APP, f"Sortero will copy tonight's tracks to the stick and write {libraries}, "
                     "with your playlists, beat grids, cue points, waveforms and artwork. "
                     "Then it checks the stick.\n\n"
                     + ("" if theirs else state.main_plan(engine) + "\n\n") + untried):
            return

        def work(progress, log):
            made = make_xml(progress, log) if make_xml else None
            try:
                if theirs:
                    progress(0, 0, "removing the old library")
                    stickstate.replace(state, engine, log=log)
                return made, usbexport.write(stick, path, progress=progress, log=log,
                                             engine=engine), None
            except (usbexport.StickError, OSError) as e:
                return made, None, str(e)

        def done(res):
            made, result, error = res
            if made:
                st.xml_path, st.xml_cues, st.xml_tracks = made
            if error:
                messagebox.showerror(APP, error)
                self.refresh()
                return
            # One message, not one after another, and it says the check is next:
            # a warning on its own read as if the job had finished
            notes = written_notes(result)
            if notes:
                messagebox.showinfo(
                    APP, "The stick is written. Worth knowing before you play it:\n\n"
                         + "\n\n".join(notes)
                         + "\n\nClick OK and Sortero checks the stick. It plays every track, "
                           "so that takes a few minutes.")
            self._verify(stick, verify.MAIN, True,
                         rbxml.playlist_names(sets) if sets else None)

        self.app.task.run(work, done, "Writing the main stick")

    def skip_main(self):
        """No main stick tonight: the folders stick becomes the one to make."""
        st = self.state
        st.skip_main, st.main = True, None
        self.reports.pop("main", None)
        self._remember()
        self._advance()

    def _short_ok(self, sets):
        """Say which playlists would reach the stick missing tracks, before any
        are written. An empty playlist on a player looks like a broken stick."""
        lacking = rbxml.short(self.state.items, sets)
        if not lacking:
            return True
        lines = [f"    {name}: " + ("none of its " if not have else f"{have} of ")
                 + ui.plural(total, "track") for name, have, total in lacking[:12]]
        if len(lacking) > 12:
            lines.append(f"    …and {len(lacking) - 12} more")
        empty = sum(1 for _, have, _ in lacking if not have)
        head = (f"{ui.plural(len(lacking), 'playlist')} of {len(sets)} would go on the stick "
                "missing tracks" + (f", {empty} of them empty" if empty else "") + ":")
        return messagebox.askyesno(
            APP, head + "\n\n" + "\n".join(lines) + "\n\nSortero can't use those tracks. "
                 "Step 3 says why for each: usually the playlist points at a file that "
                 "isn't there any more, as an old playlist from another computer or "
                 "drive does.\n\nWrite the stick anyway, without them?",
            icon="warning", default="no")

    def check_backup(self, decode=True):
        stick = self._choose_stick("backup")
        if stick:
            self._verify(stick, verify.BACKUP, decode)

    def _verify(self, stick, role, decode=True, playlists=None):
        try:
            ffmpeg.require("ffprobe")
            ffmpeg.require("ffmpeg")
        except ffmpeg.Missing as e:
            self._need_ffmpeg(e)
            return
        profile = self.profile
        originals = [it.playable for it in self.state.items or [] if it.playable]

        def work(progress, log):
            return verify.verify(stick, profile, decode=decode, sources=originals or None,
                                 progress=progress, role=role, playlists=playlists)

        def done(report):
            name = os.path.basename(os.path.normpath(stick)) or stick
            if role == verify.MAIN:
                what = " and ".join(report.libraries)
                summary = (f"{what} {'library' if len(report.libraries) == 1 else 'libraries'}, "
                           if what else "") + ui.plural(report.audio, "track")
            else:
                summary = ui.plural(report.audio, "track") + " in folders"
            chk = checklist.StickCheck(name, time.time(), report.ready, report.calm_verdict,
                                       summary, report.first_problem)
            self.reports[role] = report
            self.how_open = False           # the findings need the room now
            if role == verify.MAIN:
                self.state.main = chk
            else:
                self.state.backup_check = chk
            self._remember()
            # A stick that passed goes on to what's next, where Ready to leave
            # repeats anything worth a look; one that didn't stays to be fixed
            if report.ready:
                self._advance()
            else:
                self.open_key = role
                self.notice_text = ""
                self.refresh()
            self._show_open()               # the findings, even in a small window
            # What's on it changed if it was just written: look again, quietly
            self.sticks[role] = stick
            self.after_idle(lambda: self.look_at_stick(role))

        self.app.task.run(work, done, f"Checking the {role} stick")

    # ---------------------------------------------------------- backup stick
    def write_backup(self):
        root = self.app.require_root()
        items = self.state.items
        if not root or not items:
            if self.state.earlier:
                messagebox.showinfo(APP, "Check the tracks again first (step 3): the "
                                         "backup is written from the checked tracks.")
            return
        sets, missing = backup.sets_from(items, self.state.sets or [])
        stick = self._choose_stick("backup")
        if not stick or not self._stick_usable(stick):
            return
        try:
            p = backup.plan(stick, sets)
        except backup.BackupError as e:
            messagebox.showwarning(APP, str(e))
            return
        name = os.path.basename(os.path.normpath(stick)) or stick
        free = backup.free_space(stick)
        if p.bytes > free:
            messagebox.showwarning(APP, f"{name} needs {human_size(p.bytes)} free and has "
                                        f"{human_size(free)}. Free some space, or use a "
                                        "bigger stick.")
            return
        lines = [f"Write {ui.plural(len(sets), 'playlist')} to {name} as folders?", ""]
        lines += [f"    {folder}" for folder in p.folders]
        lines.append("")
        if p.copy:
            lines.append(f"{ui.plural(len(p.copy), 'track')} to copy, "
                         f"{human_size(p.bytes)}.")
        if p.keep:
            lines.append(f"{len(p.keep):,} already there from last time.")
        if p.remove:
            lines.append(f"{len(p.remove):,} left from an earlier backup will be removed.")
        if p.blocked or missing:
            lines.append(f"{len(p.blocked) + len(missing):,} can't go on; the step will "
                         "say why.")
        lines.append("\nFiles Sortero didn't put on the stick are never touched. "
                     "Afterwards the stick is checked.")
        if not messagebox.askyesno(APP, "\n".join(lines)):
            return

        def work(progress, log):
            return backup.run(p, progress=progress, log=log)

        def done(res):
            res.skipped += [(f"{pl}: {os.path.basename(src)}", "it has no playable copy")
                            for pl, src in missing]
            self.state.backup = res
            self._verify(stick, verify.BACKUP, decode=True)

        self.app.task.run(work, done, "Writing the backup stick")

    # ---------------------------------------------------------------- tools
    def format_stick(self):
        from . import format_stick
        root = self.app.require_root()
        if not root:
            return
        keep = [root, paths.data_dir()]
        try:
            keep.append(convert.library_dir(root, settings.get("gig_library")))
        except convert.LibraryError:
            pass

        def done(label, output):
            # It comes back under its new name: step 1 takes it up when it does
            self.sticks.pop("main", None)
            self.stick_states.pop("main", None)
            settings.set("gig_last_stick", label)
            self._mounts_seen = None
            self.notice_text = (f"Formatted as FAT32 on one MBR partition, named {label}. "
                                "Sortero picks it up again as soon as it's back.")
            self.open_key = "stick"
            self.refresh()

        format_stick.open_for(self.app, keep, done)

    def choose_library(self):
        root = self.app.require_root()
        if not root:
            return
        d = filedialog.askdirectory(title="Choose where gig-safe copies go")
        if not d:
            return
        try:
            convert.library_dir(root, d)
        except convert.LibraryError as e:
            messagebox.showwarning(APP, str(e))
            return
        settings.set("gig_library", d)
        self.picker.forget_undo()
        self.set_changed("You moved the copies folder")

    def show_library(self):
        root = self.app.require_root()
        if not root:
            return
        lib = convert.library_dir(root, settings.get("gig_library"))
        if os.path.isdir(lib):
            paths.reveal(lib)
        else:
            messagebox.showinfo(APP, f"No copies yet. They'll go in:\n\n{lib}")
