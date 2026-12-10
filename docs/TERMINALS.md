# Terminals in detail

The Agents Manager lists every tmux session on the PC, shows what is on its screen, and, once a small extra
service is installed, lets you type in it from a browser, on the PC or on a phone. The
[README](../README.md) has the short version. This page has the rest: what a row shows, the two ways of
opening a terminal, the keys a phone gets, how terminals are saved and brought back, and how the part that
types is wired. Who may do what from which device is summed up [below](#who-may-view-and-who-may-type) and
explained in [SECURITY.md](SECURITY.md). Every setting named here is described in
[SETTINGS.md](SETTINGS.md).

All of this is for sessions **started inside tmux** (`tmux new -s work`, then `claude` or `codex` in it, or
**New terminal** on the page). An agent started in a plain terminal window is listed, marked "not in tmux",
and cannot be opened from the page. For those, use the agent's own remote access (Claude Code has Remote
Control).

## A row, and its summary

The **Agents** view is one table. Every Claude Code and Codex session and every tmux session gets a row:

- an agent that runs inside a tmux session shares one row with it;
- a tmux session with no agent in it has a row of its own, which says "No agent" and what is running there;
- an agent outside tmux has a row that says "not in tmux".

The rows are in this order: agents waiting for you, then working, then idle (the one that became idle last
on top), then terminals with no agent, by name.

