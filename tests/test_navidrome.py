"""Navidrome playlists in Gig prep, against a small stand-in for its web API."""
import http.server, json, os, threading, unittest, urllib.parse
from unittest import mock

from sortero.gig import navidrome as N, sources as S
from tests.test_tagio import TempDir

PLAYLISTS = [
    {"id": "p1", "name": "Loved", "songCount": 2, "rules": {"all": [{"is": {"loved": True}}]},
     "duration": 612.5, "evaluatedAt": "2026-11-28T20:00:00Z"},
    {"id": "p2", "name": "words", "songCount": 1, "rules": None, "duration": 301.0,
     "updatedAt": "2026-11-20T10:00:00Z"},
]
TRACKS = {
    "p1": [{"id": "1", "path": "Techno/A - One.mp3", "libraryPath": "/music"},
           {"id": "2", "path": "House/B - Two.flac", "libraryPath": "/music"}],
    "p2": [{"id": "1", "path": "/music/Techno/A - One.mp3", "libraryPath": "/music"}],
}


class Fake(http.server.BaseHTTPRequestHandler):
    logins = 0
    expire = False          # answer the next API call 401, as when a token runs out

    def log_message(self, *a):
        pass

    def _json(self, code, body, headers=()):
        data = json.dumps(body).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        for k, v in headers:
            self.send_header(k, v)
        self.end_headers()
        self.wfile.write(data)

    def do_POST(self):
        body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        if self.path == "/auth/login":
            if body == {"username": "dj", "password": "pw"}:
                Fake.logins += 1
                return self._json(200, {"token": f"t{Fake.logins}"})
            return self._json(401, {"error": "Invalid username or password"})
        self._json(404, {})

    def do_GET(self):
        u = urllib.parse.urlsplit(self.path)
        if u.path == "/rest/ping.view":
            return self._json(200, {"subsonic-response": {
                "status": "failed", "type": "navidrome", "serverVersion": "0.64.0"}})
        if self.headers.get(N.HEADER) != f"Bearer t{Fake.logins}" or Fake.expire:
            Fake.expire = False
            return self._json(401, {})
        if u.path == "/api/playlist":
            return self._json(200, PLAYLISTS)
        parts = u.path.split("/")
        if len(parts) == 5 and parts[:3] == ["", "api", "playlist"] and parts[4] == "tracks":
            if parts[3] in TRACKS:
                return self._json(200, TRACKS[parts[3]])
        self._json(404, {})


