# How Lelelilo Agents Manager is built

The [README](../README.md) says what the app shows and how to install it. This file says how it works
inside: the threads, the server and the page, how agents are found, how it stays light, where it looks for
other programs, the layout of the folder, what it keeps on disk, and what the tests cover.

## How it works

One Python program, standard library only, and a page with no framework that loads nothing from the internet.

**Two worker threads.** A sampler reads `/proc` and builds one snapshot per tick: every 2 seconds while a
page is open, every 10 seconds when nobody is looking. "Open" means a page asked in the last 12 seconds. A
second thread does everything that can block: `nvidia-smi`, the journal, drive and folder sizes, the agents'
own files, tmux, GitHub. Each of its jobs has its own interval, and a longer one when nobody is looking: the
graphics card every 4 seconds or every 30, tmux every 10 seconds or every 60, and so on (`JOBS` in
`agents_manager/sampler.py`).

**A server that only answers `GET`.** It runs in a thread of its own and gives each request a thread, with at
most 64 connections at a time. Any other method is answered `405`. The routes are a fixed table, and nothing
a visitor sends becomes a file path. The snapshot is turned into JSON once per tick, and every page is handed
those same bytes. The page's files are read once, at start, so restart the service after changing one. Every
page is sent with `Content-Security-Policy: default-src 'self'`: no inline script or style, nothing from
another site. [SECURITY.md](SECURITY.md) says who is answered and what is refused.

**The page.** A side menu and one view at a time: Agents, Cloud, Past terminals, This PC and Updates.
Settings is a sheet. Below about 980 pixels wide the menu becomes a bar at the bottom. The page is dark, in
one of two looks that each device picks for itself: Glass, which a device new to the app gets, and Simple.

- It asks for `/api/snapshot` every 2 seconds while its tab is visible, and redraws only the view on screen.
- The trend lines come from `/api/history`, asked for only while This PC is open.
- A tab in the background takes one quiet look every 15 seconds (`/api/snapshot?peek=1`) and updates only its
  title and its tab icon. That look does not count as somebody watching, so the monitor stays at its slow
  pace.
- Every answer carries a mark of the code the server is serving. A page that sees the mark change knows the
  app was updated while it stayed open, and loads itself again at a quiet moment (`static/fresh.js`).
- Nothing on the page animates forever, and nothing moves while nothing changes.

**Acting is somebody else's job.** The monitor never stops, deletes or changes anything. Typing in a
terminal, starting, renaming or closing one, saving and restoring them, starting the full update and adding
links to the wiki all go to a separate program: the terminal service, which is `ttyd` running
`terminal/attach.sh`. The monitor only carries the connection to it (`/tty/`), on that service's private
socket. [TERMINALS.md](TERMINALS.md) and [SECURITY.md](SECURITY.md) have the details.

## How agents are found

- **Claude Code**: processes named `claude`, joined with `~/.claude/sessions/<pid>.json`, which holds the
  session's title and whether it is busy, idle or waiting. That file is internal to Claude Code and may
  change. If it does, agents still appear, with their state shown as unknown.
- **Context** is how many tokens a session's conversation holds right now. It is read from the newest message
  in the session's transcript under `~/.claude/projects/`, reading only what was appended since the last
  look.
- **Sub-agents** (Claude Code): an agent can hand part of its work to sub-agents, which run inside its own
  process, so there is no process to look at. Claude Code keeps a transcript for each next to the session's
  own (`<session>/subagents/agent-<id>.jsonl`) and a small note saying what kind it is and, in a few words,
  what it was asked. A sub-agent is listed while the end of its transcript shows it has not given its answer
  yet and the file was written in the last 15 minutes (and since the agent itself started). Only the end of
  those files is read, and only when they change. From them the page takes the tool the sub-agent is waiting
  on, by name only: nothing it read, wrote or ran. A sub-agent has no processor or memory figure of its own.
  What it uses is in its agent's row.
