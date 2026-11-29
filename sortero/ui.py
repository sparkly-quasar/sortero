"""The shared look for every Sortero window.

Colours come from a light and a dark palette. On macOS the app watches the
system appearance and repaints when it changes; on Windows and Linux Tk doesn't
follow the system theme, so the light palette is used. Backgrounds on macOS use
the system's own dynamic colours so hand-drawn areas match native ttk widgets.

Widgets that set a colour directly register it with paint(), so a switch
between light and dark reaches them too. ttk widgets use the named styles set up
here (Muted.TLabel and friends) and repaint for free.

The module attributes (TITLE, MUTED...) hold safe fallbacks until setup() runs,
so a dialog built without the main window still draws.
"""
import colorsys, re, sys
import tkinter as tk
from tkinter import ttk, font as tkfont

IS_MAC = sys.platform == "darwin"
IS_WIN = sys.platform.startswith("win")

# fonts - replaced by named fonts in setup()
TITLE = ("Helvetica", 18, "bold")
HEADING = ("Helvetica", 13, "bold")
BODY = ("Helvetica", 12)
SMALL = ("Helvetica", 11)
STRONG = ("Helvetica", 12, "bold")   # a heading inside a card
MONO = ("Menlo", 11)
COUNT = ("Helvetica", 11)   # a count beside a name: a readout in Booth

# spacing
GAP = 8           # between related controls
SECTION = 16      # between sections
PAD = 24          # screen edge

PALETTES = {
    "light": {
        "text": "#1d1d1f", "muted": "#6e6e73", "faint": "#8e8e93",
        "warn": "#9a5b00", "good": "#1e7a46", "bad": "#b3261e", "link": "#0a62c9",
        "banner": "#9a5b00", "on_banner": "#ffffff",
        "window": "#f5f5f7", "sidebar": "#e8e8ec", "card": "#ffffff",
        "border": "#d6d6db", "select": "#cddcf2", "on_select": "#1d1d1f",
        "tab": "#0a62c9",
    },
    "dark": {
        "text": "#f2f2f7", "muted": "#a1a1a6", "faint": "#7c7c80",
        "warn": "#f0a53a", "good": "#5fcf8e", "bad": "#ff7b72", "link": "#5aa9ff",
        "banner": "#8a5a00", "on_banner": "#ffffff",
        "window": "#1e1e1e", "sidebar": "#262626", "card": "#2c2c2e",
        "border": "#3d3d40", "select": "#3f638b", "on_select": "#ffffff",
        "tab": "#5aa9ff",
    },
    # Booth: the faceplate of a club mixer. A graphite panel with a darker
    # recess down the side, and LEDs that mean what a mixer's do: green is
    # live (or done), amber is cued up next (or needs a look), red is clipping
    # (failed), and an unlit LED is just there. Links are the blue of Sync.
    "booth": {
        "text": "#ececee", "muted": "#a3a6ad", "faint": "#70737b",
        "warn": "#ffad42", "good": "#4bd88a", "bad": "#ff5c57", "link": "#5fb6ff",
        "banner": "#8a5a00", "on_banner": "#ffffff",
        "window": "#1d1e22", "sidebar": "#131417", "card": "#1d1e22",
        "border": "#33363d", "select": "#26292f", "on_select": "#ffffff",
        "control": "#2c2f36", "readout": "#ffa133",
        "live": "#4bd88a", "cue": "#ffa133", "led_off": "#3a3d45",
        "count": "#ffa133", "count_on": "#ffa133", "well": "#141518", "tab": "#4bd88a",
    },
}
# What a light or dark palette lacks, the booth one shows how it's meant. The
# LED roles only show in Booth; count and well are what those looks always had.
PALETTES["light"].update(control="#e8e8ec", readout="#b25e00", live="#1e7a46",
                         cue="#b25e00", led_off="#d6d6db", count="#6e6e73", count_on="#1d1d1f",
                         well="#ffffff")
PALETTES["dark"].update(control="#3a3a3c", readout="#ff9f43", live="#5fcf8e",
                        cue="#ff9f43", led_off="#3d3d40", count="#a1a1a6", count_on="#ffffff",
                        well="#2c2c2e")
# Booth's face for headings, counts and readouts: the DIN that mixers and
# players are labelled in. Bahnschrift is Windows' own DIN. Where none is
# installed the system font stays, so nothing looks broken.
DISPLAY_FAMILIES = {
    "darwin": ("DIN Alternate",),
    "win": ("Bahnschrift", "Bahnschrift SemiBold"),
    "linux": ("D-DIN", "DIN Alternate", "Bahnschrift", "Barlow Semi Condensed",
              "Barlow", "Roboto Condensed"),
}
# macOS dynamic colours: they follow the appearance by themselves
MAC_DYNAMIC = {
    "window": "systemWindowBackgroundColor",
    "sidebar": "systemWindowBackgroundColor1",
    # Cards share the window colour: native buttons paint the window colour
    # around themselves, so a lighter card leaves a box around every button.
    "card": "systemWindowBackgroundColor",
    "select": "systemSelectedTextBackgroundColor",
    "text": "systemTextColor",
}

_root = None
_mode = "light"
_booth = False         # the Booth look: see set_booth()
_native = None         # the ttk theme Tk started with, to go back to
_listeners = []        # called after the look changes
_painted = {}          # {widget path: (widget, {option: role})}
_fonts = []            # keep named fonts alive


