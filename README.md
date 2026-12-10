# Lelelilo Agents Manager

One page that shows every AI coding agent on your Linux PC (Claude Code and Codex): who is working, who is
waiting for you, and who is idle. Open it on the PC or on your phone, look into any agent's terminal, and answer
it from there. The same page says how the PC itself is doing.

![The Agents view on a desktop: a side menu, and one table of agents with the one that waits for you on top](docs/img/agents-desktop.webp)

It is for people who leave agents working in tmux and want to stop walking from terminal to terminal to find the
one that has a question. It runs on your own machine, uses only Python's standard library, and loads nothing
from the internet.

## Watch it first

[![Three moments of the film: the list of agents, answering one from the computer, and the keys on a phone](docs/tutorial-preview.webp)](docs/tutorial.mp4)

[The film](docs/tutorial.mp4) is under three minutes, spoken in English, with subtitles you can switch on (also
as [a text file](docs/tutorial.en.vtt)). It shows how to read the list, answer an agent from the computer and
from a phone, start a new one, and see how the PC is doing. The projects in it are made up, and the agents in its
terminals are stand-ins that play the part.

## What you get

- **Every agent in one table.** The ones waiting for you first, in gold, then the ones working, then the idle
  ones. For each: what it is doing, for how long, its model, how full its context is, and the sub-agents it is
  running right now.
- **Its terminal, in the browser.** The eye button shows an agent's terminal without being able to type. The
  keyboard button opens it to type in. On a phone there is a pad for the keys a phone keyboard lacks: arrows,
  Esc, Tab, a tall Enter, and two keys that scroll like a mouse wheel.
- **A mark when someone waits.** The browser tab's icon gets a gold dot when an agent waits for you, and a mark
  when the PC needs attention, so you can keep the page in a background tab.
- **New terminals, and the old ones back.** Start a tmux terminal (or a whole new project with Claude Code in
  it) from the page. Terminals are saved, so after a restart of the PC each comes back with its conversation.
- **The PC's health.** Processor, memory, graphics card, disks, temperatures, the busiest programs, the biggest
  folders, what agents left running, and one row per problem with the reason in plain words.

| On a phone | The PC's health |
|---|---|
| <img src="docs/img/agents-phone.webp" width="300" alt="The Agents view on a phone: stacked rows and a bar at the bottom"> | ![The This PC view: four tiles with trend lines, then disks, programs, temperatures and folders](docs/img/this-pc-desktop.webp) |

## Install in three steps

You need Linux with Python 3.11 or newer. Nothing is installed with pip.

```bash
git clone https://github.com/lelelilo-studios/lelelilo-agents-manager.git
cd lelelilo-agents-manager
./install.sh
```

Then open **http://localhost:7780**. That is all: the page now lists the agents running on this PC.

`install.sh` adds a per-user service that starts when you log in, and an entry in the applications menu. It needs
no `sudo`. To try the app without installing anything, run `python3 -m agents_manager serve` instead and stop it
with Ctrl+C.

**Who can see the page.** A fresh install answers this PC and every device on the home network it is attached
to, without a password. Agent and project names are on the page. To keep it to this PC, put `listen = "local"` in
the settings file before installing:

```bash
mkdir -p ~/.config/lelelilo-agents-manager
echo 'listen = "local"' > ~/.config/lelelilo-agents-manager/config.toml
```

[docs/SECURITY.md](docs/SECURITY.md) says exactly who is answered and what the page can and cannot do.

### Typing in terminals (optional)

Looking at a terminal works at once. Typing in one, and starting, renaming or closing terminals from the page,
needs one small program and a second service:

```bash
sudo apt install ttyd
./install-terminal.sh
sudo systemctl disable --now ttyd     # the package also starts a terminal service of its own; it is not needed
```

This works for agents **started inside tmux** (`tmux new -s name`, then `claude`), or started with the page's New
terminal button. [docs/TERMINALS.md](docs/TERMINALS.md) has the details.

| On the computer | On a phone |
|---|---|
| ![The typing page: a bar with one tab per terminal, and the terminal of an agent that asks whether to run a command](docs/img/terminal-desktop.webp) | <img src="docs/img/typing-phone.webp" width="240" alt="The typing page on a phone: the terminal, and under it a pad with Esc, Tab, the arrows and a tall Enter"> |

The agent in these two pictures is a stand-in that plays the part; the page around it is the real one.

### On your phone