- **Cloud sessions**: Claude Code sessions running in the cloud, launched from this PC by a launcher that
  keeps a log of what it started. Nothing on the PC knows what such a session is doing, so its state is read from the
  git branch it works on: one read-only GitHub query for all sessions that have not finished, through your
  own `gh` login, at most once a minute (every five minutes when nobody has the page open), and none at all
  when no cloud session is running. This is the only time the monitor reaches the internet.
  [CLOUD.md](CLOUD.md) has the rest.
- **Emdash** sessions (the Emdash app runs agents in tmux sessions of its own) are labelled "project / task"
  from two variables Emdash sets.
- **Codex**: processes named `codex`, with state, model and token counts read from the session's rollout
  file under `~/.codex/sessions/`. This side was built from the files Codex leaves on disk, not against a
  running session, and it is the weak part: every process named `codex` that is not a known side command is
  taken for a session, and a Codex that has been quiet for 90 seconds in the middle of a turn shows as
  "Possibly waiting for you".
- **Left behind**: Claude Code marks every process it starts, in that process's environment. A marked
  process that is no longer underneath a running agent was left behind. A headless browser or dev server
  without the mark is listed as a maybe, and only when it has run for half an hour with no terminal, after
  its parent has gone, in a group of processes that hosted an agent. Nothing else is listed, so your own
  browser, editor and apps never appear.
- **Temp files**: a `tmpfs` mounted at `/tmp` or `/dev/shm` is counted as memory, not disk, because that is
  where its files live. Each Claude Code session's scratch folder under `/tmp/claude-<uid>/` is sized and
  shown with that agent.
- **Nothing secret is read.** Of a process's environment only a fixed list of harmless variables is ever
  looked at (`ENV_KEYS` in `agents_manager/agents_claude.py`), and command lines never reach the page: a
  leftover is described in a few fixed words ("Headless browser", "Dev web server").

## How it stays light

- The monitor samples every 10 seconds instead of every 2 when no page has asked in the last 12 seconds, and
  the page stops asking while its tab is hidden.
- Folder sizes are measured rarely: every 12 hours, and sooner when free space on the main disk has changed
  by gigabytes. A separate process does it, at the lowest priority, sleeping most of the time, and not at
  all while the machine is overloaded. As a service, that process runs in a memory group of its own, so the
  file cache it fills while walking build folders is not counted against the monitor.
- Transcripts are read incrementally: only the bytes added since the last look. After reading a big file the
  monitor tells Linux it does not need that file kept in memory.
- Only the view on screen is redrawn, and the page draws nothing while nothing changes.
- The monitor watches its own cost, shown at the foot of the page. Above 5% of one processor thread it
  drops to the slow pace until it is back under 3%. Above 25% over four minutes it stops itself, with an
  exit code (75) that systemd is told not to restart it from.
- The unit file sets the limits for the service and its helpers: `MemoryHigh=192M`, `MemoryMax=256M`, no
  swap (`MemorySwapMax=0`), and `ManagedOOMPreference=avoid`, which asks the system's memory-pressure killer
  to end something else first. `MemoryHigh` sits well above normal use on purpose: a service that lives at
  that line is made to give memory back all day, and is then the first to be ended when memory runs short,
  which is exactly when a monitor is needed.
- The monitor pings systemd every 30 seconds. If its sampler ever hangs, systemd restarts it after 90.

Measured on the author's workstation with 8 agent sessions open and nobody looking at the page: about 0.2%
of one processor thread, and about 25 MB of memory. Your own figures are at the foot of the page, and
`python3 -m agents_manager bench` prints the cost of each part.

## Where programs are looked for

Some places name a program by its full path, and others by its name alone, which means the first one on
`PATH`.

