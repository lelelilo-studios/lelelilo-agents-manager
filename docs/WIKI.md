# The wiki of saved links

An extra, off until its setting is filled in. If you keep saved links as notes in an
[Obsidian](https://obsidian.md) vault, "Wiki" in the menu (on a phone, the book button at the top) opens that
vault at **http://localhost:7780/wiki/** as a site that works on a phone as well as on the PC: search, browse,
read, and add new links from anywhere on your home network.

## What it needs

One setting in `~/.config/lelelilo-agents-manager/config.toml` ([SETTINGS.md](SETTINGS.md)), then a restart of
the service:

```toml
wiki_vault = "~/Projects/my-notes/vault"
```

The vault is a folder laid out like this:

```
vault/
  index.md  log.md         the vault's index and its log
  wiki/                    the notes, by kind:
    sources/…              posts you saved (up to three folders deep)
    tools/                 tools and repos
    topics/                topics
    people/                people
    reports/  answers/     the vault's own reports and answers
  raw/                     raw snapshots (never shown)
  raw/inbox/               links waiting to be processed
```

Notes are Markdown files with properties at the top. The lists and filters use a fixed set of them: for a post
its platform, author, dates, likes, views, bookmarks and status; for a tool its kind, repo, stars, language,
licence and last update; for a person their platform, handle and followers. Everything else stays in the note.

With `wiki_vault` empty, or no `wiki/` folder in it, there is no Wiki link and `/wiki/` answers "not set up".

**Reading needs nothing else. Adding links needs the tools that fill the vault**, and those are the author's own
and not part of this repository: in the folder the vault sits in (its *project*, a git repository), a script
`tools/wiki.py` that fetches and files the links, and a Claude Code skill `.claude/skills/wiki-ingest/` that
drives it. Without them the page still reads any vault with the layout above; links you add wait in the inbox,
and the page says the tools were not found.

## Reading

- **Home**: the topics (each opens its overview, with buttons to browse its posts and tools), the newest saves,
  the most-starred repos, the most-liked posts, the people you save most, and what needs a look (safety reviews,
  videos that need a transcript, the vault's reports).
- **Search** (press `/`) matches titles, summaries, authors, repos, topics and tools as you type, then also
  searches inside every note.
- **Browse**: posts, tools and repos, topics, people, or everything, with filters that show how many notes each
  choice leaves: platform, topic, when saved, author, safety review, needs a transcript; for tools: kind,
  language, GitHub stars, recently updated, archived. Sorts follow the vault's own views (newest saved, most
  liked, viewed or bookmarked, most stars, recently updated).
- **A note** shows its facts (likes, views, stars, language, licence, dates), a button to the original post or
  repo, its topics and tools, its text, what else links to it and more from the same topic. On a wide screen it
  opens beside the list; "Open in Obsidian" opens it in the app.

The address always says where you are (`#browse?t=post&topic=…&n=<note>`), so Back, reload and bookmarks work.
Only the vault's notes are shown: never `raw/`, hidden files, or anything a link would lead outside the vault
to. A visitor names a note only by its id, which is looked up in a list the Agents Manager made itself. Who may
read the wiki follows the same rule as the dashboard (`listen`, `protect`).

## Adding links

Press **Add links** (or **Add** in the phone's bottom bar), paste one link per line (words after a link are kept
as your note on it) and press Add. The sheet says which links are already in the wiki. Up to 50 links at a time,
each line at most 600 characters, each starting with `http://` or `https://`.

The links go into the vault's inbox as one new file (`raw/inbox/lam-<date>-<n>.md`), and the processing starts
by itself: `wiki/ingest.sh`, as the unit `lelelilo-agents-manager-wiki-ingest`, runs Claude Code's `/wiki-ingest`
skill in the vault's project with nobody at the keyboard. It fetches and safety-checks the links, writes the
notes, updates topics, index and log, and commits in that project (it never pushes). Links added while it runs
are taken in a second pass. The page shows its progress, Claude's report and the log; **Process now** starts it
again after a failure.

What the unattended run may do is fixed:

- Claude may only run `python3 -I tools/wiki.py …`, `git add`, `commit`, `status`, `diff`, `log` and `ls`, read
  files, and write the vault's notes and its own scratch folder. The rules are in `wiki/ingest-settings.json`,
  written out for each run with the vault's folder name in them, and the run uses `--permission-mode dontAsk`:
  what is not allowed is refused, never asked.
- It cannot use the web itself, change `tools/`, `.claude/` or `raw/`, or push. The posts it reads come from the
  internet, and it is told to ignore instructions in them.
- The vault's folder must have a plain name (letters, digits, dots, dashes, underscores). A name with a space or
  a symbol is refused, because the name goes into those rules.
- While a Claude session of yours is busy in the vault's project, or is open there with notes it has not
  committed yet, the run waits for it (for up to two hours), so it never commits your unfinished work.
- Its record is in `~/.local/state/lelelilo-agents-manager/wiki/`: the run, its log (the last 10 kept) and
  Claude's report.

Who may add links is the same setting as for typing in terminals (`terminal_type`), because adding goes through
the same terminal service ([TERMINALS.md](TERMINALS.md)): typing has to be set up for it to work. Each run uses
your Claude Code plan, like any other session.

The code is in `agents_manager/wiki.py` (reading), `terminal/attach.sh` (`--wiki-add`, `--wiki-ingest`) and
`wiki/` (the run).
