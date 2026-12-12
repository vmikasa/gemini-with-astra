import contextlib
import hashlib
import io
import json
import os
import sqlite3
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch
import zipfile

DEV = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(DEV / "skills/gemini-with-astra/scripts"))
import coord
import setup
import upgrade


class UpgradeTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.base = Path(temp.name).resolve()
        self.root = self.base / "project space"
        self.root.mkdir()
        self.home = self.base / "user"
        self.home.mkdir()
        env = {
            "HOME": str(self.home),
            "USERPROFILE": str(self.home),
            "CODEX_HOME": str(self.home / "codex"),
            "GIT_CONFIG_NOSYSTEM": "1",
            "GIT_CONFIG_GLOBAL": os.devnull,
            "PYTHONDONTWRITEBYTECODE": "1",
            "PYTHONUTF8": "1",
        }
        # Restore only the fixture's keys. Clearing the entire Windows environment
        # can drop unrelated Git config values whose original value is empty.
        for key, value in env.items():
            if key in os.environ:
                self.addCleanup(os.environ.__setitem__, key, os.environ[key])
            else:
                self.addCleanup(os.environ.pop, key, None)
            os.environ[key] = value
        with zipfile.ZipFile(DEV / "tests/fixtures/public-v0.1.1.zip") as z:
            z.extractall(self.base / "old")
        subprocess.run(["git", "init", "-q", str(self.root)], check=True)
        (self.root / "main.py").write_bytes(b"# uncommitted user code\n")

    def baseline(self, mode="private", bridge=False):
        if mode == "private" or bridge:
            (self.root / "AGENTS.md").write_bytes(b"# Existing root rule\r\n")
        if bridge:
            p = self.home / "codex/AGENTS.override.md"
            p.parent.mkdir(parents=True)
            p.write_bytes(b"# Keep existing personal override\n")
        args = [
            sys.executable,
            "-B",
            str(self.base / "old/gemini-with-astra/scripts/setup.py"),
            "init",
            "--root",
            str(self.root),
            "--mode",
            mode,
        ]
        if bridge:
            args.append("--allow-global-bridge")
        proc = subprocess.run(args, capture_output=True)
        self.assertEqual(proc.returncode, 0, proc.stderr)
        task = self.root / ".ai/tasks/T007.md"
        task.parent.mkdir()
        task.write_bytes(b"# existing user task\n")
        sync = self.root / ".ai/sync"
        sync.mkdir()
        self.legacy = sync / "to-astra.md"
        self.legacy.write_bytes(b"old unresolved message\r\nsecond line\r\n")
        self.original = {
            p.relative_to(self.root): p.read_bytes()
            for p in self.root.rglob("*")
            if p.is_file() and not p.is_relative_to(self.root / ".git")
        }
        self.source = json.loads((self.root / setup.MANIFEST).read_bytes())

    def up(self, apply, rollback=False):
        with contextlib.redirect_stdout(io.StringIO()):
            return upgrade.execute(self.root, apply, rollback)

    def contents(self):
        return {
            p.relative_to(self.root): p.read_bytes()
            for p in self.root.rglob("*")
            if p.is_file() and not p.is_relative_to(self.root / ".git")
        }

    def verify_upgraded(self):
        self.assertEqual(json.loads((self.root / setup.MANIFEST).read_bytes())["version"], "0.2.0")
        self.assertEqual(
            (self.root / ".ai/tasks/T007.md").read_bytes(), self.original[Path(".ai/tasks/T007.md")]
        )
        self.assertEqual(self.legacy.read_bytes(), self.original[Path(".ai/sync/to-astra.md")])
        self.assertFalse((self.root / ".ai/sync/inboxes").exists())
        backup = self.root / upgrade.ARCHIVE / "original"
        for path in backup.rglob("*"):
            if path.is_file():
                self.assertEqual(path.read_bytes(), self.original[path.relative_to(backup)])
        unchanged = self.contents()
        self.assertEqual(self.up(True), 0)
        self.assertEqual(self.contents(), unchanged)
        self.assertEqual(coord.run(self.root, self.root, {"op": "context", "level": "L1"})["level"], "L1")

    def baseline_v2(self, mode="private", bridge=False):
        # Build the historical layout without depending on a Git checkout or current release templates.
        def legacy_files(mode, code):
            folder = "docs/" if mode == "private" else ".ai/docs/"
            return setup.wrapped(f"Previous resident rules\nActivation code: `{code}`"), {
                folder + "DUAL-COLLAB.md": b"Previous protocol\r\n",
                folder + "dual-collab-snapshot.py": b"# Original snapshot\n",
                folder + "dual-collab.py": b"# Original runtime\n",
            }

        if mode == "private" or bridge:
            (self.root / "AGENTS.md").write_bytes(b"# Keep my project rules\r\n")
        with patch.object(setup, "runtime_bundle", legacy_files), contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(setup.init(self.root, mode, bridge), 0)
        manifest = self.root / setup.MANIFEST
        old = json.loads(manifest.read_bytes())
        for key in ("release", "skill", "capabilities"):
            del old[key]
        old["ignored"] = [rel for rel in old["ignored"] if not rel.endswith("/PROJECT.md")]
        manifest.write_bytes(coord.packed(old))
        # Existing addresses, pending messages and research records must survive byte-for-byte.
        actor = coord.run(self.root, self.root, {"op": "register", "agent": "ASTRA"})["actor"]
        coord.run(self.root, self.root, {"op": "send", "actor": actor, "key": "existing",
                                        "target": "PROJECT", "body": "retained pending notice"})
        for path in (".ai/tasks/T456.md", ".ai/workspaces/existing.json", ".ai/worker-runs/session/job/result.md",
                     ".ai/upgrades/0.1.1-to-0.2.0/complete", ".ai/sync/to-gemini.md"):
            dest = self.root / path
            dest.parent.mkdir(parents=True, exist_ok=True)
            dest.write_bytes(b"previous record\r\n")
        self.original = self.contents()
        self.source = old

    def verify_restored(self):
        restored = {name: data for name, data in self.contents().items()
                    if not name.is_relative_to(Path(upgrade.ARCHIVE))}
        self.assertEqual(restored, self.original)
        self.assertTrue((self.root / upgrade.ARCHIVE / "original" / setup.MANIFEST).is_file())

    def test_v2_private_existing_state_and_resumable_restore(self):
        self.baseline_v2()
        self.assertEqual(self.up(False), 0)
        self.assertEqual(self.contents(), self.original)
        self.assertEqual(self.up(True), 0)
        new = json.loads((self.root / setup.MANIFEST).read_bytes())
        self.assertEqual(new["release"], setup.RELEASE)
        self.assertEqual(new["code"], self.source["code"])
        self.assertIn("docs/protocols/project.md", new["required"])
        self.assertTrue((self.root / "AGENTS.md").read_bytes().startswith(b"# Keep my project rules\r\n"))
        for path, data in self.original.items():
            if path.parts[0] == ".ai" and path != Path(setup.MANIFEST):
                self.assertEqual((self.root / path).read_bytes(), data)
        current = self.contents()
        self.assertEqual(self.up(True), 0)
        self.assertEqual(self.up(False, rollback=True), 0)
        self.assertEqual(self.contents(), current)
        atomic = setup.atomic

        def interrupt(path, data, before):
            if path.name == "dual-collab.py":
                raise OSError("Interrupted rollback")
            return atomic(path, data, before)

        with patch.object(setup, "atomic", interrupt), self.assertRaises(OSError):
            self.up(True, rollback=True)
        self.assertEqual(self.up(True, rollback=True), 0)
        self.verify_restored()
        self.assertEqual(self.up(True, rollback=True), 0)
        self.verify_restored()
        self.assertEqual(self.up(True), 0)

    def test_v2_local_bridge_retains_global_entries_and_custom_project_rules(self):
        self.baseline_v2("local", bridge=True)
        personal = {p: p.read_bytes() for p in self.home.rglob("*") if p.is_file()}
        self.assertEqual(self.up(True), 0)
        self.assertTrue((self.root / ".ai/docs/protocols/worker.md").is_file())
        self.assertEqual((self.root / "AGENTS.md").read_bytes(), self.original[Path("AGENTS.md")])
        self.assertEqual(self.up(True, rollback=True), 0)
        self.verify_restored()
        self.assertEqual(personal, {p: p.read_bytes() for p in self.home.rglob("*") if p.is_file()})

    def test_v2_local_rollback_guards_new_records_and_generated_drift(self):
        self.baseline_v2("local")
        self.assertEqual(self.up(True), 0)
        file = self.root / ".ai/docs/protocols/mailbox.md"
        before = file.read_bytes()
        file.write_bytes(b"user changes")
        current = self.contents()
        with self.assertRaisesRegex(ValueError, "Source changed"):
            self.up(True, rollback=True)
        self.assertEqual(self.contents(), current)
        file.write_bytes(before)
        coord.run(self.root, self.root, {"op": "register", "agent": "GEMINI"})
        current = self.contents()
        with self.assertRaisesRegex(ValueError, "state changed"):
            self.up(True, rollback=True)
        self.assertEqual(self.contents(), current)

    def test_legacy_rollback_preserves_all_original_bytes(self):
        self.baseline()
        self.assertEqual(self.up(True), 0)
        self.assertEqual(self.up(True, rollback=True), 0)
        self.verify_restored()

    def test_v2_refuses_unmanaged_files_or_live_worker(self):
        self.baseline_v2()
        job = self.root / ".ai/worker-reviews/session/task/job.sqlite"
        job.parent.mkdir(parents=True)
        with contextlib.closing(sqlite3.connect(job)) as db, db:
            db.execute("CREATE TABLE review(state TEXT)")
            db.execute("INSERT INTO review VALUES ('running')")
        with self.assertRaisesRegex(ValueError, "active Worker"):
            self.up(True)
        with contextlib.closing(sqlite3.connect(job)) as db, db:
            db.execute("UPDATE review SET state='completed'")
        (self.root / "docs/worker_control.py").write_bytes(b"# custom user file")
        current = self.contents()
        with self.assertRaisesRegex(ValueError, "Existing destination"):
            self.up(True)
        self.assertEqual(self.contents(), current)

    def test_private_preview_and_preserve(self):
        self.baseline()
        self.assertEqual(self.up(False), 0)
        self.assertEqual(self.contents(), self.original)
        self.assertEqual(self.up(True), 0)
        self.assertTrue((self.root / "AGENTS.md").read_bytes().startswith(b"# Existing root rule\r\n"))
        self.verify_upgraded()

    def test_local_preserves_git_status(self):
        self.baseline("local")
        status = lambda: subprocess.check_output(["git", "-C", str(self.root), "status", "--short"])
        before = status()
        self.assertEqual(self.up(True), 0)
        self.assertEqual(status(), before)
        self.verify_upgraded()

    def test_bridge_upgrade_leaves_both_personal_entries_byte_identical(self):
        self.baseline("local", True)
        original = {p: p.read_bytes() for p in self.home.rglob("*") if p.is_file()}
        self.assertEqual(self.up(True), 0)
        self.verify_upgraded()
        self.assertEqual(original, {p: p.read_bytes() for p in self.home.rglob("*") if p.is_file()})
        self.assertEqual((self.root / "AGENTS.md").read_bytes(), b"# Existing root rule\r\n")

    def test_bridge_drift_blocks_before_first_project_write(self):
        self.baseline("local", True)
        Path(self.source["agy_bridge"]).write_bytes(b"# drifted\n")
        for apply in (False, True):
            with self.assertRaisesRegex(ValueError, "drift"):
                self.up(apply)
            self.assertEqual(self.contents(), self.original)

    def test_existing_drift_rejects_before_backup_or_overwrite(self):
        self.baseline()
        (self.root / "docs/DUAL-COLLAB.md").write_bytes(b"custom protocol")
        before = self.contents()
        with self.assertRaisesRegex(ValueError, "drift"):
            self.up(True)
        self.assertEqual(self.contents(), before)

    def test_resume_interrupted_upgrade(self):
        self.baseline()
        real = setup.atomic

        def interrupt(p, data, expected):
            if p.name == "dual-collab.py":
                raise OSError("intentional interruption")
            real(p, data, expected)

        with patch.object(setup, "atomic", interrupt), self.assertRaises(OSError):
            self.up(True)
        self.assertEqual(json.loads((self.root / setup.MANIFEST).read_bytes())["version"], "0.1.1")
        self.assertEqual(self.up(True), 0)
        self.verify_upgraded()

    def test_legacy_only_classified_stays_pending_then_exact_delivery(self):
        self.baseline()
        self.up(True)

        def call(op, **kw):
            return coord.run(self.root, self.root, dict(op=op, **kw))

        actor = call("register", agent="GEMINI")["actor"]
        receiver = call("register", agent="ASTRA")
        admin = dict(actor=actor, side="astra", explicit=True)
        inv = call("legacy-inventory", **admin)
        kw = dict(admin, expected_sha256=inv["sha256"], first=1, last=1, task="T007", approved=True)
        call("legacy-classify", **kw)
        check = call("legacy-inventory", **admin)
        self.assertEqual(check["pending_ranges"], [[1, 2]])
        self.assertEqual(check["classifications"][0]["task"], "T007")
        self.assertFalse((self.root / ".ai/sync/inboxes").exists())
        # A confirmed legacy task may be read as-is; adopt separately to route membership broadcasts.
        call(
            "adopt-task",
            actor=actor,
            task="T007",
            owner=receiver["session"],
            status="READY",
            expected_sha256=hashlib.sha256((self.root / ".ai/tasks/T007.md").read_bytes()).hexdigest(),
            approved=True,
        )
        result = call("legacy-deliver", recipient=receiver["session"], **kw)
        self.assertEqual(call("legacy-deliver", recipient=receiver["session"], **kw), result)
        self.assertEqual(call("legacy-inventory", **admin)["pending_ranges"], [[2, 2]])
        self.assertEqual(call("legacy-inventory", **admin)["classifications"], [])
