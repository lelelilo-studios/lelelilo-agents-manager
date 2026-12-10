"""A deliberately small, GET-only HTTP server.

Routes are an exact-match table. Nothing a visitor sends reaches a file path or a format string.
The Agents Manager itself only reads. Four routes concern terminals and are held to a stricter access rule:
  /api/terminal      the visitor names a tmux session from the list; the pane to read comes from the
                     monitor's own table, never from the request.
  /api/conversation  earlier turns of the conversation in that session, read from the session's own
                     record. Again only a session name (and where to read) comes from the visitor.
  /tty/...           passed through, unchanged, to the separate terminal service (ttyd) on a private
                     socket. That is where typing happens; the Agents Manager only carries the connection.
  /api/update        the log of the full update of the PC (started through the terminal service), for whoever
                     may view a terminal. Only which run and where to read from come from the visitor.
The wiki of saved links (/wiki/, /api/wiki/...) is read like the dashboard: a visitor names a note only by an id
from the list wiki.py made, and what they search for is only ever compared with the text already read.
"""

import hmac
import os
import re
import select
import socket
import socketserver
import struct
import threading
import time
import zlib

from . import history, hq, procfs, wiki
from .config import STATE_DIR

STATIC_DIR = os.path.join(os.path.dirname(__file__), "static")
STATIC = {
    "/": ("index.html", "text/html; charset=utf-8"),
    "/app.js": ("app.js", "text/javascript; charset=utf-8"),
    "/app.css": ("app.css", "text/css; charset=utf-8"),
    "/look.js": ("look.js", "text/javascript; charset=utf-8"),
    "/nav.js": ("nav.js", "text/javascript; charset=utf-8"),         # the bar of terminals, on the terminal page
    "/tab.js": ("tab.js", "text/javascript; charset=utf-8"),         # the browser tab's icon, on every page
    "/moved.js": ("moved.js", "text/javascript; charset=utf-8"),     # settings a device saved under the app's earlier name
    "/fresh.js": ("fresh.js", "text/javascript; charset=utf-8"),     # an open page notices that the app was updated
    "/logo.svg": ("logo.svg", "image/svg+xml"),                      # the app's mark by itself
    "/favicon.svg": ("logo.svg", "image/svg+xml"),                   # (the address pages opened before the rename ask for)
    "/app-icon.svg": ("app-icon.svg", "image/svg+xml"),              # the mark on a full square, and the sizes phones want
    "/apple-touch-icon.png": ("apple-touch-icon.png", "image/png"),
    "/icon-192.png": ("icon-192.png", "image/png"),
    "/icon-512.png": ("icon-512.png", "image/png"),
    "/grain.png": ("grain.png", "image/png"),                        # the fine grain on glass panels (tools/make-grain.py)
    "/manifest.webmanifest": ("manifest.webmanifest", "application/manifest+json"),      # name and icon on a phone's home screen
    "/terminal": ("terminal.html", "text/html; charset=utf-8"),      # a session you can type in
    "/watch": ("terminal.html", "text/html; charset=utf-8"),         # the same page, view only
    "/terminal.js": ("terminal.js", "text/javascript; charset=utf-8"),
    "/wiki/": ("wiki.html", "text/html; charset=utf-8"),             # the wiki of saved links (wiki.py)
    "/wiki.js": ("wiki.js", "text/javascript; charset=utf-8"),
    "/wiki.css": ("wiki.css", "text/css; charset=utf-8"),
}
WIKI_PAGES = ("/wiki/", "/wiki.js", "/wiki.css")
# What a browser may fetch before the access code is entered: nothing in these says anything about the PC.
OPEN_FILES = ("/app.css", "/look.js", "/logo.svg", "/favicon.svg", "/icon.svg", "/app-icon.svg", "/apple-touch-icon.png",
              "/icon-192.png", "/icon-512.png", "/grain.png", "/manifest.webmanifest")
# The browser tab's icon is the app's mark plus up to two small marks, so a glance at the tab tells both things:
# top right, gold: an agent is waiting for you; bottom right, the PC: an amber triangle (needs attention), a red
# dot (critical) or a grey dot (no data). One template; /icon.svg?pc=ok|warn|crit|none&w=0|1 picks from it.
ICON_RING = "#17130f"
ICON_WAIT = '<circle cx="51" cy="13" r="11" fill="#ffc94a" stroke="%s" stroke-width="4"/>' % ICON_RING
ICON_PC = {
    "ok": "",
    "warn": '<path d="M50 36 62 59H38Z" fill="#f08a24" stroke="%s" stroke-width="4" stroke-linejoin="round"/>' % ICON_RING,
    "crit": '<circle cx="51" cy="51" r="11" fill="#d8605a" stroke="%s" stroke-width="4"/>' % ICON_RING,
    "none": '<circle cx="51" cy="51" r="11" fill="#8e99ae" stroke="%s" stroke-width="4"/>' % ICON_RING,
}


