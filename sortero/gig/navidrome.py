"""Playlists straight from a Navidrome server, smart playlists included.

Navidrome keeps playlists made on a phone, and every smart playlist (.nsp),
inside its own database, so the only way to see them as they are now is to ask
it. Sortero uses Navidrome's own web API, the one its web player uses, because
that's the one that gives each track's real path: the Subsonic API makes one up
unless every player is set to report real paths.

  POST /auth/login                      {"username", "password"} -> {"token"}
  GET  /api/playlist                    every playlist; "rules" set = smart
  GET  /api/playlist/<id>/tracks        in playlist order; a smart playlist is
                                        refreshed against its rules first

Requests carry the token in X-ND-Authorization; Navidrome hands back a fresher
one in the same header now and then.

A track's path is relative to its Navidrome library folder, on the server.
Sortero finds the same file under the collection on this computer: the
collection and Navidrome's library are normally the same folder, synced, but
Navidrome's may be the folder around it or one inside it, so leading folders
are dropped from the path until it lands on a file that's here.

The server can be typed in, or found on your Tailscale network: every device
online there is asked, on Navidrome's usual port, whether it's Navidrome.

The address and login are kept in the system's credential store, like the
TIDAL and Spotify logins. Nothing here ever changes anything in Navidrome.
"""
import concurrent.futures, json, os, shutil, subprocess, sys, time
import urllib.error, urllib.parse, urllib.request

from .. import auth, net

PROVIDER = "navidrome"
PORT = 4533
HEADER = "X-ND-Authorization"
LOTS = 100000           # the API pages with _start/_end; one page is plenty
FRESH = 30              # seconds a list of playlists is reused for
DOWN = 60               # seconds an unreachable server isn't asked again for,
                        # so Gig prep doesn't wait on it for every playlist


class NavidromeError(Exception):
    pass


class LoginError(NavidromeError):
    """The server answered, but turned down the username or password."""


# --------------------------------------------------------------- the login
def saved():
    """{"url", "username", "password"} last connected with, or None."""
    d = auth.load_tokens(PROVIDER)
    if isinstance(d, dict) and d.get("url") and d.get("username"):
        return d
    return None


def save(url, username, password):
    auth.save_tokens(PROVIDER, {"url": url, "username": username, "password": password})
    _clients.clear()


def forget():
    auth.forget(PROVIDER)
    _clients.clear()


def normal_url(text):
    """'isaac', 'isaac:4533', 'http://isaac:4533/app/' -> 'http://isaac:4533'."""
    text = (text or "").strip()
    if not text:
        return ""
    if "://" not in text:
        text = "http://" + text
    u = urllib.parse.urlsplit(text)
    host = u.hostname or ""
    if not host:
        return ""
    port = u.port or (None if u.scheme == "https" else PORT)
    netloc = f"[{host}]" if ":" in host else host
    if port and not (u.scheme == "https" and port == 443):
        netloc += f":{port}"
    return f"{u.scheme}://{netloc}"


# --------------------------------------------------------------- the server
def _open(req, timeout):
    if req.full_url.startswith("https:"):
        return net.urlopen(req, timeout=timeout)
    return urllib.request.urlopen(req, timeout=timeout)


def ping(url, timeout=3):
    """The Navidrome version answering at url, or None if it isn't Navidrome."""
    q = urllib.parse.urlencode({"f": "json", "v": "1.16.1", "c": "sortero"})
    try:
        with _open(urllib.request.Request(f"{url}/rest/ping.view?{q}"), timeout) as r:
            d = json.loads(r.read().decode("utf-8", "replace")).get("subsonic-response", {})
    except (OSError, ValueError, AttributeError):
        return None
    if str(d.get("type", "")).lower() != "navidrome":
        return None
    return d.get("serverVersion") or "?"


