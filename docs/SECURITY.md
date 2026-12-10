# Security

The Agents Manager has no user accounts. It is built for one person, on a machine and a network that person
trusts. This page says what the code enforces, so you can decide what to switch on. The rules are in
`agents_manager/httpd.py` (who is answered, and with what) and `terminal/attach.sh` (the one part that
acts); `tests/test_server_safety.py` checks them. The settings named here are described in
[SETTINGS.md](SETTINGS.md).

## The short version

- A fresh install answers this PC **and every device on the networks this PC is attached to**, without a
  password. They see the dashboard: host name, project and session names, folders, program names. Set
  `listen = "local"` to keep it to this PC.
- With the defaults, only this PC can look into a terminal or type in one. "This PC" means anything that
  connects from the machine itself, every user account on it included.
- The monitor itself only reads. The one part that can act is the optional terminal service, and it accepts
  a short fixed list of requests.
- With `terminal_type = "lan"` and no `access_code`, any device on the network can run commands as you.
- It is plain HTTP. Use it on a network you trust.

## What "this PC" means

"This PC", here and in the settings, means that a connection comes from a loopback address (127.x.x.x).
The server looks at nothing else, so it cannot tell who on the machine is asking. "This PC" is therefore:

- every user account on the machine, and every program any of them runs;
- a container that shares the host's network;
- whatever reaches the port through an SSH tunnel, or through a proxy running on the machine.

All of these are answered as the owner and are never asked for the access code. With the default settings
they see the dashboard and can view the screen of every tmux session the page lists. Once the terminal
service is installed they can also type in those sessions, which is running commands as you. The terminal
service's own socket is private to your user, but the Agents Manager's port passes a loopback connection on
to it.

On a machine that other people can log in to, set `terminal_view = "off"` and `terminal_type = "off"`, and
do not run `./install-terminal.sh`. `"off"` is the only value that refuses this PC as well. The dashboard
itself stays readable to them: no setting closes it to a loopback connection.

## It only reads

The Agents Manager itself never stops, deletes or changes anything on the PC. Where something should be
stopped or deleted, the page shows the command and a Copy button; you run it yourself in a terminal.

- Its server answers only `GET` requests.
- The only tmux commands it runs are four that read: `list-panes`, `list-clients`, `capture-pane` and
  `display-message`.