On the same Wi-Fi, open `http://<pc-name>.local:7780`, or the numeric address. This prints both:

```bash
python3 -m agents_manager url
```

Terminals are for this PC only until you say otherwise: to view or type from the phone, set `terminal_view` and
`terminal_type` to `"lan"` in the settings ([docs/SETTINGS.md](docs/SETTINGS.md)). With `"lan"` and no access
code, any device on your home network can type commands as you; the same page says how to set a code.

### Let your coding agent set it up

Paste this into Claude Code or Codex on the machine you want to watch:

```text
Please set up Lelelilo Agents Manager on this machine for me.

1. Clone https://github.com/lelelilo-studios/lelelilo-agents-manager into ~/lelelilo-agents-manager (use it if
   it is already there). That clone is the only change you may make before I say OK. Until then, only read.
2. Read README.md and docs/AGENT_SETUP.md in it, and follow AGENT_SETUP.md.
3. Check what this machine has: the Linux distribution, the Python at /usr/bin/python3, nvidia-smi, tmux,
   ttyd, systemd user services, and whether port 7780 is free.
4. Tell me what will work here and what will not, ask me which folders hold my projects, and wait for
   my OK.
5. Write ~/.config/lelelilo-agents-manager/config.toml for this machine: listen = "local", those folders, and
   warning thresholds that fit my disks and memory.
6. Install it as a user service. The page must answer on this PC only: that is listen = "local" in the
   settings file. Check it with ss -ltn, which must show 127.0.0.1 and the port, not 0.0.0.0.
7. Run the tests, open the page, and report: what works, what does not, and every file you created.

Do not run sudo, install any package, or switch on viewing or typing in terminals without asking me first.
```

## What it needs

| Needed | What for | Without it |
|---|---|---|
| Linux | Everything is read from `/proc` and `/sys` | It does not run |
| Python 3.11 or newer at `/usr/bin/python3` | Everything | It does not start once there is a settings file |
| systemd user services (`systemctl --user`) | `./install.sh`: start at login, restart on failure | Run it in the foreground: `python3 -m agents_manager serve` |
| Claude Code or Codex | The agents | The Agents view lists only your tmux terminals; the PC's health works by itself |
| `tmux` at `/usr/bin/tmux` | Terminals: viewing, typing, saving | Agents are listed, but there is no terminal to open |
| `ttyd` 1.7.4 or newer | Typing in a terminal; starting, renaming, closing, saving and restoring terminals | View only still works: it does not use ttyd |
| `nvidia-smi` at `/usr/bin/nvidia-smi` | The graphics card tile, graphics memory per agent | The tile says there is no reading |
| `journalctl` at `/usr/bin/journalctl` | The name of a program Linux stopped when memory ran out | That is left out |

`python3 -m agents_manager selfcheck` says which of these it found on your machine.
[docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) says where each program is looked for.

## The page

A side menu on the left and one view at a time on the right. The menu also carries a small **This PC** card (a
word for its health and four meters: processor, memory, graphics card, main disk), so the PC is in sight from
every view. The address keeps the view (`#cloud`, `#pc`...), so reload and the Back button work; the page always
opens on Agents.

| View | What it tells you |
|---|---|
| Agents | One table: every Claude Code and Codex session and every tmux terminal. Those waiting for you first, then working, then idle (the one that finished last on top), then terminals with no agent. For each: its state and for how long, what it is doing, its model, its context, and two buttons: an eye to view its terminal, a keyboard to open it and type. The one that waits for you is tinted gold and so is its keyboard button. Under an agent, the sub-agents it is running right now. Press a row for its summary: processor, memory, folder, branch, the last exchange, rename, close. "New terminal" starts one |
| Cloud | Claude Code sessions running in the cloud that were launched from this PC: the ones still at work, then the finished ones, each with its last commit and links to the session and its branch. See [docs/CLOUD.md](docs/CLOUD.md) |
| Past terminals | Terminals lost at a restart and ones you closed, each with a button to bring it back with its conversation; what is saved, and the switch that brings terminals back when you log in to the PC |
| This PC | Processor, memory, swap and graphics card with a trend line (1 hour, 24 hours, 7 days) and what it means; disks with free space, how it changed, and "full in about X"; busiest programs, temperatures and fans, biggest folders, what agents left behind (headless browsers, dev servers and other helpers never closed, with the command to stop them), and problems and crashes from the last 48 hours |
| Updates | One button that updates everything on the PC and cleans up after. Off until you set it up: see [docs/UPDATER.md](docs/UPDATER.md) |