def tab_icons(logo):
    """Every tab icon there is, from the mark's own file: {(pc, waiting): svg bytes}."""
    body, end = logo.strip().rsplit(b"</svg>", 1) if b"</svg>" in logo else (b"<svg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 64 64'>", b"")
    return {(pc, wait): body + mark.encode() + (ICON_WAIT.encode() if wait else b"") + b"</svg>\n"
            for pc, mark in ICON_PC.items() for wait in (False, True)}
NOTE_ID = re.compile(r"^[0-9a-f]{8}$")
SESSION_NAME = re.compile(r"^[A-Za-z0-9_.-]{1,64}$")
# Headers handed on to the terminal service; everything else from the browser is dropped.
TTY_SEND_S = 30            # a terminal connection whose other end takes nothing for this long is closed
TTY_HEADERS = (b"host", b"origin", b"user-agent", b"accept", b"accept-encoding", b"accept-language",
               b"sec-websocket-key", b"sec-websocket-version", b"sec-websocket-protocol", b"sec-websocket-extensions")
REQUEST_LINE = re.compile(rb"^([A-Z]{3,8}) (/[A-Za-z0-9._~/?=&%+-]{0,300}) HTTP/1\.([01])$")
MAX_HEADER_BYTES = 8192
MAX_CONNECTIONS = 64            # an open terminal holds one for as long as it is open
IDLE_TIMEOUT_S = 12
SECURITY_HEADERS = (
    b"X-Content-Type-Options: nosniff\r\n"
    b"Referrer-Policy: no-referrer\r\n"
    b"X-Frame-Options: DENY\r\n"
)
CSP = b"Content-Security-Policy: default-src 'self'; frame-ancestors 'none'; base-uri 'none'; form-action 'self'\r\n"
REASONS = {200: b"OK", 303: b"See Other", 304: b"Not Modified", 400: b"Bad Request", 401: b"Unauthorized",
           403: b"Forbidden", 404: b"Not Found", 405: b"Method Not Allowed", 431: b"Headers Too Large",
           502: b"Bad Gateway"}
PRIVATE_NETS = ((0x0A000000, 0xFF000000), (0xAC100000, 0xFFF00000), (0xC0A80000, 0xFFFF0000),
                (0xA9FE0000, 0xFFFF0000))
LOGIN_PAGE = (b"<!doctype html><html lang=en><meta charset=utf-8>"
              b"<meta name=viewport content='width=device-width, initial-scale=1'><title>Lelelilo Agents Manager</title>"
              b"<meta name=color-scheme content=dark><meta name=theme-color content=#080b12>"
              b"<link rel=icon type=image/svg+xml href=/logo.svg><link rel=apple-touch-icon href=/apple-touch-icon.png>"
              b"<script src=/look.js></script>"                # this device's look, as on every other page
              b"<link rel=stylesheet href=/app.css><main class='login glass'><h1><img class=brand-mark src=/logo.svg width=30 height=30 alt=''>"
              b"Lelelilo Agents Manager</h1>"
              b"<form method=get action=/login><label for=c>Access code</label>"
              b"<input id=c name=code type=password autocomplete=current-password autofocus>"
              b"<button>Open</button></form></main>")
# The same form on the wiki's address; once the code is right, it leads back to the wiki.
WIKI_LOGIN_PAGE = LOGIN_PAGE.replace(b"<button>", b"<input type=hidden name=to value=wiki><button>")


def ip_int(text):
    try:
        return struct.unpack("!I", socket.inet_aton(text))[0]
    except (OSError, struct.error):
        return None


def parse_routes(raw):
    """/proc/net/route -> [(network, mask)] of directly connected IPv4 subnets."""
    nets = []
    for line in raw.decode("ascii", "replace").splitlines()[1:]:
        f = line.split()
        if len(f) < 8:
            continue
        try:
            dest = int.from_bytes(bytes.fromhex(f[1]), "little")
            gateway = int(f[2], 16)
            mask = int.from_bytes(bytes.fromhex(f[7]), "little")
        except ValueError:
            continue
        if gateway == 0 and mask not in (0, 0xFFFFFFFF):
            nets.append((dest, mask))
    return nets


