# Lelelilo Agents Manager: notes for coding agents

A local dashboard for a Linux workstation and the coding agents running on it. `README.md` says what it
does, `docs/ARCHITECTURE.md` how it is wired, and `docs/SECURITY.md` what it exposes. If you are here to
install it on someone's machine, read `docs/AGENT_SETUP.md`. This file is for changing the code.

## Before and after every change

```bash
python3 -m unittest discover -s tests
```

More than 300 tests, about 35 seconds. The ones that need tmux at `/usr/bin/tmux` are skipped without it;
they use a tmux server and a home folder of their own in a temporary folder, so they never touch real
sessions. One test reads `git ls-files`, so run them inside the clone, after `git add` of any new file.
All of them must pass before you say a change is done.

To try a change by hand, run `python3 -m agents_manager serve` in the foreground. If the app is installed
as a service on this machine, the service runs this folder itself: `systemctl --user restart
lelelilo-agents-manager` after a change. The page's files are read once at start, so restart after
changing anything in `agents_manager/static/` too. An open page notices the new version and reloads itself.

## Rules the tests hold you to

`tests/test_server_safety.py` and `tests/test_look.py` fail if one of these is broken. Do not loosen a
test to make a change pass: change the design instead, or stop and ask.

- **Standard library only.** No pip packages, no build step. The pages use no framework and load nothing
  from the internet.
- **The monitor only reads.** Nothing in `agents_manager/` may stop, delete or change anything: no
  `os.kill`, `os.remove`, `os.unlink`, `os.rmdir`, `os.rename`, `os.chmod`, `os.truncate`, `os.system`,
  `os.popen`, `shutil`, `shell=True`, `eval(` or `exec(`.
- **Programs are started in five files only:** `gpu.py` (nvidia-smi), `klog.py` (journalctl), `tmux.py`,
  `folders.py` (its own folder-sizing worker, one `Popen`, and the only mention of `systemd-run`) and
  `cloud.py` (`/usr/bin/gh api graphql` with one read-only query, nothing else).
- **tmux is only read from Python:** `list-panes`, `list-clients`, `capture-pane`, `display-message`.
  Starting, renaming, closing and typing belong to `terminal/attach.sh`, which the terminal service runs.
  The tmux commands that script may use, and the lines that type, save or remove something, are pinned
  word for word.
- **Files are written through `history.py` only**, and only into the state folder.
- **The server answers `GET` only.** Routes are an exact-match table; nothing a visitor sends reaches a
  file path.
- **Nothing secret reaches the page.** Never export a command line or an environment. Only the variables
  in `agents_claude.ENV_KEYS` and the fields in `agents_claude.SESSION_KEYS` are ever read.
- **The pages insert text, never HTML:** no `innerHTML`, `outerHTML`, `insertAdjacentHTML`,
  `document.write`, `eval(` or `new Function`. Every `fetch` is a plain GET.
- **The pages keep to `Content-Security-Policy: default-src 'self'`:** no inline script or style, no
  `style=` attribute, no inline `on…=` handler, no `data:` URLs, nothing fetched from another site.
- **Nothing animates forever** (`infinite` is not allowed in the style sheets), and the Simple look stays
  flat and still.
- **Dark only, two looks.** Every colour a page uses is a named one that both looks define. Each of the
  five views (`agents`, `cloud`, `past`, `pc`, `updates`) holds its parts exactly once.
- **Imports stay light.** Loading the monitor must not import `logging`, `argparse`, `asyncio`, `sqlite3`,
  `http.server`, `http.client`, `email`, `xml`, `urllib.request`, `ssl`, `tomllib`, `hashlib`, `ipaddress`,
  `shutil` or `tempfile`. Import such a module inside the function that needs it.
- **Names that must agree are checked together** (`tests/test_renamed.py`): the answer markers between
  `terminal/attach.sh`, `__main__.py` and the pages, each `--unit=` and the `is-active` that looks it up,
  the root helper's path, and what each browser remembers (`lam-…` keys).

## Style

- Python 3.11 or newer. Follow the file you are in: `%` formatting, no type hints, lines up to about 120
  characters, comments that say why in plain words.
- Readers of `/proc`, `/sys` and other programs' files must be tolerant: a missing file or an unknown value
  becomes "unknown", never an error. Each parser has a test with a small fixture in `tests/test_parsers.py`.
- Text shown to people uses plain words and short sentences ("Processor", "Waiting for you").
- Every style change is made for both looks: Glass first, then the Simple overrides at the end of
  `app.css` (and of `wiki.css`).
- Test fixtures use made-up names. No real project names, paths, host names, addresses or conversation ids.
- When behaviour changes, change the matching part of `README.md` and of `docs/` in the same commit.

## Never

- Add a dependency, a route that is not `GET`, or code that makes the monitor act on the machine.
- Widen who is answered (`listen`, `terminal_view`, `terminal_type`) or weaken the Host and Origin checks
  in `httpd.py` without the owner asking for exactly that.
- Widen what the terminal service accepts (`terminal/attach.sh`), what the root helper may do
  (`updater/update-system.sh`) or what the unattended wiki run may do (`wiki/ingest-settings.json`).
- Use `sudo`, or change system files, from the code or the install scripts. The one exception is
  `install-updater.sh`, which the person runs themselves with `sudo`, once.
- Start a second copy on a port that is in use. To run next to an installed service, point `HOME` at an
  empty folder (settings and state are found through it) and set another `port` in that folder's
  `.config/lelelilo-agents-manager/config.toml`.

## Commits

One change per commit, with a message that says what changed and why in plain words. Do not push or open
a pull request unless you are asked to.