class Client:
    def __init__(self, url, username, password, timeout=15):
        self.url, self.username, self.password = url.rstrip("/"), username, password
        self.timeout, self.token = timeout, None
        self._down = None               # (until, message) after failing to reach it
        self._listing = None            # (when, playlists)

    def login(self):
        body = json.dumps({"username": self.username, "password": self.password}).encode()
        req = urllib.request.Request(f"{self.url}/auth/login", data=body, method="POST",
                                     headers={"Content-Type": "application/json"})
        try:
            with _open(req, self.timeout) as r:
                self.token = json.loads(r.read()).get("token")
        except urllib.error.HTTPError as e:
            if e.code in (401, 403):
                raise LoginError("Navidrome turned down that username or password.") from e
            raise NavidromeError(f"Navidrome at {self.url} answered {e.code} {e.reason}.") from e
        except ValueError as e:
            raise NavidromeError(f"{self.url} didn't log in like Navidrome does.") from e
        except OSError as e:
            raise self._went_down(e) from e
        if not self.token:
            raise NavidromeError(f"{self.url} didn't log in like Navidrome does.")

    def _unreachable(self, e):
        why = getattr(e, "reason", None) or e
        return (f"Couldn't reach Navidrome at {self.url} ({why}). If it's on your "
                f"Tailscale network, check Tailscale is connected on this computer.")

    def _check_up(self):
        if self._down and time.monotonic() < self._down[0]:
            raise NavidromeError(self._down[1])
        self._down = None

    def _went_down(self, e):
        msg = self._unreachable(e)
        self._down = (time.monotonic() + DOWN, msg)
        return NavidromeError(msg)

    def get(self, path, params=None, again=True):
        self._check_up()
        if not self.token:
            self.login()
        q = "?" + urllib.parse.urlencode(params) if params else ""
        req = urllib.request.Request(f"{self.url}{path}{q}",
                                     headers={HEADER: f"Bearer {self.token}",
                                              "Accept": "application/json"})
        try:
            with _open(req, self.timeout) as r:
                fresh = r.headers.get(HEADER)
                if fresh:
                    self.token = fresh.removeprefix("Bearer ").strip()
                return json.loads(r.read())
        except urllib.error.HTTPError as e:
            if e.code == 401 and again:         # the token ran out: log in again
                self.token = None
                return self.get(path, params, again=False)
            if e.code == 404:
                return None
            raise NavidromeError(f"Navidrome at {self.url} answered {e.code} {e.reason}.") from e
        except ValueError as e:
            raise NavidromeError(f"{self.url} didn't answer like Navidrome does.") from e
        except OSError as e:
            raise self._went_down(e) from e

    def playlists(self, fresh=False):
        """[{"id", "name", "songCount", "smart", "duration", "changed"}] by name.
        duration and changed (when the server last changed it) say whether
        its tracks changed without asking for them. Reused for a few
        seconds unless `fresh`, since Gig prep counts every playlist's tracks."""
        if not fresh and self._listing and time.monotonic() - self._listing[0] < FRESH:
            return self._listing[1]
        rows = self.get("/api/playlist", {"_start": 0, "_end": LOTS,
                                          "_sort": "name", "_order": "ASC"}) or []
        found = [{"id": p["id"], "name": p.get("name") or "Untitled",
                 "songCount": p.get("songCount") or 0, "smart": bool(p.get("rules")),
                  "duration": p.get("duration") or 0,
                  "changed": p.get("evaluatedAt") or p.get("updatedAt") or ""}
                for p in rows if isinstance(p, dict) and p.get("id")]
        self._listing = (time.monotonic(), found)
        return found

    def tracks(self, playlist_id):
        """[(path in its library, library folder on the server)] in playlist
        order, or None if the playlist has been deleted."""
        rows = self.get(f"/api/playlist/{urllib.parse.quote(playlist_id)}/tracks",
                        {"_start": 0, "_end": LOTS, "_sort": "id", "_order": "ASC"})
        if rows is None:
            return None
        return [(t["path"], t.get("libraryPath") or "") for t in rows
                if isinstance(t, dict) and t.get("path")]


_clients = {}


def client(url=None):
    """A logged-in Client for the saved login (kept for the session, so a
    survey of twenty playlists logs in once)."""
    d = saved()
    if not d or (url and normal_url(url) != normal_url(d["url"])):
        raise NavidromeError("Sortero isn't connected to that Navidrome any more. "
                             "Connect again from Gig prep: Add playlists… → From Navidrome….")
    key = (d["url"], d["username"])
    c = _clients.get(key)
    if c is None or c.password != d.get("password"):
        c = _clients[key] = Client(d["url"], d["username"], d.get("password") or "")
    return c


# ------------------------------------------------- server paths, local files
def _parts(path, library):
    p = path.replace("\\", "/")
    lib = (library or "").replace("\\", "/").rstrip("/")
    if lib and p.startswith(lib + "/"):
        p = p[len(lib) + 1:]
    return [x for x in p.split("/") if x and x != "."]


def local_paths(found, root):
    """Where each (path, library) from the server is in the collection at root.
    One that can't be found keeps its full path under root, so it's reported
    missing like any other."""
    out, drop = [], None            # how many leading folders to drop, once known
    for path, library in found:
        parts = _parts(path, library)
        if not parts:
            continue
        tries = ([drop] if drop is not None else []) + [
            k for k in range(len(parts)) if k != drop]
        for k in tries:
            p = os.path.join(root, *parts[k:])
            if os.path.exists(p):
                drop = k
                break
        else:
            p = os.path.join(root, *parts[drop or 0:])
        out.append(os.path.normpath(p))
    return out


# --------------------------------------------------------------- Tailscale
def _tailscale_cli():
    found = shutil.which("tailscale")
    if found:
        return found
    for p in ("/Applications/Tailscale.app/Contents/MacOS/Tailscale",
              r"C:\Program Files\Tailscale\tailscale.exe"):
        if os.path.isfile(p):
            return p
    return None


def tailnet_hosts():
    """Names of this computer and the devices online on its Tailscale network,
    or None when Tailscale isn't installed or isn't connected."""
    cli = _tailscale_cli()
    if not cli:
        return None
    try:
        r = subprocess.run([cli, "status", "--json"], capture_output=True, text=True,
                           timeout=10, **({"creationflags": 0x08000000}
                                          if sys.platform == "win32" else {}))
        d = json.loads(r.stdout)
    except (OSError, subprocess.SubprocessError, ValueError):
        return None
    if d.get("BackendState") not in (None, "Running"):
        return None
    hosts = []
    for node in [d.get("Self") or {}, *(d.get("Peer") or {}).values()]:
        if not isinstance(node, dict) or node.get("Online") is False:
            continue
        name = (node.get("DNSName") or "").rstrip(".")
        ips = node.get("TailscaleIPs") or []
        host = name or (ips[0] if ips else "")
        if host and host not in hosts:
            hosts.append(host)
    return hosts


def find_on_tailscale():
    """[(url, version)] for every Navidrome on the Tailscale network, or None
    when Tailscale isn't running here."""
    hosts = tailnet_hosts()
    if hosts is None:
        return None
    urls = [normal_url(h) for h in hosts]
    with concurrent.futures.ThreadPoolExecutor(max_workers=16) as pool:
        versions = list(pool.map(lambda u: ping(u, timeout=3), urls))
    return [(u, v) for u, v in zip(urls, versions) if v]


def web_link(url, playlist_id):
    """The playlist in Navidrome's web player."""
    return f"{url.rstrip('/')}/app/#/playlist/{urllib.parse.quote(playlist_id)}/show"
