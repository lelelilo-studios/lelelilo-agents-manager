"""The full update of the PC: the updater scripts (updater/), how the terminal service starts one, and how the Agents Manager
reads what it did (agents_manager/updates.py, /api/update). The scripts run here only in temporary home folders, with
stand-ins for the programs they would call: nothing on this PC is updated, removed or asked for a password."""

import json
import os
import re
import subprocess
import tempfile
import time
import types
import unittest

from agents_manager import httpd, procfs, updates
from test_server_safety import get, start

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
UPDATE_PC = os.path.join(ROOT, "updater", "update-pc.sh")
UPDATE_SYSTEM = os.path.join(ROOT, "updater", "update-system.sh")
ATTACH = os.path.join(ROOT, "terminal", "attach.sh")


def code_lines(path):
    with open(path) as f:
        return [line.strip() for line in f.read().splitlines() if line.strip() and not line.lstrip().startswith("#")]


def write(path, text, mode=0o644):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w") as f:
        f.write(text)
    os.chmod(path, mode)


class Home(unittest.TestCase):
    """A temporary home folder with a bin folder of stand-ins that note how they were called."""

    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        self.addCleanup(self.dir.cleanup)
        self.home = os.path.realpath(self.dir.name)
        self.bin = self.home + "/.local/bin"
        self.calls = self.home + "/calls.log"
        os.makedirs(self.bin)
        self.env = {k: v for k, v in os.environ.items()
                    if k not in ("HF_HOME", "PIP_CACHE_DIR", "UV_CACHE_DIR", "TMUX", "TMUX_PANE", "LAM_AS_SERVICE")}
        self.env.update(HOME=self.home, PATH=self.bin + ":/usr/bin:/bin", LAM_CALLS=self.calls,
                        LAM_UPDATE_STATE=self.home + "/state", LAM_UPDATE_SCRATCH=self.home + "/scratch",
                        LAM_UPDATE_ROOT_CMD=self.home + "/no-such-root-part", LAM_UPDATE_TRASH_MOUNTS="",
                        LAM_UPDATE_BOOT=self.home + "/boot", LAM_UPDATE_NVIDIA_PROC=self.home + "/nvidia-version",
                        LAM_UPDATE_REBOOT_FILE=self.home + "/reboot-required")

    def stub(self, name, body="exit 0"):
        write(self.bin + "/" + name, '#!/bin/bash\nprintf "%%s\\n" "%s $*" >> "$LAM_CALLS"\n%s\n' % (name, body), 0o755)

    def called(self):
        try:
            with open(self.calls) as f:
                return f.read().splitlines()
        except OSError:
            return []