- It starts five programs and no others: `nvidia-smi`, `journalctl`, `tmux` (those four commands), its own
  folder-sizing worker (through `systemd-run` when it runs as a service, so the worker gets a memory group
  of its own), and `gh` for one read-only query (see [Where it reaches out](#where-it-reaches-out)).
- The only files it writes are its own, in `~/.local/state/lelelilo-agents-manager/`: the trend history,
  the event log, a few small notes (agents it has seen, token counts, cloud sessions) and the lists of
  saved and closed terminals.
- The pages insert text, never HTML, and every request they make to the Agents Manager is a plain `GET`.
  Whatever acts goes to the terminal service, over the connection described next.

### The one part that acts: the terminal service

The one way to act on the PC from the page is the terminal service: ttyd running `terminal/attach.sh`. It
is a separate program, installed separately (`./install-terminal.sh`), and the Agents Manager only carries
the connection to it. Without it the page cannot act at all. [TERMINALS.md](TERMINALS.md) says how it is
wired.

ttyd starts the script with words taken from the address, so the script checks every word. It accepts
eleven requests and nothing else:

| Request | What it does |
|---|---|
| join a session | Attaches to the tmux session of that name. This is the terminal you type in |
| start one | A new tmux session in your home folder. As a project: a new folder `~/Projects/NAME`, the session there, and the word `claude` typed into it |
| rename one | Gives a session another name. Refused for sessions the Emdash app made |
| close one | Ends a session and everything running in it. If it held a conversation, its saved entry moves to the closed terminals. Refused for Emdash's |
| save | Writes the list of terminals that are open now |
| restore | Starts the saved terminals that are not running, or one saved or closed terminal by name |
| forget | Takes one terminal that is not running off the saved list, or one off the closed list |
| at login, on or off | Makes or removes one empty marker file. The unit that acts at login runs only the same restore |
| start the full update | Starts `updater/update-pc.sh` as a unit of its own. Takes no words from the page |
| wiki: add links | Takes up to 50 lines over the connection, checks that each starts with a web link, and writes them as one new file in the wiki's inbox; then starts the ingest |
| wiki: process now | Starts `wiki/ingest.sh` as a unit of its own. Takes no words from the page |

What keeps these narrow:

- **Names are checked.** A session name is up to 64 letters, digits, dots, dashes and underscores; a new
  name has no dots and starts with a letter or digit. Anything else is refused.
- **Restoring takes nothing from the page** but which terminal to start. What it starts comes from the
  saved file, and every field of that file is checked before it is used: the name, the conversation id (a
  UUID), the model (one plain word), the folder (an absolute path with no control characters).
- **It types in two places only**, each time into a session the same request created a moment before: the
  fixed line `claude --resume <conversation id>` (with `--model` if the conversation was started with one)
  when restoring, and the fixed word `claude` for a new project. It never types into a session that was
  already there.
- **The tmux commands it may use are a fixed set**: `has-session`, `list-sessions`, `list-clients`,
  `new-session`, `rename-session`, `kill-session`, `attach-session` and `send-keys`. The tests pin the
  lines that type, start, save or remove something word for word.
- **Saving and forgetting** read and write only the two list files in the Agents Manager's own state
  folder. The only file the script itself removes or empties is its own "at login" marker. A new project
  makes one new folder, and removes it again if the terminal could not be started.
- **The update and the wiki's ingest run under fixed unit names**, so only one of each runs at a time, and
  they go on when the page is closed. What they do is on their own pages: [UPDATER.md](UPDATER.md) and
  [WIKI.md](WIKI.md).

## Who is answered

- It listens on one TCP port (7780 unless you change it), IPv4, plain HTTP.
- `listen = "local"` binds to `127.0.0.1`: only this PC can connect.
- `listen = "lan"` binds to all interfaces and then answers only two kinds of client: this PC, and a
  private address (10.x, 172.16 to 172.31, 192.168.x, 169.254.x) on a network this PC is directly attached
  to. Any other connection is closed without an answer.
- **`"lan"` is what a fresh install has.** It is also what you get with a settings file that has no
  `listen` line, with a `listen` value of the wrong kind (`listen = 1`), and with a file that cannot be
  read as TOML: such a file is ignored whole, and `listen = local` without the quotes makes one. A word in
  quotes other than `"lan"` gives `"local"`. When a setting was not understood, the foot of the page says
  which. To be sure, set `listen = "local"`, restart the service and check with `ss -ltn | grep 7780`: it
  must show `127.0.0.1:7780`, not `0.0.0.0:7780`.
- "A network this PC is directly attached to" is your home Wi-Fi, but it is also an office or café
  network, and any VPN or container network with private addresses. On a laptop that travels, use
  `listen = "local"`.
- Every device that is answered sees the whole dashboard without a password, and the wiki and the HQ page
  if you set those up. To change that, set an `access_code` and `protect = "page"`.
- At most 64 connections are held at once; more are refused, not queued. An idle connection is closed
  after 12 seconds.

To reach a PC that listens only locally from another machine, use an SSH tunnel with the same port number
on both ends (the page refuses requests addressed to another port):
`ssh -L 7780:127.0.0.1:7780 you@the-pc`, then open `http://localhost:7780`. Through the tunnel you count as
the PC itself.

## What a request must look like

- **`GET` only.** Anything else gets `405`. A request line or headers that are malformed or too long (8 KB
  of headers) are refused.
- **The `Host` header must name this PC**: `localhost`, `127.0.0.1`, its host name, its host name with
  `.local`, the address the connection arrived on, or a name you listed in `host_names` (for example
  `my-pc.lan` from your own DNS server), with the right port. Anything else gets `403`.
- **An `Origin` header, if there is one, must name the same**, port included. A request the browser marks
  as coming from another site (`Sec-Fetch-Site: cross-site`) is refused. Together these stop a website you
  visit from reading the page or reaching a terminal through your browser, also when it points a name of
  its own at your PC's address.
- **The terminal service's page needs a key.** That page (`/tty/`) starts whatever its address names, and
  to a browser a page on another port of the same PC counts as the same site. So `/tty/` is handed out
  only with a key that the app's own pages read from `/api/me`. The key is random, new each time the
  Agents Manager starts, given only to a device that may type, and a page on another port or site cannot
  read it. An address without the right key gets `403` and never reaches the terminal service.
- **Addresses are matched against a fixed table.** Nothing a visitor sends is used as a file path. Where a
  request names something, it names it from a list the server made: a tmux session by its name, a wiki
  note by an eight-character id, a file of the HQ page by a plain name at most three levels deep.
- **What is sent back** carries `Content-Security-Policy: default-src 'self'`, may not be framed, and tells
  the browser not to guess content types or send a referrer. The pages have no inline script or style and
  load nothing from another site.

## Who may use terminals

Two settings, `terminal_view` and `terminal_type`, each `"local"`, `"lan"` or `"off"`. The table is in
[TERMINALS.md](TERMINALS.md#who-may-view-and-who-may-type). In short:

- `"local"` (the default for both): this PC only.
- `"lan"`: also the other devices the page answers. If an `access_code` is set they must enter it first; if
  none is set they get straight in.
- `"off"`: nobody, this PC included.

`terminal_view` covers the screen of a session, its earlier conversation and the log of the full update.
`terminal_type` covers typing and every request in the table above. Whoever may view a session may also
read its earlier conversation: one setting covers both.

The page names a session and nothing else: which pane or which file is read is decided by the Agents
Manager, never by the request. The terminal service is not on the network: the Agents Manager passes `/tty`
on to its socket file and hands over ten named request headers and no others (cookies are not among them).
ttyd itself also refuses connections started by another website.

## The access code

`access_code` is for other devices. They enter it once, on a small login page. It guards terminals, or
everything with `protect = "page"`. This PC is never asked. What it does and does not do:

- **Write it in quotes.** A code written without quotes, like `access_code = 4821`, is a number where a
  word belongs: it is ignored, there is no code at all, and the foot of the page says the setting was not
  understood. Spaces, symbols and accented letters in a code work.
- **It does not limit guessing.** A wrong guess makes that one connection wait a second. Other connections
  are not slowed, and the server takes up to 64 at once. Nothing counts wrong guesses or locks a device
  out. Choose a long code.
- **The code travels in the address** of the one request that logs in, over plain HTTP.
- **The cookie is no safer than the code.** After the right code the browser gets a cookie: one fixed
  value derived from the code, the same for every device, valid for a year. It is hidden from scripts and
  not sent along with requests from other sites, but it is sent without the `Secure` flag, over plain
  HTTP, with every request. Anyone who can read the traffic can copy it and use it. Deriving it only keeps
  the code itself out of the browser's cookie store. The server cannot end one login: the value stays good
  until the code is changed and the service restarted, and that ends all of them. (A cookie handed out
  under the app's earlier name is still accepted, so nobody had to enter the code again after the rename.)
- **Some addresses answer without the code, even with `protect = "page"`:** `/healthz` (the word `ok`, the
  number of samples taken and the age of the last one); `/api/me` (whether the asker is this PC, a status
  number each for viewing and typing, which shows whether that switch is off, local, or waiting for the
  code, and whether the wiki and the HQ page are set up); the login page itself; and what the login page
  is drawn with (the stylesheet, a small script for the look, the app's icons, its manifest and a
  background texture). The terminal addresses (`/api/terminal`, `/api/conversation`, `/api/update`,
  `/tty`) are refused under their own rule, and the refusal also shows which of those three states the
  switch is in. Everything else answers `401`, or `404` for a terminal page whose switch is `"off"`.
- **`protect = "page"` does nothing without an `access_code`:** with no code set, nobody is asked for one.
  With the default `protect = "terminals"`, the dashboard, the wiki and the HQ page stay open to every
  device that is answered, code or no code.

## What reaches the page, and what never does

The dashboard, which every answered device gets, carries names: the host, your projects and their folders,
tmux sessions, programs, git branches, and the titles of conversations. A title is the name you gave a
conversation, or the one Claude Code made for it; for a past terminal with neither, it is the first 80
characters of the last thing typed in it. It never carries:

- **A process's command line or its environment.** Agent processes carry secret tokens in their
  environment; only a fixed list of eight harmless variables is ever read from it. Command lines are read
  for three things: to recognise what a program is (a headless browser, a dev server), an agent's
  `--model`, and how Codex was started. Only what was recognised is kept, never the command line. From
  Claude Code's own file about a session, nine named fields are read and nothing else.
- **The id that would resume a conversation.** It stays in the saved-terminals file. (The view-only page
  is given its first eight characters, to notice when another conversation has begun in that terminal.)
- **Anything a sub-agent read, wrote or ran.** A sub-agent is shown with its kind, the few words Claude
  Code keeps about what it was asked, and the name of the tool it is waiting on.
- **What a cloud session wrote.** Only commit times, the first line of the last commit's message and
  whether its result file exists. See [CLOUD.md](CLOUD.md).

Viewing a terminal is different, and nothing is filtered there:

- **The screen** (`/api/terminal`) is the text tmux has on that session's screen right now, as it is.
  Whatever is printed or pasted there reaches whoever may view: the output of `env` or of `cat .env`, a
  token pasted into a prompt, tool output the agent's interface shows.
- **The earlier conversation** (`/api/conversation`) carries what was typed, the agent's answers, and one
  line per action: the tool's name and what it was pointed at, which can be the start of a command or a
  file path. Tool output, attachments, images and the model's private reasoning are not read out. That
  holds for this address only, not for the screen.
- **The update's log** (`/api/update`) is what the update printed: package names, versions, paths.

## Where it reaches out

The monitor makes no network connection of its own, with one exception: **GitHub, and only for cloud
sessions**. While a cloud session launched from this PC has not finished, it runs `gh api graphql` with a
read-only query about that session's branch, through your own `gh` login, never a token of its own: at most
once a minute while a page is open, every five minutes otherwise. When no cloud session is running, it asks
nothing. [CLOUD.md](CLOUD.md) has the details.

The pages load nothing from the internet. Two optional extras do use the network, and both are started
through the terminal service, by whoever may type: the full update downloads packages
([UPDATER.md](UPDATER.md)), and the wiki's ingest runs Claude Code and the vault's own script, which fetches
the links you added ([WIKI.md](WIKI.md)).

## The updater's sudo rule

The full update is optional and needs one more step, `sudo ./install-updater.sh`. That copies the
updater's root part to `/usr/local/sbin/lelelilo-agents-manager-update-system` and adds a sudo rule that
lets your account run that one program, with one of its fixed actions, without a password. So anything
running as you, an agent or a terminal opened from the page included, can then start those updates and
clean-ups as root; it still cannot run anything else as root. [UPDATER.md](UPDATER.md) lists the actions
and how to remove the rule.

## Plain HTTP

There is no encryption. On a shared network, what the page shows, what you type in a terminal, the access
code and its cookie can be read by another device on it. Keep it to a network you trust, or to this PC.
