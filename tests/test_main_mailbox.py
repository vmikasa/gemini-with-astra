import json
import subprocess
import sys
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from unittest.mock import patch

import test_runtime as fixtures
from main_mailbox import MainMailbox

coord = fixtures.coord


class MainMailboxTests(unittest.TestCase):
    def setUp(self):
        self.p = fixtures.RuntimeTests()
        self.p.setUp()
        self.addCleanup(self.p.doCleanups)
        self.call = self.p.call
        self.g, self.a, self.b = self.p.g, self.p.a, self.p.b

    def bind(self):
        for chat in (self.g, self.a):
            self.call("mailbox-bind", chat)

    def note(self, chat, key, topic, body, task=None, **options):
        if task:
            options.update(task=task, level="L2")
        return self.call("mailbox-note", chat, key=key, topic=topic, body=body, **options)

    def push(self, chat, key):
        return self.call("mailbox-push", chat, key=key)

    def check(self, chat, **options):
        return self.call("mailbox-check", chat, workspace="readonly", **options)

    def test_multiturn_supersession_idempotence_and_two_way_delivery(self):
        self.bind()
        self.note(self.a, "CON", "fig/1.svg", "version two", "T001")
        self.note(self.a, "Key", "fig/2-units", "milliseconds confirmed", "T001", kind="decision")
        self.note(self.a, "key", "fig/1.svg", "version three", "T001")
        self.note(self.a, "independent", "source-data", "new independent finding", kind="finding")
        self.assertEqual(self.note(self.a, "CON", "fig/1.svg", "version two", "T001")["state"], "already_recorded")
        with self.assertRaisesRegex(ValueError, "different update"):
            self.note(self.a, "CON", "fig/1.svg", "unexpected", "T001")
        self.assertEqual(self.check(self.g), {"messages": [], "other_scopes": {}})
        first = self.push(self.a, "sync-1")
        self.assertEqual(first["recipient"], self.g["session"])
        self.assertEqual({b["scope"]: b["updates"] for b in first["batches"]}, {"T001": 2, "PROJECT": 1})
        inbox = self.check(self.g, level="L2", task="T001")
        bodies = "\n".join(m["body"] for m in inbox["messages"])
        for term in ("version three", "milliseconds confirmed", "new independent finding"):
            self.assertIn(term, bodies)
        self.assertNotIn("version two", bodies)
        empty = self.push(self.a, "empty")
        self.assertEqual(empty["state"], "empty")
        self.note(self.a, "later", "fig/1.svg", "draft version four", "T001")
        self.assertEqual(first, self.push(self.a, "sync-1"))
        self.assertEqual(empty, self.push(self.a, "empty"))
        self.assertEqual(inbox, self.check(self.g, level="L2", task="T001"))
        reverted = self.note(self.a, "revert", "fig/1.svg", "version three", "T001")
        self.assertEqual(reverted["state"], "unchanged")
        self.assertEqual(self.push(self.a, "after-revert")["state"], "empty")

        self.note(self.g, "reverse", "layout", "Please decide which panel to keep", kind="question")
        reply = self.push(self.g, "sync-1")
        self.assertEqual(reply["recipient"], self.a["session"])
        incoming = self.check(self.a)["messages"]
        self.assertEqual(len(incoming), 1)
        self.assertIn("which panel", incoming[0]["body"])
        self.assertEqual(self.p.check(self.b)["messages"], [])

    def test_scoped_reads_other_scopes_headers_only_ack_explicit(self):
        self.bind()
        self.p.stream("WS-A", self.a)
        self.p.stream("WS-B", self.b)
        for task, ws, text in [
            (None, None, "independent"), ("T001", None, "parent"), ("T002", None, "sealed task"),
            ("T001", "WS-A", "selected stream"), ("T001", "WS-B", "sealed stream")
        ]:
            self.note(self.a, text.replace(" ", "-"), "result", text, task, ws=ws)
        self.push(self.a, "all")
        # A directed message from the peer is eligible; unrelated mail in the same bucket stays closed.
        for actor, target, key in [
            (self.a, "SESSION:" + self.g["session"], "peer-direct"),
            (self.b, "SESSION:" + self.g["session"], "nonmain-direct"),
            (self.a, "PROJECT", "all-sessions")
        ]:
            self.call("send", actor, key=key, body=key, target=target)
        unscoped = self.check(self.g)
        self.assertEqual(unscoped["other_scopes"], {"T001": 1, "T002": 1, "T001~WS-A": 1, "T001~WS-B": 1})
        self.assertEqual(len(unscoped["messages"]), 2)
        with patch.object(coord, "content", wraps=coord.content) as reads:
            current = self.check(self.g, level="L2", task="T001", ws="WS-A")
        self.assertEqual(current["other_scopes"], {"T002": 1, "T001~WS-B": 1})
        self.assertEqual(len(reads.call_args_list), 4)
        paths = [args.args[0] for args in reads.call_args_list]
        self.assertEqual({p.parent.name for p in paths}, {"T001", "T001~WS-A", "PROJECT"})
        self.assertEqual(current, self.check(self.g, level="L2", task="T001", ws="WS-A"))
        delivery = next(m["meta"]["delivery_id"] for m in current["messages"] if m["body"] == "peer-direct")
        with self.assertRaises(ValueError):
            self.p.ack(self.g, delivery)
        self.p.ack(self.g, delivery, explicit_notifications=True)
        self.assertEqual(len(self.check(self.g)["messages"]), 1)
        self.assertEqual(len(self.check(self.g, level="L2", task="T002")["messages"]), 2)
        with self.assertRaises(ValueError):
            self.check(self.g, task="T002")

    def test_opt_in_authentication_and_scope_boundaries(self):
        self.assertFalse((self.p.root / MainMailbox.BASE).exists())
        for operation in ("mailbox-check", "mailbox-note", "mailbox-push"):
            with self.assertRaisesRegex(ValueError, "Designate this chat"):
                self.call(operation, self.a)
        self.assertFalse((self.p.root / MainMailbox.BASE).exists())
        self.call("mailbox-bind", self.a)
        self.note(self.a, "before", "figure", "keep this until main arrives")
        with self.assertRaisesRegex(ValueError, "remain pending"):
            self.push(self.a, "until-ready")
        peer = self.call("mailbox-bind", self.g)
        self.assertEqual(peer, self.call("mailbox-bind", self.g))
        self.assertEqual(peer["peer"], self.a["session"])
        self.assertNotIn(self.a["actor"], json.dumps(peer))
        self.assertEqual(self.push(self.a, "until-ready")["state"], "delivered")
        with self.p.observe() as paths:
            self.call("context", level="L1", workspace="readonly")
        self.assertFalse(any("/sync/" in p or "/sessions/" in p for p in paths))
        for operation in ("mailbox-bind", "mailbox-push", "mailbox-note", "mailbox-check"):
            with self.assertRaisesRegex(ValueError, "L1"):
                self.call(operation, self.a, level="L1")
            with self.assertRaisesRegex(ValueError, "sealed"):
                self.call(operation, self.a, blind=True)
        for operation in ("mailbox-bind", "mailbox-push", "mailbox-note"):
            with self.assertRaisesRegex(ValueError, "read-only"):
                self.call(operation, self.a, workspace="readonly")
        with self.assertRaises(ValueError):
            self.call("mailbox-check", {"actor": self.a["session"]})
        with self.assertRaisesRegex(ValueError, "Designate"):
            self.check(self.b)

    def test_main_replacement_preserves_original_envelopes_and_drafts(self):
        self.bind()
        self.note(self.a, "before", "old contribution", "sent by original Astra")
        self.push(self.a, "before")
        self.note(self.g, "incoming", "new idea", "original Astra's private delivery")
        self.push(self.g, "in")
        self.note(self.a, "held", "unit", "unpublished contribution")
        with self.assertRaises(ValueError):
            self.call("mailbox-bind", self.b)
        with self.assertRaisesRegex(ValueError, "carry_pending"):
            self.call("mailbox-bind", self.b, replace=self.a["session"])
        with self.assertRaises(ValueError):
            self.call("mailbox-bind", self.b, replace=self.p.c["session"], carry_pending=True)
        self.call("mailbox-bind", self.b, replace=self.a["session"], carry_pending=True)
        self.assertEqual(self.check(self.b)["messages"], [])
        with self.assertRaisesRegex(ValueError, "Designate"):
            self.push(self.a, "stale")
        self.push(self.b, "carried")
        seen = self.check(self.g)["messages"]
        self.assertEqual(len(seen), 2)
        moved = next(m for m in seen if "unpublished" in m["body"])
        self.assertEqual(moved["meta"]["from_session"], self.b["session"])
        self.assertIn(self.a["session"], moved["body"])
        old_inbox = self.call("notifications", self.a, level="L2", explicit_notifications=True)
        self.assertEqual(len(old_inbox), 1)
        self.call("close", self.b, approved=True)
        self.note(self.g, "after", "new idea", "keep pending while peer closed")
        with self.assertRaisesRegex(ValueError, "remain pending"):
            self.push(self.g, "after")
        self.call("mailbox-bind", self.p.c, replace=self.b["session"])
        self.push(self.g, "after")
        self.assertIn("while peer closed", self.check(self.p.c)["messages"][0]["body"])

    def test_partial_write_recovery_and_concurrent_pushes(self):
        self.bind()
        self.note(self.a, "first", "result", "v1", "T001")
        self.note(self.a, "second", "another", "independent")
        replace = coord.replace_file

        def interrupted(path, data):
            if path.parent.name == "sends":
                raise OSError("simulated interrupt after delivery write")
            return replace(path, data)

        with patch.object(coord, "replace_file", side_effect=interrupted):
            with self.assertRaisesRegex(OSError, "interrupt"):
                self.push(self.a, "p1")
        with self.assertRaisesRegex(ValueError, "Interrupted"):
            self.check(self.g)
        self.assertEqual(len(self.push(self.a, "p1")["batches"]), 2)
        self.note(self.a, "third", "result", "v2", "T001")
        with ThreadPoolExecutor(2) as pool:
            results = list(pool.map(lambda key: self.push(self.a, key), ["p2", "p3"]))
        self.assertCountEqual([r["state"] for r in results], ["empty", "delivered"])
        self.assertEqual(len(self.check(self.g, level="L2", task="T001")["messages"]), 3)


