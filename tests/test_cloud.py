"""Cloud sessions started with the cloud-subagents skill (agents_manager/cloud.py), and where the page puts them."""

import json
import os
import tempfile
import types
import unittest

from agents_manager import cloud
from agents_manager.sampler import Monitor

NOW = 1_796_000_000                     # 2026-12-01
LAUNCH = "a" * 40
OTHER = "b" * 40
SLUG = "lelelilo-studios/cloud-transport"
NO_WAIT = lambda s: None


def iso(t):
    import time
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(t))


def line(t, kind, task="paint", parent=None, github=SLUG, model="claude-opus-5-5", effort="xhigh", old=False):
    f = [iso(t), kind, "proj", "transport", "/home/u/Projects/cloud-transport", "cloud/proj/x-" + task,
         "sessions/proj/x-" + task, "Default", "session_01" + task.replace("-", "") + "ABCDEFGH", "proj/" + task,
         LAUNCH if kind == "launch" else "-", "copy" if kind == "launch" else "-"]
    if not old:
        f += [parent or "-", github if kind == "launch" else "-", model if kind == "launch" else "-",
              effort if kind == "launch" else "-"]
    return "\t".join(f)


def index(*lines):
    return ("\n".join(lines) + "\n").encode()


def seen(head=OTHER, head_at=NOW - 60, subject="Step", result_at=None, made=3, checked=NOW):
    return {"gone": False, "head": head, "head_at": head_at, "subject": subject, "result_at": result_at,
            "made": made, "checked": checked}


class ReadIndex(unittest.TestCase):
    def test_new_lines_carry_parent_repo_model_and_effort(self):
        s = cloud.read_index(index(line(NOW - 100, "launch", parent="11111111-aaaa")), NOW)
        (b, x), = s.items()
        self.assertEqual(b, "cloud/proj/x-paint")
        self.assertEqual((x["github"], x["model"], x["effort"], x["parent"]), (SLUG, "claude-opus-5-5", "xhigh", "11111111-aaaa"))
        self.assertEqual((x["time"], x["launch"], x["asked"]), (NOW - 100, LAUNCH, []))

    def test_old_lines_find_their_repo_in_the_git_config(self):
        asked = []
        s = cloud.read_index(index(line(NOW - 100, "launch", old=True)), NOW, slug_of=lambda r: asked.append(r) or SLUG)
        x = s["cloud/proj/x-paint"]
        self.assertEqual((x["github"], x["parent"], x["model"]), (SLUG, "", ""))
        self.assertEqual(asked, ["/home/u/Projects/cloud-transport"])

    def test_a_message_is_noted_and_its_sender_becomes_the_parent(self):
        s = cloud.read_index(index(line(NOW - 900, "launch", parent="11111111-aaaa"),
                                   line(NOW - 100, "message", parent="22222222-bbbb")), NOW)
        x = s["cloud/proj/x-paint"]
        self.assertEqual((x["asked"], x["parent"]), ([NOW - 100], "22222222-bbbb"))
        s = cloud.read_index(index(line(NOW - 900, "launch", parent="11111111-aaaa"), line(NOW - 100, "message")), NOW)
        self.assertEqual(s["cloud/proj/x-paint"]["parent"], "11111111-aaaa")     # sent by hand: the launcher stays

    def test_old_and_odd_lines_are_left_out(self):
        bad = line(NOW - 100, "launch", task="odd").replace("session_01oddABCDEFGH", "session_; rm -rf ~")
        s = cloud.read_index(index(line(NOW - 9 * 86400, "launch", task="old"), "garbage", bad,
                                   line(NOW - 100, "message", task="orphan"), line(NOW - 50, "launch", task="new")), NOW)
        self.assertEqual(list(s), ["cloud/proj/x-new"])

    def test_untrusted_columns_are_checked(self):
        s = cloud.read_index(index(line(NOW - 100, "launch", parent="x; y", github="not a repo", model="$(id)", effort="huge")),
                             NOW, slug_of=lambda r: "")
        x = s["cloud/proj/x-paint"]
        self.assertEqual((x["parent"], x["github"], x["model"], x["effort"]), ("", "", "", ""))

    def test_origin_slug(self):
        with tempfile.TemporaryDirectory() as d:
            os.mkdir(d + "/.git")
            for url, want in (("git@github.com:me/game.git", "me/game"), ("https://github.com/me/game", "me/game"),
                              ("https://gitlab.com/me/game.git", "")):
                with open(d + "/.git/config", "w") as f:
                    f.write('[core]\n\tbare = false\n[remote "upstream"]\n\turl = https://github.com/x/y\n'
                            '[remote "origin"]\n\turl = %s\n\tfetch = +refs/heads/*:refs/remotes/origin/*\n' % url)
                self.assertEqual(cloud.origin_slug(d), want, url)
            self.assertEqual(cloud.origin_slug(d + "/nowhere"), "")