class RootPart(unittest.TestCase):
    """updater/update-system.sh runs as root with sudo, so what it accepts is kept as small as can be."""

    def run_it(self, *args):
        r = subprocess.run(["bash", UPDATE_SYSTEM] + list(args), capture_output=True, text=True, timeout=15)
        return r.returncode, r.stdout + r.stderr

    def verbs(self):
        with open(UPDATE_SYSTEM) as f:
            m = re.search(r'^VERBS="([a-z -]+)"$', f.read(), re.M)
        return m.group(1).split()

    def test_it_takes_one_of_its_own_verbs_and_nothing_else(self):
        for bad in ((), ("bogus",), ("check", "extra"), ("apt-update", "--yes"), ("$(id)",), ("check;id",), ("",)):
            code, said = self.run_it(*bad)
            self.assertEqual(code, 2, bad)
            self.assertIn("usage", said, bad)

    @unittest.skipIf(os.geteuid() == 0, "these tests are running as root")
    def test_it_refuses_to_run_without_root(self):
        for verb in self.verbs():
            code, said = self.run_it(verb)
            self.assertEqual(code, 2, verb)
            self.assertIn("must run as root", said)

    def test_the_sudo_rule_allows_exactly_its_verbs(self):
        # Every verb in the list has its own branch, every branch is in the list, and the installer builds the rule
        # from that same list, read from the copy it has just installed.
        with open(UPDATE_SYSTEM) as f:
            script = f.read()
        branches = re.findall(r"^  ([a-z-]+)\)$", script, re.M)
        self.assertEqual(sorted(branches), sorted(self.verbs()))
        with open(os.path.join(ROOT, "install-updater.sh")) as f:
            installer = f.read()
        self.assertIn("""verbs=$(sed -n 's/^VERBS="\\([a-z -]*\\)"$/\\1/p' "$TARGET")""", installer)
        self.assertIn('allowed+="${allowed:+, }$TARGET $v"', installer)
        self.assertIn("NOPASSWD: LAM_UPDATE", installer)
        self.assertIn('visudo -c -f "$RULE.new"', installer)
        self.assertIn("TARGET=/usr/local/sbin/lelelilo-agents-manager-update-system", installer)
        self.assertEqual(updates.INSTALLED, "/usr/local/sbin/lelelilo-agents-manager-update-system")
        self.assertIn('RULE=/etc/sudoers.d/%s ' % os.path.basename(updates.RULE), installer)

    def test_boot_loader_leftovers_are_never_purged(self):
        # Purging grub-pc's leftover settings deleted /etc/default/grub on 2026-10-22, while grub-efi still used it.
        # The script's own lines run here against a stand-in dpkg-query.
        lines = code_lines(UPDATE_SYSTEM)
        pick = [line for line in lines if line.startswith(("PKG_OK=", "mapfile -t leftover "))]
        self.assertEqual(len(pick), 2)
        with tempfile.TemporaryDirectory() as d:
            write(d + "/dpkg-query", "#!/bin/bash\nprintf '%s\\n' 'rc  grub-pc' 'rc  grub-efi-amd64-bin' 'rc  shim-signed' "
                                     "'rc  linux-image-7.0.0-30-generic' 'ii  bash' 'rc  emdash'\n", 0o755)
            r = subprocess.run(["bash", "-c", "\n".join(pick) + '\nprintf "%s\\n" "${leftover[@]}"'],
                               env=dict(os.environ, PATH=d + ":/usr/bin:/bin"), capture_output=True, text=True, timeout=15)
        self.assertEqual(r.stdout.split(), ["linux-image-7.0.0-30-generic", "emdash"], r.stderr)

    def snap_refresh(self, list_out, list_code):
        """The script's own snap-refresh branch, run against a stand-in snap. Returns (exit code, notes, snaps it
        tried to update)."""
        with open(UPDATE_SYSTEM) as f:
            script = f.read()
        branch = re.search(r"^  snap-refresh\)\n(.*?)^    ;;$", script, re.M | re.S).group(1)
        head = [line for line in script.splitlines() if line.startswith(("WARN=", "SNAP_OK=", "note() "))]
        self.assertEqual(len(head), 3)
        with tempfile.TemporaryDirectory() as d:
            write(d + "/list.txt", list_out)
            write(d + "/snap", "#!/bin/bash\n"
                               f'if [[ "$*" == "refresh --list" ]]; then cat {d}/list.txt; exit {list_code}; fi\n'
                               f'echo "${{@: -1}}" >> {d}/tried\n', 0o755)
            r = subprocess.run(["bash", "-c", "\n".join(head) + f'\nOUT={d}/out\n' + branch],
                               env=dict(os.environ, PATH=d + ":/usr/bin:/bin"), capture_output=True, text=True, timeout=15)
            tried = []
            if os.path.exists(d + "/tried"):
                with open(d + "/tried") as f:
                    tried = f.read().split()
        notes = [line[6:] for line in r.stdout.splitlines() if line.startswith("note: ")]
        return r.returncode, notes, tried

    def test_an_unreachable_snap_store_is_a_warning_and_no_snap_is_made_up(self):
        # 2026-11-11, during Canonical's outage: "context" and "exceeded" from the error were taken for snap names.
        for err in ('error: cannot list updates: Post "https://api.snapcraft.io/v2/snaps/refresh":\n'
                    '       context deadline exceeded\n',
                    'error: cannot list updates: Post "https://api.snapcraft.io/v2/snaps/refresh":\n'
                    '       net/http: request canceled while waiting for connection (Client.Timeout\n'
                    '       exceeded while awaiting headers)\n'):
            code, notes, tried = self.snap_refresh(err, 1)
            self.assertEqual(code, 10, notes)
            self.assertEqual(notes, ["the snap store did not answer, so snaps were not checked "
                                     "(snap also updates them by itself later)"])
            self.assertEqual(tried, [])
        code, notes, tried = self.snap_refresh("", 124)          # timeout stopped the list
        self.assertEqual((code, tried), (10, []))

    def test_another_snap_list_failure_is_a_failure_that_says_why(self):
        code, notes, tried = self.snap_refresh('error: cannot communicate with server: Get "http://localhost/v2/find":\n'
                                               '       dial unix /run/snapd.socket: connect: no such file or directory\n', 1)
        self.assertEqual(code, 1)
        self.assertEqual(notes, ['snap could not list its updates: cannot communicate with server: '
                                 'Get "http://localhost/v2/find":'])
        self.assertEqual(tried, [])

    def test_snaps_with_updates_are_updated(self):
        code, notes, tried = self.snap_refresh("Name      Version        Rev   Size   Publisher    Notes\n"
                                               "chromium  157.0.8103.38  3590  195MB  canonical**  -\n", 0)
        self.assertEqual((code, notes, tried), (0, ["1 updated"], ["chromium"]))
        code, notes, tried = self.snap_refresh("All snaps up to date.\n", 0)
        self.assertEqual((code, notes, tried), (0, ["all snaps are up to date"], []))

    def test_it_starts_again_with_a_clean_environment(self):
        lines = code_lines(UPDATE_SYSTEM)
        self.assertTrue(any(line.startswith("exec /usr/bin/env -i LAM_CLEAN=1 PATH=/usr/sbin:/usr/bin:/sbin:/bin HOME=/root")
                            for line in lines))
        with open(UPDATE_SYSTEM) as f:
            self.assertTrue(f.readline().startswith("#!/bin/bash"))
        for word in ("$HOME/", "eval ", "bash -c", "sh -c", "curl ", "wget "):
            self.assertFalse(any(word in line for line in lines), word)
        self.assertFalse(any(re.match(r"^(source|\.)\s", line) for line in lines))     # it runs no other file