class Server(TempDir):
    def setUp(self):
        super().setUp()
        Fake.logins, Fake.expire = 0, False
        self.httpd = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Fake)
        threading.Thread(target=self.httpd.serve_forever, daemon=True).start()
        self.url = f"http://127.0.0.1:{self.httpd.server_port}"
        self.login = {"url": self.url, "username": "dj", "password": "pw"}
        p = mock.patch.object(N, "saved", lambda: self.login)
        p.start()
        self.addCleanup(p.stop)
        N._clients.clear()
        self.root = self.path("DJ Collection")
        for rel in ("Techno/A - One.mp3", "House/B - Two.flac"):
            os.makedirs(os.path.dirname(os.path.join(self.root, rel)), exist_ok=True)
            open(os.path.join(self.root, rel), "wb").close()

    def tearDown(self):
        self.httpd.shutdown()
        self.httpd.server_close()
        super().tearDown()

    def test_ping_knows_navidrome(self):
        self.assertEqual(N.ping(self.url), "0.64.0")
        self.assertIsNone(N.ping("http://127.0.0.1:9"))

    def test_every_playlist_smart_ones_marked(self):
        found = S.navidrome_sources()
        self.assertEqual([(s.name, s.ref, n) for s, n in found],
                         [("Loved", ("p1", "smart"), 2), ("words", ("p2", ""), 1)])
        self.assertEqual(found[0][0].where, "Navidrome smart playlist on 127")

    def test_tracks_found_in_the_collection_in_order(self):
        src = S.navidrome_sources()[0][0]
        self.assertEqual(S.tracks(src, self.root),
                         [os.path.join(self.root, "Techno", "A - One.mp3"),
                          os.path.join(self.root, "House", "B - Two.flac")])
        self.assertEqual(S.count(src, self.root), 2)

    def test_which_tracks_from_the_list_of_playlists(self):
        src = S.navidrome_sources()[1][0]
        n, before = S.measure(src, self.root)
        self.assertEqual(n, 1)
        self.assertEqual(before, "1:301.0:2026-11-20T10:00:00Z")
        # one song swapped for another: the same count, a new length and time
        PLAYLISTS[1].update(duration=287.0, updatedAt="2026-11-29T09:00:00Z")
        self.addCleanup(PLAYLISTS[1].update, duration=301.0, updatedAt="2026-11-20T10:00:00Z")
        N._clients.clear()          # the list of playlists is kept for a few seconds
        n, after = S.measure(src, self.root)
        self.assertEqual(n, 1)
        self.assertNotEqual(after, before)

    def test_absolute_server_paths(self):
        src = S.navidrome_sources()[1][0]
        self.assertEqual(S.tracks(src, self.root),
                         [os.path.join(self.root, "Techno", "A - One.mp3")])

    def test_a_deleted_playlist(self):
        gone = S.Source(S.NAVIDROME, self.url, "Gone", ("nope", ""))
        with self.assertRaises(S.SourceError):
            S.tracks(gone, self.root)
        with self.assertRaises(S.SourceError):
            S.count(gone, self.root)

    def test_logs_in_again_when_the_token_runs_out(self):
        src = S.navidrome_sources()[0][0]
        Fake.expire = True
        self.assertEqual(len(S.tracks(src, self.root)), 2)
        self.assertEqual(Fake.logins, 2)

    def test_wrong_password(self):
        with self.assertRaises(N.LoginError):
            N.Client(self.url, "dj", "nope").login()

    def test_unreachable_server_fails_fast_after_once(self):
        c = N.Client("http://127.0.0.1:9", "dj", "pw", timeout=2)
        with self.assertRaises(N.NavidromeError):
            c.playlists()
        with mock.patch.object(N.urllib.request, "urlopen") as op:
            with self.assertRaises(N.NavidromeError):
                c.playlists()
            op.assert_not_called()

    def test_not_connected_any_more(self):
        self.login = None
        src = S.Source(S.NAVIDROME, self.url, "Loved", ("p1", "smart"))
        with self.assertRaises(S.SourceError):
            S.tracks(src, self.root)


class Paths(TempDir):
    def test_library_is_the_folder_around_the_collection(self):
        root = os.path.join(self.path("Music"), "DJ Collection")
        os.makedirs(os.path.join(root, "Techno"))
        open(os.path.join(root, "Techno", "x.mp3"), "wb").close()
        self.assertEqual(N.local_paths([("DJ Collection/Techno/x.mp3", "/srv/Music"),
                                        ("DJ Collection/Techno/gone.mp3", "/srv/Music")],
                                       root),
                         [os.path.join(root, "Techno", "x.mp3"),
                          os.path.join(root, "Techno", "gone.mp3")])

    def test_missing_track_stays_under_the_collection(self):
        self.assertEqual(N.local_paths([("A/b.mp3", "")], "/c"), ["/c/A/b.mp3"])


class Addresses(unittest.TestCase):
    def test_normal_url(self):
        self.assertEqual(N.normal_url("isaac"), "http://isaac:4533")
        self.assertEqual(N.normal_url("isaac:8080"), "http://isaac:8080")
        self.assertEqual(N.normal_url("http://isaac:4533/app/#/"), "http://isaac:4533")
        self.assertEqual(N.normal_url("https://music.example.com"), "https://music.example.com")
        self.assertEqual(N.normal_url(""), "")

    def test_tailnet_hosts_skips_offline_devices(self):
        status = {"BackendState": "Running",
                  "Self": {"DNSName": "me.ts.net.", "Online": True},
                  "Peer": {"a": {"DNSName": "isaac.ts.net.", "Online": True},
                           "b": {"DNSName": "", "TailscaleIPs": ["100.1.2.3"], "Online": False}}}
        run = mock.Mock(return_value=mock.Mock(stdout=json.dumps(status)))
        with mock.patch.object(N, "_tailscale_cli", return_value="tailscale"), \
                mock.patch.object(N.subprocess, "run", run):
            self.assertEqual(N.tailnet_hosts(), ["me.ts.net", "isaac.ts.net"])
        with mock.patch.object(N, "_tailscale_cli", return_value=None):
            self.assertIsNone(N.tailnet_hosts())
            self.assertIsNone(N.find_on_tailscale())


if __name__ == "__main__":
    unittest.main()