class GeneratedMainMailboxTests(unittest.TestCase):
    def test_both_generated_modes_from_separate_cli_processes(self):
        for mode in ("private", "local"):
            with self.subTest(mode=mode), tempfile.TemporaryDirectory() as tmp:
                root = Path(tmp).resolve()

                def cli(*args, data=None):
                    result = subprocess.run(args, cwd=root, input=data, capture_output=True, encoding="utf-8")
                    self.assertEqual(result.returncode, 0, result.stderr + result.stdout)
                    return result.stdout

                cli("git", "init", "-q")
                cli(sys.executable, "-B", "-X", "utf8", str(fixtures.SCRIPTS / "setup.py"),
                    "init", "--root", str(root), "--mode", mode)
                docs = root / ("docs" if mode == "private" else ".ai/docs")

                def call(op, chat=None, **args):
                    if chat:
                        args["actor"] = chat["actor"]
                    return json.loads(cli(sys.executable, "-B", "-X", "utf8", str(docs / "dual-collab.py"),
                                          "--root", str(root), data=json.dumps({"op": op, **args})))

                self.assertIn("推送到信箱", (root / "AGENTS.md").read_text("utf-8"))
                self.assertIn("Main-session mailbox", (docs / "DUAL-COLLAB.md").read_text("utf-8"))
                for name in ("SPEC.md", "DECISIONS.md"):
                    (docs / name).write_text("# 实验\n" + "中" * 64000, encoding="utf-8")
                raw = cli(sys.executable, "-B", "-X", "utf8", str(docs / "dual-collab.py"),
                          data=json.dumps({"op": "context", "workspace": "readonly"}))
                self.assertLessEqual(len(raw.encode("utf-8")), 4096)
                self.assertEqual(json.loads(raw)["level"], "L1")
                self.assertFalse((root / ".ai/sessions").exists())
                self.assertFalse((root / ".ai/sync").exists())
                astra = call("register", agent="ASTRA")
                gemini = call("register", agent="GEMINI")
                for chat in (astra, gemini):
                    self.assertEqual(call("mailbox-bind", chat)["policy"], "on-demand")
                call("create-task", astra, task="T003", owner=astra["session"], body="核对插图。")
                for key, topic, body in [("a", "图1", "图1草稿"), ("b", "图2", "图2单位为毫秒"),
                                         ("c", "图1", "图1定稿")]:
                    call("mailbox-note", astra, key=key, topic=topic, body=body, task="T003", level="L2")
                call("mailbox-note", astra, key="d", topic="资料", body="资料页码已核实")
                call("mailbox-push", astra, key="switch")
                overview = call("mailbox-check", gemini, workspace="readonly")
                self.assertEqual(overview["other_scopes"], {"T003": 1})
                self.assertIn("资料页码", overview["messages"][0]["body"])
                result = call("mailbox-check", gemini, level="L2", task="T003", workspace="readonly")
                body = "\n".join(m["body"] for m in result["messages"])
                for term in ("图1定稿", "图2单位为毫秒", "资料页码"):
                    self.assertIn(term, body)
                self.assertNotIn("草稿", body)
                call("mailbox-note", gemini, key="reply", topic="回复", body="还需用户决定页宽", kind="question")
                call("mailbox-push", gemini, key="back")
                self.assertIn("决定页宽", call("mailbox-check", astra)["messages"][0]["body"])
                self.assertEqual(call("mailbox-push", gemini, key="again")["state"], "empty")
                update = dict(kind="finding", topic="实验", body="准确率提升了 1.7 个百分点")
                receipt = call("mailbox-push", astra, key="runs", updates=[update])
                self.assertEqual(call("mailbox-push", astra, key="runs", updates=[update]), receipt)
                first = call("mailbox-inbox", gemini, workspace="readonly")
                self.assertEqual(first, call("mailbox-inbox", gemini, workspace="readonly"))
                matching = [m for m in first["messages"] if "1.7" in str(m)]
                self.assertEqual(len(matching), 1)
                did = matching[0]["delivery"]
                call("mailbox-seen", gemini, deliveries=[did])
                repeat = call("mailbox-inbox", gemini)
                self.assertNotIn("1.7", str(repeat))
                self.assertIn(did, str(repeat))
                full = call("mailbox-inbox", gemini, view="full", delivery=did)
                self.assertIn(update["body"], full["messages"][0]["body"])
