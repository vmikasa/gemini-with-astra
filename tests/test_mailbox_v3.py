"""Policy, reduced context, replacement and recovery behavior of the v0.3 main mailbox."""

import unittest
from unittest.mock import patch

import test_runtime as fixtures
from main_mailbox import MainMailbox

coord = fixtures.coord


class MainSyncTests(unittest.TestCase):
    def setUp(self):
        project = fixtures.RuntimeTests()
        project.setUp()
        self.addCleanup(project.doCleanups)
        self.project = project
        self.call, self.root = project.call, project.root
        self.a, self.g, self.b = project.a, project.g, project.b
        self.call("mailbox-bind", self.a)
        self.call("mailbox-bind", self.g)

    def push(self, key, *updates, **options):
        return self.call("mailbox-push", self.a, key=key, updates=list(updates), **options)

    def inbox(self, actor=None, **options):
        return self.call("mailbox-inbox", actor or self.g, workspace="readonly", **options)

    def status(self, actor=None, **options):
        return self.call("mailbox-status", actor or self.a, workspace="readonly", **options)

    def test_policies_old_bindings_and_explicit_overrides(self):
        self.assertEqual(self.status()["policy"], "on-demand")
        for i in range(10):
            result = self.call("mailbox-note", self.a, automatic=True, key=f"round-{i}",
                               topic="measure", body=str(i))
            self.assertEqual(result["state"], "skipped")
        self.assertEqual(self.status()["pending"], 0)
        self.assertFalse((self.root / MainMailbox.BASE / "operations").exists())

        self.call("mailbox-policy", self.a, policy="staged")
        self.call("mailbox-note", self.a, automatic=True, key="stage", topic="measure", body="recorded")
        self.assertEqual(self.status()["pending"], 1)
        self.assertEqual(self.status(self.g)["policy"], "on-demand")
        result = self.call("mailbox-note", self.a, automatic=True, key="no", topic="other",
                           body="not staged", policy_override="on-demand")
        self.assertEqual(result["state"], "skipped")
        self.assertEqual(self.status()["policy"], "staged")

        # v0.2 bindings stored addresses only. A pre-upgrade pending update must survive.
        (self.root / MainMailbox.BASE / "outboxes/ASTRA/policy.json").unlink()
        old = self.status()
        self.assertEqual(old["policy"], "staged")
        self.assertTrue(old["legacy_staged"])
        self.call("mailbox-policy", self.a, policy="off")
        self.assertFalse(self.status()["legacy_staged"])
        with self.assertRaisesRegex(ValueError, "off"):
            self.push("one")
        self.assertEqual(self.status()["pending"], 1)
        self.assertEqual(self.push("one", one_shot=True)["state"], "delivered")
        self.assertEqual(self.status()["policy"], "off")
        self.assertEqual(self.inbox()["messages"][0]["updates"][0]["summary"], "recorded")
        with self.assertRaises(ValueError):
            self.call("mailbox-policy", self.a, policy="new")
        with self.assertRaisesRegex(ValueError, "read-only"):
            self.call("mailbox-policy", self.a, policy="staged", workspace="readonly")

    def test_on_demand_combines_pending_and_observations_with_peer_specific_baselines(self):
        self.call("mailbox-note", self.a, key="before", topic="fig1", body="old")
        self.call("mailbox-note", self.a, key="before2", topic="fig2", body="ms")
        first = {"topic": "fig1", "body": "new version"}
        scoped = {"task": "T001", "level": "L2", "topic": "result", "body": "observed", "kind": "finding"}
        receipt = self.push("switch", first, scoped)
        self.assertEqual(receipt, self.push("switch", first, scoped))
        self.assertEqual({b["scope"]: b["updates"] for b in receipt["batches"]}, {"PROJECT": 2, "T001": 1})
        self.assertEqual(self.inbox()["other_scopes"], {"T001": 1})
        self.assertEqual({u["summary"] for u in self.inbox()["messages"][0]["updates"]}, {"ms", "new version"})
        self.assertEqual({u["topic"] for u in self.status()["last_sent"]}, {"fig1", "fig2"})
        self.assertEqual(self.status(task="T001", level="L2")["last_sent"][0]["topic"], "result")
        with self.assertRaisesRegex(ValueError, "different"):
            self.push("switch", first)
        self.assertEqual(self.push("new-click", first, scoped)["state"], "empty")

        next_g = self.call("register", agent="GEMINI")
        self.call("mailbox-bind", next_g, replace=self.g["session"])
        self.assertEqual(self.status()["last_sent"], [])
        self.assertEqual(self.push("other-receiver", first)["state"], "delivered")
        self.call("mailbox-bind", self.g, replace=next_g["session"])
        self.assertEqual(self.push("back", first)["state"], "empty")
        with self.assertRaisesRegex(ValueError, "L2"):
            self.push("bad", {"task": "T001", "topic": "x", "body": "unknown level"})

    def test_peer_missing_and_pending_updates_survive_key_replay(self):
        self.call("close", self.g, approved=True)
        new = {"topic": "calibration", "body": "new evidence"}
        saved = self.push("first", new)
        self.assertEqual(saved["state"], "pending")
        self.assertEqual(self.status()["last_sent"], [])
        self.assertEqual(self.status()["pending"], 1)
        receiver = self.call("register", agent="GEMINI")
        self.call("mailbox-bind", receiver, replace=self.g["session"])
        self.assertEqual(self.push("second")["state"], "delivered")
        self.assertEqual(self.push("first", new), saved)
        self.assertEqual(self.status()["pending"], 0)
        self.assertEqual(len(self.inbox(receiver)["messages"]), 1)

    def test_legacy_drafts_preserve_source_when_a_successor_reuses_the_topic(self):
        outbox = self.root / MainMailbox.BASE / "outboxes/ASTRA"
        legacy = {"kind": "change", "topic": "curve", "body": "earlier", "recorded_by": self.a["session"],
                  "task": None, "ws": None}
        filename = coord.snapshot_id("curve") + ".json"
        pending = outbox / "pending/PROJECT" / filename
        pending.parent.mkdir(parents=True)
        pending.write_bytes(coord.packed(legacy))
        self.call("mailbox-bind", self.b, replace=self.a["session"], carry_pending=True)
        self.call("mailbox-push", self.b, key="carry", updates=[
            {"topic": "curve", "body": "later", "supersedes": True}])
        updates = self.inbox()["messages"][0]["updates"]
        self.assertEqual({u["recorded_by"]: u["summary"] for u in updates},
                         {self.a["session"]: "earlier", self.b["session"]: "later"})
        self.assertFalse(pending.exists())

    def test_legacy_sent_digest_still_suppresses_duplicates(self):
        sent = self.root / MainMailbox.BASE / "outboxes/ASTRA/sent/PROJECT"
        sent.mkdir(parents=True)
        old = {"kind": "finding", "topic": "curve", "body": "same", "recorded_by": self.a["session"],
               "task": None, "ws": None}
        baseline = {"recipient": self.g["session"], "signature": coord.sha(coord.packed(old))}
        (sent / (coord.snapshot_id("curve") + ".json")).write_bytes(coord.packed(baseline))
        self.assertEqual(self.push("unchanged", old)["state"], "empty")

    def test_authorized_transfer_of_an_ordinary_direct_notice(self):
        original = self.project.send("SESSION:" + self.a["session"], "old-message")
        successor = self.call("register", agent="ASTRA", resumes_from=self.a["session"])
        self.call("mailbox-bind", successor, replace=self.a["session"])
        self.call("transfer-notifications", successor, **{
            "from": self.a["session"], "approved": True, "explicit_notifications": True,
            "deliveries": [original["deliveries"][self.a["session"]]]})
        entry = self.inbox(successor)["messages"][0]
        self.assertIn("old-message", entry["updates"][0]["summary"])
        self.project.ack(successor, entry["delivery"], explicit_notifications=True)
        history = self.inbox(successor, view="history")["messages"][0]
        self.assertEqual(history["state"], "handled")

    def test_seen_requires_selected_deliveries_and_handled_history_is_scoped(self):
        self.project.stream("WS-A", self.a)
        scope = {"level": "L2", "task": "T001", "ws": "WS-A"}
        delivery = self.push("d", dict(scope, topic="new", body="detailed " * 80))["batches"][0]["delivery"]
        with self.project.observe() as paths:
            self.assertEqual(self.inbox()["other_scopes"], {"T001~WS-A": 1})
        self.assertFalse(any("/topics/" in path or "/seen/" in path for path in paths))
        with self.assertRaises(ValueError):
            self.inbox(view="full", delivery=delivery)
        with self.assertRaises(ValueError):
            self.call("mailbox-seen", self.g, deliveries=[delivery])
        with self.assertRaisesRegex(ValueError, "read-only"):
            self.call("mailbox-seen", self.g, deliveries=[delivery], workspace="readonly", **scope)
        before = self.inbox(**scope)["messages"][0]
        self.assertEqual(before["state"], "delivered")
        self.assertLess(len(before["updates"][0]["summary"]), 165)
        marked = self.call("mailbox-seen", self.g, deliveries=[delivery], **scope)
        self.assertEqual(marked, self.call("mailbox-seen", self.g, deliveries=[delivery], **scope))
        seen = self.inbox(**scope)["messages"][0]
        self.assertEqual(seen["state"], "seen")
        self.assertNotIn("summary", seen["updates"][0])
        full = self.inbox(view="full", delivery=delivery, **scope)["messages"][0]
        self.assertEqual(full["body"].count("detailed"), 80)
        self.project.ack(self.g, delivery, task="T001", ws="WS-A")
        self.assertEqual(self.inbox(**scope)["messages"], [])
        history = self.inbox(view="history", **scope)["messages"][0]
        self.assertEqual(history["state"], "handled")
        self.assertEqual(history["body"], full["body"])
        self.assertEqual(self.inbox(view="history")["messages"], [])
        self.assertEqual(self.inbox(view="full", delivery=delivery, **scope)["messages"][0]["body"], full["body"])

    def test_only_explicitly_superseded_updates_fold_and_others_stay_available(self):
        change = {"topic": "curve", "body": "first draft"}
        self.push("p1", change, dict(change, kind="question", body="uncertain?"))
        self.push("p2", dict(change, body="second draft"))
        self.assertEqual(len(self.inbox()["messages"]), 2)
        self.push("p3", dict(change, body="final", supersedes=True),
                  dict(change, kind="finding", body="better"), dict(change, kind="finding", body="worse"))
        rows = [u for message in self.inbox()["messages"] for u in message["updates"]]
        self.assertCountEqual([u["summary"] for u in rows], ["uncertain?", "final", "better", "worse"])
        with self.assertRaises(ValueError):
            self.push("bad", dict(change, kind="question", supersedes=True))
        all_mail = self.inbox(view="history")["messages"]
        self.assertEqual(len(all_mail), 3)
        self.assertIn("second draft", " ".join(m["body"] for m in all_mail))
        self.project.ack(self.g, all_mail[0]["delivery"], explicit_notifications=True)
        left = self.inbox()["messages"]
        self.assertEqual(len(left), 1)
        self.assertEqual(left[0]["updates"][0]["summary"], "uncertain?")
        # A new sender using the same topic cannot collapse the prior sender's work.
        self.call("mailbox-bind", self.b, replace=self.a["session"])
        self.call("mailbox-push", self.b, key="new-sender", updates=[dict(change, supersedes=True)])
        self.assertEqual(len(self.inbox()["messages"]), 2)

    def test_unscoped_direct_message_seen_status_archive_and_paging(self):
        deliveries = {}
        for key in ("first", "second", "third"):
            result = self.project.send("SESSION:" + self.a["session"], key)
            deliveries[key] = result["deliveries"][self.a["session"]]
        with patch.object(coord, "content", wraps=coord.content) as read:
            first = self.inbox(self.a, limit=1)
        self.assertEqual(read.call_count, 1)
        self.assertEqual(first["next_offset"], 1)
        second = self.inbox(self.a, offset=first["next_offset"], limit=2)
        self.assertIsNone(second["next_offset"])
        self.assertCountEqual([m["delivery"] for m in first["messages"] + second["messages"]], deliveries.values())
        self.call("mailbox-seen", self.a, deliveries=[deliveries["first"]])
        self.assertEqual(self.call("delivery-status", self.g, key="first")[self.a["session"]], "seen")
        self.project.ack(self.a, deliveries["first"], explicit_notifications=True)
        self.assertEqual(self.call("delivery-status", self.g, key="first")[self.a["session"]], "handled")
        self.assertEqual(len(self.inbox(self.a)["messages"]), 2)
        self.assertEqual(len(self.inbox(self.a, view="history")["messages"]), 3)
        with self.assertRaises(ValueError):
            self.inbox(self.a, limit=0)

    def test_approved_takeover_retains_topic_and_resets_recipient_seen(self):
        scoped = {"task": "T001", "level": "L2"}
        result = self.call("mailbox-push", self.g, key="send", updates=[
            dict(scoped, topic="evidence", body="awaiting check", supersedes=True)])
        self.call("mailbox-seen", self.a, deliveries=[result["batches"][0]["delivery"]], **scoped)
        successor = self.call("register", agent="ASTRA", resumes_from=self.a["session"])
        self.call("mailbox-bind", successor, replace=self.a["session"])
        self.assertEqual(self.inbox(successor, **scoped)["messages"], [])
        self.call("takeover", successor, **{"from": self.a["session"], "task": "T001", "revision": 1,
                                           "key": "transfer", "approved": True})
        moved = self.inbox(successor, **scoped)["messages"][0]
        self.assertEqual(moved["state"], "delivered")
        self.assertEqual(moved["updates"][0]["summary"], "awaiting check")

    def test_mailbox_is_sealed_for_new_operations(self):
        for op in ("mailbox-inbox", "mailbox-seen", "mailbox-status", "mailbox-policy"):
            with self.assertRaisesRegex(ValueError, "sealed"):
                self.call(op, self.a, blind=True)
            with self.assertRaisesRegex(ValueError, "L1"):
                self.call(op, self.a, level="L1")
            with self.assertRaisesRegex(ValueError, "Designate"):
                self.call(op, self.b)
