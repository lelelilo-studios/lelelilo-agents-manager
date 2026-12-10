# Lelelilo HQ

An extra, off until its two settings are filled in. [Lelelilo HQ](https://lelelilo-studios.github.io/lelelilo-hq-web/)
draws a company of AI agents as an isometric office of pillow characters. The Agents Manager can serve a live copy
of that page at **http://localhost:7780/hq/**, where the office shows the agents on this PC, one employee for
each session. "HQ" then appears in the menu (on a phone, a button at the top).

## What it needs

- **A build of the HQ page in a folder.** HQ is a project of its own, and its source is not part of this
  repository. In the HQ project, `cargo xtask install` puts a build in `~/.local/share/lelelilo-hq/web`.
- **Two settings** in `~/.config/lelelilo-agents-manager/config.toml` ([SETTINGS.md](SETTINGS.md)), then a
  restart of the service:

```toml
hq_web = "~/.local/share/lelelilo-hq/web"     # the folder with the build's index.html
hq_root = "~/Projects/my-company"             # the company's folder: its sub-folders are the departments
```

With `hq_web` empty, or no `index.html` in that folder, there is no HQ link and `/hq/` answers "not found".
`hq_root` only decides who sits where: agents working inside that folder work in its departments, by sub-folder.

## What the page is given

The HQ page reads `/api/hq`, which says what the dashboard already shows of each agent, in a few words:

```json
{"v": 2, "now": 1796874311, "root": "~/Projects/my-company", "agents": [
  {"id": "…", "kind": "claude", "parent": null, "title": "Orders table and checkout",
   "folder": "~/Projects/my-company/shop", "state": "working", "text": "Working", "since": 1796874000,
   "tool": "Bash", "last": "Bash", "at": 1796874300, "doing": ["cargo"],
   "subagents": [{"id": "…", "kind": "general-purpose", "what": "Check the sprite sheet sizes", "doing": "Bash"}]}]}
```

That is: its state (working, waiting for you or idle) and since when, its folder with the home folder written
`~`, the names of the programs it runs (at most four), what its sub-agents were asked, and the name of the tool
it is calling. Nothing an agent read or wrote is in it.

Files under `/hq/` are served from the build's folder only: plain names, at most three folders deep, of the
kinds a build is made of, never a hidden file, and never anything a link would lead outside that folder to.
Who may open `/hq/` and `/api/hq` follows the same rule as the dashboard itself (`listen`, `protect`).

The code is in `agents_manager/hq.py`.
