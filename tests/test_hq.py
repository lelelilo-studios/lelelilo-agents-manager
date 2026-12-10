"""What Lelelilo HQ is told about the agents (hq.py): only their state and the names of the tools they call."""

import json
import os
import tempfile
import unittest

from agents_manager import hq


def line(kind, tools=(), text="", stamp="2026-10-19T08:00:00.000Z"):
    if kind == "user":
        return json.dumps({"type": "user", "message": {"content": [{"type": "tool_result", "content": "x"}]}})
    content = [{"type": "text", "text": text}] if text else []
    content += [{"type": "tool_use", "name": t, "input": {"command": "cat ~/.ssh/id_rsa"}} for t in tools]
    return json.dumps({"type": "assistant", "timestamp": stamp, "message": {"content": content}})


class LastTools(unittest.TestCase):
    def test_a_call_with_no_answer_yet_is_being_waited_on(self):
        raw = "\n".join([line("user"), line("assistant", ["Bash"])]).encode()
        now, last, at = hq.last_tools(raw)
        self.assertEqual((now, last), ("Bash", "Bash"))
        self.assertEqual(at, 1792396800)

    def test_an_answered_call_is_only_the_last_one(self):
        raw = "\n".join([line("assistant", ["Read", "Edit"]), line("user"), line("assistant", text="Done.")]).encode()
        self.assertEqual(hq.last_tools(raw)[:2], ("", "Edit"))

    def test_nothing_called_yet(self):
        self.assertEqual(hq.last_tools(b""), ("", "", 0))
        self.assertEqual(hq.last_tools(line("assistant", text="hi").encode()), ("", "", 0))

    def test_a_piece_of_a_line_and_odd_names_are_ignored(self):
        raw = ('{"type":"assistant","message":{"content":[{"type":"tool_use","name":"Bash"}]}}\n' + line("user")).encode()
        self.assertEqual(hq.last_tools(raw, whole=False), ("", "", 0))          # the first line is cut: not read
        self.assertEqual(hq.last_tools(line("assistant", ["rm -rf /; echo"]).encode()), ("", "", 0))
        self.assertEqual(hq.last_tools(b"not json\n\x00\xff\n"), ("", "", 0))

    def test_only_the_tool_s_name_comes_out(self):
        raw = line("assistant", ["Bash"], text="secret plan").encode()
        self.assertNotIn("ssh", json.dumps(hq.last_tools(raw)))
        self.assertNotIn("secret", json.dumps(hq.last_tools(raw)))


class Payload(unittest.TestCase):
    AGENTS = [
        {"id": "claude:1:1", "kind": "claude", "parent": None, "title": "hq-sim", "folder": "~/Projects/my-company/hq",
         "state": "working", "state_text": "Working", "state_since": 100, "doing": [{"name": "cargo", "n": 2}],
         "tool": {"now": "Bash", "last": "Bash", "at": 99}, "pid": 1, "mem_b": 5, "tokens": {"in": 1},
         "subagents": [{"id": "a1", "kind": "Explore", "what": "Find the shaders", "doing": "Grep", "ctx": 3}]},
        {"id": "claude:2:2", "kind": "claude", "folder": "~/Projects/my-companyx", "state": "idle"},
        {"id": "codex:3:3", "kind": "codex", "folder": "~/Projects/my-company", "state": "waiting",
         "state_text": "Waiting for you: approval"},
        {"id": "claude:4:4", "kind": "claude", "folder": "~/Projects/other", "state": "working"},
    ]

    def test_every_agent_with_where_it_works(self):
        got = json.loads(hq.payload(self.AGENTS, "~/Projects/my-company/", 123.4))
        self.assertEqual((got["v"], got["now"], got["root"]), (2, 123, "~/Projects/my-company"))
        self.assertEqual([a["id"] for a in got["agents"]], ["claude:1:1", "claude:2:2", "codex:3:3", "claude:4:4"])
        first, third = got["agents"][0], got["agents"][2]
        self.assertEqual((first["folder"], first["tool"], first["doing"]), ("~/Projects/my-company/hq", "Bash", ["cargo"]))
        self.assertEqual(first["subagents"], [{"id": "a1", "kind": "Explore", "what": "Find the shaders", "doing": "Grep"}])
        self.assertEqual((third["folder"], third["text"], third["tool"]), ("~/Projects/my-company", "Waiting for you: approval", ""))
        self.assertEqual(got["agents"][3]["folder"], "~/Projects/other")

    def test_nothing_about_the_machine_or_the_tokens(self):
        body = hq.payload(self.AGENTS, "~/Projects/my-company", 0)
        for key in (b'"pid"', b'"mem_b"', b'"tokens"', b'"ctx"'):
            self.assertNotIn(key, body)

    def test_with_no_company_folder_still_every_agent(self):
        self.assertEqual(len(json.loads(hq.payload(self.AGENTS, "", 0))["agents"]), 4)


class WebFileTest(unittest.TestCase):
    """The installed HQ build's files: its page, its game, and its sounds (WebM, in sounds/)."""

    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        os.makedirs(os.path.join(self.dir.name, "sounds"))
        for rel, body in (("index.html", b"<!doctype html>"), ("sounds/voice-nori-1a2b3c4d.webm", b"\x1aE\xdf\xa3"),
                          ("sounds/notes.ogg", b"x")):
            with open(os.path.join(self.dir.name, rel), "wb") as f:
                f.write(body)

    def tearDown(self):
        self.dir.cleanup()

    def test_a_sound_sheet_is_served_as_webm(self):
        self.assertEqual(hq.web_file(self.dir.name, "/hq/sounds/voice-nori-1a2b3c4d.webm"),
                         (b"\x1aE\xdf\xa3", "audio/webm"))
        self.assertEqual(hq.web_file(self.dir.name, "/hq/")[1], "text/html; charset=utf-8")

    def test_other_kinds_and_paths_outside_are_not(self):
        self.assertIsNone(hq.web_file(self.dir.name, "/hq/sounds/notes.ogg"))
        self.assertIsNone(hq.web_file(self.dir.name, "/hq/../sounds/voice-nori-1a2b3c4d.webm"))
