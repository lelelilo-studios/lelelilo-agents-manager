"""The app was called PC Health. What must survive the new name: files written under the old one are still read,
what a device remembers is carried over, names that have to agree across files do, and the one-time move on a PC
that had the old app (tools/migrate-from-pc-health.sh) loses nothing and can be undone."""
import os
import re
import shutil
import subprocess
import tempfile
import unittest

from agents_manager import config, folders, history, httpd, saved, updates, wiki
from test_server_safety import ROOT, get, start

STATIC = os.path.join(ROOT, "agents_manager", "static")
SCRIPT = os.path.join(ROOT, "tools", "migrate-from-pc-health.sh")
BEFORE = re.compile(r"(?i)pc[-_ ]?health|\bpch\b|pch[-_][a-z0-9]|pch[0-9]")
# The only places that may still say the earlier name: each reads something written under it, or moves it.
SAYS_THE_OLD_NAME = {"agents_manager/saved.py", "agents_manager/history.py", "agents_manager/updates.py", "agents_manager/httpd.py",
                     "agents_manager/static/moved.js", "terminal/attach.sh", "install-updater.sh", "tools/migrate-from-pc-health.sh",
                     "README.md", "tests/test_renamed.py", "tests/test_server_safety.py"}


def text(*path):
    with open(os.path.join(ROOT, *path), encoding="utf-8") as f:
        return f.read()


class OldFiles(unittest.TestCase):
    A = "0a1b2c3d-1111-4222-8333-444455556666"

    def test_a_list_saved_under_the_old_name_is_read_and_the_new_marker_is_written(self):
        rows = [{"name": "work", "sid": self.A, "model": "opus[1m]", "folder": "/home/me/Projects/work"},
                {"name": "plain", "sid": "", "model": "", "folder": "/home/me"}]
        new = saved.dump(rows, 1791330000)
        self.assertTrue(new.startswith(b"lam-saved-terminals\t1\t"))
        old = new.replace(b"lam-saved-terminals", b"pch-saved-terminals", 1)
        self.assertEqual(saved.parse(old), saved.parse(new))
        self.assertEqual(saved.parse(old)["rows"], rows)
        # Through the file, as the monitor and the terminal service's commands use it: an old list is not taken
        # for "no list", so changing it keeps the other rows, and what is written back carries the new marker.
        with tempfile.TemporaryDirectory() as d:
            path = os.path.join(d, "saved-terminals.tsv")
            with open(path, "wb") as f:
                f.write(old)
            self.assertEqual(saved.load(path)["rows"], rows)
            self.assertTrue(saved.forget("plain", path))
            with open(path, "rb") as f:
                after = f.read()
            self.assertTrue(after.startswith(b"lam-saved-terminals\t1\t"))
            self.assertEqual(saved.parse(after)["rows"], rows[:1])
        self.assertIsNone(saved.parse(new.replace(b"lam-saved-terminals", b"abc-saved-terminals", 1)))

    def test_history_written_under_the_old_name_is_read(self):
        h = history.History()
        for i in range(120):
            h.push(1_700_000_000 + i * 60, "cpu_busy_pct", i % 100)
        new = h.dump()
        self.assertEqual(new[:4], b"LAM1")
        old = b"PCH1" + new[4:]
        again = history.History()
        self.assertEqual(again.load(old), history.History().load(new))
        self.assertGreater(again.load(old), 0)
        self.assertEqual(again.ring("cpu_busy_pct", "24h").value_at(1_700_000_000 + 119 * 60), 119 % 100)
        self.assertEqual(again.dump()[:4], b"LAM1")
        self.assertEqual(history.History().load(b"XYZ1" + new[4:]), 0)

    def test_the_last_update_and_the_last_ingest_are_still_shown(self):
        run = "id\t20261209-094849\npid\t7940\nstarted\t1796820529\n"
        for old, new, magic in (("pch-update-run", "lam-update-run", None), ("pch-wiki-run", "lam-wiki-run", wiki.RUN_MAGIC)):
            args = () if magic is None else (magic,)
            got = updates.parse_run((new + "\t1\n" + run).encode(), *args)
            self.assertEqual(got["id"], "20261209-094849")
            self.assertEqual(updates.parse_run((old + "\t1\n" + run).encode(), *args), got)
            self.assertIsNone(updates.parse_run((old + "\t2\n" + run).encode(), *args))
        self.assertIsNone(updates.parse_run(("pch-wiki-run\t1\n" + run).encode()))          # one kind is not taken for the other
        steps = "a\tA\tok\t3\tfine\n"
        self.assertEqual(updates.parse_steps(("pch-update-steps\t1\n" + steps).encode()), updates.parse_steps(("lam-update-steps\t1\n" + steps).encode()))
        self.assertEqual(len(updates.parse_steps(("pch-update-steps\t1\n" + steps).encode())), 1)
        # What the scripts write now carries the new markers.
        self.assertIn("printf 'lam-update-steps\\t1\\n'", text("updater", "update-pc.sh"))
        self.assertIn("printf 'lam-update-run\\t1\\n'", text("updater", "update-pc.sh"))
        self.assertIn("printf 'lam-wiki-run\\t1\\n'", text("wiki", "ingest.sh"))

    def test_a_device_that_entered_the_code_before_is_still_let_in(self):
        import hashlib
        import hmac
        srv, _ = start({"access_code": "open-sesame", "protect": "page"})
        self.addCleanup(srv.server_close)
        self.addCleanup(srv.shutdown)
        old = hmac.new(b"open-sesame", b"pc-health-cookie", hashlib.sha256).hexdigest()
        self.assertEqual(srv.cookies, {"lam": srv.cookie, "pch": old})
        self.assertNotEqual(old, srv.cookie)

        def let_in(cookie):
            h = httpd.Handler.__new__(httpd.Handler)
            h.server, h.client_address = srv, ("192.168.1.50", 5000)
            return httpd.Handler._authorised(h, {b"cookie": cookie.encode()} if cookie else {})

        self.assertTrue(let_in("lam=" + srv.cookie))
        self.assertTrue(let_in("other=1; pch=" + old))
        for wrong in ("", "pch=" + srv.cookie, "lam=" + old, "pch=", "lam=x", "abc=" + old):
            self.assertFalse(let_in(wrong), wrong)
        self.assertIn("Set-Cookie: lam=%s; HttpOnly" % srv.cookie, get(srv, "/login?code=open-sesame")[1])      # what is set now is the new one


