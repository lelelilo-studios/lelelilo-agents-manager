# Updating the PC from the page

An extra, off until you set it up. The **Updates** view (on a phone: the update line at the top of PC) has one
button, **Update PC**. It runs `updater/update-pc.sh`, a full update of the machine followed by a clean-up, and
shows which step it is on, its log, and afterwards what needs you.

It is written for **Ubuntu** (apt and snap). The steps for tools that are not installed are skipped, so it also
runs on a machine that has only some of them. You can run it yourself in a terminal too;
`updater/update-pc.sh --dry-run` shows what it would do and changes nothing.

## What a run does

1. **Updates** system packages (apt, including the NVIDIA driver), snaps (and flatpaks if installed), Claude Code,
   Codex, the Hugging Face CLI, Oh My Pi, uv and its tools, conda (base only), Rust, and the tools installed with
   cargo. Never `wasm-bindgen-cli`: its version must match the projects that use it. Existing config files are
   kept, and when an apt update would need packages removed, it waits for you (the card says which). If the snap
   store does not answer, the Snaps step is a warning, not a failure: snap updates them by itself later.
2. **Cleans up**: packages nothing needs (old kernels too) and leftover settings (not those of boot loader
   packages), old snap copies, the system journal beyond 500 MB or a month, old Claude Code and Codex versions (the
   current one and the one before stay, and any that a running program still uses), caches (uv, pip files older
   than 60 days, npm, conda, thumbnails), old revisions of downloaded models (a model whose only copy is pinned to
   a commit stays whole), Docker leftovers, and Trash items deleted more than 30 days ago. Old kernels and unused
   packages wait while the system packages did not install cleanly: removing one then can leave no kernel that
   starts.
3. **Reports** firmware updates, a new Ubuntu release, and whether the PC needs a restart (also when the graphics
   driver was updated). If the newest kernel lacks its boot image or the NVIDIA driver, it says to keep starting
   the PC on the current kernel instead. Nothing restarts by itself, except the Agents Manager's own two services
   if an update replaced the Python they run on.

Each step is tried on its own: one that fails or times out never stops the others, and the card lists what needs
you. A Rust update waits while a build is running, and the model cache is left alone while a program has a model
open. The run is a unit of its own (`systemctl --user status lelelilo-agents-manager-update`), so closing the page,
the phone or the browser does not stop it, and only one runs at a time. It runs at low priority, so the PC stays
usable. Big temporary files go to a scratch folder (`/data/scratch/lelelilo-agents-manager-update/` when
`/data/scratch` exists and can be written, otherwise under your cache folder) and are deleted at the end. Its
record is in `~/.local/state/lelelilo-agents-manager/update/`, with the logs of the last 10 runs.

## One-time setup

The system steps need root. Run once, in a terminal (it asks for your password):

```bash
sudo ./install-updater.sh            # again after updater/update-system.sh changes; the card says when
sudo ./install-updater.sh --remove   # undo
```

It copies `updater/update-system.sh` to `/usr/local/sbin/lelelilo-agents-manager-update-system` (owned by root)
and adds a sudo rule that lets your account run that program with one of its nine fixed actions without a
password, and nothing else:

| Action | What it does |
|---|---|
| `check` | answers "ok", so the run can see that the setup is done |
| `repair` | finishes an install that was interrupted |
| `apt-update` | refreshes the package lists |
| `apt-upgrade` | installs every update, keeping your config files; never removes a package to do it |
| `apt-clean` | removes packages nothing needs any more, leftover configs, downloaded package files |
| `snap-refresh` | updates the snaps |
| `snap-clean` | removes the old copies snap keeps, and keeps at most 2 from now on |
| `flatpak` | updates the system's flatpaks and removes unused runtimes |
| `journal` | trims the system journal to 500 MB and one month |

The program takes no other words and reads nothing from your home folder.

**What the rule means.** Anything running as you (an agent, or a terminal opened from the page) can then start
those updates and clean-ups as root without a password. It still cannot run anything else as root. If that is
more than you want, do not run the setup: a run from the page then skips the system packages and snaps, and a run
in a terminal asks for your password instead.

## Who may press the button

The same setting as for typing in terminals (`terminal_type`, see [SETTINGS.md](SETTINGS.md)), because the
button goes through the same terminal service ([TERMINALS.md](TERMINALS.md)). Who may read the log is the same
setting as for viewing terminals (`terminal_view`). The page sends no words with the request: the run takes
nothing from the browser.

## Not covered

Programs you built from source or installed by hand (a game engine, a model runner) are left for you to update.
