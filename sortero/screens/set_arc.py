"""Set designer's arc: the set as it plays, on a tab of its own.

One block per track, in play order: as wide as the track is long (but never
too narrow to see), coloured by its key on the Camelot wheel, with its key,
BPM and title. The set's energy runs over the blocks as a line, so its shape
(the warm-up, the peak, the come-down) shows at a glance. Under each join, a
quiet ✓ where the blend is smooth or OK, and an amber mark where it's rough or
a clash: the same words as the set's Blend column, from the same scoring, so
the two never disagree.

Clicking a block selects that track in the set, so the note under the arc says
how it blends from the one before. Dragging a block moves the track to where
it's dropped. Pointing at a block or a mark says what it is in one line.
"""
import tkinter as tk
from tkinter import ttk, font as tkfont

from .. import nextup, paths, ui

WEAK = ("Rough", "Clash")       # the Blend words the list colours as a warning


def widths(seconds, room, gap=4, least=56):
    """Each track's width in pixels: as long as it plays, out of `room`, but
    never narrower than `least`, so a short track can still be seen and
    pointed at. Tracks of unknown length take the average. When everything at
    its least is wider than the room, the arc scrolls instead."""
    n = len(seconds)
    if not n:
        return []
    known = [s for s in seconds if s and s > 0]
    avg = sum(known) / len(known) if known else 1.0
    secs = [s if s and s > 0 else avg for s in seconds]
    free = room - gap * (n - 1)
    if free <= least * n:
        return [float(least)] * n
    # Give every track its least, then share what's left by length; a track
    # held up by the least frees nothing, so share again without it.
    fixed = set()
    while True:
        share = free - least * len(fixed)
        total = sum(s for i, s in enumerate(secs) if i not in fixed)
        out = [least if i in fixed else s / total * share for i, s in enumerate(secs)]
        small = {i for i, w in enumerate(out) if w < least} - fixed
        if not small:
            return [float(w) for w in out]
        fixed |= small


def drop_index(xs, x, i):
    """Where track i goes when dropped at x: its index in the set once moved.
    xs: each block's (left, right). It lands after every other block whose
    middle is left of x."""
    return sum(1 for n, (a, b) in enumerate(xs) if n != i and (a + b) / 2 < x)


def bpm_text(rec):
    v = nextup.bpm_of(rec)
    return "" if v is None else f"{round(v, 1):g}"


def about(n, rec):
    """Track n (from 0) in one line, for pointing at its block."""
    parts = [rec.camelot or "no key",
             f"{bpm_text(rec)} BPM" if bpm_text(rec) else "no BPM",
             f"energy {rec.energy}" if rec.energy is not None else "no energy rating"]
    if rec.duration:
        m, s = divmod(round(rec.duration), 60)
        parts.append(f"{m}:{s:02d}")
    return f"#{n + 1} {rec.display}  ·  " + "  ·  ".join(parts)


def about_join(n, word, fit):
    """The join into track n (from 0) in one line, for pointing at its mark."""
    reasons = ", ".join(fit.reasons) if fit is not None and fit.reasons else ""
    return f"#{n} into #{n + 1}: {word}" + (f". {reasons}" if reasons else "")


def fit_text(s, font, width):
    """s, cut short with … to fit width pixels, or '' if not even a letter fits."""
    s = str(s or "")
    if not s or width <= 0:
        return ""
    if font.measure(s) <= width:
        return s
    while s and font.measure(s + "…") > width:
        s = s[:-1]
    return s + "…" if s else ""