def dark():
    return _mode in ("dark", "booth")


def booth():
    return _booth


def c(role):
    """The current colour for a role such as 'muted' or 'card'."""
    # The sidebar holds only plain labels, so Booth can give it (and its chosen
    # item) colours of its own without leaving a box around a native control.
    if IS_MAC and role in MAC_DYNAMIC and not (_booth and role in ("select", "sidebar")):
        return MAC_DYNAMIC[role]
    if not IS_MAC and role in ("window", "card") and _root is not None:
        bg = ttk.Style(_root).lookup(".", "background")
        if bg:
            return bg
    return PALETTES[_mode][role]


def _detect(root):
    if _booth:
        return "booth"
    if not IS_MAC:
        return "light"
    try:
        return "dark" if int(root.tk.call("tk::unsupported::MacWindowStyle",
                                          "isdark", ".")) else "light"
    except (tk.TclError, ValueError):
        return "light"


def display_family(available, platform=sys.platform):
    """The DIN-like face Booth uses for headings and readouts, from the font
    families installed, or None to keep the system font."""
    have = {f.lower(): f for f in available}
    key = "darwin" if platform == "darwin" else ("win" if platform.startswith("win")
                                                  else "linux")
    for want in DISPLAY_FAMILIES[key]:
        if want.lower() in have:
            return have[want.lower()]
    return None


_font_specs = {}       # {named font: (system config, Booth config or None)}


def setup(root, booth=False):
    """Create fonts and styles. Call once, straight after creating the Tk root."""
    global _root, _mode, _native, TITLE, HEADING, BODY, SMALL, STRONG, MONO, COUNT
    _root = root
    _native = ttk.Style(root).theme_use()
    _mode = _detect(root)
    base = tkfont.nametofont("TkDefaultFont", root=root).actual()
    fam, size = base["family"], abs(int(base["size"])) or 12
    mono = "Menlo" if IS_MAC else ("Consolas" if IS_WIN else "DejaVu Sans Mono")
    din = display_family(tkfont.families(root))
    small = dict(family=fam, size=max(size - 1, 9))
    # (name, the system look, Booth's look). Booth sets DIN a point larger:
    # it's narrower than the system faces, so at the same size it reads small.
    for name, kw, bk in (
            ("SorteroTitle", dict(family=fam, size=size + 8, weight="bold"),
             dict(family=din, size=size + 10, weight="bold")),
            ("SorteroHeading", dict(family=fam, size=size + 3, weight="bold"),
             dict(family=din, size=size + 4, weight="bold")),
            ("SorteroBody", dict(family=fam, size=size), None),
            ("SorteroSmall", small, None),
            ("SorteroStrong", dict(family=fam, size=size, weight="bold"),
             dict(family=din, size=size + 1, weight="bold")),
            ("SorteroMono", dict(family=mono, size=size + 1), None),
            # a count beside a name, as in the sidebar: small text normally,
            # an amber readout in Booth
            ("SorteroCount", dict(small, weight="normal"),
             dict(family=din, size=size + 1, weight="bold"))):
        _font_specs[name] = (kw, bk if din else None)
        try:
            f = tkfont.Font(root=root, name=name, exists=True)
            f.configure(**kw)
        except tk.TclError:
            f = tkfont.Font(root=root, name=name, **kw)
        _fonts.append(f)
    TITLE, HEADING, BODY, SMALL, STRONG, MONO, COUNT = (
        "SorteroTitle", "SorteroHeading", "SorteroBody", "SorteroSmall",
        "SorteroStrong", "SorteroMono", "SorteroCount")
    _style()
    if booth:
        root.update_idletasks()     # macOS can't set an appearance before this
        set_booth(True)
    if IS_MAC:
        root.after(2000, _watch)


def set_booth(on):
    """Switch the Booth look on or off, straight away.

    On macOS the windows are made dark and the native controls stay; on
    Windows and Linux the native themes can't be recoloured, so Booth is a ttk
    theme of its own built on clam.
    """
    global _booth, _mode
    _booth = bool(on)
    if _root is None:
        return
    if IS_MAC:
        _mac_appearance(_root)
        if not getattr(_root, "_booth_bound", False):
            # dialogs made later follow too; the appearance is set per window
            _root.bind_class("Toplevel", "<Map>", lambda e: _mac_appearance(e.widget),
                             add="+")
            _root._booth_bound = True
    else:
        s = ttk.Style(_root)
        if _booth:
            if "booth" not in s.theme_names():
                _create_booth_theme(s)
            s.theme_use("booth")
        else:
            s.theme_use(_native)
        _menu_colours()
    _mode = _detect(_root)
    _set_fonts()
    _style()
    repaint()
    for fn in list(_listeners):
        try:
            fn()
        except tk.TclError:
            pass


def _set_fonts():
    """Booth's headings in DIN; back to the system font without it."""
    for name, (kw, bk) in _font_specs.items():
        try:
            tkfont.Font(root=_root, name=name, exists=True).configure(
                **(bk if _booth and bk else kw))
        except tk.TclError:
            pass


def _mac_appearance(win):
    try:
        if win.winfo_toplevel() is win:
            win.tk.call("::tk::unsupported::MacWindowStyle", "appearance", win,
                        "darkaqua" if _booth else "auto")
    except tk.TclError:
        pass                # an older Tk without appearances


