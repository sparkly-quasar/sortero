"""While Sortero is free (store.SELLING off): no reminders, no Support screen,
and a built copy updates itself from the public GitHub release."""
import tkinter as tk, unittest
from unittest import mock

from sortero import settings, store, supporter


class NothingAsksForALicence(unittest.TestCase):
    def test_no_reminder_however_many_tracks(self):
        settings.set("tracks_sorted", 5000)
        settings.set("supporter_reminded_at", 0)
        with mock.patch.object(store, "SELLING", False):
            self.assertEqual(supporter.due(), 0)
        with mock.patch.object(store, "SELLING", True), \
                mock.patch("sortero.licence.status") as status:
            status.return_value.pro = False
            self.assertEqual(supporter.due(), 5000)


class UpdatesFromGitHub(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        import tempfile
        settings.set("root", tempfile.mkdtemp(prefix="sortero-free-"))
        settings.set("setup_complete", True)
        settings.set("check_updates_on_launch", False)
        from sortero.app import Sortero
        try:
            cls.app = Sortero()
        except tk.TclError as e:
            raise unittest.SkipTest(f"Tk can't open a window here ({e})")
        cls.app.withdraw()

    @classmethod
    def tearDownClass(cls):
        cls.app.destroy()

    def test_no_support_sortero_in_the_sidebar(self):
        self.assertFalse(store.SELLING)
        self.assertNotIn("pro", self.app.nav_rows)

    def test_a_built_copy_installs_the_public_release(self):
        from sortero import updater
        res = {"message": "Sortero v9.9.9 is out.", "assets": [
            {"name": "Sortero-macOS-universal2.zip", "browser_download_url": "https://x/m.zip"},
            {"name": "Sortero-windows-x86_64.zip", "browser_download_url": "https://x/w.zip"},
            {"name": "Sortero-linux-x86_64.zip", "browser_download_url": "https://x/l.zip"}]}
        picked = []

        def run(work, done, label):
            picked.append(work(lambda *a: None, lambda *a: None))

        with mock.patch.object(updater, "running_frozen", return_value=True), \
                mock.patch("sortero.app.messagebox.askyesno", return_value=True), \
                mock.patch.object(updater, "prepare",
                                  side_effect=lambda a, progress=None: a["name"]), \
                mock.patch("sortero.licence.latest_build") as server, \
                mock.patch.object(self.app.task, "run", side_effect=run):
            self.app._offer_install(res)
        server.assert_not_called()
        self.assertEqual(picked[0][0], "ok")
        self.assertEqual(picked[0][1], updater.pick_asset(res["assets"])["name"])


if __name__ == "__main__":
    unittest.main()
