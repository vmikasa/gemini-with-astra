#!/usr/bin/env python3
"""Preview, upgrade or roll back a quiescent project. Preserve original managed files byte-for-byte."""

import argparse
import base64
from contextlib import closing, nullcontext
import json
import os
from pathlib import Path
import re
import sqlite3
import sys

import setup
from coord import JOURNAL, LOCK, file_lock, packed, replace_file, require, sha, under

ARCHIVE = f".ai/upgrades/to-{setup.RELEASE}"
PLAN = ARCHIVE + "/plan.json"


def encode(b):
    return base64.b64encode(b).decode("ascii")


def checked_block(old, before, after):
    for eol in (b"\n", b"\r\n"):
        source = before.strip().encode().replace(b"\n", eol)
        if old.count(source) == 1:
            return old.replace(source, after.strip().encode().replace(b"\n", eol), 1)
    raise ValueError("Managed rule changed; inspect it before upgrading")


def coordination_state(root, managed):
    """Fingerprint existing state without archiving user chats, messages or experimental data."""
    require(not under(root, JOURNAL).exists(), "Recover the interrupted coordination transaction before upgrading")
    inventory = []
    for area in ("sessions", "tasks", "sync", "legacy", "workspaces", "explore", "worker-reviews", "worker-runs"):
        for item in sorted(under(root, ".ai/" + area).rglob("*")):
            rel = item.relative_to(root).as_posix()
            path = under(root, rel)
            if rel in managed or path.is_dir():
                continue
            require(path.is_file(), "Unsupported state entry: " + rel)
            if area == "worker-reviews" and path.suffix == ".sqlite":
                with closing(sqlite3.connect(path.as_uri() + "?mode=ro&immutable=1", uri=True)) as db:
                    state = db.execute("SELECT state FROM review").fetchone()
                require(state and state[0] in ("completed", "failed", "cancelled"),
                        "Wait for the active Worker to finish: " + rel)
            # Worker directories can include large datasets. Detect new files and time/size changes
            # there; these directories are never replaced or deleted by either operation.
            if area in ("worker-runs", "worker-reviews"):
                info = path.stat()
                inventory.append([rel, info.st_size, info.st_mtime_ns])
            else:
                inventory.append([rel, sha(path.read_bytes())])
    return sha(packed(inventory))


def check_external(root, m):
    common = (root / setup.text_git(root, "rev-parse", "--git-common-dir")).resolve()
    allowed_external = {(common / "info/exclude").resolve()}
    if m["entry"] == "bridge":
        home = Path(os.environ.get("CODEX_HOME", str(Path.home() / ".codex"))).expanduser().resolve()
        active = home / (
            "AGENTS.override.md" if setup.read(home / "AGENTS.override.md").strip() else "AGENTS.md"
        )
        agy = (Path.home() / ".gemini/config/rules" / ("dual-collab-" + m["code"].lower() + ".md")).resolve()
        require(str(active) == m["codex_bridge"] and str(agy) == m["agy_bridge"], "Bridge profile/root changed")
        allowed_external.update((active, agy))
    for check in m["checks"]:
        if not check.get("absolute"):
            continue
        path = Path(check["path"])
        require(path in allowed_external and path.is_file(), "Invalid or missing external rule")
        data = setup.read(path)
        if "sha256" in check:
            require(sha(data) == check["sha256"], "External file drift: " + str(path))
        if "contains" in check:
            require(check["contains"].strip() in setup.normalized(data), "External rule drift: " + str(path))


