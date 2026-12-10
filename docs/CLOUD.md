# Cloud sessions

An extra that switches itself on when there is something to show. The **Cloud** view lists Claude Code sessions
that run in Anthropic's cloud and were launched from this PC: the ones still at work, then the finished ones, each
with its last commit and links to the session on claude.ai and to its branch on GitHub.

Nothing on the PC knows what a cloud session is doing. The Agents Manager works it out from two things: a log of
launches on this PC, and the session's git branch on GitHub.

## What it needs

- **A launcher that keeps a log.** The author launches cloud sessions with a Claude Code skill of their own
  (called cloud-subagents), which is not part of this repository. Any launcher works if it writes the same log
  (below) and has its sessions follow the same habits: one git branch per session, a commit pushed after every
  step, and a `RESULT.md` written last.
- **The GitHub CLI**, `gh`, at `/usr/bin/gh`, signed in to an account that can read those repositories. The
  Agents Manager never sees a token: it runs `gh api graphql` and reads the answer.

Without the log the view stays empty and nothing is asked of GitHub.

## The log

`~/.claude/cloud-subagents/index.tsv`, one tab-separated line per launch and per message sent to a session:

```
time  kind  project  mode  repo_dir  branch  folder  env  session  title  launch_commit  source  [parent  github  model  effort]
```

| Column | What it holds |
|---|---|
| `time` | when, as `2026-11-29T15:41:08Z` |
| `kind` | `launch` or `message` (other lines are skipped) |
| `repo_dir` | the local clone the session was launched from; used to find the GitHub repo when `github` is empty |
| `branch` | the branch the session works on |
| `folder` | the folder in the repo where the session writes `RESULT.md` |
| `env` | the cloud environment's name |
| `session` | the session's id, `session_…`; the link to claude.ai is made from it |
| `title` | what the session was asked, in a few words |
| `launch_commit` | the commit the branch started from |
| `parent` | the local Claude Code session that launched it or sent the message |
| `github` | `owner/repo` of the branch |
| `model`, `effort` | shown in the row |

`project`, `mode` and `source` are not used by the page. The last four columns are optional. A line with a value
that does not look right (a branch with odd characters, a session id of another shape) is skipped. Lines older
than 8 days are not read.

## What is asked of GitHub

For every session that has not finished: the branch's last commit (its time and the first line of its message),
when `RESULT.md` was last written, and how many commits the branch has since the launch. It is one GraphQL
`query` for all of them, never a `mutation`: nothing is changed on GitHub and nothing is fetched into your
repositories. What a session wrote is never read.

It asks at most once a minute while someone has the page open, every five minutes when nobody does, and not at
all when no session is unfinished. This is the only place the Agents Manager reaches out to
([SECURITY.md](SECURITY.md)).

## What a row says

| State | Meaning |
|---|---|
| Starting | launched, no commit yet |
| Working | commits are arriving |
| Quiet | no commit for 20 minutes, or none 15 minutes after the launch: it may be stuck, or asking something |
| Finished | `RESULT.md` was written after the last message you sent it |
| Branch gone | its branch is no longer on GitHub |
| Can't check | GitHub has not answered for 10 minutes |

A look at GitHub that gets no answer is tried once more 5 seconds later; if that fails too, the row says so
("can't reach GitHub · last checked …") and keeps the last state it saw.

A session at work is also shown in the Agents view, under the agent that launched it or sent it the last message
when that agent runs on this PC. A finished one leaves that table: the agent gets a small cloud button with the
number of them by its name. One with no sign of life for a day is dropped; finished ones stay listed for a week.
Which sessions are done is kept in `cloud.json` in the state folder, so after a restart they are known to be done
even if GitHub cannot be reached just then.

The code is in `agents_manager/cloud.py`; [ARCHITECTURE.md](ARCHITECTURE.md) says where it sits.
