import unittest
import test_runtime as fixtures


class ProjectContextTests(unittest.TestCase):
    def setUp(self):
        self.p = fixtures.RuntimeTests()
        self.p.setUp()
        self.addCleanup(self.p.doCleanups)
        self.call = self.p.call
        self.docs = self.p.root / ".ai/docs"
        self.docs.mkdir()

    def test_defaults_bound_background_and_allow_explicit_full_reads(self):
        for name in ("SPEC.md", "DECISIONS.md"):
            (self.docs / name).write_text("# 目标\n" + "中" * 64000, encoding="utf-8")
        (self.p.root / "README.md").write_text("实验目录", encoding="utf-8")
        for fields in ({}, {"task": "T001"}):
            overview = self.call("context", **fields)["project"]
            self.assertLessEqual(len(fixtures.coord.packed(overview)), 4096)
            self.assertEqual(overview["documents"]["README.md"]["text"], "实验目录")
            for name in ("SPEC.md", "DECISIONS.md"):
                doc = overview["documents"][name]
                self.assertEqual(doc["headings"], ["目标"])
                self.assertEqual(doc["next_offset"], len(doc["text"]))
                self.assertLess(len(doc["text"]), 1024)
        full = self.call("context", project_view="full", document="SPEC.md")["project"]
        self.assertEqual(self.call("context", level="L1")["project"]["SPEC.md"], full["text"])
        self.assertTrue(full["text"].endswith("中" * 64000))

    def test_project_index_is_optional_and_paginated(self):
        path = self.docs / "PROJECT.md"
        self.assertFalse(path.exists())
        text = "# Goals\n题目\n## Runs\n三组\n### Evidence\n实验一\n## Limitations\n待验证"
        fields = dict(file="PROJECT.md", expected_sha256=None, approved=True, approval="user", body=text)
        with self.p.observe() as opened:
            self.call("publish-fact", level="L1", **fields)
            index = self.call("context", workspace="readonly")["project"]
        self.assertFalse(any("/sessions/" in p or "/inboxes/" in p or "/tasks/" in p for p in opened))
        self.assertEqual(index["documents"]["PROJECT.md"]["text"], text)
        with self.assertRaisesRegex(ValueError, "Stale"):
            self.call("publish-fact", level="L1", **fields)
        offset, parts = 0, []
        while offset is not None:
            doc = self.call("context", project_view="document", document="PROJECT.md",
                            section="Runs", offset=offset, limit=5)["project"]
            parts.append(doc["text"])
            offset = doc["next_offset"]
        self.assertEqual("".join(parts), "## Runs\n三组\n### Evidence\n实验一\n")
        for name in ("../tasks/T001.md", "SESSION.md"):
            with self.assertRaises(ValueError):
                self.call("context", project_view="full", document=name)

    def test_scoped_reads_omit_unrequested_files(self):
        self.p.send("SESSION:" + self.p.a["session"], "unread", task="T001")
        self.call("progress", self.p.a, task="T001", revision=1, status="IN_PROGRESS", body="in progress")
        with self.p.observe() as opened:
            out = self.call("context", self.p.a, task="T001", task_view="brief", project_view="none")
        self.assertNotIn("in progress", str(out))
        self.assertIn("T001 contract", str(out))
        self.assertNotIn("messages", out)
        self.assertFalse(any("/inboxes/" in p or "/docs/" in p for p in opened))
        with self.p.observe() as opened:
            out = self.call("context", self.p.a, task="T001", task_view="none", messages="selected")
        self.assertNotIn("task", out)
        self.assertEqual(out["messages"][0]["body"], "message unread")
        self.assertFalse(any("T001.md" in p for p in opened))
        (self.docs / "PROJECT.md").write_text("sealed personal notes")
        with self.p.observe() as opened:
            self.call("context", self.p.a, task="T001", blind=True,
                      project_view="full", document="PROJECT.md")
        self.assertFalse(any("/docs/" in p or "/inboxes/" in p for p in opened))