class WhatADeviceRemembers(unittest.TestCase):
    def test_every_saved_choice_is_copied_once_and_none_is_deleted(self):
        used = set()
        for name in sorted(os.listdir(STATIC)):
            if name.endswith(".js") and name != "moved.js":
                used |= set(re.findall(r'"(lam-[a-z-]+)"', text("agents_manager", "static", name)))
        self.assertGreaterEqual(len(used), 7)
        moved = text("agents_manager", "static", "moved.js")
        keys = re.search(r"for \(const key of \[([^\]]*)\]\)", moved).group(1)
        self.assertEqual({"lam-" + k for k in re.findall(r'"([a-z-]+)"', keys)}, used)
        self.assertIn('localStorage.getItem("pch-" + key)', moved)
        self.assertIn('localStorage.getItem("lam-" + key) === null', moved)                # a choice made since is not overwritten
        for never in ("removeItem", ".clear(", "sessionStorage", "document.cookie"):
            self.assertNotIn(never, moved)
        # It runs before anything reads a saved choice: first of the page's scripts, on every page.
        for page in ("index.html", "terminal.html", "wiki.html"):
            scripts = re.findall(r'<script src="([^"]+)"', text("agents_manager", "static", page))
            self.assertEqual(scripts[0], "/moved.js", page)
        srv, _ = start()
        self.addCleanup(srv.server_close)
        self.addCleanup(srv.shutdown)
        self.assertEqual(get(srv, "/moved.js")[0], 200)