class OneWayToDelete(unittest.TestCase):
    def test_the_updater_deletes_in_one_place_only(self):
        lines = code_lines(UPDATE_PC)
        self.assertEqual([line for line in lines if re.search(r"(?<!cache )\brm\b", line)],      # not "hf cache rm"
                         ['rm -rf --one-file-system -- "${ok[@]:i:500}" 9>&- || return 1'])
        for word in ("-delete", "unlink ", "rmdir ", "shred ", "truncate ", "eval ", "bash -c", "sh -c", "sudo -S"):
            self.assertFalse(any(word in line for line in lines), word)
        # ~/.bashrc is read for a few folder names, never run.
        self.assertFalse(any(re.match(r"^(source|\.)\s", line) for line in lines))


class Starting(Home):
    """attach.sh --update: the terminal service asks the login session to start the updater as a unit of its own."""

    def setUp(self):
        super().setUp()
        self.stub("systemd-run", '[[ -n "$LAM_REFUSE" ]] && exit 1\nexit 0')
        self.stub("systemctl", '[[ -n "$LAM_ACTIVE" ]] && exit 0\nexit 3')

    def ask(self, *args, **more):
        r = subprocess.run(["bash", ATTACH] + list(args), env=dict(self.env, **more), capture_output=True, text=True, timeout=15)
        return r.returncode, r.stdout.strip()

    def test_it_starts_the_updater_and_nothing_else(self):
        self.assertEqual(self.ask("--update"), (0, "LAM-OK started"))
        self.assertEqual(self.called(), [
            "systemd-run --user --quiet --collect --unit=lelelilo-agents-manager-update --slice=background.slice --expand-environment=no "
            "--description=Lelelilo Agents Manager: full update -- " + ROOT + "/updater/update-pc.sh"])
        self.assertFalse(os.path.exists(self.home + "/.local/state"))           # it leaves the state folder alone

    def test_it_takes_no_words(self):
        for extra in (("--dry-run",), ("x",), ("", ""), ("--update",)):
            code, said = self.ask("--update", *extra)
            self.assertEqual((code, said), (1, "LAM-ERROR Unknown request."), extra)
        self.assertEqual(self.called(), [])

    def test_one_at_a_time(self):
        self.assertEqual(self.ask("--update", LAM_REFUSE="1", LAM_ACTIVE="1"), (1, "LAM-ERROR An update is already running."))
        self.assertEqual(self.ask("--update", LAM_REFUSE="1"), (1, "LAM-ERROR The update could not be started."))