def is_loopback(ip):
    return ip is not None and (ip >> 24) == 127


def client_allowed(client, nets, lan):
    """Loopback always; with LAN access, also private addresses on a subnet this PC is attached to."""
    ip = ip_int(client)
    if ip is None:
        return False
    if is_loopback(ip):
        return True
    if not lan or not any(ip & m == n for n, m in PRIVATE_NETS):
        return False
    return any(ip & mask == net for net, mask in nets)


def lan_addresses():
    """This PC's addresses on directly connected private subnets."""
    out = []
    for net, mask in parse_routes(procfs.read("/proc/net/route", 1 << 14) or b""):
        if not any(net & m == n for n, m in PRIVATE_NETS):
            continue
        try:
            with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
                s.connect((socket.inet_ntoa(struct.pack("!I", net | 1)), 9))   # no packet is sent
                addr = s.getsockname()[0]
        except OSError:
            continue
        if addr not in out and not addr.startswith("127."):
            out.append(addr)
    return out


def host_names(cfg):
    """The extra names from the settings, cleaned up; anything that is not a plain name is left out."""
    names = []
    for h in cfg.get("host_names") or []:
        h = h.strip().lower() if isinstance(h, str) else ""
        if h and h not in names and all(c.isalnum() or c in ".-" for c in h):
            names.append(h)
    return names


def page_urls(cfg):
    port = cfg["port"]
    urls = ["http://localhost:%d" % port]
    if cfg["listen"] == "lan":
        urls.extend("http://%s:%d" % (h, port) for h in host_names(cfg))
        urls.append("http://%s.local:%d" % (socket.gethostname(), port))
        urls.extend("http://%s:%d" % (a, port) for a in lan_addresses())
    return urls


def gzip_bytes(data):
    c = zlib.compressobj(5, zlib.DEFLATED, 31)
    return c.compress(data) + c.flush()


def page_from_before(srv, who, headers):
    """Is this a page asking its regular question, as it was loaded before pages could follow updates?

    Pages now send X-Build with the question and load themselves again when the answer's differs (fresh.js).
    A main page left open from before that knows one thing only: when the answer is 401 it loads itself
    again, which was meant for the access code. So such a page is answered 401: it reloads, gets today's
    code, and is not seen here again.

    It is told apart by what a browser's script sends and other programs do not (a browser's name, a
    language, "any kind of answer"), so a script, curl or an address typed into the address bar is never
    refused. A page says nothing about which page it is (they ask for no Referer), so an old typing page
    looks the same; it ignores the answer and misses one refresh of its tabs. To keep that, and a browser
    that somehow went on running old code, harmless: at most one such answer in 10 seconds to one address,
    and 6 in 10 minutes."""
    if b"x-build" in headers or headers.get(b"accept") != b"*/*" or b"accept-language" not in headers:
        return False
    if not headers.get(b"user-agent", b"").startswith(b"Mozilla/"):
        return False
    # Browsers add these two only on some addresses (this PC, or https). Where they are sent they must fit.
    if headers.get(b"sec-fetch-site", b"same-origin") != b"same-origin" or headers.get(b"sec-fetch-dest", b"empty") != b"empty":
        return False
    now = time.monotonic()
    if len(srv.nudged) > 256:
        srv.nudged.clear()
    seen = srv.nudged.get(who)
    if not seen or now - seen[1] > 600:
        seen = srv.nudged[who] = [0, now, 0.0]          # how many, since when, the last one
    if seen[0] >= 6 or (seen[0] and now - seen[2] < 10):
        return False
    seen[0] += 1
    seen[2] = now
    return True