class NamesThatMustAgree(unittest.TestCase):
    NAME = "lelelilo-agents-manager"

    def test_the_old_names_are_gone_except_where_old_things_are_read(self):
        files = subprocess.run(["git", "ls-files"], cwd=ROOT, capture_output=True, text=True).stdout.split()
        self.assertGreater(len(files), 40)
        says = set()
        for name in files:
            if name != "tools/migrate-from-pc-health.sh":          # named after what it moves away from
                self.assertIsNone(BEFORE.search(name), name)
            try:
                if BEFORE.search(text(name)):
                    says.add(name)
            except (UnicodeDecodeError, FileNotFoundError):
                continue
        self.assertEqual(says - SAYS_THE_OLD_NAME, set())

    def test_answers_from_the_terminal_service_are_read_by_the_same_words(self):
        attach, main = text("terminal", "attach.sh"), text("agents_manager", "__main__.py")
        self.assertIn('printf \'LAM-OK %s\\n\'', attach)
        self.assertIn('printf \'LAM-ERROR %s\\n\'', attach)
        self.assertIn('"LAM-OK" if worked else "LAM-ERROR"', main)
        self.assertIn("/LAM-(OK|ERROR) ([^\\r\\n]*)\\r?\\n/", text("agents_manager", "static", "app.js"))
        self.assertIn("LAM-(OK|ERROR) ([^\\r\\n]*)\\r?\\n/", text("agents_manager", "static", "wiki.js"))
        for name in ("app.js", "wiki.js", "terminal.js"):
            self.assertNotIn("PCH-", text("agents_manager", "static", name))

    def test_each_unit_is_looked_up_under_the_name_it_is_started_with(self):
        attach = text("terminal", "attach.sh")
        started = set(re.findall(r"--unit=([a-z-]+)(?=[ \"])", attach))
        self.assertEqual(started, {self.NAME + "-wiki-ingest", self.NAME + "-update"})
        for unit in started:
            self.assertIn("systemctl --user is-active --quiet %s.service" % unit, attach)
        self.assertEqual(set(re.findall(r"is-active --quiet ([a-z-]+)\.service", attach)), started)
        self.assertIn('--unit="%s-tmux-$$"' % self.NAME, attach)
        # The three services: the files here, what the installers copy, what the uninstaller removes.
        units = [self.NAME + ".service", self.NAME + "-terminal.service", self.NAME + "-restore.service"]
        for unit in units:
            self.assertTrue(os.path.isfile(os.path.join(ROOT, unit)), unit)
            self.assertIn("/" + unit, text("uninstall.sh"))
        self.assertIn('"$HERE/%s" > "$UNIT_DIR/%s"' % (units[0], units[0]), text("install.sh"))
        self.assertIn('UNIT="$HOME/.config/systemd/user/%s"' % units[1], text("install-terminal.sh"))
        self.assertIn('RESTORE_UNIT="$HOME/.config/systemd/user/%s"' % units[2], text("install-terminal.sh"))
        self.assertEqual(config.AT_LOGIN_UNIT, os.path.expanduser("~/.config/systemd/user/" + units[2]))
        self.assertIn("-m agents_manager", text(units[0]))
        self.assertTrue(os.path.isdir(os.path.join(ROOT, "agents_manager")))
        self.assertEqual(folders.WORKER[-2:], ["-m", "agents_manager.dirscan"])
        self.assertIn("Environment=LAM_SCAN_GROUP=own", text(units[0]))
        self.assertIn('os.environ.get("LAM_SCAN_GROUP") == "own"', text("agents_manager", "folders.py"))

    def test_settings_state_and_the_login_switch_are_in_one_place(self):
        self.assertEqual(config.CONFIG_PATH, os.path.expanduser("~/.config/%s/config.toml" % self.NAME))
        self.assertEqual(config.STATE_DIR, os.path.expanduser("~/.local/state/" + self.NAME))
        self.assertEqual(config.AT_LOGIN_FLAG, config.STATE_DIR + "/restore-at-login")
        self.assertIn("ConditionPathExists=%%h/.local/state/%s/restore-at-login" % self.NAME, text(self.NAME + "-restore.service"))
        self.assertIn('AT_LOGIN="$HOME/.local/state/%s/restore-at-login"' % self.NAME, text("terminal", "attach.sh"))
        self.assertEqual(saved.PATH, config.STATE_DIR + "/saved-terminals.tsv")
        self.assertIn('"$HOME/.local/state/%s/saved-terminals.tsv"' % self.NAME, text("terminal", "attach.sh"))

    def test_the_root_helper_has_one_address(self):
        installer, run = text("install-updater.sh"), text("updater", "update-pc.sh")
        self.assertEqual(updates.INSTALLED, "/usr/local/sbin/%s-update-system" % self.NAME)
        self.assertEqual(updates.RULE, "/etc/sudoers.d/%s-update" % self.NAME)
        self.assertIn("TARGET=" + updates.INSTALLED + "\n", installer)
        self.assertRegex(installer, r"(?m)^RULE=%s\s" % re.escape(updates.RULE))
        self.assertIn('ROOT_CMD="${LAM_UPDATE_ROOT_CMD:-%s}"' % updates.INSTALLED, run)
        # The helper installed under the old name is taken away by the same run, and by --remove: a root program
        # with a sudo rule that nothing uses any more does not stay behind.
        self.assertIn("BEFORE=(/etc/sudoers.d/pc-health-update /usr/local/sbin/pc-health-update-system)", installer)
        self.assertIn('rm -f -- "$RULE" "$RULE.new" "$TARGET" "${BEFORE[@]}"', installer)
        self.assertIn('for old in "${BEFORE[@]}"; do', installer)