class Updater(Home):
    """updater/update-pc.sh in a home of its own."""

    def setUp(self):
        super().setUp()
        self.state = self.home + "/state"
        self.stub("sudo", "exit 1")                       # no rule, no password: the system steps must be skipped
        self.stub("curl", "exit 0")
        self.stub("systemctl", "echo 0")                  # never the real services
        self.stub("fwupdmgr", "exit 2")
        self.stub("do-release-upgrade", "exit 1")
        self.stub("npm", "exit 0")
        self.stub("claude", '[[ "$1" == --version ]] && { echo "1.0.0 (Claude Code)"; exit 0; }\necho "cannot update"; exit 1')
        self.stub("codex", '[[ "$1" == --version ]] && { [[ -e "$HOME/codex-new" ]] && echo "codex-cli 0.2.0" || echo "codex-cli 0.1.0"; exit 0; }\n'
                  ': > "$HOME/codex-new"')
        self.stub("snap")
        self.stub("apt-get")
        self.stub("dpkg-query")                           # not this PC's packages
        # Old versions of the apps, as they lie in a real home.
        versions = self.home + "/.local/share/claude/versions"
        for v in ("1.0.0", "0.9.9", "0.9.8"):
            write(versions + "/" + v, "binary", 0o755)
        rel = self.home + "/.codex/packages/standalone/releases"
        for v in ("0.1.0-x86_64-unknown-linux-musl", "0.0.9-x86_64-unknown-linux-musl", "0.0.8-x86_64-unknown-linux-musl"):
            write(rel + "/" + v + "/codex", "binary", 0o755)
        os.symlink(rel + "/0.1.0-x86_64-unknown-linux-musl", self.home + "/.codex/packages/standalone/current")

    def run_it(self, *args, **more):
        r = subprocess.run(["bash", UPDATE_PC] + list(args), env=dict(self.env, **more), capture_output=True, text=True,
                           timeout=240, stdin=subprocess.DEVNULL)
        return r.returncode, r.stdout + r.stderr

    def test_a_dry_run_changes_nothing_and_asks_for_no_password(self):
        before = sorted(os.listdir(self.home + "/.codex/packages/standalone/releases"))
        code, said = self.run_it("--dry-run")
        self.assertEqual(code, 0, said)
        self.assertIn("(dry run)", said)
        self.assertIn("would be removed", said)
        self.assertNotIn("sudo", " ".join(self.called()))
        self.assertFalse(any(c.startswith(("claude update", "codex update", "npm cache")) for c in self.called()))
        self.assertFalse(os.path.exists(self.state))
        self.assertEqual(sorted(os.listdir(self.home + "/.codex/packages/standalone/releases")), before)
        self.assertEqual(len(os.listdir(self.home + "/.local/share/claude/versions")), 3)
        self.assertEqual(os.listdir(self.home + "/scratch"), [])                  # its scratch folder is gone again

    def test_a_run_records_every_step_and_one_failure_stops_nothing(self):
        code, said = self.run_it()
        self.assertEqual(code, 1, said)                                           # claude's update failed
        with open(self.state + "/run.tsv", "rb") as f:
            run = updates.parse_run(f.read())
        with open(self.state + "/steps.tsv", "rb") as f:
            steps = {s["id"]: s for s in updates.parse_steps(f.read())}
        self.assertEqual(run["result"], "fail")
        self.assertNotEqual(run["ended"], "0")
        self.assertEqual(steps["claude"]["state"], "fail")
        self.assertEqual((steps["codex"]["state"], steps["codex"]["note"]), ("ok", "0.1.0 → 0.2.0"))
        self.assertEqual(steps["system"]["state"], "skip")
        self.assertIn("setup needed: sudo " + ROOT + "/install-updater.sh", steps["system"]["note"])
        self.assertEqual(steps["firmware"]["state"], "ok")
        self.assertNotIn("pending", [s["state"] for s in steps.values()])
        self.assertIn("claude update", self.called())
        self.assertEqual([c for c in self.called() if c.startswith("sudo")], [])     # nothing to ask sudo for
        # Codex was updated, so its old releases went: the current one and the newest older one stay.
        self.assertEqual(sorted(os.listdir(self.home + "/.codex/packages/standalone/releases")),
                         ["0.0.9-x86_64-unknown-linux-musl", "0.1.0-x86_64-unknown-linux-musl"])
        with open(self.state + "/run.log") as f:
            log = f.read()
        self.assertIn("[1/", log)
        self.assertIn("== Done in", log)
        # The next run keeps this one's log.
        first = run["id"]
        time.sleep(1.1)
        self.run_it()
        self.assertEqual(os.listdir(self.state + "/runs"), [first + ".log"])

    def test_a_run_that_is_stopped_says_so_and_tidies_up(self):
        self.stub("claude", '[[ "$1" == --version ]] && { echo "1.0.0"; exit 0; }\nexec sleep 30')
        p = subprocess.Popen(["bash", UPDATE_PC], env=self.env, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                             stderr=subprocess.DEVNULL, start_new_session=True)
        self.addCleanup(lambda: subprocess.run(["pkill", "-KILL", "-s", str(p.pid)]) if p.poll() is None else None)
        for _ in range(200):
            if "claude update" in self.called():
                break
            time.sleep(0.05)
        subprocess.run(["pkill", "-TERM", "-s", str(p.pid)])       # every process of the run, as systemd stops a unit
        self.assertEqual(p.wait(timeout=20), 143)
        with open(self.state + "/run.tsv", "rb") as f:
            self.assertEqual(updates.parse_run(f.read())["result"], "interrupted")
        with open(self.state + "/steps.tsv", "rb") as f:
            steps = {s["id"]: s for s in updates.parse_steps(f.read())}
        self.assertEqual((steps["claude"]["state"], steps["claude"]["note"]), ("fail", "stopped before it finished"))
        self.assertEqual(steps["trash"]["state"], "skip")
        self.assertEqual(os.listdir(self.home + "/scratch"), [])

    def test_only_one_run_at_a_time(self):
        os.makedirs(self.state)
        with open(self.state + "/lock", "w") as lock:
            import fcntl
            fcntl.flock(lock, fcntl.LOCK_EX)
            code, said = self.run_it()
        self.assertEqual(code, 75)
        self.assertIn("already running", said)
        self.assertFalse(os.path.exists(self.state + "/run.tsv"))


