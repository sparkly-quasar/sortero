"""Gig prep's steps as a row across the top, and one step's page under it.

The steps used to be a column of cards that opened and closed in place, so
every step done moved everything under it and scrolled the window to keep up.
Now the row stays put, and the page under it is the one step being done, with
its button always in the same place: bottom right.

Each page offers what the cards did (title, text, body, tools, the one
button), so the screen fills a page the way it filled a card.
"""
import tkinter as tk
from tkinter import ttk

from .. import ui
from ..paths import IS_MAC

HAND = "pointinghand" if IS_MAC else "hand2"


class StepPage(tk.Frame):
    """One step: a heading, a line of text, the body, and the step's button."""

    def __init__(self, parent):
        super().__init__(parent, highlightthickness=1, bd=0, padx=16, pady=12)
        ui.paint(self, bg="card", highlightbackground="border", highlightcolor="border")
        self.columnconfigure(0, weight=1)
        self.rowconfigure(2, weight=1)
        head = tk.Frame(self)
        ui.paint(head, bg="card")
        head.grid(row=0, column=0, columnspan=2, sticky="ew")
        self.tools = tk.Frame(head)         # small actions at the right of the heading
        ui.paint(self.tools, bg="card")
        self.tools.pack(side="right")
        self.title = tk.Label(head, font=ui.HEADING, anchor="w", justify="left")
        ui.paint(self.title, bg="card", fg="text")
        self.title.pack(side="left", fill="x", expand=True)
        self.text = tk.Label(self, font=ui.BODY, anchor="w", justify="left")
        ui.paint(self.text, bg="card", fg="muted")
        self.text.bind("<Configure>",
                       lambda e: self.text.configure(wraplength=max(e.width - 4, 200)))
        self.body = tk.Frame(self)
        ui.paint(self.body, bg="card")
        self.body.grid(row=2, column=0, columnspan=2, sticky="nsew", pady=(ui.GAP, 0))
        self.button = ttk.Button(self, default="active")

    def update(self, title, text="", tone="text", text_tone="muted", button=None,
               command=None, open=True, enabled=True):
        self.title.configure(text=title)
        self.text.configure(text=text)
        ui.paint(self.text, fg=text_tone)
        if text:
            self.text.grid(row=1, column=0, columnspan=2, sticky="ew", pady=(2, 0))
        else:
            self.text.grid_remove()
        if button:
            self.button.configure(text=button, command=command or (lambda: None),
                                  state="normal" if enabled else "disabled")
            self.button.grid(row=3, column=1, sticky="e", pady=(ui.GAP, 0))
        else:
            self.button.grid_remove()

    def tool(self, text, command):
        """A quiet link in the heading row."""
        lk = tk.Label(self.tools, text=text, font=ui.BODY, cursor=HAND)
        ui.paint(lk, bg="card", fg="link")
        lk.bind("<Button-1>", lambda e: command())
        return lk


class StepRow(tk.Frame):
    """The steps across the top: a mark, a number and a short name each. The open
    one is underlined; one that's waiting can't be clicked yet."""

    def __init__(self, parent, steps, on_open):
        super().__init__(parent)
        ui.paint(self, bg="window")
        self.on_open, self.tabs = on_open, {}
        for i, (key, label) in enumerate(steps):
            self.columnconfigure(i, weight=1, uniform="step")
            cell = tk.Frame(self)
            ui.paint(cell, bg="window")
            cell.grid(row=0, column=i, sticky="ew", padx=(0 if i == 0 else 2, 0))
            lab = tk.Label(cell, font=ui.BODY, anchor="w", padx=2, pady=4)
            ui.paint(lab, bg="window", fg="muted")
            lab.pack(fill="x")
            bar = tk.Frame(cell, height=3)
            ui.paint(bar, bg="border")
            bar.pack(fill="x")
            for w in (cell, lab):
                w.bind("<Button-1>", lambda e, k=key: self._clicked(k))
            self.tabs[key] = (lab, bar, label)
        self.clickable = set()

    def _clicked(self, key):
        if key in self.clickable:
            self.on_open(key)

    def draw(self, statuses, marks, open_key):
        """statuses: {key: DONE/NEXT/WAITING}; marks: {status: "✓"...}."""
        from ..gig.checklist import DONE, WAITING
        self.clickable = {k for k, s in statuses.items() if s != WAITING}
        for i, (key, (lab, bar, label)) in enumerate(self.tabs.items(), 1):
            status, is_open = statuses.get(key), key == open_key
            lab.configure(text=f"{marks[status]}  {i}  {label}",
                          font=ui.STRONG if is_open else ui.BODY,
                          cursor=HAND if key in self.clickable and not is_open else "")
            tone = ("text" if is_open else "good" if status == DONE
                    else "faint" if status == WAITING else "muted")
            ui.paint(lab, fg=tone)
            ui.paint(bar, bg="link" if is_open else "good" if status == DONE else "border")


class StepPages(tk.Frame):
    """The row of steps, and under it the open step's page. Nothing else moves."""

    def __init__(self, parent, steps, on_open):
        super().__init__(parent)
        ui.paint(self, bg="window")
        self.row = StepRow(self, steps, on_open)
        self.row.pack(fill="x", pady=(0, ui.GAP))
        self.area = tk.Frame(self)
        ui.paint(self.area, bg="window")
        self.area.pack(fill="both", expand=True)
        self.pages = {key: StepPage(self.area) for key, _ in steps}
        self.shown = None

    def show(self, key):
        if key == self.shown:
            return False
        if self.shown:
            self.pages[self.shown].pack_forget()
        self.pages[key].pack(fill="both", expand=True)
        self.shown = key
        return True
