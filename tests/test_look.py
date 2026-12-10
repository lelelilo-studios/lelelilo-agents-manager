"""The page's layout and its two looks: a side menu with one view at a time, Glass (the default) and Simple, dark only."""
import json
import os
import re
import shutil
import struct
import subprocess
import sys
import unittest
from html.parser import HTMLParser

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from agents_manager import httpd                      # noqa: E402
from test_server_safety import get, start             # noqa: E402

STATIC = os.path.join(ROOT, "agents_manager", "static")
VIEWS = ["agents", "cloud", "past", "pc", "updates"]
# Every part of the page as it was before the side menu, and the view it lives in now.
HOME = {"agents-card": "agents", "ended-box": "agents",
        "cloud-run": "cloud", "cloud-done": "cloud",
        "past-lost": "past", "past-closed": "past", "keep": "past",
        "tiles": "pc", "disks-card": "pc", "top-card": "pc", "temps-card": "pc", "folders-card": "pc",
        "leftovers-card": "pc", "events-card": "pc",
        "update-card": "updates"}


def text(name):
    with open(os.path.join(STATIC, name), encoding="utf-8") as f:
        return f.read()


class Page(HTMLParser):
    """Which view each element with an id sits in, and what the menu and the phone's bar link to."""
    VOID = {"meta", "link", "img", "input", "br", "hr", "use", "path", "circle", "rect", "line", "polyline", "ellipse"}

    def __init__(self, html):
        super().__init__()
        self.stack, self.where, self.views, self.menu, self.bar, self.count = [], {}, [], [], [], {}
        self.feed(html)

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        inside = [x for x in self.stack if x[1]]
        if tag == "section" and "view" in (a.get("class") or "").split():
            self.views.append((a.get("id"), a.get("data-view"), "hidden" in a))
        if a.get("id"):
            self.count[a["id"]] = self.count.get(a["id"], 0) + 1
            self.where.setdefault(a["id"], []).append(inside[-1][1] if inside else None)
        if a.get("data-view") and tag in ("a", "button"):
            if any(x[2] == "menu" for x in self.stack):
                self.menu.append(a["data-view"])
            if any(x[2] == "tabbar" for x in self.stack):
                self.bar.append(a["data-view"])
        if tag not in self.VOID:
            view = a.get("data-view") if tag == "section" and "view" in (a.get("class") or "").split() else None
            self.stack.append((tag, view, a.get("id")))

    def handle_startendtag(self, tag, attrs):
        if dict(attrs).get("id"):
            self.handle_starttag(tag, attrs)
            if tag not in self.VOID:
                self.stack.pop()

    def handle_endtag(self, tag):
        for i in range(len(self.stack) - 1, -1, -1):
            if self.stack[i][0] == tag:
                del self.stack[i:]
                return