class Server(socketserver.ThreadingTCPServer):
    allow_reuse_address = True
    daemon_threads = True
    request_queue_size = 32

    def __init__(self, address, cfg, monitor):
        self.cfg = cfg
        self.mon = monitor
        self.port = cfg["port"]
        self.lan = cfg["listen"] == "lan"
        self.code = cfg.get("access_code") or ""
        self.protect_page = cfg.get("protect") == "page"
        self.terminal_view = cfg.get("terminal_view", "local")
        self.terminal_type = cfg.get("terminal_type", "off")
        self.tty_socket = cfg.get("terminal_socket", "")
        self.hq_root = cfg.get("hq_root", "")
        self.hq_web = cfg.get("hq_web", "")
        self.wiki = wiki.Vault(cfg.get("wiki_vault", ""), STATE_DIR)       # read on first use
        # Only this app's own pages may load the terminal service's page (/tty/): they read this key from
        # /api/me, which no other site or port can read, and pass it along. New at every start.
        self.tty_key = os.urandom(16).hex()
        self.cookie = ""
        self.cookies = {}               # cookie name -> the value that lets a device in
        if self.code:
            import hashlib
            self._hmac = hmac
            self.cookie = hmac.new(self.code.encode(), b"lelelilo-agents-manager-cookie", hashlib.sha256).hexdigest()
            # A device that entered the code before the app was renamed (it was "PC Health") holds the cookie
            # of that time. It is still let in, so nobody has to enter the code again because of a new name.
            self.cookies = {"lam": self.cookie,
                            "pch": hmac.new(self.code.encode(), b"pc-health-cookie", hashlib.sha256).hexdigest()}
        self.hostname = socket.gethostname().lower()
        self.host_names = set(host_names(cfg))
        self.slots = threading.BoundedSemaphore(MAX_CONNECTIONS)
        self.nets = []
        self.nets_at = 0.0
        self.static = {}
        for route, (name, ctype) in STATIC.items():
            data = procfs.read(os.path.join(STATIC_DIR, name), 1 << 21) or b""
            self.static[route] = (data, gzip_bytes(data), ctype.encode(), b'"%08x"' % zlib.crc32(data))
        self.icons = {key: (svg, gzip_bytes(svg), b"image/svg+xml", b'"%08x"' % zlib.crc32(svg))
                      for key, svg in tab_icons(self.static["/logo.svg"][0]).items()}
        # The build: a mark of the code this server serves. Every snapshot answer carries it, and a page that
        # sees it change knows the app was updated while it was open, and loads itself again (fresh.js).
        self.build = b"%08x" % zlib.crc32(b"".join(self.static[route][3] for route in sorted(self.static)))
        self.nudged = {}                # address -> [how many, since when, the last one]: see page_from_before
        self._gz = {}                   # range -> (raw bytes object, gzipped)
        super().__init__(address, Handler)

    def connected_nets(self):
        now = time.monotonic()
        if now - self.nets_at > 60 or not self.nets_at:
            self.nets = parse_routes(procfs.read("/proc/net/route", 1 << 14) or b"")
            self.nets_at = now
        return self.nets

    def verify_request(self, request, client_address):
        return client_allowed(client_address[0], self.connected_nets(), self.lan)

    def process_request(self, request, client_address):
        if not self.slots.acquire(blocking=False):
            self.shutdown_request(request)      # too many open connections: refuse rather than queue
            return
        super().process_request(request, client_address)

    def process_request_thread(self, request, client_address):
        try:
            super().process_request_thread(request, client_address)
        finally:
            self.slots.release()

    def handle_error(self, request, client_address):
        pass                                    # a broken connection is not worth a traceback

    def history_gz(self, rng):
        raw = self.mon.history_bytes(rng)
        cached = self._gz.get(rng)
        if cached is None or cached[0] is not raw:
            cached = self._gz[rng] = (raw, gzip_bytes(raw))
        return cached