Above whichever view is open, when something needs attention: one row per problem, with how serious, where and
for how long. "Show" opens the view that has it and outlines the place; the row opens to the reason in plain
words and the command to fix it when there is one.

On a phone (and in any window narrower than about 980 px) the menu becomes a bar at the bottom, in thumb reach:
Agents (with a gold count when one waits for you), Cloud, PC and New. The four meters sit in a slim strip on top,
agents become stacked rows, and the two views with no place in the bar are one tap away: "Past terminals" at the
foot of Agents, the update line at the top of PC.

### Two looks, both dark

Pick one in Settings (in the menu; on a phone, the button at the top right). The choice is remembered on that
device only.

- **Glass** (what a device new to the app gets): frosted panels with a lit rim over still fields of coloured
  light, whose hue follows the health level; a soft highlight follows the mouse over a panel.
- **Simple**: the same layout, flat and still. Solid panels, no light behind, no frost, grain, shadows or
  transitions. It is built to cost a browser as little as possible, for the processor and the graphics card
  alike. A device that used the app before Glass became the default, and never chose, stays on Simple.

![The Simple look: the same Agents view with flat, solid panels](docs/img/simple-desktop.webp)

In both, nothing moves while nothing changes, and only the view on screen is redrawn at each refresh. Measured on
the author's PC over 30 untouched seconds on the Agents view, in processor time: Chromium 0.16 s in Simple and
0.20 s in Glass (an empty page: 0.11 s); Firefox, which draws on the processor there, 1.60 s and 1.57 s.

## Extras, each off until you switch it on

| Extra | What it adds | Needs | Page |
|---|---|---|---|
| Typing in terminals | Type in a tmux session from the browser; start, rename, close, save and restore terminals | `ttyd`, `./install-terminal.sh` | [TERMINALS.md](docs/TERMINALS.md) |
| Updating the PC | One button for a full update and clean-up of an Ubuntu machine | `sudo ./install-updater.sh`, once | [UPDATER.md](docs/UPDATER.md) |
| Cloud sessions | The state of Claude Code sessions in the cloud, read from their git branches | A launcher that keeps a log, and `gh` | [CLOUD.md](docs/CLOUD.md) |
| Wiki of saved links | An Obsidian vault of saved links as a site, with search and "add links" | `wiki_vault` in the settings | [WIKI.md](docs/WIKI.md) |
| Lelelilo HQ | A live office of pillow characters, one for each agent | A build of the HQ page, `hq_web` in the settings | [HQ.md](docs/HQ.md) |

## Everyday commands

```bash
systemctl --user status lelelilo-agents-manager     # is it running?
systemctl --user restart lelelilo-agents-manager    # after changing settings, or after pulling a new version
journalctl --user -u lelelilo-agents-manager        # its log (normally empty)
./uninstall.sh                                      # stop it and remove the service

python3 -m agents_manager serve       # run in the foreground (the service does this)
python3 -m agents_manager url         # addresses of the page
python3 -m agents_manager selfcheck   # which data sources work on this machine
python3 -m agents_manager --once      # print one snapshot as JSON
python3 -m agents_manager bench       # cost of each part of a sample
```

The service runs while you are logged in. To keep it running when you are logged out:
`loginctl enable-linger $USER`. The unit points at the folder you cloned into, so if you move that folder, run
`./install.sh` again. Uninstalling leaves your settings (`~/.config/lelelilo-agents-manager/`) and history
(`~/.local/state/lelelilo-agents-manager/`) in place; delete those two folders and the clone to remove everything.

A page that is open while you update the app loads itself again within a few seconds, at a quiet moment (not
while a sheet is open or you are typing), so you never use an old page against newer code.

**Settings** are optional. They live in `~/.config/lelelilo-agents-manager/config.toml`, and `config.example.toml`
is a copy to start from (it shows the defaults). [docs/SETTINGS.md](docs/SETTINGS.md) lists every key.

## It only reads

The Agents Manager itself never stops, deletes or changes anything on the PC. Its server answers only `GET`
requests, only from this PC and the home network it is attached to, and refuses requests that another website
could be making through your browser. It never sends command lines or environment variables to the page.

The one way to act on the PC from the page is the terminals: typing into your own tmux sessions, and starting,
renaming, closing, saving and restoring them. That goes to a separate program, the terminal service, which
accepts a short fixed list of requests and nothing else. It is off until you install it.