class Views(unittest.TestCase):
    def setUp(self):
        self.page = Page(text("index.html"))

    def test_five_views_and_the_page_opens_on_agents(self):
        self.assertEqual([v[1] for v in self.page.views], VIEWS)
        self.assertEqual([v[0] for v in self.page.views], ["view-" + v for v in VIEWS])
        self.assertEqual([v[2] for v in self.page.views], [False, True, True, True, True])     # drawn before the script runs
        self.assertEqual(self.page.menu, VIEWS)                                               # the side menu, in this order
        self.assertEqual(self.page.bar, ["agents", "cloud", "pc"])                            # the phone's bar: the three in thumb reach
        js = text("app.js")
        self.assertIn('const VIEWS = ["agents", "cloud", "past", "pc", "updates"];', js)
        # The address keeps the view, so reload and Back work; an address the page does not know opens Agents.
        self.assertIn('addEventListener("hashchange"', js)
        self.assertRegex(js, r'VIEWS\.includes\(\w+\) \? \w+ : "agents"')

    def test_every_part_of_the_page_lives_in_exactly_one_view(self):
        for part, view in HOME.items():
            self.assertEqual(self.page.where.get(part), [view], part)
        for part, n in self.page.count.items():
            self.assertEqual(n, 1, part)                                                      # an id is used once
        # The two views with no place in the phone's bar are one tap away from a view that has one.
        self.assertEqual(self.page.where["past-link"], ["agents"])
        self.assertEqual(self.page.where["pc-update"], ["pc"])
        html = text("index.html")
        self.assertRegex(html, r'<a class="fold-link"[^>]*id="past-link"[^>]*href="#past"')
        self.assertRegex(html, r'<a class="fold-link"[^>]*id="pc-update"[^>]*href="#updates"')

    def test_show_in_a_problem_leads_to_a_part_that_exists(self):
        js = text("app.js")
        places = re.search(r"const SECTION = \{(.*?)\};", js, re.S).group(1)
        ids = re.findall(r'\[\s*"[^"]+",\s*"([a-z-]+)"\s*\]', places)
        self.assertGreaterEqual(len(ids), 7)
        for part in ids:
            self.assertIn(part, self.page.where, part)
            self.assertIn(self.page.where[part][0], VIEWS, part)

    def test_the_pc_is_in_sight_from_every_view(self):
        html = text("index.html")
        for prefix in ("pc", "m"):                              # the card at the foot of the menu; the strip on a phone
            for meter in ("cpu", "mem", "gpu", "disk"):
                self.assertEqual(html.count('id="%s-%s"' % (prefix, meter)), 1, (prefix, meter))
                self.assertEqual(html.count('id="%s-%s-fill"' % (prefix, meter)), 1, (prefix, meter))
        self.assertRegex(html, r'<a class="side-pc"[^>]*href="#pc"')
        self.assertRegex(html, r'<a class="m-pc glass"[^>]*href="#pc"')