A row shows the terminal's name with the title of the conversation in it, a pill for what the agent is doing
and for how long, what it is doing in a few words, its model and how many tokens are in its context. A
"Codex" or "Emdash" tag marks what kind of session it is, and a small bookmark marks a terminal that is
saved (see [below](#saving-the-terminals-and-bringing-them-back)). A row that waits for you is tinted gold.

At the end of the row are the two ways in, as round buttons that say what they are when pointed at:

- an eye, **View**: look at the terminal without being able to type;
- a keyboard, **Type**: open the terminal itself. It is gold on the row that waits for you.

The same pair, in the same order, is in the summary and in the **View only | Type** switch of the terminal
page. A button is missing where the device may not use it, or where the terminal cannot be opened.

A press anywhere else on the row opens its **summary**: the state and the conversation's title; a grid of
small numbers (the agent, its model, its context, how long it has been running, the processor and memory it
uses, graphics memory and temp files when there are any); the folder it works in with its git branch; what
it is running now; its sub-agents and cloud sessions; the terminal's size, how many places it is open in,
and whether it is saved. For a Claude Code session the last exchange follows: what you asked and what it
answered. At the bottom are **View only**, **Type**, **Rename** and **Close**. The summary follows every
refresh while it is open, and closes by itself when its terminal is gone.

## View only, and typing

**View** opens `/watch?s=NAME`: a copy of the session's screen, colours included, read again every second
while the page is in front. The page does not join the session and does not resize it. Nothing you press is
sent, and the page says so: a hatched strip at the top, a dashed frame around the screen, and a nudge of
the strip when you start typing. View only needs tmux and nothing else. It shows the pane you would land on
if you joined the session.

Claude Code draws full-screen, so tmux keeps no scrollback for it and the screen only ever shows the latest
part. For those sessions, scrolling up to the top loads the **earlier conversation** above the screen, page
by page back to its start: what you typed, what the agent answered, and one line per action it took. It is
read from the session's own record under `~/.claude/projects/`. What was said since is added every ten
seconds. Codex sessions have no earlier conversation here.

**Type** opens `/terminal?s=NAME`: the session itself, in the browser. It is the same session your local
terminal shows, with all its windows, and what you type goes into it. This needs the terminal service, see
[Switching typing on](#switching-typing-on).

Both pages have a text-size control (A− and A+). The size is remembered on the device, one setting for
typing and one for viewing. Until you change it, the view-only page picks the size that makes the session's
width fit the window.

## The bar of terminals

The terminal page, typing or view only, has one bar: the way back to the main page, a tab per tmux session,
the **View only | Type** switch, the text size and, when typing, a button that shows or hides the keys.

A tab is a mark for what its agent is doing and the terminal's name. The mark is a square for waiting for
you, a filled dot for working and a ring for idle; a terminal with no agent has no mark. The tabs are in the
order of the Agents table. The terminal on screen is the raised tab, and it also says its state in words
("Idle · 6 min"). Another tab switches terminal in the same mode. A terminal that waits for you stays tinted
gold for as long as it waits.

A small dot after a name means that terminal has something for you since you last opened it: its agent
finished (it was working, now it is idle) or it began to wait for you. The dot goes when you open that
terminal, or when its agent is at work again. Pointing at it does not clear it. This is remembered per
browser tab, so it is not lost while you move from one terminal to another.

When the tabs do not all fit, the row scrolls sideways and fades out at the side that has more. If a
terminal that wants you (it is waiting, or it has its dot) is out of view, a small button with an arrow and
a dot appears at that end of the row, gold when one of them is waiting. Pressing it brings the nearest one
into view. By itself the row only scrolls to keep the terminal on screen in view. In a window up to 700
pixels wide, the tabs take a row of their own under the rest.

The switch takes the same session from one mode to the other. A side that this device may not use, or that
needs the terminal service when it is not running, is greyed out and says why when pointed at.

## Keys on a phone

A phone's keyboard lacks the keys a terminal program needs. On a touch screen the typing page adds a pad
under the terminal. It always fits the width, and nothing in it scrolls:

| | | | | | | |
|---|---|---|---|---|---|---|
| Wheel up | Esc | Tab | Page Up | Up | Page Down | Enter |
| Wheel down | Shift+Tab | ⋯ | Left | Down | Right | (the same Enter: one tall key) |

| The pad | With the rare keys shown |
|---|---|
| <img src="img/typing-phone.webp" width="280" alt="The typing page on a phone: an agent asks which layout to use; under the terminal, the pad of keys"> | <img src="img/typing-phone-more.webp" width="280" alt="The same page after pressing the key with three dots: one more row with Ctrl+C, Ctrl+O, Ctrl+B and Ctrl+End"> |

(The agent in the pictures is a stand-in that plays the part.)

- The two keys at the left edge, a mouse with an arrow, are the mouse wheel: they scroll up and down the way a
  wheel does on a computer. One press is three notches, and a held key glides one notch at a time. A program
  that takes the mouse, such as Claude Code in full screen, scrolls its own view, and nothing is typed into
  it. To a program that does not, a wheel inside tmux is the Up or Down arrow, on a computer as well as here.
- The arrows sit where they sit on a keyboard, with Page Up and Page Down beside Up.
- A held wheel key, arrow or Page key repeats: after about a third of a second, then about 14 times a second.
  It stops when you lift the finger, slide off the key, or leave the page.
- `⋯` shows one more row with the rare keys: Ctrl+C (stop), Ctrl+O (expand), Ctrl+B (the tmux prefix) and
  Ctrl+End (jump to the latest output). That row closes again after one press, so Ctrl+C is not hit by
  accident.
- The phone's own keyboard comes up when you tap in the terminal, and only then. The pad's keys, the
  text-size buttons and the keys button never bring it up, and never close it while you type. Once you put
  the keyboard away it stays away until you tap in the terminal again. A real keyboard connected to the
  phone or tablet types all the while. The page keeps everything above the on-screen keyboard.

The keys button in the bar shows or hides the pad on any device, and the choice is remembered there. The
pad starts shown on a touch screen and hidden elsewhere. A touch screen that reports itself as a mouse can
be given the pad with `&keys=1` at the end of the address. The view-only page has no pad: nothing is sent
from it.

## New terminal

**New terminal** is the gold button at the top of Agents; on a phone it is **New** in the bar at the
bottom. It asks for a name, starts a tmux session with that name in your home folder, and opens it, ready
to type.

- A name is up to 64 letters, digits, dashes and underscores, starting with a letter or a digit. No spaces,
  and no dots: tmux does not keep dots in names. A name that is already in use is refused.
- The tick box under the name, off each time the sheet opens, makes it a **project** instead: a new folder
  `~/Projects/NAME`, the session started there, and `claude` typed into it, so Claude Code is waiting when
  the terminal opens (a new folder first asks whether you trust it). The folder must be new. If
  `~/Projects/NAME` already exists nothing is made, so a second agent is never started by mistake in a
  project someone is working in. There must already be a `Projects` folder in your home folder.
- Pressing Cancel while it is being made closes the sheet and nothing else happens; a terminal that was
  already made is simply in the table.

## Rename and close

Both are in a terminal's summary.

- **Rename** gives the session another name, by the same rules as a new one. Its entry in the saved list
  follows it.
- **Close** ends the tmux session and everything running in it, after asking once more. The question says
  when an agent is working or waiting in it, and whether its conversation will wait under Past terminals.

Rename and Close are for terminals you started yourself. Terminals that the Emdash app started show
neither: Emdash finds its sessions again by name and expects them to be there, so they are Emdash's to
rename or end. A session counts as Emdash's when its name is the kind Emdash gives (ending in a dash and ten
hex digits, like `web-store-3f9c2e7a1b`), or when an Emdash window is or was attached to it. Such rows carry
an "Emdash" tag. Sessions with an Emdash name are not saved either.

New terminal, Rename, Close, and everything under the next heading are done by the terminal service, so
they need typing to be allowed on the device (`terminal_type`). Where it is not, the buttons are not shown.

## Saving the terminals, and bringing them back

tmux sessions do not survive a restart of the PC. The conversations in them do. So the Agents Manager keeps
a list of the terminals that are open: the name of each, the Claude Code conversation running in it, the
model it was started with, and the folder that conversation was started in. A terminal without a
conversation is saved as an empty terminal in your home folder. A Codex session is saved as a terminal
only: it comes back empty.

### The list keeps itself up to date

Nothing needs pressing:

- a new terminal is added once it has been seen open for 20 seconds (the monitor looks at tmux every 10
  seconds while a page is open, every 60 otherwise);
- when the conversation in a terminal changes (`/clear`, or another one started there), the new one is
  saved in its place. While no conversation runs there (Claude was closed, or is still coming up) the saved
  one stays;
- a renamed terminal keeps its entry, and a conversation resumed in another terminal moves there;
- a terminal you close is taken off: at once when closed from the page, after it has been gone for 20
  seconds when it ended some other way while tmux kept running. If it held a Claude conversation it moves to
  the closed terminals instead of being forgotten.

It never forgets a terminal merely because it is gone. After a restart of the PC, or if tmux itself
crashes, nothing is running, and everything that was open is still on the list.

A small bookmark marks what is saved, next to the name in the Agents table, and the summary says it in
words. The bookmark is filled when what is saved is what is there now, and an outline when the terminal is
saved with something else: another conversation, one that is not running there now, or, for an agent whose
conversation cannot be saved, the terminal alone.

To keep the list by hand instead, set `terminal_autosave = false`. It then changes only when you press
**Save current terminals** in the Saved terminals card, and closing a terminal moves nothing to the closed
ones.

### Past terminals

**Past terminals** is a view of its own in the menu; on a phone it is the link at the foot of Agents. It
lists the terminals that are not running and can come back one at a time:

- **Lost at a restart**: saved, but not running;
- **Closed**: the ones you closed, newest first, only those that held a conversation.

Each shows its name, the conversation's title (the name you gave it with `/rename`, else the one Claude
Code made, else the last thing you typed) and when it was last active. Each has two buttons:

- **Restore** brings that one back with its conversation. If a terminal with that name is open by now, it
  comes back as `NAME-2` (up to `NAME-9`).
- **×** takes it off the list, without asking. The conversation itself stays in Claude Code's history:
  `claude --resume` in its folder still finds it.

Closed terminals never come back by themselves: not with Restore all and not at login.

### Restoring

**Restore all**, above the lost ones, and **Restore saved terminals**, in the **Saved terminals** card at
the end of that view, do the same thing. Each saved terminal that is not running is started again: a tmux
session with the same name, in the saved folder, with `claude --resume <conversation>` typed into it (and
`--model` if the conversation was started with one). A terminal without a conversation comes back as an
empty terminal in your home folder.

Restoring never touches a terminal that is running. A conversation that is already open somewhere is
skipped, and so is a name that is in use or a folder that is gone; the answer says which and why. Pressing
it twice does no harm.

With **Bring them back when I log in to the PC** ticked in that card, the same restore runs by itself each
time you log in to the desktop. It is off until you tick it. The tick box is there once
`./install-terminal.sh` has installed the unit that does it (`lelelilo-agents-manager-restore`).

### Forgetting

**Forget what is not running**, in the same card, makes the list exactly the terminals as they are right
now. It first says which saved ones are not running and would be dropped, and which are open without the
conversation saved with them; a second press does it. With `terminal_autosave = false` the same button
reads **Save current terminals** (then **Save again**).

The two lists are small text files in `~/.local/state/lelelilo-agents-manager/`: `saved-terminals.tsv`
and `closed-terminals.tsv`, one line per terminal.

## Switching typing on

Viewing works as soon as the Agents Manager runs. Typing, and every action above, needs a small extra
program, [ttyd](https://github.com/tsl0922/ttyd), version 1.7.4 or newer, set up once. On Ubuntu:

```bash
sudo apt install ttyd
./install-terminal.sh
```

`install-terminal.sh` needs no `sudo`. It checks that the ttyd it finds has the options it needs, then
writes and enables two per-user units:

- `lelelilo-agents-manager-terminal.service`, the terminal service (ttyd);
- `lelelilo-agents-manager-restore.service`, which brings the saved terminals back at login and does
  nothing until you tick the box for it.

Check that it came up with `systemctl --user is-active lelelilo-agents-manager-terminal`. The unit runs
`/usr/bin/ttyd` and points at the folder you installed from; if you move that folder, run the script
again. Until the service runs, the Agents view says "Typing is off" with the command, and the Type side of
the switch is greyed out.

To switch typing off again: `systemctl --user disable --now lelelilo-agents-manager-terminal`, or set
`terminal_type = "off"` and restart the Agents Manager.

Not needed by the Agents Manager: Ubuntu's ttyd package also sets up a system service of its own,
`ttyd.service`, which puts a login prompt on port 7681 of the PC's loopback address (its options are in
`/etc/default/ttyd`). `systemctl is-enabled ttyd` says whether it is on. If you do not want it:
`sudo systemctl disable --now ttyd`.

## The terminal service

How typing is wired, and what that means:

- **ttyd is not on the network.** It listens on a socket file in your login session's runtime folder
  (`$XDG_RUNTIME_DIR/lelelilo-agents-manager-ttyd.sock`, or the path in `terminal_socket`). The only way
  to it is through the Agents Manager, on the same address as the dashboard, under `/tty`, after the
  Agents Manager has decided that the device may type.
- **It runs one script**, `terminal/attach.sh`, with words taken from the address. The script checks every
  word and accepts a fixed list of requests and nothing else: join a session, start one, rename one, close
  one, save, restore, take one off a list, switch restoring at login on or off, start the full update of
  the PC, and two for the wiki. [SECURITY.md](SECURITY.md) lists them one by one. Each action answers with
  one line and leaves.
- **The first terminal started from the page after a restart of the PC is what starts tmux itself**, and
  every terminal after it descends from that. The script asks your login session (systemd) to start it, as
  a small unit of its own (`lelelilo-agents-manager-tmux-…`), instead of starting it inside the terminal
  service. Terminals made from the page therefore behave like ones you open yourself: `sudo` and snap
  programs (Chromium, Firefox, Blender) work in them, programs started in them can open windows, and
  restarting the terminal service does not end them.
- **Screen size.** While you use a session from a smaller screen, tmux resizes the session to that screen;
  your local terminal shows it at that size until you use it there again. View only never resizes anything.
- **An update of the app does not cut you off.** A page that notices newer code loads itself again, but a
  typing page waits until it is out of sight or has no terminal on it.

## Who may view and who may type

Two settings, one for each:

| Setting | Guards | Default |
|---|---|---|
| `terminal_view` | The view-only screen of a session, its earlier conversation, and the log of the full update | `"local"` |
| `terminal_type` | Typing in a session; starting, renaming and closing one; saving, restoring and forgetting; starting the full update; adding links to the wiki | `"local"` |

Each takes one of three values:

| Value | This PC | Another device that the page answers |
|---|---|---|
| `"local"` | Allowed | Refused |
| `"lan"` | Allowed | Allowed. If an `access_code` is set it must be entered first; if none is set they get straight in |
| `"off"` | Refused | Refused |

So with the defaults a phone sees the dashboard, with the names of your sessions and what their agents are
doing, but cannot look into a terminal or type in one. With both settings `"off"` the monitor does not ask
tmux anything, and the table lists agents only.

Three things to know before you rely on this table, all explained in [SECURITY.md](SECURITY.md):

- "This PC" is anything that connects from the machine itself, other user accounts included.
- "View" shows the screen as it is, secrets on it included.
- **With `terminal_type = "lan"` and no `access_code`, any device on the network can run commands as
  you.**

## Limits

- **8 at once.** The terminal service runs ttyd with `-m 8`. Every terminal open for typing is one, in
  whatever browser tab or device it is open. Each action (start, rename, close, save, restore, forget, the
  login switch, starting the update, adding links) makes a short connection under the same limit. View only
  does not use ttyd and is not counted. A device that stops taking what it is sent for 30 seconds (a phone
  gone to sleep, a dropped Wi-Fi) is let go, so it does not hold a place.
- **32 saved, 32 closed.** Each list holds at most 32 terminals. Pressing *Save current terminals* says
  which were left out; the list that keeps itself up to date stops at 32 without saying so.
- **Names.** A session can be opened from the page when its name is up to 64 letters, digits, dots, dashes
  and underscores. A session with another kind of name (a space, say) is listed but has no buttons.
- **The default tmux server.** Typing, every action and saving work on the tmux server that plain `tmux`
  talks to. A session on another socket (`tmux -L name`) is listed when an agent runs in it and can be
  viewed, but not typed in.
- **Claude Code only:** the earlier conversation, the last exchange in the summary, sub-agents, and coming
  back with the conversation after a restart. A Codex terminal comes back empty.
- **The view-only screen is one pane**, the one you would land on when joining the session, and at most
  400,000 characters of it.
- **Only two fixed lines are ever typed for you.** Restoring types `claude --resume <conversation id>` (with `--model`),
  and a new project types `claude`, each only into a session that was created a moment before by the same
  request. Nothing else is typed by the service itself.
- **Plain HTTP, no accounts.** What you type crosses the network unencrypted. See
  [SECURITY.md](SECURITY.md).