class Handler(socketserver.StreamRequestHandler):
    timeout = IDLE_TIMEOUT_S

    def handle(self):
        for _ in range(2000):                   # requests per connection
            try:
                line = self.rfile.readline(2050)
            except OSError:
                return
            if not line:
                return
            line = line.rstrip(b"\r\n")
            if not line:
                continue
            headers = self._read_headers()
            if headers is None:
                return self._send(431, b"headers too large\n", close=True)
            m = REQUEST_LINE.match(line)
            if m is None:
                return self._send(400, b"bad request\n", close=True)
            method, target, minor = m.group(1), m.group(2).decode("ascii"), m.group(3)
            if method != b"GET":
                return self._send(405, b"read-only: GET only\n", close=True, extra=b"Allow: GET\r\n")
            keep = minor == b"1" and headers.get(b"connection", b"").lower() != b"close"
            if not self._origin_ok(headers):
                return self._send(403, b"forbidden\n", close=True)
            path, _, query = target.partition("?")
            if not self._route(path, query, headers, keep) or not keep:
                return

    def _read_headers(self):
        headers = {}
        size = 0
        for _ in range(80):
            try:
                line = self.rfile.readline(MAX_HEADER_BYTES + 2)
            except OSError:
                return None
            size += len(line)
            if size > MAX_HEADER_BYTES or not line:
                return None
            line = line.rstrip(b"\r\n")
            if not line:
                return headers
            name, sep, value = line.partition(b":")
            if sep:
                headers[name.strip().lower()] = value.strip()
        return None

    def _origin_ok(self, headers):
        """Refuse requests a web page on another site could be making through the browser."""
        srv = self.server
        allowed = {"localhost", "127.0.0.1", srv.hostname, srv.hostname + ".local",
                   self.request.getsockname()[0]} | srv.host_names

        def host_ok(value):
            host, sep, port = value.lower().rpartition(":")
            if not sep:
                host, port = value.lower(), ""
            return host in allowed and port in ("", str(srv.port))
        host = headers.get(b"host", b"").decode("ascii", "replace")
        if not host_ok(host):
            return False
        origin = headers.get(b"origin")
        if origin is not None:
            o = origin.decode("ascii", "replace")
            if not o.startswith("http://") or not host_ok(o[7:]):
                return False
        return headers.get(b"sec-fetch-site", b"").lower() != b"cross-site"

    def _authorised(self, headers):
        srv = self.server
        if not srv.code or is_loopback(ip_int(self.client_address[0])):
            return True
        for part in headers.get(b"cookie", b"").decode("ascii", "replace").split(";"):
            name, _, value = part.strip().partition("=")
            if name in srv.cookies and srv._hmac.compare_digest(value, srv.cookies[name]):
                return True
        return False

    def _route(self, path, query, headers, keep):
        srv = self.server
        gz_ok = b"gzip" in headers.get(b"accept-encoding", b"")
        if path == "/healthz":
            age = time.time() - srv.mon.snapshot.get("ts", 0)
            return self._send(200, b"ok %d %d\n" % (srv.mon.seq, age), keep=keep, ctype=b"text/plain")
        if path == "/login" and srv.code:
            given, back = "", "/"
            for pair in query.split("&"):
                k, _, v = pair.partition("=")
                if k == "code":
                    # As the browser's form sends it: a space as "+", a symbol as "%26". Compared as sent, a
                    # code with a space or a symbol in it could never match.
                    given = wiki.unquote(v)
                elif k == "to" and v == "wiki":
                    back = "/wiki/"
            if srv._hmac.compare_digest(given.encode(), srv.code.encode()):
                cookie = b"Set-Cookie: lam=%s; HttpOnly; SameSite=Strict; Max-Age=31536000; Path=/\r\nLocation: %s\r\n" \
                    % (srv.cookie.encode(), back.encode())
                return self._send(303, b"", keep=keep, extra=cookie)
            time.sleep(1.0)                     # slow down guessing
            page = WIKI_LOGIN_PAGE if back == "/wiki/" else LOGIN_PAGE
            return self._send(401, page, keep=keep, ctype=b"text/html; charset=utf-8")
        if path == "/api/terminal":
            return self._terminal(query, headers, keep)
        if path == "/api/conversation":
            return self._conversation(query, headers, keep, gz_ok)
        if path == "/api/update":
            return self._update_log(query, headers, keep, gz_ok)
        if path == "/api/me":
            may_type = self._may(srv.terminal_type, headers)
            body = b'{"local":%s,"watch":%d,"type":%d,"wiki":%s,"hq":%s,"k":"%s"}' % (
                b"true" if is_loopback(ip_int(self.client_address[0])) else b"false",
                self._may(srv.terminal_view, headers), may_type,
                b"true" if srv.wiki.present() else b"false",
                b"true" if srv.hq_web and os.path.isfile(os.path.join(os.path.expanduser(srv.hq_web), "index.html")) else b"false",
                srv.tty_key.encode() if may_type == 200 else b"")
            return self._send(200, body, keep=keep, ctype=b"application/json", extra=b"Cache-Control: no-store\r\n")
        if path == "/tty" or path.startswith("/tty/"):
            status = self._may(srv.terminal_type, headers)
            if status != 200:
                return self._send(status, b"terminals are not available to this device\n", keep=keep)
            if path in ("/tty", "/tty/"):
                # The terminal service's page starts whatever its address names (open, close, new, update). A
                # page on another port of this PC could load it in a frame, and the browser would treat that as
                # ours. So the page is only handed out with the key our own pages carry.
                given, rest = "", []
                for pair in query.split("&"):
                    if pair.startswith("k="):
                        given = pair[2:]
                    elif pair:
                        rest.append(pair)
                if not hmac.compare_digest(given.encode("ascii", "replace"), srv.tty_key.encode()):
                    return self._send(403, b"This terminal page is out of date. Reload the page it is in.\n", keep=keep)
                query = "&".join(rest)
            return self._proxy_tty(path + ("?" + query if query else ""), headers)
        if path in ("/terminal", "/watch", "/terminal.js"):
            may_type, may_view = self._may(srv.terminal_type, headers), self._may(srv.terminal_view, headers)
            off = {"/terminal": may_type == 404, "/watch": may_view == 404,
                   "/terminal.js": may_type == 404 and may_view == 404}[path]       # the script serves both pages
            if off:
                return self._send(404, b"not found\n", keep=keep)
        if self.server.protect_page and not self._authorised(headers):
            if path in OPEN_FILES:
                pass                            # the login page needs its stylesheet and the app's mark
            elif path == "/":
                return self._send(401, LOGIN_PAGE, keep=keep, ctype=b"text/html; charset=utf-8")
            elif path in ("/wiki", "/wiki/"):
                return self._send(401, WIKI_LOGIN_PAGE, keep=keep, ctype=b"text/html; charset=utf-8")
            else:
                return self._send(401, b"access code required\n", keep=keep)
        if path == "/api/snapshot":
            # (Only the plain question: the page from before reloads on this answer nowhere else.)
            if not query and page_from_before(srv, self.client_address[0], headers):
                return self._send(401, b"this page is from before an update: load it again\n", keep=keep)
            if query != "peek=1":             # the dashboard is on screen: sample at the fast rate
                srv.mon.viewed(self.client_address[0])
            if query == "rescan=1":           # a terminal was just started, renamed or closed: look again now
                srv.mon.rescan()
            return self._send(200, srv.mon.snapshot_bytes, keep=keep, ctype=b"application/json",
                              extra=b"Cache-Control: no-store\r\nX-Build: " + srv.build + b"\r\n")
        if path == "/api/hq":                 # the agents of the company, for Lelelilo HQ (hq.py)
            srv.mon.viewed(self.client_address[0])
            return self._send(200, srv.mon.hq_bytes(srv.hq_root), keep=keep, ctype=b"application/json",
                              extra=b"Cache-Control: no-store\r\n")
        if path == "/hq":
            return self._send(303, b"", keep=keep, extra=b"Location: /hq/\r\n")
        if path.startswith("/hq/"):
            return self._hq_file(path, headers, keep, gz_ok)
        if path == "/wiki" or path in WIKI_PAGES or path.startswith("/api/wiki/"):
            if not srv.wiki.present():
                return self._send(404, b"the wiki is not set up (wiki_vault)\n", keep=keep)
            if path == "/wiki":
                return self._send(303, b"", keep=keep, extra=b"Location: /wiki/\r\n")
            if path.startswith("/api/wiki/"):
                return self._wiki_api(path, query, headers, keep, gz_ok)
        if path == "/api/history":
            rng = "1h"
            for pair in query.split("&"):
                k, _, v = pair.partition("=")
                if k == "range" and v in history.RANGES:
                    rng = v
            raw, gz = srv.history_gz(rng)
            body, enc = (gz, b"Content-Encoding: gzip\r\n") if gz_ok else (raw, b"")
            return self._send(200, body, keep=keep, ctype=b"application/json",
                              extra=b"Cache-Control: no-store\r\nVary: Accept-Encoding\r\n" + enc)
        entry = srv.static.get(path)
        if path == "/icon.svg":               # the tab's icon: the mark, plus what the query asks for from a fixed set
            want = dict(pair.partition("=")[::2] for pair in query.split("&"))
            entry = srv.icons[(want.get("pc") if want.get("pc") in ICON_PC else "ok", want.get("w") == "1")]
        if entry is not None:
            raw, gz, ctype, etag = entry
            extra = b"Cache-Control: no-cache\r\nVary: Accept-Encoding\r\nETag: " + etag + b"\r\n"
            if headers.get(b"if-none-match") == etag:
                return self._send(304, b"", keep=keep, extra=extra)
            if gz_ok and ctype != b"image/png":           # a PNG is packed already
                return self._send(200, gz, keep=keep, ctype=ctype, extra=extra + b"Content-Encoding: gzip\r\n")
            return self._send(200, raw, keep=keep, ctype=ctype, extra=extra)
        return self._send(404, b"not found\n", keep=keep)

    def _hq_file(self, path, headers, keep, gz_ok):
        """A file of the installed Lelelilo HQ page (read from its folder each time: it is reinstalled often)."""
        got = hq.web_file(self.server.hq_web, path) if self.server.hq_web else None
        if got is None:
            return self._send(404, b"not found\n", keep=keep)
        data, ctype = got
        etag = b'"%08x"' % zlib.crc32(data)
        extra = b"Cache-Control: no-cache\r\nVary: Accept-Encoding\r\nETag: " + etag + b"\r\n"
        if headers.get(b"if-none-match") == etag:
            return self._send(304, b"", keep=keep, extra=extra, csp=hq.CSP)
        # Pictures, fonts, sounds and music are packed already: packing them again on every request costs time
        # and saves nothing.
        if gz_ok and not ctype.startswith(("image/png", "image/jpeg", "font/", "audio/", "video/")):
            return self._send(200, gzip_bytes(data), keep=keep, ctype=ctype.encode(),
                              extra=extra + b"Content-Encoding: gzip\r\n", csp=hq.CSP)
        return self._send(200, data, keep=keep, ctype=ctype.encode(), extra=extra, csp=hq.CSP)

    def _wiki_api(self, path, query, headers, keep, gz_ok):
        """The wiki's notes and its ingest, as JSON (wiki.py)."""
        vault = self.server.wiki
        js = b"application/json; charset=utf-8"
        nostore = b"Cache-Control: no-store\r\n"
        if path == "/api/wiki/index":
            st = vault.get()
            if st is None:
                return self._send(404, b'{"error":"none"}', keep=keep, ctype=js, extra=nostore)
            extra = b"Cache-Control: no-cache\r\nVary: Accept-Encoding\r\nETag: " + st.etag + b"\r\n"
            if headers.get(b"if-none-match") == st.etag:
                return self._send(304, b"", keep=keep, extra=extra)
            if gz_ok:
                if st.index_gz is None:
                    st.index_gz = gzip_bytes(st.index)
                return self._send(200, st.index_gz, keep=keep, ctype=js, extra=extra + b"Content-Encoding: gzip\r\n")
            return self._send(200, st.index, keep=keep, ctype=js, extra=extra)
        if path == "/api/wiki/note":
            nid = wiki.query_value(query, "id")
            body = vault.note_bytes(nid) if NOTE_ID.match(nid) else None
            if body is None:
                return self._send(404, b'{"error":"gone"}', keep=keep, ctype=js, extra=nostore)
        elif path == "/api/wiki/search":
            body = vault.search_bytes(wiki.unquote(wiki.query_value(query, "q"))[:80])
        elif path == "/api/wiki/status":
            body = vault.status_bytes()
        elif path == "/api/wiki/log":
            run, after = wiki.query_value(query, "run")[:15], wiki.query_value(query, "after")
            body = vault.log_bytes(run, int(after) if after.isdigit() and len(after) <= 15 else None)
        else:
            return self._send(404, b"not found\n", keep=keep)
        if gz_ok and len(body) > 2048:
            return self._send(200, gzip_bytes(body), keep=keep, ctype=js, extra=nostore + b"Content-Encoding: gzip\r\n")
        return self._send(200, body, keep=keep, ctype=js, extra=nostore)

    def _may(self, mode, headers):
        """May this client use a terminal feature set to `mode`? -> 200, 401 (enter the code), 403 or 404."""
        if mode == "off":
            return 404
        if is_loopback(ip_int(self.client_address[0])):
            return 200
        if mode != "lan":
            return 403
        if self.server.code and not self._authorised(headers):
            return 401
        return 200

    def _terminal(self, query, headers, keep):
        """The screen of a tmux session, read-only."""
        srv = self.server
        js = b"application/json"
        nostore = b"Cache-Control: no-store\r\n"
        status = self._may(srv.terminal_view, headers)
        if status != 200:
            reason = {404: b"off", 403: b"local", 401: b"code"}[status]
            return self._send(status, b'{"error":"%s"}' % reason, keep=keep, ctype=js, extra=nostore)
        name = ""
        for pair in query.split("&"):
            k, _, v = pair.partition("=")
            if k == "session":
                name = v
        body = srv.mon.terminal(name) if SESSION_NAME.match(name) else None
        if body is None:
            return self._send(404, b'{"error":"gone"}', keep=keep, ctype=js, extra=nostore)
        return self._send(200, body, keep=keep, ctype=js, extra=nostore)

    def _conversation(self, query, headers, keep, gz_ok):
        """Earlier turns of the conversation in a tmux session, for whoever may view that session."""
        srv = self.server
        js = b"application/json"
        nostore = b"Cache-Control: no-store\r\n"
        status = self._may(srv.terminal_view, headers)
        if status != 200:
            reason = {404: b"off", 403: b"local", 401: b"code"}[status]
            return self._send(status, b'{"error":"%s"}' % reason, keep=keep, ctype=js, extra=nostore)
        name, before, after = "", None, None
        for pair in query.split("&"):
            k, _, v = pair.partition("=")
            if k == "session":
                name = v
            elif k in ("before", "after") and v.isdigit() and len(v) <= 15:
                before, after = (int(v), after) if k == "before" else (before, int(v))
        body = srv.mon.conversation(name, before, after) if SESSION_NAME.match(name) else None
        if body is None:
            return self._send(404, b'{"error":"none"}', keep=keep, ctype=js, extra=nostore)
        if gz_ok and len(body) > 2048:
            return self._send(200, gzip_bytes(body), keep=keep, ctype=js, extra=nostore + b"Content-Encoding: gzip\r\n")
        return self._send(200, body, keep=keep, ctype=js, extra=nostore)

    def _update_log(self, query, headers, keep, gz_ok):
        """The log of the PC's full update, from where the page got to."""
        js = b"application/json"
        nostore = b"Cache-Control: no-store\r\n"
        status = self._may(self.server.terminal_view, headers)
        if status != 200:
            reason = {404: b"off", 403: b"local", 401: b"code"}[status]
            return self._send(status, b'{"error":"%s"}' % reason, keep=keep, ctype=js, extra=nostore)
        run, after = "", None
        for pair in query.split("&"):
            k, _, v = pair.partition("=")
            if k == "run" and len(v) <= 15:
                run = v
            elif k == "after" and v.isdigit() and len(v) <= 15:
                after = int(v)
        body = self.server.mon.update_log(run, after)
        if gz_ok and len(body) > 2048:
            return self._send(200, gzip_bytes(body), keep=keep, ctype=js, extra=nostore + b"Content-Encoding: gzip\r\n")
        return self._send(200, body, keep=keep, ctype=js, extra=nostore)

    def _proxy_tty(self, target, headers):
        """Hand the connection to the terminal service and carry bytes both ways until either side closes.

        The service listens on a private socket, so this is the only way in: every request has already
        passed the client-address, Host and Origin checks above.
        """
        upgrade = headers.get(b"upgrade", b"").lower() == b"websocket"
        lines = [b"GET " + target.encode("ascii") + b" HTTP/1.1"]
        lines += [name + b": " + headers[name] for name in TTY_HEADERS if name in headers]
        lines.append(b"Connection: Upgrade\r\nUpgrade: websocket" if upgrade else b"Connection: close")
        up = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        up.settimeout(5)
        try:
            up.connect(self.server.tty_socket)
            up.sendall(b"\r\n".join(lines) + b"\r\n\r\n")
        except OSError:
            up.close()
            return self._send(502, b"The terminal service is not running. Start it with ./install-terminal.sh\n",
                              close=True)
        client = self.request
        # Reads below only happen once select() says there is something to read, so these limits are about
        # sending. A device that stops taking what it is sent (a phone gone to sleep mid-page, a dropped Wi-Fi)
        # used to hold this thread, and one of the terminal service's few places, for good.
        client.settimeout(TTY_SEND_S)
        up.settimeout(TTY_SEND_S)
        idle = 120 if upgrade else 20        # the service pings open terminals every few seconds
        watching = [client, up]
        try:
            while up in watching:
                ready, _, _ = select.select(watching, [], [], idle)
                if not ready:
                    break
                for src in ready:
                    try:
                        data = src.recv(65536)
                    except OSError:
                        data = b""
                    if src is up:
                        if not data:
                            watching.remove(up)           # the service is done: so are we
                            break
                        client.sendall(data)
                    elif data:
                        up.sendall(data)
                    else:
                        # The browser has finished sending; let the reply still in flight arrive.
                        watching.remove(client)
                        try:
                            up.shutdown(socket.SHUT_WR)
                        except OSError:
                            pass
        except OSError:
            pass
        finally:
            up.close()
        return False

    def _send(self, status, body, keep=False, close=False, ctype=b"text/plain; charset=utf-8", extra=b"", csp=CSP):
        keep = keep and not close
        head = b"HTTP/1.1 %d %s\r\nContent-Type: %s\r\nContent-Length: %d\r\nConnection: %s\r\n" % (
            status, REASONS.get(status, b"OK"), ctype, len(body), b"keep-alive" if keep else b"close")
        try:
            self.wfile.write(head + SECURITY_HEADERS + csp + extra + b"\r\n" + body)
            self.wfile.flush()
        except OSError:
            return False
        return keep


def make_server(cfg, monitor):
    host = "0.0.0.0" if cfg["listen"] == "lan" else "127.0.0.1"
    return Server((host, cfg["port"]), cfg, monitor)