| Program | Run by its full path in `/usr/bin` | Run by name, through `PATH` |
|---|---|---|
| `python3` | `lelelilo-agents-manager.service` (the monitor). `terminal/attach.sh`, for what it asks of the saved-terminals list and for the wiki's folder. `wiki/ingest.sh` and `updater/update-pc.sh`, for small helpers | `install.sh`, to get the page's address for the menu entry and to print the addresses at the end. `install-terminal.sh`, to work out where the socket goes. Every `python3 -m …` command in the documentation, the tests included |
| `tmux` | The monitor (`agents_manager/tmux.py`): the list of sessions and the view-only screen. The tests, to decide whether to skip the 27 that need it | `terminal/attach.sh`: joining, starting, renaming, closing and restoring a session |
| `ttyd` | `lelelilo-agents-manager-terminal.service` | `install-terminal.sh`: its check that ttyd is there and has the options it needs |
| `nvidia-smi` | The monitor (`agents_manager/gpu.py`) | Nowhere |
| `journalctl` | The monitor (`agents_manager/klog.py`) | Nowhere |
| `gh` | The monitor (`agents_manager/cloud.py`), for cloud sessions only | `wiki/ingest.sh`, to warn when it is not signed in |
| `systemd-run` | The monitor (`agents_manager/folders.py`), as a service only, to give the folder-sizing process a memory group of its own | `terminal/attach.sh`: tmux itself, the full update and the wiki ingest each start as a unit of their own |
| `claude` | Nowhere | `wiki/ingest.sh`. A restored terminal has `claude --resume …` typed into it, so there the terminal's own shell finds it |

The folder-sizing process is run with the same Python as the monitor.

What follows from the table:

- The monitor never looks for a `ttyd` program. It only looks whether the terminal service's socket is there
  (`_socket_alive` in `agents_manager/sampler.py`), and the page offers typing when it is.
- `install-terminal.sh` and the unit it installs can mean two different copies of ttyd. With ttyd on `PATH`
  and none at `/usr/bin/ttyd` (built into `/usr/local/bin`, a download in `~/.local/bin`), the script's
  check passes, it installs the units, and the service cannot start. The script can still end with
  "Terminals are on.", and the page goes on saying "Typing is off". To know, ask systemd:
  `systemctl --user is-active lelelilo-agents-manager-terminal`.
- With tmux on `PATH` and none at `/usr/bin/tmux`, the monitor counts tmux as missing: no terminals are
  listed although `tmux` works in your shell, and 27 tests are skipped.
- `install.sh` runs `python3 -m agents_manager url` with the `python3` on `PATH`, once before it enables the
  service. If that `python3` cannot run the app, the script stops there: the unit file is written, and the
  service is neither enabled nor started.
- The monitor reads tmux with `/usr/bin/tmux`, and the terminal script acts on tmux with the `tmux` it finds
  by name. The `PATH` that counts for the script is the one of the service that runs it, which is not
  necessarily your shell's.
- Without `/usr/bin/gh`, or without a `gh` login, cloud sessions are still listed, with "Can't check" as
  their state.

Check before installing, and go by the second line where the two differ:

```bash
command -v python3 tmux ttyd                           # what the install scripts and attach.sh find
ls -l /usr/bin/python3 /usr/bin/tmux /usr/bin/ttyd     # what the monitor and the services run
/usr/bin/python3 --version                             # must be 3.11 or newer
```

Python must be 3.11 or newer because the settings file is read with `tomllib`. With 3.10 the app runs until
there is a settings file, and stops then.

Three habits of the author's machine are still in the code:

- sub-folders of `/data/scratch` are sized, if that folder exists;
- a folder under `/data/` is labelled "not on the main disk" in "Biggest folders";
- the Disks card says "Files in /tmp are held in memory, so they are counted under Memory", and agents'
  scratch folders under `/tmp` are listed as "Temp files held in memory", whether or not `/tmp` is a RAM disk
  on your machine. The figures themselves do check: `/tmp` counts as memory only where it is a `tmpfs`.

## Layout