SYSTEMCTL = r"""#!/bin/bash
# A stand-in for systemctl: notes what it was asked, and keeps two lists (enabled, active).
echo "$*" >> "$STUB/log"
[[ "$1" == --user ]] && shift
cmd="$1"; shift || true
names=(); for a in "$@"; do [[ "$a" == -* ]] || names+=("$a"); done
has() { grep -qxF -- "$2" "$STUB/$1" 2>/dev/null; }
add() { has "$1" "$2" || echo "$2" >> "$STUB/$1"; }
del() { [[ -f "$STUB/$1" ]] || return 0; grep -vxF -- "$2" "$STUB/$1" > "$STUB/$1.new" || true; mv "$STUB/$1.new" "$STUB/$1"; }
case "$cmd" in
  is-active) for n in "${names[@]}"; do has active "$n" || exit 3; done ;;
  is-enabled) for n in "${names[@]}"; do has enabled "$n" || exit 1; done ;;
  stop) for n in "${names[@]}"; do del active "$n"; done ;;
  start|restart) for n in "${names[@]}"; do add active "$n"; done ;;
  enable) for n in "${names[@]}"; do add enabled "$n"; done ;;
  disable) for n in "${names[@]}"; do del enabled "$n"; done ;;
esac
exit 0
"""
GSETTINGS = r"""#!/bin/bash
echo "gsettings $*" >> "$STUB/log"
case "$1" in
  get) cat "$STUB/favorites" ;;
  set) printf '%s\n' "$4" > "$STUB/favorites" ;;
esac
"""
TTYD = '#!/bin/bash\necho "ttyd 1.7.4: --writable --check-origin --url-arg --base-path --interface"\n'
SUDO = '#!/bin/bash\necho "sudo $*" >> "$STUB/log"\nexit 1\n'
OLD_UNITS = ["pc-health.service", "pc-health-terminal.service", "pc-health-restore.service", "pc-health-notify.service"]