class Pruning(Home):
    """Old versions of Claude Code and Codex: the current one and the newest older one stay, and so does any a
    running program uses. Only folders and files of the expected shape inside their own folders are touched."""

    def shell(self, script):
        r = subprocess.run(["bash", "-c", 'f=$1; shift; . "$f"; ' + script, "pruning", UPDATE_PC], env=self.env,
                           capture_output=True, text=True, timeout=60)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        return r.stdout

    def test_claude_keeps_the_current_and_previous_versions(self):
        versions = self.home + "/.local/share/claude/versions"
        for v in ("2.1.9", "2.1.10", "2.1.11", "2.1.12", "notes.txt"):
            write(versions + "/" + v, "x")
        os.symlink(versions + "/2.1.11", self.bin + "/claude")              # the one in use is not the newest
        os.makedirs(self.home + "/.local/state/claude/locks")
        write(self.home + "/.local/state/claude/locks/2.1.9.lock", '{"pid": %d, "version": "2.1.9"}' % os.getpid())
        out = self.shell("load_links; allow \"$HOME/.local/share/claude/versions\"; prune_claude; echo \"$R_NOTE\"")
        self.assertEqual(sorted(os.listdir(versions)), ["2.1.11", "2.1.12", "2.1.9", "notes.txt"])
        self.assertIn("2.1.9: still in use, kept", out)

    def test_codex_keeps_current_previous_and_any_in_use(self):
        rel = self.home + "/.codex/packages/standalone/releases"
        for v in ("0.1.0", "0.2.0", "0.3.0", "0.4.0", "0.5.0"):
            write(rel + "/%s-x86_64-unknown-linux-musl/codex" % v, "x")
        outside = self.home + "/elsewhere/0.0.1-x86_64-unknown-linux-musl"
        write(outside + "/keep", "x")
        os.symlink(outside, rel + "/0.0.1-x86_64-unknown-linux-musl")
        os.symlink(rel + "/0.4.0-x86_64-unknown-linux-musl", self.home + "/.codex/packages/standalone/current")
        busy = subprocess.Popen(["sleep", "30"], cwd=rel + "/0.2.0-x86_64-unknown-linux-musl")
        self.addCleanup(busy.wait)
        self.addCleanup(busy.kill)
        self.shell('load_links; allow "$HOME/.codex/packages/standalone/releases"; prune_codex')
        self.assertEqual(sorted(os.listdir(rel)), ["0.0.1-x86_64-unknown-linux-musl", "0.2.0-x86_64-unknown-linux-musl",
                                                   "0.4.0-x86_64-unknown-linux-musl", "0.5.0-x86_64-unknown-linux-musl"])
        self.assertTrue(os.path.exists(outside + "/keep"))

    def test_nothing_is_removed_outside_the_allowed_folders(self):
        write(self.home + "/a/x", "x")
        write(self.home + "/b/y", "y")
        write(self.home + "/b/dir/inner", "z")
        os.symlink(self.home + "/b/dir", self.home + "/a/link")
        out = self.shell('allow "$HOME/a"; remove_path "$HOME/a/x" "$HOME/b/y" "$HOME/a/../b/y" "$HOME/a/link/inner" '
                         '"$HOME/a" relative/path; remove_path "$HOME/a/link"')
        self.assertFalse(os.path.exists(self.home + "/a/x"))
        self.assertFalse(os.path.lexists(self.home + "/a/link"))           # the link itself, not what it points to
        for kept in ("/a", "/b/y", "/b/dir/inner"):
            self.assertTrue(os.path.exists(self.home + kept), kept)
        self.assertEqual(out.count("not removing"), 5)