```
agents_manager/
  procfs.py sysfs.py gpu.py klog.py     readers for /proc, /sys, nvidia-smi, the journal
  proctable.py attribution.py           process tree, which process belongs to which agent
  agents_claude.py agents_codex.py      session files and state mapping
  leftovers.py folders.py dirscan.py    leftover rules, folder watch list, gentle folder sizing
  tokens.py                             tokens in each session's context, read incrementally from transcripts
  subagents.py                          the sub-agents an agent is running now, from the end of their transcripts
  cloud.py                              cloud sessions launched from this PC, their state read from GitHub
  tmux.py                               which tmux pane an agent is in, and what it shows (read-only)
  saved.py                              which terminals to bring back after a restart: finds the conversation in each,
                                        keeps the list up to date (the terminal service does the bringing back)
  conversation.py                       earlier turns of a Claude Code conversation, for the view-only page
  updates.py                            what the full update is doing and its log, read from its own files
  wiki.py                               the wiki of saved links: the vault's notes, read for the page at /wiki/
  hq.py                                 Lelelilo HQ: what /api/hq says of each agent, and the files served at /hq/
  disks.py history.py alerts.py         time-to-full; trend buffers, the event log and the one function that writes
                                        files; health rules
  config.py                             the defaults, and the optional settings file
  sampler.py httpd.py __main__.py       the two worker threads, the GET-only server, commands
  __init__.py                           the version
  static/index.html app.js app.css      the dashboard (no framework, nothing loaded from the internet)
  static/look.js                        which look this device uses, set before the page is drawn
  static/terminal.html terminal.js      the terminal page (/terminal to type, /watch to view only): text size,
                                        the key pad, earlier conversation
  static/nav.js                         the bar of terminals (one tab per session, with its status) on that page
  static/wiki.html wiki.js wiki.css     the wiki page
  static/tab.js                         the browser tab's icon: who is waiting, how the PC is
  static/fresh.js                       an open page notices that the app was updated, and loads itself again
  static/moved.js                       what a browser remembered under the app's earlier name, carried over once
  static/logo.svg app-icon.svg          the app's mark, by itself and on a full square
  static/icon-192.png icon-512.png apple-touch-icon.png manifest.webmanifest
                                        name and icon for a phone's home screen
  static/grain.png                      the fine grain on glass panels
terminal/attach.sh                      what the terminal service (ttyd) may do: join, start, rename or close a tmux
                                        session, save the open ones, restore the saved ones (or one saved or closed
                                        one), take one off its list, switch restoring at login on or off, start the
                                        full update, put links into the wiki's inbox, start the wiki ingest
updater/update-pc.sh                    the full update of the PC (runs as you): every step, its record and its log
updater/update-system.sh                its root part, one fixed action per call (installed by install-updater.sh)
wiki/ingest.sh                          turns the links waiting in the wiki's inbox into notes: Claude Code, unattended
wiki/ingest-settings.json               what that unattended Claude may do
wiki/log_filter.py                      turns Claude Code's stream of events into a log a person can read
lelelilo-agents-manager.service         the monitor, as a per-user service (install.sh fills in the folder)
lelelilo-agents-manager-terminal.service
                                        the terminal service (install-terminal.sh fills in the folder and the socket)
lelelilo-agents-manager-restore.service runs the restore when you log in, while the switch on the page is on
install.sh install-terminal.sh          install the monitor, and the terminal service, as per-user services
install-updater.sh                      the one-time setup for the update's root actions (run with sudo)
uninstall.sh                            stops the services and removes the units and the menu entry
config.example.toml                     every setting with its default, to copy and edit
tools/make-grain.py                     draws static/grain.png
tools/                                  also holds the one-time move for an install made under the app's earlier name
tests/                                  unit tests, including the read-only and no-secrets checks
docs/AGENT_SETUP.md                     instructions for a coding agent that installs the app for you
docs/ARCHITECTURE.md                    this file
docs/SETTINGS.md                        every setting, and opening the page from a phone
docs/TERMINALS.md                       terminals in detail, and how they are saved and brought back
docs/SECURITY.md                        who is answered, what is refused, what reaches the page
docs/UPDATER.md  docs/CLOUD.md  docs/WIKI.md  docs/HQ.md
                                        the extras: the full update, cloud sessions, the wiki, Lelelilo HQ
README.md                               what it is, and how to install it
CLAUDE.md                               notes for coding agents that change the code
LICENSE                                 MIT
```