class TheMove(unittest.TestCase):
    """tools/migrate-from-pc-health.sh, in a home folder of its own with stand-ins for systemctl, gsettings, ttyd
    and sudo: none of your services, settings or files is read or touched. The page it checks at the end is a
    test server in this process."""

    A = "0a1b2c3d-1111-4222-8333-444455556666"

    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="lam-move-")
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.srv, _ = start()
        self.addCleanup(self.srv.server_close)
        self.addCleanup(self.srv.shutdown)
        self.home, self.stub = self.tmp + "/home", self.tmp + "/stub"
        self.units = self.home + "/.config/systemd/user"
        self.apps = self.home + "/.local/share/applications"
        self.cfg, self.state = self.home + "/.config/pc-health", self.home + "/.local/state/pc-health"
        self.new_cfg, self.new_state = self.home + "/.config/lelelilo-agents-manager", self.home + "/.local/state/lelelilo-agents-manager"
        self.backup = self.tmp + "/backup"
        for d in (self.units, self.apps, self.cfg, self.state + "/update", self.stub + "/bin", self.tmp + "/proc/4242", self.tmp + "/run"):
            os.makedirs(d)
        self.put(self.cfg + "/config.toml", "# PC Health settings. A copy lives in ~/.config/pc-health/config.toml\n"
                 "# After changing this file:  systemctl --user restart pc-health\nport = %d\nlisten = \"local\"\n"
                 "wiki_vault = \"~/.config/pc-health/notes\"\n" % self.srv.port)
        self.saved = ("pch-saved-terminals\t1\t1791330000\nwork\t%s\topus[1m]\t/home/me/Projects/work\nplain\t-\t-\t/home/me\n" % self.A).encode()
        self.put(self.state + "/saved-terminals.tsv", self.saved)
        self.put(self.state + "/closed-terminals.tsv", b"pch-saved-terminals\t1\t1791330001\ngone\t-\t-\t/home/me\n")
        h = history.History()
        for i in range(90):
            h.push(1_700_000_000 + i * 60, "cpu_busy_pct", i)
        self.history = b"PCH1" + h.dump()[4:]
        self.put(self.state + "/history.bin", self.history)
        self.put(self.state + "/update/run.tsv", "pch-update-run\t1\nid\t20261209-094849\n")
        for unit in OLD_UNITS:
            self.put(self.units + "/" + unit, "[Service]\nWorkingDirectory=/somewhere/PC-health\n# %s\n" % unit)
        self.put(self.apps + "/pc-health.desktop", "[Desktop Entry]\nName=PC Health\n")
        self.put(self.tmp + "/proc/4242/cgroup", "0::/user.slice/user-1000.slice/user@1000.service/app.slice/pc-health-tmux-99.service\n")
        for name, body in (("systemctl", SYSTEMCTL), ("gsettings", GSETTINGS), ("ttyd", TTYD), ("sudo", SUDO)):
            self.put(self.stub + "/bin/" + name, body)
            os.chmod(self.stub + "/bin/" + name, 0o755)
        self.put(self.stub + "/enabled", "pc-health.service\npc-health-terminal.service\n")
        self.put(self.stub + "/active", "pc-health.service\npc-health-terminal.service\n")
        self.put(self.stub + "/favorites", "['firefox.desktop', 'pc-health.desktop', 'org.gnome.Nautilus.desktop']\n")
        self.put(self.stub + "/log", "")
        self.env = dict(os.environ, HOME=self.home, STUB=self.stub, PATH=self.stub + "/bin:" + os.environ["PATH"],
                        XDG_RUNTIME_DIR=self.tmp + "/run", LAM_MIGRATE_TMUX_PIDS="4242", LAM_MIGRATE_PROC=self.tmp + "/proc")
        self.env.pop("XDG_CONFIG_HOME", None)

    def put(self, path, data):
        with open(path, "wb" if isinstance(data, bytes) else "w") as f:
            f.write(data)

    def got(self, path):
        with open(path, "rb") as f:
            return f.read()

    def run_it(self, *args):
        p = subprocess.run([SCRIPT, *args], env=self.env, cwd=self.tmp, capture_output=True, text=True, timeout=120)
        return p.returncode, p.stdout + p.stderr

    def log(self):
        return self.got(self.stub + "/log").decode().splitlines()

    def tree(self):
        out = {}
        for top, _, names in os.walk(self.home):
            for name in names:
                out[os.path.join(top, name)] = self.got(os.path.join(top, name))
        return out

    def changed(self):
        """What a refused or check-only run must leave empty: anything asked of systemd beyond questions."""
        return [line for line in self.log() if not re.match(r"(--user is-(active|enabled) |gsettings get )", line)]

    def test_a_check_says_what_is_there_and_changes_nothing(self):
        before = self.tree()
        code, said = self.run_it("--check")
        self.assertEqual(code, 0, said)
        for line in ("unit files:            " + " ".join(OLD_UNITS), "starting at login:     pc-health.service pc-health-terminal.service",
                     "saved terminals:       2      closed terminals: 1      trend lines: %d" % history.History().load(self.history),
                     "terminals back at login: off", "tmux server:           4242", "Nothing stands in the way."):
            self.assertIn(line, said)
        self.assertEqual(self.tree(), before)
        self.assertEqual(self.changed(), [])
        self.assertFalse(os.path.exists(self.backup))

    def test_the_move_keeps_everything_and_can_be_undone(self):
        before = self.tree()
        code, said = self.run_it("--backup", self.backup)
        self.assertEqual(code, 0, said)
        self.assertIn("Done. Lelelilo Agents Manager is running at http://localhost:%d" % self.srv.port, said)
        self.assertIn("saved terminals: 2, closed terminals: 1", said)
        # Settings and state: under the new names, byte for byte (but for the one line that names the service).
        self.assertFalse(os.path.exists(self.cfg) or os.path.exists(self.state))
        self.assertEqual(self.got(self.new_state + "/saved-terminals.tsv"), self.saved)
        self.assertEqual(self.got(self.new_state + "/history.bin"), self.history)
        self.assertEqual(self.got(self.new_state + "/update/run.tsv"), b"pch-update-run\t1\nid\t20261209-094849\n")
        self.assertEqual(self.got(self.new_cfg + "/config.toml").decode(),
                         "# Lelelilo Agents Manager settings. A copy lives in ~/.config/lelelilo-agents-manager/config.toml\n"
                         "# After changing this file:  systemctl --user restart lelelilo-agents-manager\nport = %d\nlisten = \"local\"\n"
                         "wiki_vault = \"~/.config/pc-health/notes\"\n" % self.srv.port)       # a setting is never rewritten, only the comments
        # A copy of everything replaced, and the record that undo reads.
        self.assertEqual(self.got(self.backup + "/state/saved-terminals.tsv"), self.saved)
        self.assertEqual(self.got(self.backup + "/config/config.toml"), before[self.cfg + "/config.toml"])
        self.assertEqual(sorted(os.listdir(self.backup + "/units")), sorted(OLD_UNITS))
        self.assertTrue(os.path.isfile(self.backup + "/pc-health.desktop"))
        was = self.got(self.backup + "/what-was.txt").decode()
        self.assertIn("enabled=pc-health.service pc-health-terminal.service\n", was)
        self.assertIn("tmux=4242\n", was)
        self.assertEqual(os.stat(self.backup).st_mode & 0o777, 0o700)
        # The services: the old ones stopped by their exact names and gone, the new ones installed from this folder.
        log = self.log()
        self.assertIn("--user stop pc-health.service pc-health-terminal.service", log)
        self.assertEqual([line for line in log if "*" in line or "sudo" in line or "kill" in line], [])
        self.assertEqual([line for line in log if " stop " in line], ["--user stop pc-health.service pc-health-terminal.service"])
        self.assertEqual(sorted(os.listdir(self.units)), ["lelelilo-agents-manager-restore.service", "lelelilo-agents-manager-terminal.service",
                                                          "lelelilo-agents-manager.service"])
        unit = self.got(self.units + "/lelelilo-agents-manager.service").decode()
        self.assertIn("WorkingDirectory=" + ROOT, unit)
        self.assertNotIn("@DIR@", unit)
        self.assertEqual(self.got(self.stub + "/active").decode().split(), ["lelelilo-agents-manager.service", "lelelilo-agents-manager-terminal.service"])
        # "Bring terminals back at login" was not set up before (its unit was not enabled), so it is not now.
        self.assertEqual(self.got(self.stub + "/enabled").decode().split(), ["lelelilo-agents-manager.service", "lelelilo-agents-manager-terminal.service"])
        self.assertFalse(os.path.exists(self.new_state + "/restore-at-login"))
        self.assertEqual(os.listdir(self.apps), ["lelelilo-agents-manager.desktop"])
        self.assertEqual(self.got(self.stub + "/favorites").decode(), "['firefox.desktop', 'lelelilo-agents-manager.desktop', 'org.gnome.Nautilus.desktop']\n")
        # A second run finds the new app installed and stops.
        code, said = self.run_it("--backup", self.tmp + "/backup2")
        self.assertEqual(code, 0, said)
        self.assertIn("Nothing of PC Health was found here", said)

        # ---- and back
        self.put(self.new_state + "/written-since", "x")
        code, said = self.run_it("--undo", self.backup)
        self.assertEqual(code, 0, said)
        after = self.tree()
        self.assertEqual({k: v for k, v in after.items()}, before)
        self.assertEqual(self.got(self.stub + "/enabled").decode().split(), ["pc-health.service", "pc-health-terminal.service"])
        self.assertEqual(self.got(self.stub + "/active").decode().split(), ["pc-health.service", "pc-health-terminal.service"])
        self.assertEqual(self.got(self.stub + "/favorites").decode(), "['firefox.desktop', 'pc-health.desktop', 'org.gnome.Nautilus.desktop']\n")
        kept = [d for d in os.listdir(self.backup) if d.startswith("after-")]
        self.assertEqual(len(kept), 1)
        self.assertTrue(os.path.isfile(os.path.join(self.backup, kept[0], "state", "written-since")))       # nothing written since is thrown away

    def test_the_login_switch_stays_on_when_it_was_on(self):
        self.put(self.stub + "/enabled", "pc-health.service\npc-health-terminal.service\npc-health-restore.service\n")
        self.put(self.state + "/restore-at-login", "")
        code, said = self.run_it("--backup", self.backup)
        self.assertEqual(code, 0, said)
        self.assertEqual(sorted(self.got(self.stub + "/enabled").decode().split()),
                         ["lelelilo-agents-manager-restore.service", "lelelilo-agents-manager-terminal.service", "lelelilo-agents-manager.service"])
        self.assertTrue(os.path.isfile(self.new_state + "/restore-at-login"))
        self.assertIn("marker=1\n", self.got(self.backup + "/what-was.txt").decode())

    def test_without_the_terminal_service_none_is_installed(self):
        os.unlink(self.units + "/pc-health-terminal.service")
        os.unlink(self.units + "/pc-health-restore.service")
        self.put(self.stub + "/enabled", "pc-health.service\n")
        self.put(self.stub + "/active", "pc-health.service\n")
        code, said = self.run_it("--backup", self.backup)
        self.assertEqual(code, 0, said)
        self.assertEqual(os.listdir(self.units), ["lelelilo-agents-manager.service"])
        self.assertEqual(self.got(self.stub + "/enabled").decode().split(), ["lelelilo-agents-manager.service"])

    def test_it_refuses_and_changes_nothing(self):
        def tmux_in_the_service():
            self.put(self.tmp + "/proc/4242/cgroup", "0::/user.slice/user-1000.slice/user@1000.service/app.slice/pc-health-terminal.service\n")

        def an_update_runs():
            self.put(self.stub + "/active", "pc-health.service\npc-health-update.service\n")

        def an_ingest_runs():
            self.put(self.stub + "/active", "pc-health.service\npc-health-wiki-ingest.service\n")

        def new_state_is_there():
            os.makedirs(self.new_state)
            self.put(self.new_state + "/history.bin", b"x")

        def new_unit_is_there():
            self.put(self.units + "/lelelilo-agents-manager.service", "[Service]\n")

        def a_list_is_not_understood():
            self.put(self.state + "/saved-terminals.tsv", b"something else\n")

        def history_is_not_understood():
            self.put(self.state + "/history.bin", b"something else entirely\n")

        def the_backup_folder_is_in_use():
            os.makedirs(self.backup)
            self.put(self.backup + "/mine", "x")

        for make, words in ((tmux_in_the_service, "would close every terminal"), (an_update_runs, "pc-health-update.service is running"),
                            (an_ingest_runs, "pc-health-wiki-ingest.service is running"), (new_state_is_there, "is there already, with files in it"),
                            (new_unit_is_there, "the new app seems to be installed"), (a_list_is_not_understood, "does not understand"),
                            (history_is_not_understood, "does not understand"), (the_backup_folder_is_in_use, "Name another folder")):
            with self.subTest(make.__name__):
                self.setUp()
                make()
                before = self.tree()
                code, said = self.run_it("--backup", self.backup)
                self.assertEqual(code, 1, said)
                self.assertIn("Nothing was changed: ", said)
                self.assertIn(words, said)
                self.assertEqual(self.tree(), before)
                self.assertEqual(self.changed(), [])
        self.assertEqual(self.run_it("--undo", self.tmp + "/no-such-folder")[0], 1)
        self.assertEqual(self.run_it("--everything")[0], 2)

    def test_an_empty_new_folder_is_no_obstacle_and_a_pc_without_the_old_app_is_left_alone(self):
        os.makedirs(self.new_state)                           # made by a stray start, nothing in it
        code, said = self.run_it("--backup", self.backup)
        self.assertEqual(code, 0, said)
        self.assertEqual(self.got(self.new_state + "/saved-terminals.tsv"), self.saved)
        self.setUp()
        shutil.rmtree(self.home)
        os.makedirs(self.home)
        code, said = self.run_it()
        self.assertEqual((code, self.changed()), (0, []))
        self.assertIn("Nothing of PC Health was found here", said)
        self.assertEqual(os.listdir(self.home), [])

    def test_the_script_never_asks_for_root_and_names_services_exactly(self):
        script = text("tools", "migrate-from-pc-health.sh")
        code = "\n".join(line for line in script.splitlines() if not line.lstrip().startswith(("#", "say ")))
        for never in ("sudo", "pkill", "killall", "kill ", "rm -r", "systemctl --user stop pc-health*", "tmux kill"):
            self.assertNotIn(never, code, never)
        self.assertIn('sc stop "$OLD.service" "$OLD-terminal.service"', code)
        self.assertEqual(re.findall(r"\brm\b[^\n]*", code), ['rm -f -- "$old_socket"                    # the stopped terminal service\'s socket: nothing listens on it'])
        self.assertTrue(os.access(SCRIPT, os.X_OK))


if __name__ == "__main__":
    unittest.main()