class GitHubQuery(unittest.TestCase):
    def sessions(self):
        raw = index(line(NOW - 100, "launch"), line(NOW - 90, "launch", task="two", github="me/game"))
        return list(cloud.read_index(raw, NOW).values())

    def test_only_a_read_query_with_every_value_passed_apart(self):
        sessions = self.sessions()
        sessions[0]["branch"] = 'cloud/x") { mutation'           # whatever a log says, it never enters the query
        query, values = cloud.build_query(sessions)
        self.assertTrue(query.startswith("query("))
        self.assertNotIn("mutation", query)
        self.assertNotIn("cloud-transport", query)
        self.assertEqual((values["o1"], values["n1"], values["r1"]), ("me", "game", "refs/heads/cloud/proj/x-two"))
        self.assertEqual(values["p0"], "sessions/proj/x-paint/RESULT.md")
        self.assertEqual(values["s0"], iso(NOW - 100))
        args = cloud.gh_args(query, values)
        self.assertEqual(args[:5], ["/usr/bin/gh", "api", "graphql", "-f", "query=" + query])
        self.assertEqual(args[5::2], ["-f"] * len(values))       # strings only: no -F, which reads files
        self.assertNotIn("--method", args)
        self.assertNotIn("-X", args)

    def test_reading_the_answer(self):
        reply = {"data": {
            "a0": {"ref": {"target": {"oid": OTHER, "committedDate": iso(NOW - 60), "messageHeadline": "Add\x1b[31m a flag",
                                      "result": {"nodes": [{"committedDate": iso(NOW - 60)}]}, "made": {"totalCount": 4}}}},
            "a1": {"ref": None},
            "a2": None}}
        got = cloud.parse_reply(json.dumps(reply).encode(), 3)
        self.assertEqual(got[0], {"gone": False, "head": OTHER, "head_at": NOW - 60, "subject": "Add [31m a flag",
                                  "result_at": NOW - 60, "made": 4})
        self.assertEqual(got[1], {"gone": True})
        self.assertIsNone(got[2])
        self.assertIsNone(cloud.parse_reply(b"gh: not logged in", 1))
        self.assertIsNone(cloud.parse_reply(b'{"errors": [{"message": "x"}]}', 1))


class Judge(unittest.TestCase):
    def session(self, asked=()):
        s = cloud.read_index(index(line(NOW - 3600, "launch")), NOW)["cloud/proj/x-paint"]
        s["asked"] = list(asked)
        return s

    def test_states(self):
        s = self.session()
        j = lambda g, err="", now=NOW: cloud.judge(s, g, err, now)[0]
        self.assertEqual(j(None), "starting")
        self.assertEqual(j(None, "GitHub did not answer in 20 s"), "unknown")
        self.assertEqual(j(seen(head=LAUNCH, made=1), now=NOW - 3600 + 60), "starting")
        self.assertEqual(j(seen(head=LAUNCH, made=1)), "quiet")                 # an hour and not one commit
        self.assertEqual(j(seen(head_at=NOW - 120)), "working")
        self.assertEqual(j(seen(head_at=NOW - 25 * 60)), "quiet")
        self.assertEqual(j(seen(result_at=NOW - 30)), "finished")
        self.assertEqual(j({"gone": True, "checked": NOW}), "gone")
        self.assertEqual(j(seen(checked=NOW - 11 * 60), "offline"), "unknown")  # failed looks for a while
        self.assertEqual(j(seen(checked=NOW - 60), "offline"), "working")       # one failed look changes nothing

    def test_a_follow_up_reopens_a_finished_session(self):
        s = self.session(asked=[NOW - 300])
        self.assertEqual(cloud.judge(s, seen(head_at=NOW - 2000, result_at=NOW - 2000), "", NOW)[:2], ("working", "Working"))
        self.assertIn("follow-up", cloud.judge(s, seen(head_at=NOW - 2000, result_at=NOW - 2000), "", NOW)[2])
        self.assertEqual(cloud.judge(s, seen(head_at=NOW - 30, result_at=NOW - 30), "", NOW)[0], "finished")
        self.assertEqual(cloud.judge(s, seen(head_at=NOW - 2000, result_at=NOW - 2000), "", NOW + 21 * 60)[0], "quiet")