def _create_booth_theme(s):
    p = PALETTES["booth"]
    s.theme_create("booth", parent="clam", settings={
        ".": {"configure": {
            "background": p["window"], "foreground": p["text"],
            "fieldbackground": p["card"], "bordercolor": p["border"],
            "darkcolor": p["window"], "lightcolor": p["border"],
            "troughcolor": p["sidebar"], "selectbackground": p["select"],
            "selectforeground": p["on_select"], "insertcolor": p["text"],
            "focuscolor": p["live"]},
            "map": {"foreground": [("disabled", p["faint"])],
                    "background": [("disabled", p["window"])]}},
        # Buttons are a mixer's rubber keys: flat and dark, lighter under the
        # finger. The screen's one primary button (default="active", which ttk
        # calls 'alternate') has its rim lit green, like a playing Play key.
        "TButton": {"configure": {"background": p["control"], "padding": (12, 4),
                                  "relief": "raised",   # clam draws the rim only then
                                  "lightcolor": p["control"], "darkcolor": p["control"],
                                  "bordercolor": p["border"]},
                    "map": {"background": [("pressed", p["select"]),
                                           ("active", p["border"])],
                            "lightcolor": [("pressed", p["select"]),
                                           ("active", p["border"])],
                            "darkcolor": [("pressed", p["select"]),
                                          ("active", p["border"])],
                            "bordercolor": [("disabled", p["border"]),
                                            ("alternate", p["live"])]}},
        "TMenubutton": {"configure": {"background": p["control"], "arrowcolor": p["text"]},
                        "map": {"background": [("active", p["border"])]}},
        "TCombobox": {"configure": {"arrowcolor": p["text"], "background": p["control"]},
                      "map": {"fieldbackground": [("readonly", p["card"])],
                              "foreground": [("readonly", p["text"])]}},
        "TCheckbutton": {"configure": {"indicatorbackground": p["well"],
                                       "indicatorforeground": p["live"]},
                         "map": {"background": [("active", p["window"])]}},
        "TRadiobutton": {"configure": {"indicatorbackground": p["well"],
                                       "indicatorforeground": p["live"]},
                         "map": {"background": [("active", p["window"])]}},
        "TEntry": {"configure": {"fieldbackground": p["well"]}},
        "TScrollbar": {"configure": {"background": p["control"], "arrowcolor": p["muted"],
                                     "troughcolor": p["window"]}},
        "TProgressbar": {"configure": {"background": p["live"]}},
        "Treeview": {"configure": {"background": p["well"], "fieldbackground": p["well"],
                                   "foreground": p["text"]},
                     "map": {"background": [("selected", p["select"])],
                             "foreground": [("selected", p["on_select"])]}},
        "Treeview.Heading": {"configure": {"background": p["sidebar"],
                                           "foreground": p["muted"], "relief": "flat"},
                             "map": {"background": [("active", p["control"])]}},
    })


def _menu_colours():
    """Menus and the list a combobox drops down are plain tk widgets: they take
    their colours from the option database when they're made."""
    _root.option_clear()        # nothing else in Sortero sets options
    if _booth:
        p = PALETTES["booth"]
        for opt, val in (("*Menu.background", p["card"]), ("*Menu.foreground", p["text"]),
                         ("*Menu.activeBackground", p["select"]),
                         ("*Menu.activeForeground", p["on_select"]),
                         ("*TCombobox*Listbox.background", p["well"]),
                         ("*TCombobox*Listbox.foreground", p["text"]),
                         ("*TCombobox*Listbox.selectBackground", p["select"])):
            _root.option_add(opt, val)


# ---------------------------------------------------------------- deck colours
def key_colour(camelot):
    """The colour for a Camelot key such as '6A' or '11B', or None.

    Each of the 12 numbers gets a hue a twelfth of the way round, so keys that
    mix well (next to each other on the wheel) have colours that sit together.
    B keys are a little lighter than A keys, as on most key wheels.
    """
    m = re.match(r"\s*(\d{1,2})\s*([ABab])\s*$", camelot or "")
    if not m or not 1 <= int(m.group(1)) <= 12:
        return None
    hue = ((int(m.group(1)) - 1) * 30 + 165) % 360 / 360
    light = 0.70 if m.group(2).upper() == "B" else 0.62
    if not dark():
        light -= 0.30
    r, g, b = colorsys.hls_to_rgb(hue, light, 0.75)
    return "#%02x%02x%02x" % (round(r * 255), round(g * 255), round(b * 255))


def blend(a, b, t):
    """Colour a mixed toward colour b by t (0 is a, 1 is b); both '#rrggbb'."""
    pa = [int(a[i:i + 2], 16) for i in (1, 3, 5)]
    pb = [int(b[i:i + 2], 16) for i in (1, 3, 5)]
    return "#%02x%02x%02x" % tuple(round(x + (y - x) * t) for x, y in zip(pa, pb))


def hex_of(widget, colour):
    """Any colour Tk knows, macOS's own named ones included, as '#rrggbb', so
    it can be blended."""
    r, g, b = widget.winfo_rgb(colour)
    return "#%02x%02x%02x" % (r >> 8, g >> 8, b >> 8)


METER = 10


def meter(value):
    """An energy rating from 1 to 10 as a row of lit and unlit segments."""
    try:
        n = max(0, min(METER, int(value)))
    except (TypeError, ValueError):
        return None
    return "■" * n + "□" * (METER - n)