class UnfinishedKernel(Home):
    """A new kernel whose install did not finish (here: the NVIDIA driver did not build for it, as on 2026-10-28).
    The run says why, removes no old kernel meanwhile, and asks for no restart into it."""

    DKMS_FAILED = (
        "Autoinstall of module nvidia/615.71.10 for kernel 7.0.0-42-generic (x86_64)\n"
        "Building module(s)........(bad exit status: 2)\n"
        "Consult /var/lib/dkms/nvidia/615.71.10/build/make.log for more information.\n"
        "Autoinstall on 7.0.0-42-generic succeeded for module(s) xone.\n"
        "Autoinstall on 7.0.0-42-generic failed for module(s) nvidia(10).\n"
        "note: dpkg could not finish an earlier install\n")

    def setUp(self):
        super().setUp()
        self.stub("sudo", "exit 0")                       # the one-time setup is done
        self.stub("snap")
        self.stub("systemctl", "echo 0")                  # never the real services
        self.stub("uname", "echo 1.0.0-generic")
        self.stub("modinfo", 'exit "${LAM_MODINFO:-1}"')

    def shell(self, script, **more):
        r = subprocess.run(["bash", "-c", 'f=$1; shift; . "$f"; OUT=$HOME/out; R_STATE=ok; R_NOTE=""; ' + script,
                            "unfinished", UPDATE_PC], env=dict(self.env, **more), capture_output=True, text=True, timeout=60)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        return r.stdout.strip()

    def test_the_driver_and_kernel_are_named(self):
        write(self.home + "/out", self.DKMS_FAILED)
        said = self.shell('R_NOTE="dpkg could not finish an earlier install"; driver_note; driver_note; echo "$R_STATE|$R_NOTE"')
        self.assertEqual(said, "fail|dpkg could not finish an earlier install; the nvidia driver could not be built for "
                               "kernel 7.0.0-42-generic, so that kernel's install is unfinished "
                               "(why: /var/lib/dkms/nvidia/615.71.10/build/make.log)")
        write(self.home + "/out", "Setting up linux-image-7.0.0-42-generic (7.0.0-42.42) ...\n")
        self.assertEqual(self.shell('driver_note; echo "$R_STATE|$R_NOTE"'), "ok|")

    def test_no_old_kernel_is_removed_while_an_install_is_unfinished(self):
        root = self.env["LAM_UPDATE_ROOT_CMD"]
        clean = 'SUDO_MODE=rule; %s step_clean_system; echo "$R_STATE|$R_NOTE"'
        self.stub("dpkg-query", 'printf "ii  bash\\niF  linux-image-7.0.0-42-generic\\niH  linux-image-7.0.0-34-generic\\n"')
        said = self.shell(clean % "")
        self.assertEqual(said, "note|old kernels and unused packages left alone until the system packages install cleanly "
                               "(unfinished: linux-image-7.0.0-42-generic linux-image-7.0.0-34-generic)")
        self.stub("dpkg-query", 'printf "ii  bash\\nrc  old-thing\\n"')
        self.assertIn("left alone", self.shell(clean % "ST[system]=fail;"))     # the update failed some other way
        calls = [c for c in self.called() if c.startswith("sudo")]
        self.assertEqual(calls, ["sudo -n %s %s" % (root, verb) for verb in ("snap-clean", "journal") * 2])
        self.shell(clean % "ST[system]=ok;")                                   # all in order: the clean-up runs
        self.assertIn("sudo -n %s apt-clean" % root, self.called())

    def test_no_restart_is_asked_for_into_a_kernel_that_is_not_ready(self):
        write(self.home + "/boot/vmlinuz-1.0.0-generic", "")
        write(self.home + "/boot/initrd.img-1.0.0-generic", "")
        write(self.home + "/boot/vmlinuz-1.0.1-generic", "")
        write(self.home + "/nvidia-version", "NVRM version: NVIDIA UNIX Open Kernel Module for x86_64  615.71.10  Release Build\n")
        restart = 'step_restart; echo "$R_STATE|$RESTART|$R_NOTE"'
        self.assertEqual(self.shell(restart), "warn|0|the newest kernel, 1.0.1-generic, is not ready (missing: boot image, "
                                              "NVIDIA driver); keep starting the PC on 1.0.0-generic until it is fixed")
        write(self.home + "/boot/initrd.img-1.0.1-generic", "")
        self.assertEqual(self.shell(restart, LAM_MODINFO="0"), "ok|0|no restart needed")
        os.remove(self.home + "/nvidia-version")                                # no NVIDIA driver in use: none needed
        self.assertEqual(self.shell(restart), "ok|0|no restart needed")