class Watching(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        self.addCleanup(self.dir.cleanup)
        self.path = self.dir.name + "/index.tsv"
        self.calls = []
        self.answer = {}

    def write(self, *lines):
        with open(self.path, "w") as f:
            f.write(index(*lines).decode())
        os.utime(self.path, ns=(len(self.calls) * 10**9 + 1, len(self.calls) * 10**9 + 1 + len(lines)))

    def run_gh(self, args):
        self.calls.append(args)
        values = {a.split("=", 1)[0]: a.split("=", 1)[1] for a in args[6::2]}
        data = {}
        for k, v in values.items():
            if k.startswith("r"):
                data["a" + k[1:]] = self.answer.get(v[len("refs/heads/"):])
        return json.dumps({"data": data}).encode(), ""

    def target(self, result_at=None, made=3, head_at=NOW - 60):
        return {"ref": {"target": {"oid": OTHER, "committedDate": iso(head_at), "messageHeadline": "Step",
                                   "result": {"nodes": [{"committedDate": iso(result_at)}] if result_at else []},
                                   "made": {"totalCount": made}}}}

    def test_only_unfinished_sessions_are_asked_about_and_not_too_often(self):
        w = cloud.Watcher(self.path, sleep=NO_WAIT, run=self.run_gh)
        self.write(line(NOW - 600, "launch", parent="11111111-aaaa"), line(NOW - 500, "launch", task="done"))
        self.answer = {"cloud/proj/x-paint": self.target(), "cloud/proj/x-done": self.target(result_at=NOW - 100)}
        self.assertEqual(w.step(NOW, True), 2)
        self.assertEqual(len(self.calls), 1)                     # one query for all of them
        self.assertEqual(w.step(NOW + 30, True), 0)              # not again within the minute
        self.assertEqual(w.step(NOW + 61, True), 1)              # the finished one is not asked about again
        self.assertEqual(w.step(NOW + 122, False), 1)
        self.assertEqual(w.step(NOW + 200, False), 0)            # nobody watching: every five minutes
        rows = {r["task"]: r for r in w.export(NOW + 200)}
        self.assertEqual((rows["paint"]["state"], rows["done"]["state"]), ("working", "finished"))
        self.assertEqual(rows["paint"]["commits"], 2)
        self.assertEqual(rows["paint"]["last_commit"], {"at": NOW - 60, "subject": "Step"})
        self.assertEqual(rows["paint"]["url"], "https://claude.ai/code/session_01paintABCDEFGH")
        self.assertEqual(rows["paint"]["parent"], "11111111-aaaa")
        self.assertEqual(rows["paint"]["model"] + rows["paint"]["effort"], "claude-opus-5-5xhigh")

    def test_a_new_message_is_looked_at_at_once(self):
        w = cloud.Watcher(self.path, sleep=NO_WAIT, run=self.run_gh)
        self.write(line(NOW - 600, "launch"))
        self.answer = {"cloud/proj/x-paint": self.target(result_at=NOW - 100)}
        w.step(NOW, True)
        self.assertEqual(w.export(NOW)[0]["state"], "finished")
        self.write(line(NOW - 600, "launch"), line(NOW + 10, "message"))
        self.assertEqual(w.step(NOW + 11, True), 1)
        row = w.export(NOW + 11)[0]
        self.assertEqual((row["state"], row["followups"]), ("working", 1))

    def test_finished_ones_stay_a_week_and_are_asked_about_once(self):
        w = cloud.Watcher(self.path, sleep=NO_WAIT, run=self.run_gh)
        self.write(line(NOW - 3 * 86400, "launch"), line(NOW - 4 * 86400, "launch", task="stuck"))
        self.answer = {"cloud/proj/x-paint": self.target(result_at=NOW - 3 * 86400 + 600, head_at=NOW - 3 * 86400 + 600),
                       "cloud/proj/x-stuck": self.target(head_at=NOW - 4 * 86400 + 60)}
        self.assertEqual(w.step(NOW, True), 2)                   # never looked at (say, after a restart): once
        rows = w.export(NOW)
        self.assertEqual([(r["task"], r["state"], r["worked"]) for r in rows], [("paint", "finished", NOW - 3 * 86400 + 600)])
        self.assertEqual(w.step(NOW + 3600, True), 0)            # finished: done; no news for days: given up on
        self.assertEqual(w.export(NOW + 4 * 86400 + 1000), [])   # a week after it finished, it is gone from the list

    def test_a_failed_look_is_said_at_once_and_the_state_kept(self):
        w = cloud.Watcher(self.path, sleep=NO_WAIT, run=self.run_gh)
        self.write(line(NOW - 600, "launch"))
        self.answer = {"cloud/proj/x-paint": self.target()}
        w.step(NOW, True)
        self.assertEqual(w.export(NOW)[0]["trouble"], "")
        w.run = lambda args: (b"", "error connecting to api.github.com")
        w.step(NOW + 60, True)
        row = w.export(NOW + 60)[0]
        self.assertEqual((row["state"], row["trouble"], row["checked"]), ("working", "error connecting to api.github.com", NOW))
        w.step(NOW + 11 * 60, True)
        row = w.export(NOW + 11 * 60)[0]
        self.assertEqual((row["state"], row["word"], row["trouble"]), ("unknown", "Can't check", ""))
        w.run = self.run_gh
        w.step(NOW + 12 * 60, True)
        row = w.export(NOW + 12 * 60)[0]
        self.assertEqual((row["state"], row["trouble"]), ("working", ""))

    def test_a_look_that_fails_is_tried_once_more_before_it_counts(self):
        waits = []
        w = cloud.Watcher(self.path, run=self.run_gh, sleep=waits.append)
        self.write(line(NOW - 600, "launch"))
        self.answer = {"cloud/proj/x-paint": self.target()}
        w.step(NOW, True)
        tries = []
        def flaky(args):                          # the first try's lookup stalls, the second gets through
            tries.append(args)
            return (b"", "error connecting to api.github.com") if len(tries) == 1 else self.run_gh(args)
        w.run = flaky
        w.step(NOW + 60, True)
        self.assertEqual((len(tries), tries[0] == tries[1], waits), (2, True, [cloud.RETRY_S]))
        self.assertEqual((w.export(NOW + 60)[0]["trouble"], w.status), ("", "ok"))
        tries.clear()
        w.run = lambda args: tries.append(args) or (b"", "error connecting to api.github.com")
        w.step(NOW + 120, True)
        self.assertEqual(len(tries), 2)                          # once more, not again and again
        self.assertEqual(w.export(NOW + 120)[0]["trouble"], "error connecting to api.github.com")

    def test_one_repo_failing_leaves_the_others_alone(self):
        w = cloud.Watcher(self.path, sleep=NO_WAIT, run=self.run_gh)
        self.write(line(NOW - 600, "launch"), line(NOW - 500, "launch", task="hidden", github="me/private"))
        self.answer = {"cloud/proj/x-paint": self.target()}          # GitHub gives nothing for the other one
        w.step(NOW, True)
        rows = {r["task"]: r for r in w.export(NOW)}
        self.assertEqual((rows["paint"]["state"], rows["paint"]["trouble"]), ("working", ""))
        self.assertEqual((rows["hidden"]["state"], rows["hidden"]["note"]), ("unknown", "GitHub said nothing about it"))

    def test_when_github_cannot_be_reached(self):
        w = cloud.Watcher(self.path, sleep=NO_WAIT, run=lambda args: (b"", "GitHub did not answer in 20 s"))
        self.write(line(NOW - 600, "launch"))
        w.step(NOW, True)
        self.assertTrue(w.status.startswith("error"))
        row = w.export(NOW)[0]
        self.assertEqual((row["state"], row["word"], row["note"]), ("unknown", "Can't check", "GitHub did not answer in 20 s"))

    def test_an_old_failure_goes_once_nobody_is_left_to_ask_about(self):
        w = cloud.Watcher(self.path, sleep=NO_WAIT, run=self.run_gh)
        self.write(line(NOW - 600, "launch"))
        self.answer = {"cloud/proj/x-paint": self.target()}
        w.step(NOW, True)
        self.assertEqual(w.status, "ok")
        w.run = lambda args: (b"", "GitHub did not answer in 20 s")
        w.step(NOW + 3600, True)
        self.assertTrue(w.status.startswith("error"))
        w.step(NOW + 3610, True)                                    # between two looks the failure still stands
        self.assertTrue(w.status.startswith("error"))
        # A day without news: the session is no longer listed or asked about, so nothing would ever clear the
        # failure. It used to stay on the page for good.
        self.assertEqual(w.step(NOW + cloud.SHOW_S + 7200, True), 0)
        self.assertEqual((w.status, w.error), ("ok", ""))
        # The same when the session is taken off the log.
        w.error, w.status = "x", "error: x"
        self.calls.append(None)
        self.write(line(NOW - 500, "launch", task="other", github=""))
        self.assertEqual(w.step(NOW + cloud.SHOW_S + 7300, True), 0)
        self.assertEqual((w.status, w.error), ("ok", ""))

    def test_done_ones_are_remembered_across_a_restart(self):
        w = cloud.Watcher(self.path, sleep=NO_WAIT, run=self.run_gh)
        self.write(line(NOW - 600, "launch"), line(NOW - 500, "launch", task="busy"))
        self.answer = {"cloud/proj/x-paint": self.target(result_at=NOW - 100), "cloud/proj/x-busy": self.target()}
        w.step(NOW, True)
        self.assertTrue(w.dirty)
        kept = w.dump(NOW)
        self.assertEqual(list(json.loads(kept)["done"]), ["cloud/proj/x-paint"])     # only what is done
        again = cloud.Watcher(self.path, sleep=NO_WAIT, run=lambda args: (b"", "error connecting to api.github.com"))
        again.load(kept)
        self.assertEqual(again.step(NOW + 60, True), 1)          # only the busy one is asked about
        rows = {r["task"]: r["state"] for r in again.export(NOW + 60)}
        self.assertEqual(rows, {"paint": "finished", "busy": "unknown"})

    def test_a_kept_file_is_checked_before_it_is_believed(self):
        w = cloud.Watcher(self.path, sleep=NO_WAIT, run=self.run_gh)
        for raw in (b"", b"[]", b'{"v": 2, "done": {}}', b'{"v": 1, "done": []}',
                    json.dumps({"v": 1, "done": {"cloud/x": {"checked": 1, "head": "nope", "head_at": 1, "result_at": 1,
                                                             "made": 1, "subject": "s"}, "bad branch!": {"gone": True, "checked": 1}}}).encode()):
            w.load(raw)
        self.assertEqual(w.seen, {})
        w.load(json.dumps({"v": 1, "done": {"cloud/x": {"gone": True, "checked": 5}}}).encode())
        self.assertEqual(w.seen, {"cloud/x": {"gone": True, "checked": 5}})

    def test_no_log_no_question(self):
        w = cloud.Watcher(self.path, sleep=NO_WAIT, run=self.run_gh)
        self.assertEqual(w.step(NOW, True), 0)
        self.assertEqual((self.calls, w.export(NOW)), ([], []))


class OnThePage(unittest.TestCase):
    def test_each_goes_under_the_agent_that_launched_it(self):
        rows = [{"id": "session_01a", "parent": "sid-one"}, {"id": "session_01b", "parent": "sid-gone"},
                {"id": "session_01c", "parent": ""}]
        stub = types.SimpleNamespace(
            cloud=types.SimpleNamespace(export=lambda now: [dict(r) for r in rows]),
            attr=types.SimpleNamespace(agents={1: types.SimpleNamespace(sid="sid-one", id="ag1"),
                                               2: types.SimpleNamespace(sid="sid-hidden", id="ag2"),
                                               3: types.SimpleNamespace(sid=None, id="ag3")}))
        out = Monitor._cloud_rows(stub, [{"id": "ag1"}, {"id": "ag3"}], NOW)
        self.assertEqual([(r["id"], r["under"]) for r in out], [("session_01a", "ag1"), ("session_01b", None), ("session_01c", None)])
        self.assertTrue(all("parent" not in r for r in out))     # local session ids are not handed out


if __name__ == "__main__":
    unittest.main()