It speaks plain HTTP and has no password unless you set one, so it is for your home network only.
[docs/SECURITY.md](docs/SECURITY.md) is the full account.

## Coming from PC Health

This app was called PC Health, and its services, settings folder and state folder carried that name. If it is
installed on your PC under the old name, do not run `install.sh`: put the new code in a folder of its own and
run the one-time move from there.

```bash
tools/migrate-from-pc-health.sh --check     # says what it found and whether anything stands in the way
tools/migrate-from-pc-health.sh             # the move: about half a minute without the page
```

It stops the two old services by name, moves your settings and state to the new names (keeping a copy),
installs the new services, and checks that the page answers and that your saved terminals, closed terminals
and history are all there. tmux and every agent in it keep running. Nothing is deleted: what it replaces is
kept in a backup folder, and `--undo` with that folder puts everything back. What each browser remembers (look,
text size, tab order) is carried over the first time it opens the page.

If you had set up the full update (`install-updater.sh`), run `sudo ./install-updater.sh` once more: it
installs the root helper under the new name and removes the old one.

## Status and limits

This is a personal tool, version 0.1.0, shared as it is.

- **One machine so far.** It has run on Ubuntu 26.04 with an NVIDIA card, Python 3.14, tmux 3.6 and ttyd 1.7.7.
  Nobody has tried another distribution yet.
- **Codex is the weak part.** The Codex side was built from the files Codex leaves on disk, not against a
  running Codex session. Sub-agents, the earlier conversation and restoring a conversation after a restart are
  Claude Code only; a saved Codex terminal comes back as an empty terminal.
- **It depends on files that are internal to Claude Code and Codex** (session files, transcripts, rollout
  files). They can change with any release. The readers are tolerant: what is not recognised shows as unknown
  or is left out.
- **No user accounts, IPv4 only, plain HTTP.** Whatever connects from the PC itself is treated as its owner, and
  that includes every other user account on the machine.
- **Graphics card:** NVIDIA only, and only the first card.
- **Temperatures:** AMD (`k10temp`, `zenpower`) and Intel (`coretemp`) processors, NVMe drives, and sensors
  labelled as coolant or liquid. Other sensors are not shown.
- **Drives:** ext4, ext3, xfs, btrfs, f2fs, NTFS and exFAT on a `/dev` device. ZFS and network drives are not
  listed.
- **Crash dumps** are looked for where Ubuntu's apport puts them (`/var/lib/apport/coredump`, `/var/crash`).
- **Three habits of the author's machine are still in the code:** sub-folders of `/data/scratch` are sized if
  that folder exists; a folder under `/data/` is labelled "not on the main disk"; and an agent's scratch folder
  under `/tmp` is called "Temp files in memory" whether or not `/tmp` is a RAM disk on your machine.
- **The extras were written for the author's own setup.** The updater is for Ubuntu. Adding links to the wiki
  and launching cloud sessions need tools that are not in this repository; their pages say what exactly.
- **No package.** It runs from the folder you cloned.

## More to read

| Page | What is in it |
|---|---|
| [docs/TERMINALS.md](docs/TERMINALS.md) | Viewing and typing, the bar of terminals, the phone's keys, saving terminals and bringing them back |
| [docs/SECURITY.md](docs/SECURITY.md) | Who is answered, what a request must look like, the access code, what reaches the page and what never does |
| [docs/SETTINGS.md](docs/SETTINGS.md) | Every setting and threshold, and opening the page from a phone |
| [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) | How it works, how agents are found, how it stays light, the layout of the code |
| [docs/AGENT_SETUP.md](docs/AGENT_SETUP.md) | Instructions for a coding agent that sets it up on someone's machine |
| [docs/UPDATER.md](docs/UPDATER.md), [CLOUD.md](docs/CLOUD.md), [WIKI.md](docs/WIKI.md), [HQ.md](docs/HQ.md) | The extras |
| [CLAUDE.md](CLAUDE.md) | Notes for coding agents changing the code |

## Tests

```bash
python3 -m unittest discover -s tests
```

They need nothing but Python, take about 35 seconds, and never touch your real sessions: the ones that use tmux
start a tmux server and a home folder of their own in a temporary folder. They also pin the rules above (the
monitor only reads, `GET` only, nothing secret reaches the page).

## Licence

MIT. See [LICENSE](LICENSE).