class CargoTools(Home):
    """A tool installed with `cargo install --features ...` is rebuilt with the same features, and a rebuild that
    installs nothing is not reported as done (cargo-about needs --features cli, and said "rebuilt" for weeks)."""

    def setUp(self):
        super().setUp()
        self.stub("pgrep", "exit 1")                      # no Rust build running
        self.stub("cargo", r'''
case "$1" in
  install)
    if [[ "$2" == --list ]]; then
      v=0.9.2; [[ -e "$HOME/about-new" ]] && v=0.9.3
      printf 'cargo-about v%s:\n    cargo-about\nplain-tool v1.0.0:\n    plain-tool\n' "$v"
      exit 0
    fi
    [[ " $* " == *" --features cli cargo-about "* ]] && : > "$HOME/about-new"
    echo "warning: none of the package's binaries are available for install using the selected features"
    exit 0 ;;
  search)
    case "$5" in cargo-about) echo 'cargo-about = "0.9.3"    # license listing';; plain-tool) echo 'plain-tool = "1.0.0"';; esac ;;
esac''')
        record = {"installs": {
            "cargo-about 0.9.2 (registry+https://github.com/rust-lang/crates.io-index)":
                {"features": ["cli"], "all_features": False, "no_default_features": False, "profile": "release"},
            "plain-tool 1.0.0 (registry+https://github.com/rust-lang/crates.io-index)":
                {"features": [], "all_features": False, "no_default_features": False, "profile": "release"}}}
        write(self.home + "/.cargo/.crates2.json", json.dumps(record))

    def cargo_step(self):
        r = subprocess.run(["bash", "-c", 'f=$1; shift; . "$f"; OUT=$HOME/out; SCRATCH=$HOME/scratch; R_STATE=ok; R_NOTE=""; '
                            'step_cargo; echo "$R_STATE|$R_NOTE"', "cargo", UPDATE_PC],
                           env=self.env, capture_output=True, text=True, timeout=60)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        return r.stdout.strip().splitlines()[-1]

    def test_the_features_it_was_installed_with_are_used_again(self):
        self.assertEqual(self.cargo_step(), "ok|rebuilt: cargo-about 0.9.2 → 0.9.3")
        self.assertIn("cargo install --locked --features cli cargo-about", self.called())

    def test_a_rebuild_that_installs_nothing_is_not_done(self):
        os.remove(self.home + "/.cargo/.crates2.json")                       # features unknown
        self.assertEqual(self.cargo_step(), "warn|could not rebuild: cargo-about")
        self.assertIn("cargo install --locked cargo-about", self.called())


class Reading(unittest.TestCase):
    """agents_manager/updates.py: what the page is told."""

    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        self.addCleanup(self.dir.cleanup)
        self.state = self.dir.name
        os.makedirs(self.state + "/update")
        self.repo = self.dir.name + "/repo"
        write(self.repo + "/updater/update-system.sh", "root part")

    def put(self, name, text):
        path = self.state + "/update/" + name
        write(path, text)
        st = os.stat(path)
        os.utime(path, ns=(st.st_atime_ns, st.st_mtime_ns + 1000))       # a change the reader must see

    def put_run(self, **fields):
        own_start = procfs.pid_stat(os.getpid())[6]
        run = dict(id="20261022-140000", pid=os.getpid(), pid_start=own_start, started=1000, ended=0, result="running",
                   freed=0, free_root=0, restart=0, restart_why="")
        run.update(fields)
        self.put("run.tsv", "lam-update-run\t1\n" + "".join("%s\t%s\n" % kv for kv in run.items()))

    def put_steps(self, *rows):
        self.put("steps.tsv", "lam-update-steps\t1\n" + "".join("\t".join(map(str, r)) + "\n" for r in rows))

    def test_files_that_are_not_ours_are_ignored(self):
        self.assertIsNone(updates.parse_run(b"id\t20261022-140000\n"))
        self.assertIsNone(updates.parse_run(b"lam-update-run\t1\nid\t../../etc\n"))
        self.assertIsNone(updates.parse_steps(b"nope"))
        self.assertEqual(updates.parse_steps(b"lam-update-steps\t1\na\tA\tok\t3\tfine\nb\tB\tweird\t1\t\nc\tC\tok\n"),
                         [{"id": "a", "name": "A", "state": "ok", "s": 3, "note": "fine"}])

    def test_never_run(self):
        s = updates.Reader(self.state, self.repo).summary()
        self.assertEqual(s["state"], "never")
        self.assertEqual(s["setup_cmd"], "sudo " + self.repo + "/install-updater.sh")

    def test_a_run_in_progress(self):
        self.put_run()
        self.put_steps(("check", "Checks", "ok", 1, ""), ("system", "System packages", "warn", 30, "a source failed"),
                       ("codex", "Codex", "running", 0, ""), ("trash", "Trash", "pending", 0, ""))
        self.put("run.log", "hello\n")
        s = updates.Reader(self.state, self.repo).summary()
        self.assertEqual((s["state"], s["i"], s["n"], s["step"], s["log_b"]), ("running", 3, 4, "Codex", 6))
        self.assertEqual(s["attention"], [{"name": "System packages", "state": "warn", "note": "a source failed"}])

    def test_a_run_whose_program_is_gone_was_interrupted(self):
        self.put_run(pid_start=1)                       # this pid, but another process
        self.put_steps(("check", "Checks", "ok", 1, ""), ("codex", "Codex", "running", 0, ""))
        s = updates.Reader(self.state, self.repo).summary()
        self.assertEqual(s["state"], "interrupted")
        self.assertEqual(s["attention"][0], {"name": "Codex", "state": "fail", "note": "stopped before it finished"})

    def test_a_restart_is_asked_for_until_the_pc_restarts(self):
        booted = time.time() - procfs.boot_seconds()
        self.put_run(result="ok", ended=int(booted) + 60, restart=1, restart_why="graphics driver")
        r = updates.Reader(self.state, self.repo)
        s = r.summary()
        self.assertEqual((s["state"], s["result"], s["restart_why"]), ("done", "ok", "graphics driver"))
        self.assertTrue(s["restart"])
        self.put_run(result="ok", ended=int(booted) - 60, restart=1, restart_why="graphics driver")
        self.assertEqual(r.summary()["restart"], os.path.exists(updates.REBOOT_FLAG))

    def test_setup(self):
        r = updates.Reader(self.state, self.repo)
        old = updates.INSTALLED, updates.RULE
        self.addCleanup(lambda: setattr(updates, "INSTALLED", old[0]) or setattr(updates, "RULE", old[1]))
        updates.INSTALLED, updates.RULE = self.dir.name + "/installed", self.dir.name + "/rule"
        self.assertEqual(r.summary()["setup"], "missing")
        write(updates.INSTALLED, "root part")
        write(updates.RULE, "")
        self.assertEqual(r.summary()["setup"], "ok")
        write(updates.INSTALLED, "an older root part")
        self.assertEqual(r.summary()["setup"], "outdated")

    def test_the_log_is_handed_out_in_whole_lines_from_where_the_page_got_to(self):
        self.put_run()
        r = updates.Reader(self.state, self.repo)
        r.summary()
        self.put("run.log", "one\n\x1b[1mtwo\x1b[0m\nprogress 10%\rprogress 100%\nhalf a li")
        got = json.loads(r.log_chunk("20261022-140000", 0))
        self.assertEqual(got["text"], "one\ntwo\nprogress 100%\n")
        self.assertFalse(got["reset"])
        nxt = got["next"]
        self.assertEqual(json.loads(r.log_chunk("20261022-140000", nxt))["text"], "")    # the half line waits
        with open(self.state + "/update/run.log", "a") as f:
            f.write("ne\n")
        self.assertEqual(json.loads(r.log_chunk("20261022-140000", nxt))["text"], "half a line\n")
        other = json.loads(r.log_chunk("20261021-090000", nxt))                         # another run: from the start
        self.assertTrue(other["reset"])
        self.assertEqual(other["from"], 0)
        self.assertTrue(json.loads(r.log_chunk("20261022-140000", 10 ** 9))["reset"])   # past the end

    def test_the_end_of_a_long_log_starts_at_a_whole_line(self):
        self.put_run(result="ok", ended=2000)
        r = updates.Reader(self.state, self.repo)
        r.summary()
        self.put("run.log", "".join("line %d\n" % k for k in range(20000)))
        got = json.loads(r.log_chunk("", None))
        self.assertTrue(got["text"].startswith("line "))
        self.assertTrue(got["text"].endswith("line 19999\n"))
        self.assertLessEqual(len(got["text"]), updates.CHUNK)
        self.assertEqual(got["next"], got["size"])