class SetArc(tk.Frame):
    PAD = 6                     # either end, so the first and last marks fit
    GAP = 6                     # between blocks
    LEAST = 72                  # the narrowest a block gets
    CURVE = (22, 92)            # where energy 10 and energy 0 sit
    BLOCK = (108, 196)          # a block's top and bottom
    HEIGHT = 216
    DRAG = 5                    # pixels the pointer moves before a press is a drag

    def __init__(self, parent, on_pick, on_move):
        super().__init__(parent)
        ui.paint(self, bg="card")
        self.on_pick, self.on_move = on_pick, on_move
        self.recs, self.words, self.fits, self.selected = [], [], [], set()
        self.xs, self.end = [], 0       # each block's left and right, the arc's width
        self._press = None              # (track, x where pressed, last x) while pressed
        self._dragging = False
        head = tk.Frame(self)
        ui.paint(head, bg="card")
        head.pack(fill="x")
        lab = tk.Label(head, text="The set as it plays, with its energy as the line "
                                  "along the top. Drag a block to move a track.",
                       font=ui.SMALL, anchor="w")
        ui.paint(lab, bg="card", fg="muted")
        lab.pack(side="left")
        # what the pointer is over: a block's track, or a join's blend
        self.hover = tk.Label(self, font=ui.BODY, anchor="w")
        ui.paint(self.hover, bg="card", fg="text")
        self.hover.pack(side="bottom", fill="x", pady=(ui.GAP, 0))

        self.cv = tk.Canvas(self, height=self.HEIGHT, highlightthickness=0, bd=0)
        ui.paint(self.cv, bg="card")
        self.cv.pack(fill="x", pady=(ui.GAP, 0))
        self.bar = ttk.Scrollbar(self, orient="horizontal", command=self.cv.xview)
        self.cv.configure(xscrollcommand=self._moved)
        self.cv.bind("<Configure>", lambda e: self._draw())
        self.cv.bind("<B1-Motion>", self._drag)
        self.cv.bind("<ButtonRelease-1>", self._release)
        for seq in ("<Shift-MouseWheel>", "<Shift-Button-4>", "<Shift-Button-5>"):
            self.cv.bind(seq, self._wheel)
        ui.on_change(self._redraw)

    def show(self, recs, fits, words, selected=()):
        """recs: the set; fits and words: each blend's Fit and Blend word, as the
        set's list shows them; selected: the indices selected there."""
        self.recs, self.fits, self.words = list(recs), list(fits), list(words)
        self.selected = set(selected)
        self._draw()
        if len(self.selected) == 1:
            self._see(next(iter(self.selected)))

    def _see(self, n):
        """Scroll so block n is in view, when the arc is wider than the window."""
        if n >= len(self.xs) or not self.end:
            return
        a, b = self.xs[n]
        room = self.cv.winfo_width()
        left = self.cv.canvasx(0)
        if a < left or b > left + room:
            self.cv.xview_moveto(max(0.0, (a - self.PAD) / self.end))

    def _redraw(self):
        if self.winfo_exists():
            self._draw()

    # ------------------------------------------------------------ drawing
    def _colour(self, role):
        return ui.hex_of(self.cv, ui.c(role))

    def _draw(self):
        cv = self.cv
        cv.delete("all")
        self.xs, self.end = [], 0
        room = cv.winfo_width()
        if room <= 1:
            return
        card, text, muted = self._colour("card"), self._colour("text"), self._colour("muted")
        faint, warn, good = self._colour("faint"), self._colour("warn"), self._colour("good")
        if not self.recs:
            cv.configure(scrollregion=(0, 0, room, self.HEIGHT))
            cv.create_text(self.PAD, (self.BLOCK[0] + self.BLOCK[1]) / 2, anchor="w",
                           fill=muted, font=ui.BODY,
                           text="Your set shows here as it plays, one block per track, "
                                "once it has a track.")
            return
        ws = widths([r.duration for r in self.recs], room - 2 * self.PAD, gap=self.GAP,
                    least=self.LEAST)
        xs, x = [], self.PAD
        for w in ws:
            xs.append((x, x + w))
            x += w + self.GAP
        end = x - self.GAP + self.PAD
        self.xs, self.end = xs, max(end, room)
        cv.configure(scrollregion=(0, 0, max(end, room), self.HEIGHT))
        body, small, strong = (tkfont.Font(font=ui.BODY), tkfont.Font(font=ui.SMALL),
                               tkfont.Font(font=ui.STRONG))

        # the energy, as a line over the blocks, with faint guides at 0, 5 and 10
        top, bottom = self.CURVE
        level = lambda e: bottom - (bottom - top) * max(0, min(e, 10)) / 10
        for e in (0, 5, 10):
            cv.create_line(self.PAD, level(e), end - self.PAD, level(e),
                           fill=ui.blend(faint, card, 0.6), dash=(2, 4))
            cv.create_text(self.PAD, level(e) - 2, text=str(e), anchor="sw",
                           fill=ui.blend(faint, card, 0.3), font=ui.SMALL)
        line = ui.blend(text, card, 0.15)
        pts = [((a + b) / 2, level(r.energy))
               for (a, b), r in zip(xs, self.recs) if r.energy is not None]
        if len(pts) > 1:
            cv.create_line(*[c for p in pts for c in p], fill=line, width=2,
                           smooth=len(pts) > 2)
        for px, py in pts:
            cv.create_oval(px - 3.5, py - 3.5, px + 3.5, py + 3.5, fill=line, width=0)

        # one block per track
        y0, y1 = self.BLOCK
        for n, ((a, b), r) in enumerate(zip(xs, self.recs)):
            col = ui.key_colour(r.camelot) if r.camelot else None
            tag = f"track{n}"
            tags = (tag, "track")
            if col:
                cv.create_rectangle(a, y0, b, y1, fill=ui.blend(col, card, 0.72), width=0,
                                    tags=tags)
                cv.create_rectangle(a, y0, b, y0 + 5, fill=col, width=0, tags=tags)
            else:       # no key: an outline, so it reads as not known
                cv.create_rectangle(a + 0.5, y0 + 0.5, b - 0.5, y1 - 0.5, outline=faint,
                                    dash=(3, 3), fill=card, tags=tags)
            if n in self.selected:
                cv.create_rectangle(a - 1, y0 - 1, b + 1, y1 + 1, outline=text, width=2,
                                    tags=tags)
            # the key and BPM on one line, the title and artist under them
            key, bpm = r.camelot or "?", bpm_text(r)
            key_w = strong.measure(key + "  ")
            lines = [(y0 + 20, a + 8, key, ui.STRONG, strong, col or faint)]
            if bpm:
                lines.append((y0 + 20, a + 8 + key_w, bpm, ui.STRONG, strong, text))
            lines += [(y0 + 44, a + 8, r.title or r.display, ui.BODY, body, text),
                      (y0 + 64, a + 8, r.artist or "", ui.SMALL, small, muted)]
            for y, lx, s, font, f, fill in lines:
                s = fit_text(s, f, b - lx - 6)
                if s:
                    cv.create_text(lx, y, text=s, fill=fill, font=font, anchor="w",
                                   tags=tags)
            cv.tag_bind(tag, "<Enter>", lambda e, n=n, r=r: self._point(about(n, r), True))
            cv.tag_bind(tag, "<Leave>", lambda e: self._point("", False))
            cv.tag_bind(tag, "<ButtonPress-1>", lambda e, n=n: self._pressed(n, e))

        # the joins: a quiet ✓ where it blends, amber where it's rough or a clash
        for n, word in enumerate(self.words[:len(xs) - 1]):
            mx = (xs[n][1] + xs[n + 1][0]) / 2
            tag = f"join{n}"
            fit = self.fits[n] if n < len(self.fits) else None
            if word in WEAK:
                cv.create_line(mx, y0 - 2, mx, y1 + 2, fill=warn, width=2, tags=tag)
                cv.create_text(mx, y1 + 11, text="!", fill=warn, font=ui.STRONG,
                               anchor="center", tags=tag)
            else:
                cv.create_text(mx, y1 + 11, text="✓", fill=ui.blend(good, card, 0.35),
                               font=ui.BODY, anchor="center", tags=tag)
            # n + 1: the join leads into that track, whose blend the note explains
            cv.tag_bind(tag, "<Enter>",
                        lambda e, n=n, w=word, f=fit: self._point(about_join(n + 1, w, f),
                                                                  True))
            cv.tag_bind(tag, "<Leave>", lambda e: self._point("", False))
            cv.tag_bind(tag, "<Button-1>", lambda e, n=n: self.on_pick(n + 1))

    def _point(self, s, over):
        if self._dragging:
            return
        self.hover.configure(text=s)
        self.cv.configure(cursor=_HAND if over else "")

    # ------------------------------------------------------------ dragging
    def _pressed(self, n, e):
        x = self.cv.canvasx(e.x)
        self._press = (n, x, x)
        self._dragging = False

    def _drag(self, e):
        if self._press is None:
            return
        n, start, last = self._press
        x = self.cv.canvasx(e.x)
        if not self._dragging:
            if abs(x - start) < self.DRAG or len(self.recs) < 2:
                return
            self._dragging = True
            self.cv.configure(cursor=_GRAB)
            self.cv.tag_raise(f"track{n}")
        self.cv.move(f"track{n}", x - last, 0)
        self._press = (n, start, x)
        # where it would land: a line in the gap
        self.cv.delete("drop")
        to = drop_index(self.xs, x, n)
        others = [ab for i, ab in enumerate(self.xs) if i != n]
        if to == 0:
            gx = others[0][0] - self.GAP / 2
        elif to >= len(others):
            gx = others[-1][1] + self.GAP / 2
        else:
            gx = (others[to - 1][1] + others[to][0]) / 2
        y0, y1 = self.BLOCK
        self.cv.create_line(gx, y0 - 8, gx, y1 + 8, width=3, tags="drop",
                            fill=self._colour("link"))
        self.hover.configure(text=f"Move #{n + 1} {self.recs[n].display} to #{to + 1}"
                             if to != n else f"#{n + 1} {self.recs[n].display} stays put")
        # near an edge of a long set, scroll along
        w = self.cv.winfo_width()
        if e.x < 30:
            self.cv.xview_scroll(-1, "units")
        elif e.x > w - 30:
            self.cv.xview_scroll(1, "units")

    def _release(self, e):
        press, dragging = self._press, self._dragging
        self._press, self._dragging = None, False
        if press is None:
            return
        n, _, _ = press
        self.cv.configure(cursor="")
        if not dragging:
            self.on_pick(n)
            return
        to = drop_index(self.xs, self.cv.canvasx(e.x), n)
        self.hover.configure(text="")
        if to == n:
            self._draw()            # back where it was
        else:
            self.on_move(n, to)

    def _moved(self, first, last):
        self.bar.set(first, last)
        needed = float(first) > 0 or float(last) < 1
        if needed and not self.bar.winfo_manager():
            self.bar.pack(fill="x", after=self.cv)
        elif not needed and self.bar.winfo_manager():
            self.bar.pack_forget()

    def _wheel(self, e):
        if e.num == 4:
            step = -1
        elif e.num == 5:
            step = 1
        else:
            step = -1 if e.delta > 0 else 1
        self.cv.xview_scroll(step * 3, "units")
        return "break"


_HAND = "pointinghand" if paths.IS_MAC else "hand2"
_GRAB = "closedhand" if paths.IS_MAC else "fleur"
