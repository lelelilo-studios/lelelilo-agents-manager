"""The README and the pages in docs/: their links lead somewhere, and what they list is what the code has."""

import os
import re
import unittest

from agents_manager import config

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PAGES = ["README.md"] + sorted("docs/" + n for n in os.listdir(os.path.join(ROOT, "docs")) if n.endswith(".md"))
LINK = re.compile(r"\]\(([^)\s]+)\)|(?:src|href)=\"([^\"]+)\"")


def text(name):
    with open(os.path.join(ROOT, name), encoding="utf-8") as f:
        return f.read()


def anchors(page):
    """The anchors GitHub gives a page's headings."""
    out = set()
    for line in text(page).splitlines():
        m = re.match(r"^#{1,6}\s+(.*)$", line)
        if m:
            words = re.sub(r"[`*]", "", m.group(1)).strip().lower()
            out.add(re.sub(r"[^a-z0-9 _-]", "", words).replace(" ", "-"))
    return out


class Docs(unittest.TestCase):
    def test_the_pages_are_there(self):
        for name in ("AGENT_SETUP", "ARCHITECTURE", "CLOUD", "HQ", "SECURITY", "SETTINGS", "TERMINALS", "UPDATER", "WIKI"):
            self.assertIn("docs/%s.md" % name, PAGES)
            self.assertIn("docs/%s.md" % name, text("README.md"), name)       # each is reachable from the README

    def test_every_link_leads_somewhere(self):
        seen = 0
        for page in PAGES:
            body = re.sub(r"```.*?```", "", text(page), flags=re.S)            # not what a code block shows
            for a, b in LINK.findall(body):
                target = a or b
                if re.match(r"^(https?:|mailto:)", target):
                    continue
                path, _, anchor = target.partition("#")
                path = path.split("?")[0]
                full = os.path.normpath(os.path.join(os.path.dirname(page), path)) if path else page
                if full in ("docs/tutorial.mp4", "docs/tutorial.en.vtt", "docs/tutorial-preview.webp"):
                    continue                                                    # the video is kept in the public copy only
                self.assertTrue(os.path.exists(os.path.join(ROOT, full)), "%s links to %s, which is not there" % (page, target))
                if anchor and full.endswith(".md"):
                    self.assertIn(anchor, anchors(full), "%s links to %s: no such heading" % (page, target))
                seen += 1
        self.assertGreater(seen, 40)

    def test_every_setting_is_listed(self):
        page, example = text("docs/SETTINGS.md"), text("config.example.toml")
        for key, default in config.DEFAULTS.items():
            if key == "thresholds":
                for rule, pair in default.items():
                    self.assertIn("| `%s` | `%s` |" % (rule, str(pair).replace("'", '"')), page, rule)
                    self.assertRegex(example, r"(?m)^%s = " % rule)
            else:
                self.assertIn("| `%s` |" % key, page, key)
                self.assertRegex(example, r"(?m)^%s = " % key)

    def test_the_services_and_commands_named_are_real(self):
        everything = "\n".join(text(p) for p in PAGES)
        for unit in set(re.findall(r"\b(lelelilo-agents-manager(?:-[a-z]+)?)\.service\b", everything)):
            self.assertTrue(os.path.isfile(os.path.join(ROOT, unit + ".service")), unit)
        with open(os.path.join(ROOT, "agents_manager", "__main__.py")) as f:
            main = f.read()
        for cmd in set(re.findall(r"python3 -m agents_manager ([a-z-]+)", everything)):
            self.assertIn('"%s"' % cmd, main, cmd)
        for script in set(re.findall(r"(?<![\w/])\./((?:install|uninstall)[a-z-]*\.sh)", everything)):
            self.assertTrue(os.path.isfile(os.path.join(ROOT, script)), script)

    def test_the_pictures_show_made_up_names_only(self):
        """The pictures are binary, so the names check cannot read them: say here what each was made from."""
        for name in sorted(os.listdir(os.path.join(ROOT, "docs", "img"))):
            self.assertIn(name, ("agents-desktop.webp", "agents-phone.webp", "this-pc-desktop.webp", "simple-desktop.webp",
                                 "typing-phone.webp", "typing-phone-more.webp", "terminal-desktop.webp"),
                          "%s: a new picture. Make it from made-up data, look at it, then list it here." % name)


if __name__ == "__main__":
    unittest.main()