class Route(unittest.TestCase):
    """/api/update: the log, for whoever may view a terminal."""

    def serve(self, **cfg):
        srv, mon = start(cfg)
        self.addCleanup(srv.server_close)
        self.addCleanup(srv.shutdown)
        return srv, mon

    def test_only_a_run_and_a_place_reach_the_monitor(self):
        srv, mon = self.serve()
        self.assertEqual(get(srv, "/api/update")[0::2], (200, b'{"run":"","text":"log"}'))
        self.assertEqual(mon.asked_update, ("", None))
        get(srv, "/api/update?run=20261022-140000&after=4096")
        self.assertEqual(mon.asked_update, ("20261022-140000", 4096))
        get(srv, "/api/update?run=" + "x" * 40 + "&after=-5&path=%2Fetc%2Fpasswd")
        self.assertEqual(mon.asked_update, ("", None))
        self.assertIn("no-store", get(srv, "/api/update")[1])
        self.assertEqual(get(srv, "/api/update/")[0], 404)

    def test_it_follows_the_watch_switch(self):
        srv, _ = self.serve(terminal_view="off")
        self.assertEqual(get(srv, "/api/update")[0], 404)
        srv, _ = self.serve(terminal_view="local")
        sent = {}
        h = types.SimpleNamespace(server=srv, client_address=("192.168.68.77", 5555), _authorised=lambda headers: False,
                                  _send=lambda status, body, **kw: sent.update(status=status, body=body))
        h._may = lambda mode, headers: httpd.Handler._may(h, mode, headers)
        httpd.Handler._update_log(h, "", {}, True, False)
        self.assertEqual((sent["status"], sent["body"]), (403, b'{"error":"local"}'))


if __name__ == "__main__":
    unittest.main()