def meter_colour(value):
    """Green, then yellow, then red at the top: the colours of a level meter."""
    try:
        n = int(value)
    except (TypeError, ValueError):
        return None
    if n >= 9:
        return c("bad")
    return "#f0c53a" if n >= 6 and dark() else (c("warn") if n >= 6 else c("good"))


_FIELD_OPTS = ("background", "foreground", "insertbackground", "highlightbackground",
               "highlightcolor", "selectbackground", "selectforeground")


def field(widget):
    """A plain tk Text or Listbox: in the Booth look it takes the booth's
    colours (left alone it's a black box with a white rim); otherwise it keeps
    the colours Tk gave it."""
    native = {}
    for opt in _FIELD_OPTS:
        try:
            native[opt] = widget.cget(opt)
        except tk.TclError:
            pass

    def apply():
        if not widget.winfo_exists():
            return
        if _booth:
            p = PALETTES["booth"]
            # recessed, like the screen set into a player's faceplate
            want = dict(background=p["well"], foreground=p["text"],
                        insertbackground=p["cue"], highlightbackground=p["border"],
                        highlightcolor=p["live"], selectbackground=p["select"],
                        selectforeground=p["on_select"])
        else:
            want = native
        for opt, val in want.items():
            if opt in native:
                widget.configure(**{opt: val})
    apply()
    on_change(apply)
    return widget


def tag_cell(tv, tag, item, column):
    """Give one cell of a table a tag. Tk 9 can; older Tk can't, so there the
    cell keeps the row's colours. Returns whether it worked."""
    try:
        tv.tk.call(tv, "tag", "cell", "add", tag, [(item, column)])
        return True
    except tk.TclError:
        return False


# ---------------------------------------------------------------- LEDs
LED = 3                 # an LED edge's width, in pixels
_edges = {}             # {frame path: (frame, led, role or None)}
# A card's tone, as the LED down its edge: the step to do next is cued up
# (amber); anything else quiet is just unlit.
_EDGE_ROLES = {None: "led_off", "text": "cue", "muted": "led_off", "faint": "led_off"}


def edge_role(tone):
    """The LED role for a card of this tone: see _EDGE_ROLES."""
    return _EDGE_ROLES.get(tone, tone)


def edge(frame, role):
    """The Booth look: an LED down the left edge of a frame, lit in a colour
    role, or none for role=None. Outside Booth there's never one. The frame's
    own padding keeps its contents clear of it."""
    led = getattr(frame, "_led", None)
    if led is None:
        led = frame._led = tk.Frame(frame, width=LED, bd=0, highlightthickness=0)
    _edges[str(frame)] = (frame, led, role)
    _show_edge(led, role)
    return frame


def _show_edge(led, role):
    if _booth and role:
        led.configure(background=c(role))
        # Tk measures place from inside a frame's padding, so step back out
        # of it to sit on the very edge; and raise it over the contents.
        frame = led.master
        try:
            px, py = int(frame.cget("padx")), int(frame.cget("pady"))
        except (tk.TclError, ValueError):
            px = py = 0
        led.place(x=-px, y=-py, width=LED, relheight=1, height=2 * py)
        led.lift()
    else:
        led.place_forget()