## What it keeps on disk

Settings are read from `~/.config/lelelilo-agents-manager/config.toml` and never written.

State is kept in `~/.local/state/lelelilo-agents-manager/`, a few hundred kilobytes:

| File | What it holds |
|---|---|
| `history.bin` | The trend lines for 24 hours and 7 days. The 1-hour range lives in memory only |
| `events.json` | The event log: problems and crashes, shown for 48 hours |
| `registry.json` | What is known about agents that ended (so their leftovers can be named), the last folder sizes, and which crash reports were already seen |
| `tokens.json` | How far each transcript has been read |
| `cloud.json` | Which cloud sessions are known to be done |
| `saved-terminals.tsv` | The terminals to bring back after a restart |
| `closed-terminals.tsv` | The terminals you closed, newest first |
| `restore-at-login` | An empty marker: present while "bring them back when I log in" is on |
| `update/` | The record and the logs of the full update, written by `updater/update-pc.sh` |
| `wiki/` | The record and the logs of the wiki ingest, written by `wiki/ingest.sh` |

Inside the Python package one function writes files, `history.atomic_write`, and only into this folder. The
two list files have a second writer, the commands the terminal service runs, so each change to them is made
under a lock.

## Tests

```bash
python3 -m unittest discover -s tests
```

More than 330 tests, about 35 seconds, no dependencies. Run them in the cloned folder: one of them asks git for the list
of tracked files. They are run on Python 3.14 here; the code needs 3.11 or newer.

- `tests/test_parsers.py`: the readers of `/proc`, `/sys`, `nvidia-smi`, the journal, tmux and the routing
  table, each against a small fixture.
- `tests/test_logic.py`: trend buffers, time-to-full, agent states, which process belongs to which agent,
  leftovers, token counting, the earlier conversation, sub-agents, the saved-terminals rules, settings and
  the health rules.
- `tests/test_server_safety.py`: what the server refuses (other methods, odd paths, foreign `Host` and
  `Origin`), who may reach terminals in every combination of the settings, the access code, the app's name
  and icons, pages that follow updates, that the code has no call that stops, deletes or changes anything,
  which programs may be started and where, which tmux commands may appear and where, that loading the
  monitor imports nothing heavy, and that a secret planted in a process's environment and command line never
  reaches a snapshot.
- `tests/test_look.py`: the five views and what each holds, the two looks and which device gets which, dark
  only, and that every colour a page uses is defined.
- `tests/test_cloud.py`: reading the launcher's log, the one GitHub query and that it only reads, how a
  session's state is judged, and what the page is told.
- `tests/test_updater.py`: the update's root part and how little it accepts, each step of the update against
  stand-in programs in a home folder of its own, and what the page is told.
- `tests/test_wiki.py`: reading the vault and what is never shown, the routes, adding links, the ingest with
  a stand-in for Claude Code, and what the unattended Claude may do.
- `tests/test_hq.py`: what `/api/hq` says of each agent, and which files are served at `/hq/`.
- `tests/test_renamed.py`: files written under the app's earlier name are still read, what a browser
  remembered is carried over, names that must agree do, and the one-time move in a home folder of its own.

27 of them drive `terminal/attach.sh` against a tmux server and a home folder of their own, in a temporary
folder, so your sessions and saved terminals are never touched. They are skipped where `/usr/bin/tmux` is
missing. One more needs `node` on `PATH` to run the page's own script, and is skipped without it.
