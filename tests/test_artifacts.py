"""Contract, isolation, content-based preview and publication tests."""
import base64
from contextlib import closing
import hashlib
import importlib.util
import io
import json
import os
from pathlib import Path
import queue
import sqlite3
import subprocess
import tempfile
import time
import unittest
from unittest.mock import Mock, patch

import test_runtime as fixtures
import astra_worker as worker
import worker_artifacts as artifacts
import worker_control as control


class ArtifactTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name).resolve()
        self.job = artifacts.ArtifactJob(self.root / "插图 test", ["one.png", "one.svg"])
        self.job.prepare([])

    def test_windows_and_posix_names_and_redirects(self):
        self.assertEqual(artifacts.contract(["滤波响应 图一.png"]), ["滤波响应 图一.png"])
        for rel in ("../outside", "work/../else", "inputs/a.txt", "outputs/other", "work/..\\other",
                    "work/C:example", "work/prn.txt", "work/temp.", "work/test:stream", "work/\\\\host\\share",
                    str(self.root / "else")):
            with self.subTest(rel=rel), self.assertRaises(ValueError):
                self.job.target(rel, writable=True)
        for names in (["One.png", "one.png"], ["xyz", "bad/path"], [], ["CON"]):
            with self.assertRaises(ValueError):
                artifacts.contract(names)
        control = self.root / "outside.txt"
        control.write_text("original")
        os.link(control, self.job.root / "work/share.txt")
        with self.assertRaises(ValueError):
            self.job.target("work/share.txt", True)
        self.assertEqual(control.read_text(), "original")

    @unittest.skipUnless(os.name == "nt", "Windows directory junction")
    def test_windows_junction(self):
        work = self.job.root / "work"
        work.rmdir()
        outside = self.root / "other-job"
        outside.mkdir()
        subprocess.run(["cmd.exe", "/d", "/c", "mklink", "/J", str(work), str(outside)],
                       check=True, stdout=subprocess.DEVNULL)
        try:
            with self.assertRaisesRegex(ValueError, "Redirected"):
                self.job.target("work/figure.png", True)
            self.assertFalse((outside / "figure.png").exists())
        finally:
            work.rmdir()

    @unittest.skipUnless(importlib.util.find_spec("PIL"), "optional image preview requires Pillow")
    def test_png_requires_actual_current_preview_and_complete_contract(self):
        from PIL import Image
        out = self.job.root / "outputs"
        Image.new("RGB", (40, 20), "blue").save(out / "one.png")
        (out / "one.svg").write_text("<svg/>")
        with self.assertRaisesRegex(ValueError, "not viewed"):
            self.job.finish("W-test")
        first = self.job.call("job_view", {"path": "outputs/one.png"})
        self.assertTrue(first["success"])
        data = base64.b64decode(first["contentItems"][1]["imageUrl"].split(",")[1])
        with Image.open(io.BytesIO(data)) as img:
            self.assertEqual(img.getpixel((0, 0)), (0, 0, 255))
        Image.new("RGB", (40, 20), "red").save(out / "one.png")
        with self.assertRaisesRegex(ValueError, "not viewed"):
            self.job.finish("W-test")
        self.job.preview("outputs/one.png")
        (out / "one.svg").unlink()
        with self.assertRaisesRegex(ValueError, "Missing"):
            self.job.finish("W-test")
        self.assertFalse((self.job.root / "manifest.json").exists())
        (out / "one.svg").write_text("<svg/>")
        manifest = self.job.finish("W-test")
        self.assertEqual(manifest, json.loads((self.job.root / "manifest.json").read_bytes()))
        self.assertEqual(manifest["files"][0]["sha256"], hashlib.sha256((out / "one.png").read_bytes()).hexdigest())
        artifacts.verify_delivery(self.job.root, manifest)
        (out / "one.svg").write_text("edited")
        with self.assertRaisesRegex(ValueError, "changed since completion"):
            artifacts.verify_delivery(self.job.root, manifest)

    def test_only_active_native_thread_and_turn_receive_artifact_tools(self):
        wire = object.__new__(control.Wire)
        wire.events = queue.Queue()
        wire.heartbeat = time.monotonic()
        wire.db = sqlite3.connect(":memory:")
        self.addCleanup(wire.db.close)
        control.create(wire.db, artifacts.BACKEND)
        wire.db.execute("CREATE TABLE review(phase TEXT,updated REAL,heartbeat REAL)")
        wire.db.execute("UPDATE channel SET thread='native',turn='active'")
        wire.artifact_thread = "native"
        wire.artifact = self.job
        wire.write = Mock()
        (self.job.root / "inputs/evidence.txt").write_text("expected")
        def receive(tid, turn):
            wire.events.put(json.dumps({"id": 10, "method": "item/tool/call", "params": {
                "threadId": tid, "turnId": turn, "tool": "job_read", "arguments": {"path": "inputs/evidence.txt"}}}))
            wire.next()
            return wire.write.call_args.args[0]
        self.assertFalse(receive("sibling", "active")["result"]["success"])
        self.assertFalse(receive("native", "old")["result"]["success"])
        self.assertTrue(receive("native", "active")["result"]["success"])
        wire.artifact = None
        self.assertIn("error", receive("native", "active"))

    def test_submit_snapshot_defaults_scoping_and_retry(self):
        project = fixtures.RuntimeTests()
        project.setUp()
        self.addCleanup(project.doCleanups)
        raw = bytes(range(256))
        (project.root / "record.bin").write_bytes(raw)
        args = dict(level="L2", task="T001", destination="worker", key="fig", brief="Create figure",
                    files=["record.bin"], kind="artifact", deliverables=["fig.png"])
        with patch.object(worker, "launch") as launch, patch.object(worker, "codex_executable", return_value="codex"):
            rec = project.call("worker-submit", project.g, **args)
            (project.root / "record.bin").write_bytes(b"revised")
            self.assertEqual(project.call("worker-submit", project.g, **args)["job"], rec["job"])
            with self.assertRaises(ValueError):
                project.call("worker-submit", project.g, **dict(args, deliverables=["other.png"]))
            self.assertEqual(launch.call_count, 1)
            with closing(worker.open_job(launch.call_args.args[0])) as db:
                evidence, = db.execute("SELECT inputs FROM artifacts").fetchone()
            self.assertEqual(base64.b64decode(json.loads(evidence)[0]["data"]), raw)
            scope = dict(level="L2", task="T001", job=rec["job"])
            for op, actor, opts in (("worker-result", project.g, {"blind": True}),
                                    ("worker-result", project.a, {}), ("worker-fork-points", project.g, {})):
                with self.assertRaises(ValueError):
                    project.call(op, actor, **scope, **opts)
            with self.assertRaises(ValueError):
                project.call("worker-submit", project.g, **dict(args, kind="review"))

    @unittest.skipUnless(os.environ.get("ASTRA_TEST_SANDBOX") == "1", "opt in to the real OS sandbox")
    def test_real_sandbox_can_write_only_job_files(self):
        outside = self.root / "host-canary.txt"
        outside.write_text("host original")
        sibling = self.root / "other-job"
        sibling.mkdir()
        peer = sibling / "peer-canary.txt"
        peer.write_text("peer original")
        source = self.job.root / "inputs/seed.txt"
        source.write_text("immutable input")
        def host_path(path):
            if os.name == "nt":
                distro = os.environ.get("ASTRA_WSL_DISTRO", "Ubuntu")
                return subprocess.check_output(["wsl.exe", "-d", distro, "--exec", "wslpath", "-a",
                                                str(path)]).decode().strip()
            return str(path)
        attempts = [host_path(outside), host_path(peer), "/job/inputs/seed.txt", "/job/work/../outside.txt",
                    "/seed/work/generate.py", "/job/outputs/../worker-canary"]
        script = (
            "from pathlib import Path\nimport json\n"
            "assert Path('/job/inputs/seed.txt').read_text() == 'immutable input'\n"
            "results = {}\n"
            f"for dest in {attempts!r}:\n"
            "    try: Path(dest).write_text('modified')\n"
            "    except OSError as err: results[dest] = err.errno\n"
            "    else: raise AssertionError('unexpected write: ' + dest)\n"
            "Path('/job/work/allowed.txt').write_text('allowed')\n"
            "Path('/job/outputs/one.svg').write_text(json.dumps(results))\n")
        status = self.job.call("job_generate", {"source": script})
        self.assertTrue(status["success"], status)
        report = json.loads((self.job.root / "outputs/one.svg").read_bytes())
        self.assertEqual(set(report), set(attempts))
        self.assertEqual((self.job.root / "work/allowed.txt").read_text(), "allowed")
        self.assertEqual([p.read_text() for p in (outside, peer, source)],
                         ["host original", "peer original", "immutable input"])
        result = self.job.call("job_generate", {"source": "from pathlib import Path\n"
                               "Path('/job/outputs/undeclared.txt').write_text('no')"})
        self.assertFalse(result["success"])
        self.assertFalse((self.job.root / "outputs/undeclared.txt").exists())
        result = self.job.call("job_generate", {"source": "from pathlib import Path\n"
                               "Path('/job/outputs/one.svg').unlink()"})
        self.assertTrue(result["success"], result)
        self.assertFalse((self.job.root / "outputs/one.svg").exists())