def segments(width, value, maximum, seg=7, gap=3):
    """How a level meter `width` pixels wide shows value out of maximum:
    (segments, of which lit). A part-lit segment counts as lit once it's half."""
    n = max(1, (width + gap) // (seg + gap))
    try:
        share = max(0.0, min(1.0, float(value) / float(maximum)))
    except (TypeError, ValueError, ZeroDivisionError):
        share = 0.0
    return n, int(n * share + 0.5)


class Progress(ttk.Frame):
    """The status bar's progress: the native bar, or in Booth a row of LED
    segments like a channel's level meter. Takes value=, maximum= and mode=
    through configure(), and start() and stop(), as a ttk.Progressbar does.
    While a job can't count (mode="indeterminate") Booth's meter shows a
    light running along the segments."""

    SEG, GAP = 7, 3

    def __init__(self, parent, length=260):
        super().__init__(parent)
        self._value, self._max = 0.0, 100.0
        self._mode, self._step, self._job = "determinate", 0, None
        self.bar = ttk.Progressbar(self, mode="determinate", length=length)
        self.meter = tk.Canvas(self, width=length, height=8, bd=0, highlightthickness=0)
        paint(self.meter, bg="window")
        self.meter.bind("<Configure>", lambda e: self._draw())
        self._look()
        on_change(self._look)

    def configure(self, cnf=None, **kw):
        moved = False
        if "mode" in kw:
            self._mode = str(kw.pop("mode"))
            self.bar.configure(mode=self._mode)
            moved = True
        for opt in ("value", "maximum"):
            if opt in kw:
                val = kw.pop(opt)
                setattr(self, "_value" if opt == "value" else "_max", float(val))
                self.bar.configure(**{opt: val})
                moved = True
        if moved:
            self._draw()
        if cnf or kw:
            return super().configure(cnf, **kw)

    config = configure

    def cget(self, key):
        if key in ("mode", "value", "maximum"):
            return self.bar.cget(key)
        return super().cget(key)

    def start(self, interval=50):
        self.bar.start(interval)
        self._stop_chase()
        self._chase(max(int(interval) * 6, 60))

    def stop(self):
        self.bar.stop()
        self._stop_chase()
        self._draw()

    def _stop_chase(self):
        if self._job is not None:
            self.after_cancel(self._job)
            self._job = None

    def _chase(self, every):
        self._step += 1
        self._draw()
        self._job = self.after(every, lambda: self._chase(every))

    def _look(self):
        if not self.winfo_exists():
            return
        show, hide = (self.meter, self.bar) if _booth else (self.bar, self.meter)
        hide.pack_forget()
        show.pack(fill="x", expand=True, pady=(4, 4) if _booth else 0)
        self._draw()

    def _draw(self):
        if not _booth:
            return
        m = self.meter
        m.delete("all")
        width = m.winfo_width() if m.winfo_width() > 1 else int(m.cget("width"))
        n, lit = segments(width, self._value, self._max, self.SEG, self.GAP)
        on, off = c("live"), c("led_off")
        if self._mode == "indeterminate":       # three lit, running along
            first = self._step % n
            shown = {(first + k) % n for k in range(3)}
        else:
            shown = set(range(lit))
        for i in range(n):
            x = i * (self.SEG + self.GAP)
            m.create_rectangle(x, 0, x + self.SEG, 8, width=0,
                               fill=on if i in shown else off)


def _style():
    s = ttk.Style(_root)
    s.configure("Title.TLabel", font=TITLE)
    s.configure("Heading.TLabel", font=HEADING)
    s.configure("Muted.TLabel", foreground=c("muted"))
    s.configure("Small.TLabel", foreground=c("muted"), font=SMALL)
    s.configure("Warn.TLabel", foreground=c("warn"))
    s.configure("Good.TLabel", foreground=c("good"))
    s.configure("Bad.TLabel", foreground=c("bad"))
    s.configure("Link.TLabel", foreground=c("link"))
    # A list to show, as a toggle: Library's lists. On macOS the native
    # Toolbutton already looks like a toggle; elsewhere it's flat until hovered,
    # so it gets a border, and the chosen one the selection colour.
    s.configure("Chip.Toolbutton", padding=(10, 3))
    if not IS_MAC:
        s.configure("Chip.Toolbutton", relief="solid", borderwidth=1)
        s.map("Chip.Toolbutton",
              background=[("selected", c("select")), ("active", c("border"))],
              foreground=[("selected", c("on_select"))],
              relief=[("selected", "solid"), ("active", "solid")])
        if _booth:
            s.configure("Chip.Toolbutton", background=c("control"))
    s.configure("Readout.TLabel", foreground=c("readout"), font=MONO)
    s.configure("Treeview", rowheight=int(tkfont.Font(font=BODY).metrics("linespace") * 1.45))


def _watch():
    global _mode
    if _root is None:
        return
    try:
        mode = _detect(_root)
        if mode != _mode:
            _mode = mode
            _style()
            repaint()
            for fn in list(_listeners):
                try:
                    fn()
                except tk.TclError:
                    pass
        _root.after(2000, _watch)
    except tk.TclError:
        pass                # window gone


def on_change(fn):
    """Call fn() whenever the look changes, for colours a widget keeps itself,
    such as what's drawn on a Canvas."""
    _listeners.append(fn)


def paint(widget, **roles):
    """Colour a plain tk widget by role, and keep it right across theme changes.

    paint(label, bg="card", fg="muted")
    """
    opts = {}
    for opt, role in roles.items():
        opts[{"bg": "background", "fg": "foreground"}.get(opt, opt)] = role
    key = str(widget)
    if key in _painted:
        _painted[key][1].update(opts)      # re-painting (say, a selected row) replaces
    else:
        _painted[key] = (widget, opts)
    _apply(widget, opts)
    return widget


def _apply(widget, opts):
    for opt, role in opts.items():
        try:
            widget.configure(**{opt: c(role)})
        except tk.TclError:
            pass


def repaint():
    for key, (w, opts) in list(_painted.items()):
        try:
            if w.winfo_exists():
                _apply(w, opts)
                continue
        except tk.TclError:
            pass
        del _painted[key]
    for key, (frame, led, role) in list(_edges.items()):
        try:
            if frame.winfo_exists():
                _show_edge(led, role)
                continue
        except tk.TclError:
            pass
        del _edges[key]


# ---------------------------------------------------------------- widgets
class WrapLabel(ttk.Label):
    """A label that re-wraps its text to whatever width it's given."""

    def __init__(self, parent, **kw):
        kw.setdefault("justify", "left")
        super().__init__(parent, **kw)
        self.bind("<Configure>", lambda e: self.configure(wraplength=max(e.width - 4, 200)))


class ScrollFrame(ttk.Frame):
    """A column of content that scrolls when it's taller than the window.

    Put widgets in .body. The scrollbar only shows while there's more than fits,
    and the wheel or trackpad scrolls it whenever the pointer is over it. To do
    and Tidy up use it: a big collection can have more cards than a small window
    has room for, and the ones that didn't fit used to be cut off with no sign
    they were there.

    stretch=True keeps the content at least as tall as the window, so a part
    packed to expand still takes the spare room when everything fits, and the
    page scrolls only when it doesn't (Gig prep).
    """

    def __init__(self, parent, stretch=False, **kw):
        super().__init__(parent, **kw)
        self.stretch = stretch
        self.canvas = tk.Canvas(self, highlightthickness=0, bd=0, yscrollincrement=20)
        paint(self.canvas, bg="window")
        self.bar = ttk.Scrollbar(self, orient="vertical", command=self.canvas.yview)
        self.canvas.configure(yscrollcommand=self._moved)
        self.canvas.pack(side="left", fill="both", expand=True)
        self.body = ttk.Frame(self.canvas)
        self._win = self.canvas.create_window(0, 0, window=self.body, anchor="nw")
        self.body.bind("<Configure>", lambda e: self._fit())
        self.canvas.bind("<Configure>", lambda e: (
            self.canvas.itemconfigure(self._win, width=e.width), self._fit()))
        for seq in ("<MouseWheel>", "<Button-4>", "<Button-5>"):
            self.bind_all(seq, self._wheel, add="+")

    def _fit(self):
        h = self.body.winfo_reqheight()
        if self.stretch:
            h = max(h, self.canvas.winfo_height())
            self.canvas.itemconfigure(self._win, height=h)
        self.canvas.configure(scrollregion=(0, 0, self.body.winfo_reqwidth(), h))

    def _moved(self, first, last):
        self.bar.set(first, last)
        needed = float(first) > 0 or float(last) < 1
        if needed and not self.bar.winfo_manager():
            self.bar.pack(side="right", fill="y", before=self.canvas)
        elif not needed and self.bar.winfo_manager():
            self.bar.pack_forget()

    def _wheel(self, e):
        try:
            over = self.winfo_containing(e.x_root, e.y_root)
        except (tk.TclError, KeyError):
            return
        if over is None or not str(over).startswith(str(self)):
            return
        if over.winfo_class() in ("Text", "Treeview", "Listbox"):
            return                                  # it scrolls itself
        if self.body.winfo_reqheight() <= self.canvas.winfo_height():
            return
        if e.num == 4:
            step = -1
        elif e.num == 5:
            step = 1
        elif IS_MAC:
            step = -e.delta                       # small steps, one per notch
        else:
            step = -int(e.delta / 120) or (-1 if e.delta > 0 else 1)
        self.canvas.yview_scroll(step, "units")

    def to_top(self):
        self.canvas.yview_moveto(0)

    def see(self, widget):
        """Scroll so `widget` (inside .body) shows, from its top if it's taller
        than the window. Leaves the scroll alone if it's already in view."""
        self.update_idletasks()
        total = max(self.body.winfo_height(), 1)
        top = widget.winfo_rooty() - self.body.winfo_rooty()
        bottom = top + widget.winfo_height()
        first, last = (float(x) * total for x in self.canvas.yview())
        if top >= first and bottom <= last:
            return
        view = last - first
        y = top if bottom - top > view or top < first else bottom - view
        self.canvas.yview_moveto(max(0, y) / total)


def link(parent, text, command, style="Link.TLabel"):
    """Text that acts as a button, for quiet secondary actions."""
    lab = ttk.Label(parent, text=text, style=style,
                    cursor="pointinghand" if IS_MAC else "hand2")
    lab.bind("<Button-1>", lambda e: command())
    return lab


class Header(ttk.Frame):
    """Screen title, a one-line summary, and an ⓘ toggle for the longer version."""

    def __init__(self, parent, title, summary="", details=None, crumb=None):
        super().__init__(parent)
        self.crumb = None
        self._crumb_command = None
        if crumb:
            text, self._crumb_command = crumb
            self.crumb = link(self, "‹ " + text, lambda: self._crumb_command())
            self.crumb.pack(anchor="w", pady=(0, 2))
        row = ttk.Frame(self)
        row.pack(fill="x")
        self.title = ttk.Label(row, text=title, style="Title.TLabel")
        self.title.pack(side="left")
        self.details_text = details
        self.info = None
        if details:
            self.info = link(row, "ⓘ", self.toggle, style="Muted.TLabel")
            self.info.configure(font=HEADING)
            self.info.pack(side="left", padx=(10, 0), pady=(4, 0))
        self.summary = WrapLabel(self, text=summary, style="Muted.TLabel")
        self.summary.pack(fill="x", pady=(2, 0))
        self.details = WrapLabel(self, text=details or "")
        self.open = False

    def toggle(self):
        self.open = not self.open
        if self.open:
            self.details.pack(fill="x", pady=(GAP, 0), after=self.summary)
            self.info.configure(style="Link.TLabel")
        else:
            self.details.pack_forget()
            self.info.configure(style="Muted.TLabel")

    def set_summary(self, text):
        self.summary.configure(text=text)

    def set_crumb(self, text, command):
        """Point the back link somewhere else: for a tool reached from more than
        one screen, it goes back to the one you came from."""
        if self.crumb:
            self.crumb.configure(text="‹ " + text)
            self._crumb_command = command


class ActionBar(ttk.Frame):
    """Bottom row of a screen: status on the left, More ▾ and one primary button right."""

    def __init__(self, parent):
        super().__init__(parent)
        # The right-hand side is packed first so its width is reserved before
        # the left side expands into what remains. Packed the other way round,
        # a long label or a wide control on the left squeezes the primary
        # button down to a sliver, which is how a long card explanation once
        # made a button disappear entirely.
        self.right = ttk.Frame(self)
        self.right.pack(side="right")
        self.left = ttk.Frame(self)
        self.left.pack(side="left", fill="x", expand=True)
        self.primary = ttk.Button(self.right, default="active")
        self.more_btn = None
        self.menu = None
        self._items = {}

    def set_primary(self, text=None, command=None, state="normal"):
        if text is None:
            self.primary.pack_forget()
            return
        self.primary.configure(text=text, command=command or (lambda: None), state=state)
        if not self.primary.winfo_ismapped():
            self.primary.pack(side="right")

    def set_more(self, items):
        """items: [(label, command) | None for a separator]"""
        if self.more_btn is None:
            self.more_btn = ttk.Menubutton(self.right, text="More")
            self.menu = tk.Menu(self.more_btn, tearoff=0)
            self.more_btn.configure(menu=self.menu)
            self.more_btn.pack(side="right", padx=(0, GAP))
        self.menu.delete(0, "end")
        self._items = {}
        for item in items:
            if item is None:
                self.menu.add_separator()
            else:
                label, command = item
                self.menu.add_command(label=label, command=command)
                self._items[label] = self.menu.index("end")

    def enable(self, label, on=True):
        if label in self._items:
            self.menu.entryconfigure(self._items[label], state="normal" if on else "disabled")


class Card(tk.Frame):
    """A raised row: a bold line, a quieter explanation, and one button."""

    def __init__(self, parent, title, text="", button=None, command=None,
                 tone=None, link_text=None, link_command=None):
        super().__init__(parent, highlightthickness=1, bd=0, padx=14, pady=10)
        paint(self, bg="card", highlightbackground="border", highlightcolor="border")
        edge(self, edge_role(tone))
        # The button is packed before the body on purpose. The packer hands out
        # space in packing order, and the body expands, so packing it first let
        # a long explanation claim the whole card and squeeze the button down to
        # a sliver - four pixels wide in the smallest window, which reads as no
        # button at all. Reserving the button's width first leaves the body the
        # rest, which is also what lets the explanation wrap.
        if button:
            ttk.Button(self, text=button, command=command).pack(side="right",
                                                                padx=(12, 0))
        body = tk.Frame(self)
        paint(body, bg="card")
        body.pack(side="left", fill="x", expand=True, anchor="n")
        t = tk.Label(body, text=title, font=HEADING, anchor="w", justify="left")
        paint(t, bg="card", fg=tone or "text")
        t.pack(fill="x")
        if text:
            d = tk.Label(body, text=text, font=BODY, anchor="w", justify="left")
            paint(d, bg="card", fg="muted")
            d.pack(fill="x", pady=(2, 0))
            d.bind("<Configure>", lambda e: d.configure(wraplength=max(e.width - 4, 200)))
        if link_text:
            lk = tk.Label(body, text=link_text, font=BODY, anchor="w",
                          cursor="pointinghand" if IS_MAC else "hand2")
            paint(lk, bg="card", fg="link")
            lk.pack(fill="x", pady=(4, 0))
            lk.bind("<Button-1>", lambda e: link_command())


class StepCard(tk.Frame):
    """One step of a checklist, built once and updated in place.

    A header row (the title, then small tools on the right), a line of text,
    and, while the step is open, a body that can hold anything plus the step's
    one button. Updating in place keeps whatever lives in the body (a list's
    ticks and scroll position) across refreshes. Laid out with grid, so a long
    explanation can never squeeze the button (see Card).
    """

    def __init__(self, parent, on_open=None):
        super().__init__(parent, highlightthickness=1, bd=0, padx=14, pady=10)
        paint(self, bg="card", highlightbackground="border", highlightcolor="border")
        self.columnconfigure(0, weight=1)
        self.rowconfigure(2, weight=1)
        head = tk.Frame(self)
        paint(head, bg="card")
        head.grid(row=0, column=0, columnspan=2, sticky="ew")
        self.tools = tk.Frame(head)         # small actions at the right of the title
        paint(self.tools, bg="card")
        self.tools.pack(side="right")
        self.title = tk.Label(head, font=HEADING, anchor="w", justify="left")
        paint(self.title, bg="card", fg="text")
        self.title.pack(side="left", fill="x", expand=True)
        if on_open:
            self.title.configure(cursor="pointinghand" if IS_MAC else "hand2")
            self.title.bind("<Button-1>", lambda e: on_open())
        self.text = tk.Label(self, font=BODY, anchor="w", justify="left")
        paint(self.text, bg="card", fg="muted")
        self.text.bind("<Configure>",
                       lambda e: self.text.configure(wraplength=max(e.width - 4, 200)))
        self.body = tk.Frame(self)
        paint(self.body, bg="card")
        self.button = ttk.Button(self, default="active")
        self._open = None

    def update(self, title, text="", tone="text", text_tone="muted", button=None,
               command=None, open=False, enabled=True):
        self.title.configure(text=title)
        paint(self.title, fg=tone)
        edge(self, edge_role(tone))
        self.text.configure(text=text)
        paint(self.text, fg=text_tone)
        if text:
            self.text.grid(row=1, column=0, columnspan=2, sticky="ew", pady=(2, 0))
        else:
            self.text.grid_remove()
        if open != self._open:
            self._open = open
            if open:
                self.body.grid(row=2, column=0, columnspan=2, sticky="nsew", pady=(GAP, 0))
            else:
                self.body.grid_remove()
        if open and button:
            self.button.configure(text=button, command=command or (lambda: None),
                                  state="normal" if enabled else "disabled")
            self.button.grid(row=3, column=1, sticky="e", pady=(GAP, 0))
        else:
            self.button.grid_remove()

    def tool(self, text, command):
        """A quiet link in the header row, e.g. Change."""
        lk = tk.Label(self.tools, text=text, font=BODY,
                      cursor="pointinghand" if IS_MAC else "hand2")
        paint(lk, bg="card", fg="link")
        lk.bind("<Button-1>", lambda e: command())
        return lk


class StepTabs(tk.Frame):
    """A row of steps across the top of a screen, as tabs: the open one in
    bold with a line under it, the ones that can't be opened yet greyed out.
    The screen shows only the open step below them (Set designer)."""

    def __init__(self, parent, on_open):
        super().__init__(parent, highlightthickness=0, bd=0)
        paint(self, bg="window")
        self.on_open = on_open
        self.tabs = {}
        rule = tk.Frame(self, height=1, highlightthickness=0, bd=0)
        paint(rule, bg="border")
        rule.pack(side="bottom", fill="x")
        self.row = tk.Frame(self, highlightthickness=0, bd=0)
        paint(self.row, bg="window")
        self.row.pack(side="left", fill="x")

    def show(self, steps):
        """steps: [(key, text, tone, is_open, can_open)], in order."""
        for key, text, tone, is_open, can_open in steps:
            if key not in self.tabs:
                tab = tk.Frame(self.row, highlightthickness=0, bd=0)
                paint(tab, bg="window")
                tab.pack(side="left", padx=(0, 4))
                lab = tk.Label(tab, font=BODY, padx=10, pady=6)
                lab.pack(fill="x")
                line = tk.Frame(tab, height=3, highlightthickness=0, bd=0)
                line.pack(side="bottom", fill="x")
                for w in (tab, lab, line):
                    w.bind("<Button-1>", lambda e, k=key: self._click(k))
                self.tabs[key] = [tab, lab, line, False]
            tab, lab, line, _ = self.tabs[key]
            self.tabs[key][3] = can_open
            lab.configure(text=text, font=STRONG if is_open else BODY,
                          cursor=("pointinghand" if IS_MAC else "hand2") if can_open else "")
            paint(lab, bg="window", fg=(tone if can_open else "faint"))
            paint(line, bg="tab" if is_open else "window")

    def _click(self, key):
        if self.tabs[key][3]:
            self.on_open(key)


def tree(parent, columns, height=14, selectmode="extended"):
    """columns: [(id, heading, width)] - a scrolling table. Returns (frame, tv)."""
    frame = ttk.Frame(parent)
    ids = [cid for cid, _, _ in columns]
    tv = ttk.Treeview(frame, columns=ids, show="headings", height=height,
                      selectmode=selectmode)
    for cid, heading, width in columns:
        tv.heading(cid, text=heading, anchor="w")
        tv.column(cid, width=width, anchor="w", stretch=width >= 150)
    sb = ttk.Scrollbar(frame, orient="vertical", command=tv.yview)
    tv.configure(yscrollcommand=sb.set)
    # Scrollbar first. A table asks for the sum of its column widths - 840 to
    # 986px here - which is wider than the screen gives it, so packing the
    # table first left nothing for the scrollbar: clipped in the default
    # window, gone entirely in the smallest one, on every table in the app.
    sb.pack(side="right", fill="y")
    tv.pack(side="left", fill="both", expand=True)
    if selectmode == "extended":
        keyboard_ranges(tv)
    return frame, tv


def keyboard_ranges(tv):
    """Shift+↑ and Shift+↓ grow or shrink the selection from where it started,
    as in Finder and Explorer. Tk's table only knows Shift-click, so without
    this the keyboard could move through a list but never select a run of it.

    The range runs from an anchor: the row last clicked or arrowed to without
    Shift. Shift-click leaves the anchor alone, as Tk's own Shift-click does.
    """
    tv._anchor = None

    def remember(_event=None):
        tv.after_idle(lambda: setattr(tv, "_anchor", tv.focus() or None))

    tv.bind("<ButtonPress-1>", remember, add="+")
    def shift_click(event):
        # Tk's Shift-click selects the range but leaves the keyboard on the row
        # clicked before, so a Shift+↓ after it would carry on from there.
        row = tv.identify_row(event.y)
        if row:
            tv.after_idle(lambda: tv.focus(row))

    tv.bind("<Shift-ButtonPress-1>", shift_click, add="+")
    for key in ("Up", "Down", "Prior", "Next", "Home", "End"):
        tv.bind(f"<KeyPress-{key}>", remember, add="+")

    def extend(step):
        rows = tv.get_children()
        if not rows:
            return "break"
        sel = tv.selection()
        here = tv.focus() or (sel[-1] if sel else rows[0])
        if here not in rows:
            here = rows[0]
        anchor = tv._anchor if tv._anchor in rows else here
        i = rows.index(here)
        j = min(max(i + step, 0), len(rows) - 1)
        a = rows.index(anchor)
        lo, hi = sorted((a, j))
        tv.selection_set(rows[lo:hi + 1])
        tv.focus(rows[j])
        tv.see(rows[j])
        tv._anchor = anchor
        return "break"

    tv.bind("<Shift-KeyPress-Up>", lambda e: extend(-1))
    tv.bind("<Shift-KeyPress-Down>", lambda e: extend(1))


def plural(n, one, many=None):
    return f"{n:,} {one if n == 1 else (many or one + 's')}"
