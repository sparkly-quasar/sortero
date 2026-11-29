"""Tables select a run of rows from the keyboard with Shift+↑ and Shift+↓."""
import tkinter as tk
import unittest

from sortero import ui


class ShiftArrows(unittest.TestCase):
    def setUp(self):
        try:
            self.root = tk.Tk()
        except tk.TclError as e:
            raise unittest.SkipTest(f"Tk can't open a window here ({e})")
        self.addCleanup(self.root.destroy)
        # Clicks need the window on screen, but nobody needs to see it: fully
        # transparent, it doesn't pop up while the tests run.
        self.root.attributes("-alpha", 0.0)
        frame, self.tv = ui.tree(self.root, [("name", "Name", 200)])
        frame.pack()
        for i in range(10):
            self.tv.insert("", "end", iid=str(i), values=(f"Track {i}",))
        self.root.update()

    def click(self, row, shift=False):
        x, y, w, h = self.tv.bbox(row, "#1")
        state = 1 if shift else 0
        self.tv.event_generate("<ButtonPress-1>", x=x + 5, y=y + h // 2, state=state)
        self.tv.event_generate("<ButtonRelease-1>", x=x + 5, y=y + h // 2, state=state)
        self.root.update()

    def key(self, name, times=1):
        for _ in range(times):
            self.tv.event_generate(f"<{name}>")
        self.root.update()

    def test_shift_down_then_back_up(self):
        self.click("2")
        self.key("Shift-Down", 3)
        self.assertEqual(self.tv.selection(), ("2", "3", "4", "5"))
        self.assertEqual(self.tv.focus(), "5")
        self.key("Shift-Up", 2)
        self.assertEqual(self.tv.selection(), ("2", "3"))

    def test_shift_up_past_the_start_flips_the_range(self):
        self.click("5")
        self.key("Shift-Up", 2)
        self.assertEqual(self.tv.selection(), ("3", "4", "5"))
        self.key("Shift-Down", 4)
        self.assertEqual(self.tv.selection(), ("5", "6", "7"))

    def test_stops_at_the_ends(self):
        self.click("8")
        self.key("Shift-Down", 5)
        self.assertEqual(self.tv.selection(), ("8", "9"))

    def test_a_plain_arrow_moves_the_starting_point(self):
        self.click("2")
        self.key("Down", 2)
        self.key("Shift-Down")
        self.assertEqual(self.tv.selection(), ("4", "5"))

    def test_shift_click_still_works_and_keeps_the_start(self):
        self.click("1")
        self.click("4", shift=True)
        self.assertEqual(self.tv.selection(), ("1", "2", "3", "4"))
        self.key("Shift-Down")
        self.assertEqual(self.tv.selection(), ("1", "2", "3", "4", "5"))


class DeckColours(unittest.TestCase):
    """Colours for drawing: the key wheel, and mixing two colours."""

    def test_keys_round_the_wheel(self):
        self.assertRegex(ui.key_colour("6A"), r"^#[0-9a-f]{6}$")
        self.assertEqual(ui.key_colour("6a"), ui.key_colour("6A"))
        self.assertNotEqual(ui.key_colour("6A"), ui.key_colour("7A"))
        self.assertNotEqual(ui.key_colour("6A"), ui.key_colour("6B"))
        for bad in (None, "", "13A", "0B", "Am", "6C"):
            self.assertIsNone(ui.key_colour(bad), bad)

    def test_blend(self):
        self.assertEqual(ui.blend("#000000", "#ffffff", 0), "#000000")
        self.assertEqual(ui.blend("#000000", "#ffffff", 1), "#ffffff")
        self.assertEqual(ui.blend("#204060", "#a0c0e0", 0.5), "#6080a0")

    def test_meter(self):
        self.assertEqual(ui.meter(7), "■■■■■■■□□□")
        self.assertEqual(ui.meter(0), "□" * 10)
        self.assertEqual(ui.meter(12), "■" * 10)
        self.assertIsNone(ui.meter(None))


class BoothHelpers(unittest.TestCase):
    """The pieces of the Booth look that need no window."""

    def test_every_palette_has_every_role(self):
        roles = set(ui.PALETTES["booth"])
        for name in ("light", "dark"):
            self.assertEqual(set(ui.PALETTES[name]), roles, name)

    def test_display_family(self):
        self.assertEqual(ui.display_family(["Helvetica", "DIN Alternate"], "darwin"),
                         "DIN Alternate")
        self.assertEqual(ui.display_family(["Segoe UI", "bahnschrift"], "win32"),
                         "bahnschrift")
        self.assertEqual(ui.display_family(["DejaVu Sans", "Barlow"], "linux"), "Barlow")
        self.assertIsNone(ui.display_family(["Helvetica"], "darwin"))
        self.assertIsNone(ui.display_family([], "linux"))

    def test_edge_roles(self):
        self.assertEqual(ui.edge_role(None), "led_off")
        self.assertEqual(ui.edge_role("text"), "cue")      # the step to do next
        self.assertEqual(ui.edge_role("faint"), "led_off")
        for lit in ("good", "warn", "bad"):
            self.assertEqual(ui.edge_role(lit), lit)

    def test_segments(self):
        self.assertEqual(ui.segments(97, 0, 100), (10, 0))
        self.assertEqual(ui.segments(97, 50, 100), (10, 5))
        self.assertEqual(ui.segments(97, 100, 100), (10, 10))
        self.assertEqual(ui.segments(97, 300, 100), (10, 10))
        self.assertEqual(ui.segments(97, 5, 0), (10, 0))     # nothing to do yet
        self.assertEqual(ui.segments(1, 1, 1), (1, 1))


class BoothSwitch(unittest.TestCase):
    """Switching Booth on and off again leaves the usual look as it was."""

    def setUp(self):
        try:
            self.root = tk.Tk()
        except tk.TclError as e:
            raise unittest.SkipTest(f"Tk can't open a window here ({e})")
        ui.setup(self.root)

        def reset():
            ui.set_booth(False)
            ui._root, ui._booth, ui._mode = None, False, "light"
            ui._listeners.clear()
            self.root.destroy()
        self.addCleanup(reset)

    def test_round_trip(self):
        from tkinter import font as tkfont
        before = {n: tkfont.Font(root=self.root, name=n, exists=True).actual()
                  for n in ("SorteroTitle", "SorteroHeading", "SorteroCount")}
        card = ui.Card(self.root, "A card", "Some text")
        card.pack()
        bar = ui.Progress(self.root, length=97)
        bar.pack()
        bar.configure(value=3, maximum=10)
        self.root.update()
        self.assertFalse(card._led.winfo_manager())         # no LED outside Booth
        self.assertTrue(bar.bar.winfo_manager())

        ui.set_booth(True)
        self.root.update()
        self.assertEqual(card._led.winfo_manager(), "place")
        self.assertEqual(card._led.cget("background"), ui.PALETTES["booth"]["led_off"])
        self.assertFalse(bar.bar.winfo_manager())
        lit = [i for i in bar.meter.find_all()
               if bar.meter.itemcget(i, "fill") == ui.PALETTES["booth"]["live"]]
        self.assertEqual(len(lit), 3)

        ui.set_booth(False)
        self.root.update()
        self.assertFalse(card._led.winfo_manager())
        self.assertTrue(bar.bar.winfo_manager())
        self.assertEqual(float(bar.bar.cget("value")), 3)
        after = {n: tkfont.Font(root=self.root, name=n, exists=True).actual()
                 for n in before}
        self.assertEqual(after, before)

    def test_progress_moves_when_it_cant_count(self):
        """The status bar asks for mode= and start()/stop() as on a ttk bar."""
        bar = ui.Progress(self.root, length=97)
        bar.pack()
        ui.set_booth(True)
        bar.configure(mode="indeterminate", value=0)
        self.assertEqual(str(bar.cget("mode")), "indeterminate")
        bar.start(15)
        self.root.update()
        lit = [i for i in bar.meter.find_all()
               if bar.meter.itemcget(i, "fill") == ui.PALETTES["booth"]["live"]]
        self.assertEqual(len(lit), 3)
        bar.stop()
        bar.configure(mode="determinate", value=0, maximum=100)
        self.assertEqual(str(bar.cget("mode")), "determinate")
        self.assertIsNone(bar._job)



if __name__ == "__main__":
    unittest.main()