def build(root):
    mp = under(root, setup.MANIFEST)
    require(mp.is_file(), "Missing local manifest; inspect and restore verified project metadata first")
    old_upgrade = under(root, ".ai/upgrades/0.1.1-to-0.2.0")
    require(not (old_upgrade / "plan.json").exists() or (old_upgrade / "complete").is_file(),
            "Finish the interrupted v0.1.1 migration using its original upgrader first")
    original_manifest = mp.read_bytes()
    m = json.loads(original_manifest)
    legacy = m.get("version") == "0.1.1"
    require(legacy or re.fullmatch(r"0\.2\.\d+", m.get("version", "")), "Expected v0.1.1 or v0.2.x data")
    require(m["root"] == str(root), "Run from the matching primary checkout")
    require(m.get("skill", setup.SKILL) in ("gemini-with-gpt", setup.SKILL), "Unrecognized Skill")
    require("release" not in m or re.fullmatch(r"0\.[12]\.\d+", m["release"]), "Unsupported source release")
    mode = m["mode"]
    require(mode in ("local", "private") and m["entry"] in ("root", "bridge"), "Unknown layout")
    if legacy:
        for name in ("sessions", "workspaces", "legacy", "sync/sends", "sync/inboxes", "sync/receipts",
                     "sync/main", "worker-reviews", "worker-runs"):
            path = under(root, ".ai/" + name)
            require(not path.exists() or (path.is_dir() and not any(path.iterdir())),
                    "Existing v0.2 state without matching version: " + name)
    folder = "docs/" if mode == "private" else ".ai/docs/"
    rule, files = setup.runtime_bundle(mode, m["code"])
    check_external(root, m)

    writes = {}
    originals = {}

    def add(name, new, old):
        writes[name] = {"expected": sha(old) if old is not None else None, "new": encode(new)}
        if old is not None:
            originals[name] = encode(old)

    found = set()
    for check in m["checks"]:
        if check.get("absolute"):
            continue
        rel = Path(check["path"]).as_posix()
        f = under(root, rel)
        require(f.is_file(), "Missing managed file: " + rel)
        old = f.read_bytes()
        if "sha256" in check:
            require(sha(old) == check["sha256"], "Generated file drift: " + rel)
        elif "contains" in check:
            require(check["contains"].strip() in setup.normalized(old), "Managed block drift: " + rel)
        if rel in ("AGENTS.md", "AGENTS.override.md") and "contains" in check:
            new = checked_block(old, check["contains"], rule)
            check["contains"] = rule
        elif rel == LOCK:
            require(not legacy and old == b"0", "Invalid runtime lock")
            found.add(rel)
            continue
        elif rel == ".ai/AGENTS.md" and "sha256" in check:
            new = rule.encode()
            check["sha256"] = sha(new)
        elif rel in files and "sha256" in check:
            new = files[rel]
            check["sha256"] = sha(new)
        else:
            continue
        add(rel, new, old)
        found.add(rel)
    entry = ".ai/AGENTS.md" if m["entry"] == "bridge" else "AGENTS.md"
    require(
        {entry, folder + "DUAL-COLLAB.md"}.issubset(found),
        "Manifest lacks the original rule or protocol checks",
    )
    if not legacy:
        require({folder + "dual-collab.py", LOCK}.issubset(found), "Missing managed runtime or lock")
    for rel, data in {**files, LOCK: b"0"}.items():
        if rel in found:
            continue
        require(not under(root, rel).exists(), "Existing destination: " + rel)
        add(rel, data, None)
        m["checks"].append({"path": rel, "sha256": sha(data)})
    m["required"] = list(dict.fromkeys([*m["required"], *files, LOCK]))
    m["ignored"] = list(dict.fromkeys([*m["ignored"], LOCK]))
    target = "versionable" if mode == "private" else "ignored"
    m[target] = list(dict.fromkeys([*m[target], *files]))
    if mode == "local" and folder + "PROJECT.md" not in m["ignored"]:
        m["ignored"].append(folder + "PROJECT.md")
    legacy_sides = ("astra", "gemini") if legacy else ()
    for side in legacy_sides:
        legacy = ".ai/sync/to-" + side + ".md"
        path = under(root, legacy)
        if path.is_file():
            raw = path.read_bytes()
            originals[legacy] = encode(raw)
            prefix = ".ai/legacy/pending/" + side + "/"
            for rel, data in (
                (prefix + sha(raw) + ".md", raw),
                (prefix + "source.json", packed({"sha256": sha(raw)})),
            ):
                require(not under(root, rel).exists(), "Legacy backup destination already exists")
                add(rel, data, None)
    m.update(setup.runtime_metadata())
    add(setup.MANIFEST, (json.dumps(m, ensure_ascii=False, indent=2) + "\n").encode(), original_manifest)
    return {"root": str(root), "writes": writes, "originals": originals,
            "state": coordination_state(root, writes)}


