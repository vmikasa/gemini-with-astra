"""Synthetic project discovery, artifact import, native wire isolation and cancellation."""
from contextlib import closing
import importlib.util
import json
import os
from pathlib import Path
import subprocess
import sys
import unittest
from unittest.mock import patch

import test_runtime as fixtures
import astra_worker as worker
import worker_control as control
import worker_artifacts as artifacts
import worker_explorer as explorer


class ProjectExplorerTests(unittest.TestCase):
    def setUp(self):
        self.p = fixtures.RuntimeTests()
        self.p.setUp()
        self.addCleanup(self.p.doCleanups)
        self.root = self.p.root
        self.study = self.root / "study"
        self.study.mkdir()
        self.config = self.study / "hidden-split.json"
        self.config.write_text('{"split":"subject_42"}', encoding="utf-8")
        (self.root / "external.md").write_text("out of scope")
        self.access = explorer.ProjectAccess(self.root, ["study"])
        self.scope = dict(level="L2", task="T001")
        self.defaults = dict(destination="worker", brief="Find the split", key="example", kind="explorer", roots=["study"])

    def call(self, op, **options):
        return self.p.call(op, self.p.g, **self.scope, **options)

    def submit(self, **options):
        with patch.object(worker, "codex_executable", return_value=sys.executable), patch.object(worker, "launch") as launch:
            self.receipt = self.call("worker-submit", **dict(self.defaults, **options))
            self.db_path = launch.call_args.args[0]

    def tool(self, tool, path, **args):
        result = self.access.call(tool, {"path": path, **args})
        self.assertTrue(result["success"], result)
        return json.loads(result["contentItems"][0]["text"])

    def test_discover_paginate_and_detect_drift(self):
        self.assertEqual(self.tool("project_list", ".")["entries"], ["study/"])
        matches = self.tool("project_search", "study", query="subject_42")
        self.assertEqual(matches["matches"][0]["path"], "study/hidden-split.json")
        source = "精确" * 12000
        (self.study / "units.txt").write_text(source, encoding="utf-8")
        text = ""
        while True:
            page = self.tool("project_read", "study/units.txt", offset=len(text))
            self.assertLessEqual(len(page["text"].encode()), explorer.TEXT_BYTES)
            text += page["text"]
            if "next_offset" not in page:
                break
            self.assertEqual(page["next_offset"], len(text))
        self.assertEqual(text, source)
        self.config.write_text("changed")
        self.assertFalse(self.access.call("project_read", {"path": "study/hidden-split.json"})["success"])
        self.assertEqual(self.access.report()["changed_sources"], ["study/hidden-split.json"])

    def test_scope_hidden_state_credentials_datasets_and_link_exclusions(self):
        private = self.study / "credentials.json"
        private.write_text("never read this")
        (self.study / "settings.txt").write_text("api_key = never-publish")
        (self.study / "data").mkdir()
        (self.study / "data/raw.csv").write_text("private dataset")
        os.link(self.root / "external.md", self.study / "redirection.txt")
        for rel in ["external.md", str(self.config), "../external.md", ".ai/dual-collab.json", "study/../external.md",
                    "study/credentials.json", "study/data/raw.csv", "study/settings.txt", "study/redirection.txt",
                    "study/nul", "study/hidden-split.json:other"]:
            with self.subTest(rel=rel):
                self.assertFalse(self.access.call("project_read", {"path": rel})["success"])
        self.assertFalse(self.access.call("project_import", {"path": "study/hidden-split.json"})["success"])
        self.assertEqual(self.tool("project_search", "study", query="private")["matches"], [])
        self.access = explorer.ProjectAccess(self.root, ["study/data"])
        self.assertIn("private dataset", self.tool("project_read", "study/data/raw.csv")["text"])

    @unittest.skipUnless(os.name == "nt", "Windows reparse points")
    def test_project_directory_junction_is_excluded(self):
        shortcut = self.study / "link"
        subprocess.run(["cmd.exe", "/d", "/c", "mklink", "/J", str(shortcut), str(self.root)],
                       check=True, stdout=subprocess.DEVNULL)
        try:
            self.assertNotIn("study/link/", self.tool("project_list", "study")["entries"])
            self.assertFalse(self.access.call("project_read", {"path": "study/link/external.md"})["success"])
        finally:
            shortcut.rmdir()

    def test_packet_grants_and_idempotence(self):
        for change in (dict(blind=True), dict(roots=[]), dict(roots=[".ai"]), dict(kind="review"),
                       dict(forkable=True), dict(roots=["study", "study"]), dict(kind="artifact")):
            with self.subTest(change=change), self.assertRaises(ValueError):
                self.call("worker-submit", **dict(self.defaults, **change))
        self.submit()
        self.assertEqual(self.receipt["kind"], "explorer")
        with closing(worker.open_job(self.db_path)) as db:
            packet = json.loads(db.execute("SELECT packet FROM review").fetchone()[0])
        self.assertNotIn("subject_42", str(packet))
        self.assertNotIn(str(self.root), str(packet))
        self.assertEqual(self.call("worker-submit", **self.defaults)["job"], self.receipt["job"])
        with self.assertRaises(ValueError):
            self.call("worker-submit", **dict(self.defaults, roots=["external.md"]))
        with self.assertRaises(ValueError):
            self.call("worker-submit", **dict(self.defaults, kind="review", roots=None))

    def test_supplied_evidence_and_dynamic_reads_share_bounds_and_fingerprints(self):
        path = "study/hidden-split.json"
        with self.assertRaisesRegex(ValueError, "authorized project roots"):
            self.submit(files=["external.md"])
        self.submit(files=[path])
        with closing(worker.open_job(self.db_path)) as db:
            access = explorer.ProjectAccess.restore(db, None)
        self.config.write_text("modified after submission")
        self.assertFalse(access.call("project_read", {"path": path})["success"])
        report = access.report()
        self.assertEqual(report["changed_sources"], [path])
        self.assertEqual(report["files"][0]["access"], ["snapshot"])
        self.assertEqual(report["files"][0]["sha256"], artifacts.sha(b'{"split":"subject_42"}'))
        with self.config.open("wb") as stream:
            stream.truncate(artifacts.MAX_FILE + 1)
        with self.assertRaisesRegex(ValueError, "8 MiB"):
            self.access.snapshot(path)
        with patch.object(explorer, "MAX_INSPECTED_BYTES", 10):
            self.config.write_text("a short report")
            with self.assertRaisesRegex(ValueError, "Evidence limit"):
                self.access.snapshot(path)

    def test_a_file_grant_cannot_become_a_directory_grant(self):
        path = "study/hidden-split.json"
        access = explorer.ProjectAccess(self.root, [path])
        self.submit(roots=[path])
        self.config.unlink()
        self.config.mkdir()
        (self.config / "unexpected").write_text("never authorized")
        with closing(worker.open_job(self.db_path)) as db, self.assertRaisesRegex(ValueError, "root type"):
            explorer.ProjectAccess.restore(db, None)
        self.assertFalse(access.call("project_list", {"path": path})["success"])
        self.assertFalse(access.call("project_read", {"path": path + "/unexpected"})["success"])

    def test_dynamic_tools_use_consistent_canonical_registration(self):
        tools = artifacts.TOOLS + explorer.TOOLS + [explorer.IMPORT]
        self.assertEqual({t.get("type") for t in tools}, {"function"})
        self.assertEqual(len({t["name"] for t in tools}), len(tools))
        self.assertEqual(set(explorer.TOOLS[1]["inputSchema"]["required"]), {"path", "query"})

    def test_v02_delivery_remains_readable_only_at_its_recorded_layout(self):
        self.submit(kind="artifact", deliverables=["sample.md"])
        job = self.receipt["job"]
        folder = self.root / ".ai/worker-runs/T001" / job
        (folder / "outputs").mkdir(parents=True)
        (folder / "outputs/sample.md").write_bytes(b"legacy")
        manifest = {"job": job, "files": [{"path": "outputs/sample.md", "bytes": 6,
                                           "sha256": artifacts.sha(b"legacy"), "previewed_by_worker": False}]}
        (folder / "manifest.json").write_text(json.dumps(manifest))
        with closing(worker.open_job(self.db_path, True)) as db, db:
            db.execute("UPDATE review SET state='completed', result='original'")
            db.execute("UPDATE artifacts SET manifest=?", (json.dumps(manifest),))
        self.assertEqual(Path(self.call("worker-result", job=job)["directory"]), folder)

    def test_job_cancelled_before_claim_cannot_run_or_migrate(self):
        self.submit()
        job = self.receipt["job"]
        with self.assertRaises(ValueError):
            self.call("worker-cancel", job=job)
        with self.assertRaises(ValueError):
            self.call("worker-cancel", job=job, approved=True, workspace="readonly")
        for _ in range(2):
            self.assertEqual(self.call("worker-cancel", job=job, approved=True)["state"], "cancelled")
        with patch.object(control, "execute") as execute:
            worker.run_job(self.db_path, sys.executable)
            execute.assert_not_called()
        self.assertNotIn("original_review", self.call("worker-result", job=job))

    def test_imported_and_supplied_input_name_collisions_and_integrity(self):
        (self.root / "hidden-split.json").write_text("another input")
        inputs = artifacts.capture(self.root, ["study/hidden-split.json", "hidden-split.json"])
        self.assertNotEqual(inputs[0]["name"], inputs[1]["name"])
        job = artifacts.ArtifactJob(self.root / "job", None)
        job.prepare(inputs[:1])
        self.access = explorer.ProjectAccess(self.root, ["hidden-split.json"], job)
        added = self.tool("project_import", "hidden-split.json")
        self.assertNotEqual(added["name"], inputs[0]["name"])
        self.assertEqual(added, self.tool("project_import", "hidden-split.json"))
        (job.root / "outputs/split.md").write_text("result")
        inventory = job.finish("example")
        self.assertEqual(len(inventory["inputs"]), 2)
        artifacts.verify_delivery(job.root, inventory)
        (job.root / "inputs" / added["name"]).write_text("modified")
        with self.assertRaises(ValueError):
            artifacts.verify_delivery(job.root, inventory)

    @unittest.skipUnless(importlib.util.find_spec("PIL"), "image preview requires Pillow")
    def test_approved_image_preview(self):
        from PIL import Image
        Image.new("RGB", (40, 20), "green").save(self.study / "plot.png")
        response = self.access.call("project_view", {"path": "study/plot.png"})
        self.assertTrue(response["success"], response)
        self.assertEqual(response["contentItems"][1]["type"], "inputImage")

    def test_native_wire_discovers_unlisted_configuration(self):
        self.submit()
        connect = control.connection
        peer = Path(__file__).parent / "fixtures/steer_peer.py"

        def connection(command, directory, env, db):
            return connect([sys.executable, str(peer), "codex-app-server", "explore",
                            str(self.root / "log"), str(self.root / "gate")], directory, env, db)

        with patch.object(control, "connection", side_effect=connection), patch.object(control, "codex_login"):
            worker.run_job(self.db_path, sys.executable)
        result = self.call("worker-result", job=self.receipt["job"])
        self.assertEqual(result["state"], "completed", result)
        self.assertNotIn("exploration", self.call("worker-status", job=self.receipt["job"]))
        self.assertEqual(result["exploration"]["files"][0]["path"], "study/hidden-split.json")
        self.assertEqual(result["exploration"]["changed_sources"], [])

    @unittest.skipUnless(os.environ.get("ASTRA_TEST_SANDBOX") == "1", "opt in to the real OS sandbox")
    def test_exploratory_artifact_in_real_sandbox(self):
        self.submit(kind="artifact", output_goal="Deliver a report with the effective split")
        def produce(db, executable, directory, packet, backend, options, **kwargs):
            access = kwargs["explorer"]
            job = kwargs["artifact"]
            self.access = access
            path = self.tool("project_search", "study", query="split")["matches"][0]["path"]
            item = self.tool("project_import", path)
            script = ("from pathlib import Path\n"
                      f"source=Path('/job/inputs')/{item['name']!r}\n"
                      "Path('/job/outputs/summary.md').write_text(source.read_text())\n")
            generated = job.call("job_generate", {"source": script})
            self.assertTrue(generated["success"], generated)
            return "Independent result"
        with patch.object(control, "execute", side_effect=produce):
            worker.run_job(self.db_path, sys.executable)
        result = self.call("worker-result", job=self.receipt["job"])
        self.assertEqual(result["state"], "completed", result)
        manifest = result["manifest"]
        self.assertEqual(Path(result["directory"]), self.root / ".ai/worker-runs" / self.db_path.parents[2].name / result["job"])
        self.assertEqual(manifest["inputs"][0]["source"], "study/hidden-split.json")
        self.assertEqual(manifest["files"][0]["path"], "outputs/summary.md")
        self.assertIn("subject_42", (Path(result["directory"]) / "outputs/summary.md").read_text())
        self.assertEqual(result["original_report"], "Independent result")
