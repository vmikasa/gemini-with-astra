"""Checks for opt-in collaboration and durable blind exploration boundaries."""
import unittest
import test_runtime as fixtures


class BlindTests(unittest.TestCase):
    def setUp(self):
        self.p = fixtures.RuntimeTests()
        self.p.setUp()
        self.addCleanup(self.p.doCleanups)
        self.call, self.a, self.g = self.p.call, self.p.a, self.p.g
        self.scope = dict(task="T001", exploration="E001")

    def test_default_level_selects_no_private_state(self):
        with self.p.observe() as accessed:
            result = self.call("context", workspace="readonly")
        self.assertEqual(result["level"], "L1")
        self.assertFalse(any(segment in path for path in accessed for segment in
                             ("/sessions/", "/sync/", "/tasks/", "runtime-v2")))
        self.assertEqual(self.call("context", task="T001")["level"], "L2")

    def test_hidden_until_reveal_including_omitted_flag_and_retry(self):
        self.call("progress", self.a, task="T001", revision=1, status="IN_PROGRESS", body="peer argument")
        self.p.send("SESSION:" + self.a["session"], "unrelated")
        self.call("blind-begin", self.g, **self.scope)
        self.call("blind-begin", self.g, **self.scope)
        with self.p.observe() as paths:
            out = self.call("context", self.g, task="T001", blind=False)
        self.assertNotIn("peer argument", str(out))
        self.assertIn("T001 contract", str(out))
        self.assertNotIn("messages", out)
        self.assertFalse(any("/inboxes/" in p or "DECISIONS.md" in p for p in paths))
        self.assertIn("peer argument", str(self.call("context", self.a, task="T001")))
        for op in ("mailbox-check", "notifications", "transfer-preview", "transfer-notifications",
                   "worker-questions", "worker-suggestions", "worker-result", "takeover", "checkpoint"):
            with self.assertRaisesRegex(ValueError, "sealed"):
                self.call(op, self.g, level="L2", task="T001", explicit_notifications=True)
        with self.assertRaises(ValueError):
            self.call("blind-reveal", self.g, **self.scope)
        with self.assertRaises(ValueError):
            self.call("blind-reveal", self.g, exploration="E002", task="T001", approved=True)
        with self.assertRaises(ValueError):
            self.call("blind-reveal", self.g, **self.scope, approved=True, workspace="readonly")
        for _ in range(2):
            self.call("blind-reveal", self.g, **self.scope, approved=True)
        self.assertIn("peer argument", str(self.p.check(self.g)))
        with self.assertRaises(ValueError):
            self.call("blind-begin", self.g, **self.scope)
        self.call("blind-begin", self.g, exploration="E002", task="T001")
        self.call("blind-reveal", self.g, **self.scope, approved=True)
        self.assertNotIn("peer argument", str(self.p.check(self.g)))

    def test_checkpoint_and_notifications_refused_before_body_access(self):
        self.call("checkpoint", self.a, task="T001", body="private judgment")
        self.p.send("SESSION:" + self.a["session"], "conclusion")
        with self.p.observe() as opened:
            with self.assertRaisesRegex(ValueError, "sealed"):
                self.call("context", level="L3", blind=True, **{"from": self.a["session"]})
            with self.assertRaisesRegex(ValueError, "sealed"):
                self.call("notifications", self.a, blind=True, level="L2", explicit_notifications=True)
        self.assertFalse(any("/checkpoints/" in p or "/inboxes/" in p for p in opened))
        self.assertEqual(len(self.call("notifications", self.a, level="L2", explicit_notifications=True)), 1)

    def test_task_only_seal_never_selects_an_owned_stream_or_attached_overview(self):
        self.p.stream("WS-X", self.a)
        self.call("blind-begin", self.a, **self.scope)
        with self.p.observe() as paths:
            out = self.call("context", self.a, task="T001")
            self.assertNotIn("workstream", out)
            with self.assertRaisesRegex(ValueError, "anonymous"):
                self.call("context", self.a)
            self.assertEqual(self.call("context", self.a, blind=True)["project"], {})
        self.assertFalse(any("/workstreams/" in p or "README.md" in p for p in paths))

    def test_scope_boundaries_for_an_exploration(self):
        self.p.stream("WS-X", self.a)
        self.p.stream("WS-Y", self.p.b)
        self.call("blind-begin", self.a, ws="WS-X", **self.scope)
        with self.assertRaisesRegex(ValueError, "scope"):
            self.p.check(self.a, ws="WS-Y")
        self.assertIn("stream WS-X", str(self.p.check(self.a, ws="WS-X")))
        with self.assertRaises(ValueError):
            self.call("blind-reveal", self.a, approved=True, **self.scope)
        self.call("blind-reveal", self.a, approved=True, ws="WS-X", **self.scope)