def preflight(root, plan, rollback, resuming):
    """Verify all destinations before doing any writes, including after an interruption."""
    require(plan["root"] == str(root), "Upgrade plan belongs to another checkout")
    writes, originals = plan["writes"], plan["originals"]
    target = json.loads(base64.b64decode(writes[setup.MANIFEST]["new"], validate=True))
    require(target["release"] == setup.RELEASE and target["root"] == str(root), "Upgrade release or root mismatch")
    require(not setup.tracked(root, ".ai"), "Private state must be Git-excluded")
    check_external(root, target)
    for key in ("ignored", "versionable"):
        bad = setup.visibility_conflicts(root, target[key], local=key == "ignored")
        require(not bad, "Git visibility conflict: " + ", ".join(bad))
    require(coordination_state(root, writes) == plan["state"],
            "Coordination state changed. Preserve new records and reconcile them before continuing.")
    for name, step in writes.items():
        path = under(root, name)
        old = sha(base64.b64decode(originals[name], validate=True)) if name in originals else None
        require(step["expected"] == old, "Damaged backup record: " + name)
        new = sha(base64.b64decode(step["new"], validate=True))
        current = sha(path.read_bytes()) if path.exists() else None
        allowed = (old, new) if resuming else (new if rollback else old,)
        require(current in allowed, "Source changed: " + name)
    for name, value in originals.items():
        data = base64.b64decode(value, validate=True)
        if name.startswith(".ai/sync/"):
            require(under(root, name).read_bytes() == data, "Legacy writer still active")
        backup = under(root, ARCHIVE + "/original/" + name)
        if rollback or backup.exists():
            require(backup.is_file() and backup.read_bytes() == data, "Backup drift: " + name)


def apply_steps(root, plan, rollback):
    # Keep the manifest last so the old release is visible until all managed files are ready.
    for name in sorted(plan["writes"], key=lambda n: n == setup.MANIFEST):
        path = under(root, name)
        step = plan["writes"][name]
        new = base64.b64decode(step["new"])
        old = base64.b64decode(plan["originals"][name]) if name in plan["originals"] else None
        source, dest = (new, old) if rollback else (old, new)
        current = path.read_bytes() if path.exists() else None
        if current == dest:
            continue
        require(current == source, "Concurrent edit: " + name)
        if dest is None:
            path.unlink()
        else:
            setup.atomic(path, dest, source or b"")


def execute(root, apply, rollback=False):
    control = under(root, PLAN)
    marker = under(root, ARCHIVE + "/state")
    phase = marker.read_text(encoding="ascii") if marker.is_file() else None
    if control.is_file():
        plan = json.loads(control.read_bytes())
        require(plan["root"] == str(root), "Upgrade plan belongs to another checkout")
        if rollback and phase == "restored":
            print("Original managed files already restored.")
            return 0
        if not rollback and phase == "complete":
            print("Already upgraded; existing user edits preserved.")
            return setup.status(root)
        require(phase != "restoring" or rollback, "Resume the interrupted rollback with --rollback --apply")
        require(not rollback or phase in ("complete", "restoring"), "Finish the interrupted upgrade first")
    else:
        require(not rollback, "No upgrade backup for this release")
        require(not control.parent.exists(), "Unexpected backup directory; inspect it first")
        mp = under(root, setup.MANIFEST)
        if mp.is_file() and json.loads(mp.read_bytes()).get("release") == setup.RELEASE:
            return setup.status(root)
        plan = build(root)
    print("Backup:", under(root, ARCHIVE + "/original"))
    action = "RESTORE" if rollback else "UPDATE"
    for name in plan["writes"]:
        print(action if not rollback or name in plan["originals"] else "REMOVE GENERATED", name)
    for name in plan["originals"]:
        if name.startswith(".ai/sync/"):
            print("RETAIN LEGACY", name)
    lock = under(root, LOCK)
    # v0.1.1 has no runtime lock. Its upgrade creates the lock and its rollback removes it.
    guard = file_lock(lock, True) if apply and LOCK not in plan["writes"] else nullcontext()
    with guard:
        preflight(root, plan, rollback, control.exists() and phase in (None, "applying", "restoring"))
        if not apply:
            print("PREVIEW ONLY. Quiesce old writers and obtain approval before --apply.")
            return 0
        if not control.exists():
            replace_file(control, packed(plan))
        if not rollback:
            for name, encoded in plan["originals"].items():
                backup = under(root, ARCHIVE + "/original/" + name)
                if not backup.exists():
                    replace_file(backup, base64.b64decode(encoded))
        replace_file(marker, b"restoring" if rollback else b"applying")
        apply_steps(root, plan, rollback)
        if rollback:
            replace_file(marker, b"restored")
            print("Restored original managed files. Backup retained.")
            return 0
    result = setup.status(root)
    if not result:
        replace_file(marker, b"complete")
    return result


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--root", default=".")
    ap.add_argument("--apply", action="store_true")
    ap.add_argument("--rollback", action="store_true", help="Preview restoration, or restore with --apply")
    a = ap.parse_args()
    try:
        root = setup.root_at(a.root)
        if a.apply:
            with setup.setup_lock(root):
                sys.exit(execute(root, True, a.rollback))
        sys.exit(execute(root, False, a.rollback))
    except (ValueError, KeyError, OSError, RuntimeError, sqlite3.Error) as e:
        print("ERROR:", e, file=sys.stderr)
        sys.exit(2)