class Looks(unittest.TestCase):
    def test_the_two_looks(self):
        html = text("index.html")
        self.assertEqual(re.findall(r'<input type="radio" name="look" value="([a-z]+)"', html), ["glass", "simple"])
        look = text("look.js")
        self.assertIn('let look = "glass";', look)                       # a device new to the app
        self.assertIn('look = "simple"', look)                           # one that used it before and never chose
        self.assertIn('localStorage.setItem("lam-look", look)', look)    # worked out once
        for page in ("index.html", "wiki.html"):                         # before the stylesheet: the page never flashes the other look
            head = text(page)
            self.assertLess(head.index('<script src="/look.js"></script>'), head.index('rel="stylesheet"'), page)

    @unittest.skipUnless(shutil.which("node"), "needs node to run the page's script")
    def test_who_gets_which_look(self):
        run = """
          const fs = require("fs");
          const out = {};
          for (const [name, saved] of Object.entries(JSON.parse(process.argv[2]))) {
            const store = new Map(Object.entries(saved));
            globalThis.localStorage = { getItem: (k) => (store.has(k) ? store.get(k) : null), setItem: (k, v) => store.set(k, String(v)) };
            globalThis.document = { documentElement: { dataset: {} } };
            (0, eval)(fs.readFileSync(process.argv[1], "utf8"));
            out[name] = [document.documentElement.dataset.look, store.get("lam-look")];
          }
          globalThis.localStorage = { getItem() { throw new Error("private"); }, setItem() { throw new Error("private"); } };
          globalThis.document = { documentElement: { dataset: {} } };
          (0, eval)(fs.readFileSync(process.argv[1], "utf8"));
          out.private = [document.documentElement.dataset.look, null];
          console.log(JSON.stringify(out));
        """
        cases = {"new": {}, "new, after the copy of old names": {"lam-moved": "1"},
                 "seen before": {"lam-seen": "1765000000", "lam-moved": "1"}, "typed before": {"lam-term-font": "13"},
                 "chose glass": {"lam-look": "glass", "lam-seen": "1"}, "chose simple": {"lam-look": "simple"},
                 "nonsense saved": {"lam-look": "neon"}}
        got = json.loads(subprocess.run(["node", "-e", run, os.path.join(STATIC, "look.js"), json.dumps(cases)],
                                        capture_output=True, text=True, timeout=30, check=True).stdout)
        self.assertEqual(got, {"new": ["glass", "glass"], "new, after the copy of old names": ["glass", "glass"],
                               "seen before": ["simple", "simple"], "typed before": ["simple", "simple"],
                               "chose glass": ["glass", "glass"], "chose simple": ["simple", "simple"],
                               "nonsense saved": ["glass", "glass"], "private": ["glass", None]})

    def test_dark_only(self):
        for sheet in ("app.css", "wiki.css"):
            css = text(sheet)
            for never in ("prefers-color-scheme", "light-dark(", "color-scheme: light"):
                self.assertNotIn(never, css, sheet)
        self.assertIn("color-scheme: dark", text("app.css"))
        for page in ("index.html", "terminal.html", "wiki.html"):
            html = text(page)
            self.assertIn('<meta name="color-scheme" content="dark">', html, page)
            self.assertEqual(html.count('name="theme-color"'), 1, page)
            self.assertNotIn("prefers-color-scheme", html, page)

    def test_the_page_that_asks_for_the_code_is_the_same_glass(self):
        for page in (httpd.LOGIN_PAGE.decode(), httpd.WIKI_LOGIN_PAGE.decode()):
            self.assertIn("<meta name=color-scheme content=dark>", page)
            self.assertIn("<main class='login glass'>", page)
            self.assertLess(page.index("<script src=/look.js></script>"), page.index("<link rel=stylesheet href=/app.css>"))
        for needed in ("/look.js", "/app.css", "/grain.png", "/logo.svg"):       # all it loads, before any code is given
            self.assertIn(needed, httpd.OPEN_FILES)
        look = text("look.js")                        # open to anyone: it must say nothing of the PC, and it asks for nothing
        for never in ("fetch(", "XMLHttpRequest", "/api/"):
            self.assertNotIn(never, look)

    def test_the_wiki_draws_from_the_same_names(self):
        css, base = text("wiki.css"), text("app.css")
        given = set(re.findall(r"(--[a-z0-9-]+)\s*:", css + base))
        self.assertEqual(sorted(set(re.findall(r"var\((--[a-z0-9-]+)\)", css)) - given), [])
        html = text("wiki.html")
        self.assertIn('<header class="wk-top glass float" id="top">', html)       # things scroll under both: the denser glass
        self.assertIn('<nav class="wk-dock glass float" id="dock"', html)

    def test_every_colour_and_size_the_page_uses_is_defined(self):
        """Both looks draw from one set of names: Simple only overrides some. A name used and never given would
        leave something unpainted in both."""
        css = text("app.css")
        given = set(re.findall(r"(--[a-z0-9-]+)\s*:", css)) | set(re.findall(r'@property\s+(--[a-z0-9-]+)', css))
        given |= set(re.findall(r'setProperty\("(--[a-z0-9-]+)"', text("app.js")))
        used_bare = set(re.findall(r"var\((--[a-z0-9-]+)\)", css))          # used with nothing to fall back on
        self.assertEqual(sorted(used_bare - given), [])
        simple = css[css.index("==== the Simple look"):]
        base = css[:css.index("==== the Simple look")]
        for name in set(re.findall(r"^\s*(--[a-z0-9-]+)\s*:", simple, re.M)):     # Simple changes names that exist, it adds none
            self.assertIn(name + ":", base, name)

    def test_simple_is_flat_and_still(self):
        css = text("app.css")
        simple = css[css.index("==== the Simple look"):]
        self.assertNotIn(":root[data-look=\"glass\"]", simple)
        for line in ('.glass::after { content: none; }', "backdrop-filter: none", "transition: none !important; animation: none !important",
                     "--backdrop: none"):
            self.assertIn(line, simple, line)
        self.assertNotRegex(simple, r"backdrop-filter:\s*(blur|saturate)")
        self.assertNotIn("grain.png", simple)
        # Glass itself rests: no animation runs on its own, and the light behind only moves when the PC's level changes.
        self.assertNotIn("infinite", css)
        self.assertNotIn("@keyframes drift", css)

    def test_the_typing_page_takes_the_look_and_keeps_the_terminal_dark(self):
        page = text("terminal.html")
        self.assertLess(page.index('<script src="/look.js"></script>'), page.index('rel="stylesheet"'))
        self.assertIn('<meta name="color-scheme" content="dark">', page)
        self.assertEqual(page.count('name="theme-color"'), 1)
        self.assertIn('<img class="brand-mark" src="/icon.svg"', page)           # the way back carries the mark and its status
        # One colour behind a terminal's text on both of its pages, whatever the look: the page's card and the
        # terminal program's own background are the same.
        card = re.search(r"--term:\s*(#[0-9a-f]{6});", text("app.css")).group(1)
        js = text("terminal.js")
        self.assertIn('const TERM_BG = "%s";' % card, js)
        self.assertIn("{ background: TERM_BG }", js)
        css = text("app.css")
        self.assertRegex(css, r"\.tp-frame, \.tp-view \{[^}]*background: var\(--term\)")
        simple = css[css.index("==== the Simple look"):]
        self.assertNotIn("--term", simple)
        # The pad: seven columns, two rows, one tall gold Enter; in Simple the keys are solid.
        self.assertRegex(css, r"\.tp-pad \{[^}]*grid-template-columns: repeat\(7, minmax\(0, 1fr\)\); grid-template-rows: 46px 46px")
        # Its left column is the mouse wheel as two keys, up over down, and they repeat while held. To a program that
        # asked for the mouse they send what a wheel sends; to any other the arrows, as the terminal does on a PC.
        pad = page[page.index('<div class="tp-pad">'):]
        self.assertEqual(re.findall(r'data-key="([a-z-]+)"', pad),
                         ["wheel-up", "esc", "tab", "pgup", "up", "pgdn", "enter", "wheel-down", "shift-tab", "left", "down", "right"])
        for key in ("wheel-up", "wheel-down"):
            self.assertIn('class="wheel" data-key="%s" data-repeat aria-label="Scroll ' % key, pad)
        self.assertIn('if (mouse && mouse !== "none" && mouse !== "x10") {', js)
        self.assertIn('send(("\\x1b[<" + (up ? 64 : 65) + ";"', js)
        self.assertIn('} else for (let i = 0; i < notches; i++) sendKey(up ? "up" : "down");', js)
        self.assertIn(':root:not([data-look="glass"]) .tp-keys .wheel { background: #', simple)
        # A phone's own keyboard comes up after a tap in the terminal, and only then: until that tap, and again once
        # the keyboard was put away, the terminal's text field asks for none (Android shows it on any tap while a
        # text field has the focus, so every pad key used to open it). Only where there is a touch screen.
        self.assertIn('const TOUCH = navigator.maxTouchPoints > 0 || matchMedia("(pointer: coarse)").matches;', js)
        self.assertIn("const t = term(), field = TOUCH && t && t.textarea;", js)
        self.assertIn('else if (field.getAttribute("inputmode") !== "none") field.setAttribute("inputmode", "none");', js)
        self.assertIn('doc.addEventListener("mousedown", () => {', js)
        self.assertIn('if (!VIEW) visualViewport.addEventListener("resize", watchKeyboard);', js)
        self.assertRegex(css, r"\.tp-keys \.enter \{[^}]*grid-row: span 2;[^}]*var\(--gold-fill\)")
        self.assertIn(':root:not([data-look="glass"]) .tp-keys button { background: #', simple)

    def test_the_grain_is_a_small_file_of_this_app(self):
        srv, _ = start()
        self.addCleanup(srv.server_close)
        self.addCleanup(srv.shutdown)
        status, head, body = get(srv, "/grain.png")
        self.assertEqual(status, 200)
        self.assertIn("Content-Type: image/png", head)
        self.assertEqual(body[:8], b"\x89PNG\r\n\x1a\n")
        self.assertEqual(struct.unpack(">II", body[16:24]), (128, 128))
        self.assertLess(len(body), 16 * 1024)
        self.assertIn("/grain.png", httpd.OPEN_FILES)                    # the page that asks for the code is glass too
        self.assertIn("url(/grain.png)", text("app.css"))


if __name__ == "__main__":
    unittest.main()
