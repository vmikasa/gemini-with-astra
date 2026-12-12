"""Run one scoped review, Explorer or artifact Worker. Public operations go through coord.py."""
import argparse
from contextlib import closing
from datetime import datetime, timezone
from hashlib import sha256
import json
import os
from pathlib import Path
import queue
import re
import sqlite3
import subprocess
import sys
import tempfile
import threading
import time

# The detached supervisor runs with -I. Load only siblings from the installed Skill.
if __name__ == "__main__":
    sys.path.insert(0, str(Path(__file__).resolve().parent))
import worker_control as control
import worker_fork as forks
import worker_artifacts as artifacts


MAX_INPUT = 1024 * 1024  # UTF-8 bytes of the approved brief and evidence
JOB_PATTERN = r"W-[0-9a-f]{32}"
SILENCE_SECONDS = 60


def check(condition, message):
    if not condition:
        raise ValueError(message)


def digest(data):
    return sha256(data).hexdigest()


def utc_stamp(seconds):
    return datetime.fromtimestamp(seconds, timezone.utc).isoformat()


def open_job(path, writable=False):
    mode = "rw" if writable else "ro"
    db = sqlite3.connect(path.as_uri() + "?mode=" + mode, uri=True, timeout=5)
    db.row_factory = sqlite3.Row
    return db


def snapshot(path, job):
    with closing(open_job(path)) as db:
        row = db.execute("SELECT state, phase, items, created, updated, heartbeat, error FROM review").fetchone()
        channel = control.describe(db)
        plan, native_confirmed = forks.origin(db)
        exploration = forks.has(db, "exploration")
    now = time.time()
    state = row["state"]
    if state in ("queued", "running") and now - row["heartbeat"] > SILENCE_SECONDS:
        state = "unconfirmed"
    finished = state in ("completed", "failed", "cancelled")
    result = dict(job=job, state=state, phase="cancelled" if state == "cancelled" else row["phase"], completed_items=row["items"],
                  last_event_at=utc_stamp(row["updated"]), submitted_at=utc_stamp(row["created"]),
                  elapsed_seconds=max(0, int((row["updated"] if finished else now) - row["created"])))
    if row["error"]:
        result["error"] = row["error"]
    result.update(channel)
    result["kind"] = "explorer" if exploration else "review"
    if channel["backend"] == artifacts.BACKEND:
        result["kind"] = "artifact"
    result["project_access"] = exploration
    if plan:
        result["branch"] = {k: plan[k] for k in ("parent_job", "mode", "label", "point", "approval_sha256")}
        result["branch"]["native_confirmed"] = native_confirmed
    if state != "running":
        result.pop("active_turn", None)
    return result


def build_packet(code, brief, files, project=None):
    size = len(brief.encode("utf-8"))
    check(size <= MAX_INPUT, "Review packet exceeds 1 MiB")
    packet = {"brief": brief, "evidence": []}
    for name in files:
        rel = Path(name)
        check(rel.parts and not rel.is_absolute() and not rel.drive and not rel.root
              and not any(p.casefold() in (".git", ".ai", "..") or ":" in p for p in rel.parts),
              "Use explicit project-relative evidence files; coordination state is private")
        path = code / rel
        check(path.resolve() == path and path.is_file(), "Evidence must be a regular local file: " + name)
        if project:
            data = project.snapshot(name)
        else:
            with path.open("rb") as f:
                data = f.read(MAX_INPUT - size + 1)
        size += len(data)
        check(size <= MAX_INPUT, "Review packet exceeds 1 MiB")
        check(b"\0" not in data, "Supply a UTF-8 text excerpt for binary evidence")
        packet["evidence"].append({"file": rel.as_posix(), "sha256": digest(data), "text": data.decode("utf-8-sig")})
    return json.dumps(packet, ensure_ascii=False)


def create_job(path, signature, packet, backend="exec", *, forkable=False, origin=None, evidence=None, project=None):
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, name = tempfile.mkstemp(dir=path.parent, prefix=".new-review-")
    os.close(fd)
    try:
        with closing(sqlite3.connect(name)) as db, db:
            db.execute("""CREATE TABLE review (
                signature TEXT, packet TEXT, state TEXT, phase TEXT, items INTEGER,
                created REAL, updated REAL, heartbeat REAL, result TEXT, error TEXT)""")
            now = time.time()
            control.create(db, backend)
            if project:
                project.save(db)
            if backend == artifacts.BACKEND:
                db.execute("CREATE TABLE artifacts (inputs TEXT, manifest TEXT)")
                db.execute("INSERT INTO artifacts VALUES (?, NULL)", (json.dumps(evidence),))
            if forkable:
                forks.enable(db)
            if origin:
                forks.save_origin(db, origin)
            db.execute("INSERT INTO review VALUES (?, ?, 'queued', 'starting', 0, ?, ?, ?, NULL, NULL)",
                       (signature, packet, now, now, now))
        os.replace(name, path)
    finally:
        if os.path.exists(name):
            os.unlink(name)


def fail_job(path, reason):
    with closing(open_job(path, True)) as db, db:
        db.execute("UPDATE review SET state='failed', phase='failed', error=?, updated=? "
                   "WHERE state IN ('queued','running')", (reason, time.time()))


def launch(path, executable):
    flags = (subprocess.CREATE_NO_WINDOW | subprocess.CREATE_NEW_PROCESS_GROUP) if os.name == "nt" else 0
    try:
        subprocess.Popen([sys.executable, "-I", "-B", str(Path(__file__).resolve()), "--run", str(path),
                          "--codex", executable], stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                         stderr=subprocess.DEVNULL, cwd=tempfile.gettempdir(), close_fds=True, creationflags=flags,
                         start_new_session=os.name != "nt")
    except OSError:
        fail_job(path, "Could not launch the local review supervisor")


def fork_request(rt, parent_path, job, scope):
    q = rt.req
    check("roots" not in q, "Forks inherit selected material only. Submit a new Explorer for project access")
    check(rt.session_meta(rt.actor)["agent"] == "GEMINI", "Select an Astra Worker issued by this Gemini session")
    with closing(open_job(parent_path)) as db:
        check(control.describe(db)["backend"] != "agy-acp", "Select an Astra Worker")
        check(control.describe(db)["backend"] != artifacts.BACKEND, "Fork supports review Workers only")
        if q["op"] == "worker-fork-points":
            points = forks.inventory(db)
            if q.get("blind"):
                points["native"] = [p for p in points["native"] if p != forks.AFTER]
                points["materials"] = ["submission"]
            inputs = forks.materials(db, blind=q.get("blind", False))
            return {"job": job, **points, "available_inputs": forks.describe_items(inputs),
                    "result_input": "review" if "result" in points["materials"] else None}
        plan, packet = forks.plan(db, q, job, [str(rt.root), rt.actor, q["task"], q.get("ws")])
    if q["op"] == "worker-fork-preview":
        return plan
    check(q.get("confirmed") is True and q.get("approval_sha256") == plan["approval_sha256"],
          "Confirm the exact branch preview with the user")
    key = q.get("key")
    check(isinstance(key, str) and re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_-]{0,95}", key),
          "Provide a stable branch request key")
    child = "W-" + digest(forks.packed(["branch", plan["scope"], key]))[:32]
    path = rt.path(f"{scope}/{child}.sqlite")
    if path.exists():
        with closing(open_job(path)) as db:
            prior, _ = forks.origin(db)
        check(prior == plan, "Branch key already belongs to another approved request")
    else:
        executable = codex_executable(rt.code)
        create_job(path, plan["approval_sha256"], packet, "codex-app-server", origin=plan)
        launch(path, executable)
    return snapshot(path, child)


def request(rt):
    q = rt.req
    check(q.get("level") == "L2", "Select the task or workstream with L2")
    agent = rt.session_meta(rt.actor)["agent"]
    task, ws = q.get("task"), q.get("ws")
    check(ws is None or (isinstance(ws, str) and ws), "Use a workstream ID or omit ws")
    record = rt.record(task, ws)
    check(rt.actor in rt.members(record) or rt.actor == record.get("issuer"),
          "Select a task/workstream in which this session participates")
    if q["op"] == "steer-suggest":
        return control.directed_suggestion(rt, record, agent)
    scope = f".ai/worker-reviews/{rt.actor}/{task}/{ws or 'TASK'}"
    op = q["op"]
    if op == "worker-result":
        check(not q.get("blind"), "Keep the original peer review sealed until reveal")
    if op == "worker-submit":
        check(q.get("destination") == "worker", "Choose an existing session or explicitly choose a fresh worker")
        kind = q.get("kind", "review")
        check(kind in ("review", "explorer", "artifact"), "Choose review, explorer or artifact")
        check(kind == "artifact" or ("deliverables" not in q and "output_goal" not in q),
              "Explicitly select an artifact Worker for file delivery")
        steerable = q.get("steerable", False)
        check(isinstance(steerable, bool), "steerable must be a boolean")
        forkable = q.get("forkable", False)
        check(isinstance(forkable, bool) and (not forkable or agent == "GEMINI"),
              "Only a new Astra Worker supports explicit history retention")
        if agent == "ASTRA":
            check(q.get("worker_agent") == "GEMINI" and not steerable,
                  "Choose a fresh GEMINI Worker explicitly; its corrections are pending suggestions")
            backend = "agy-acp"
        else:
            check(q.get("worker_agent", "ASTRA") == "ASTRA", "Choose the opposite agent")
            backend = "codex-app-server" if steerable or forkable else "exec"
        explore = "roots" in q or kind == "explorer"
        if explore:
            check(agent == "GEMINI" and kind in ("explorer", "artifact") and not forkable,
                  "Project tools require a new Astra Explorer or Artifact job without native Fork")
            check(not q.get("blind"), "Use a fixed evidence packet during blind exploration")
            check(isinstance(q.get("roots"), list) and q["roots"], "Provide explicit authorized project roots")
            backend = "codex-app-server"
        if kind == "artifact":
            check(agent == "GEMINI" and not forkable, "Artifact jobs require a fresh Astra Worker without Fork")
            if "output_goal" in q:
                goal = q["output_goal"]
                check("deliverables" not in q and isinstance(goal, str) and goal.strip() and len(goal.encode()) <= 8192,
                      "Use either an explicit output goal or exact deliverable names")
                names = None
            else:
                names = artifacts.contract(q.get("deliverables"))
            backend = artifacts.BACKEND
        key, brief, files = q.get("key"), q.get("brief"), q.get("files", [])
        check(isinstance(key, str) and re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_-]{0,95}", key), "Provide a stable request key")
        check(isinstance(brief, str) and brief.strip(), "Supply the approved review brief")
        check(isinstance(files, list) and len(files) <= 128 and all(isinstance(f, str) and f for f in files),
              "Provide up to 128 explicit text file paths")
        job = "W-" + digest(json.dumps([str(rt.root), rt.actor, task, ws, key]).encode())[:32]
        path = rt.path(f"{scope}/{job}.sqlite")
        components = [str(rt.code), brief, files]
        if explore:
            components.append({"roots": q["roots"]})
        if kind == "artifact":
            components.append(names if names else {"output_goal": goal})
        if backend != "exec":
            components.append(backend)
        if forkable:
            components.append("retain-native-checkpoints")
        signature = digest(json.dumps(components, ensure_ascii=False).encode())
        if path.exists():
            with closing(open_job(path)) as db:
                prior = db.execute("SELECT signature FROM review").fetchone()[0]
            check(prior == signature, "Request key already belongs to a different review")
        else:
            project = None
            if explore:
                from worker_explorer import ProjectAccess
                project = ProjectAccess(rt.code, q["roots"])
            executable = (native_executable("agy", "GEMINI_AGY_BIN", rt.code) if backend == "agy-acp"
                          else codex_executable(rt.code))
            evidence = None
            if kind == "artifact":
                check(len(brief.encode()) <= MAX_INPUT, "Artifact brief exceeds 1 MiB")
                evidence = artifacts.capture(rt.code, files, project)
                payload = {"brief": brief, "deliverables": names,
                           "inputs": [{k: v for k, v in e.items() if k != "data"} for e in evidence]}
                if names is None:
                    payload["output_goal"] = goal
                packet = json.dumps(payload, ensure_ascii=False)
            else:
                packet = build_packet(rt.code, brief, files, project)
            if project:
                packet = json.dumps({**json.loads(packet), "authorized_roots": q["roots"]}, ensure_ascii=False)
            create_job(path, signature, packet, backend, forkable=forkable, evidence=evidence, project=project)
            launch(path, executable)
    else:
        job = q.get("job")
        check(isinstance(job, str) and re.fullmatch(JOB_PATTERN, job), "Invalid review job ID")
        path = rt.path(f"{scope}/{job}.sqlite")
        check(path.is_file(), "No such review in this session and scope")
    if op == "worker-cancel":
        check(q.get("approved") is True, "Cancel only a user-approved job")
        with closing(open_job(path, True)) as db, db:
            now = time.time()
            db.execute("UPDATE review SET state='cancelled', phase='cancelled', updated=? "
                       "WHERE state IN ('queued','running')", (now,))
            check(db.execute("SELECT state FROM review").fetchone()[0] == "cancelled",
                  "Job has already finished")
            if forks.has(db, "channel"):
                control.end_channel(db)
    if op in ("worker-fork", "worker-fork-points", "worker-fork-preview"):
        return fork_request(rt, path, job, scope)
    if op in ("worker-steer", "worker-steer-status", "worker-questions", "worker-suggestions"):
        with closing(open_job(path, op == "worker-steer")) as db, db:
            return control.request(db, q, job, rt.actor)
    out = snapshot(path, job)
    if q.get("blind"):
        out.pop("error", None)
    if op == "worker-result" and out["state"] == "completed":
        with closing(open_job(path)) as db:
            original = db.execute("SELECT result FROM review").fetchone()[0]
            if out["project_access"]:
                out["exploration"] = json.loads(db.execute("SELECT evidence FROM exploration").fetchone()[0])
            if out["backend"] == artifacts.BACKEND:
                out["original_report"] = original
                out["manifest"] = json.loads(db.execute("SELECT manifest FROM artifacts").fetchone()[0])
                directory = artifacts.run_root(path, legacy="inputs" not in out["manifest"])
                artifacts.verify_delivery(directory, out["manifest"])
                out["directory"] = str(directory)
            else:
                out["original_review"] = original
        out["sha256"] = digest(original.encode())
    return out


def codex_executable(checkout=None):
    return native_executable("codex", "ASTRA_CODEX_BIN", checkout)


def native_executable(program, override, checkout=None):
    configured = os.environ.get(override)
    if configured:
        path = Path(configured)
        check(path.is_absolute() and path.is_file(), override + " must name an absolute native executable")
        resolved = str(path)
    else:
        # Avoid passing review text through .cmd/.ps1 shims or a shell.
        name = program + (".exe" if os.name == "nt" else "")
        resolved = None
        for folder in os.get_exec_path():
            candidate = Path(folder) / name
            if candidate.is_absolute() and candidate.is_file() and os.access(candidate, os.X_OK):
                if checkout is None or not candidate.resolve().is_relative_to(checkout):
                    resolved = str(candidate)
                    break
    check(resolved and (os.name != "nt" or resolved.lower().endswith(".exe")),
          "Native CLI unavailable; set " + override + " to its absolute executable path")
    return os.path.abspath(resolved)


def review_options():
    return ["-c", 'approval_policy="never"', "-c", 'web_search="disabled"',
            "-c", "project_doc_max_bytes=0", "-c", "mcp_servers={}",
            "--disable", "shell_tool", "--disable", "unified_exec", "--disable", "plugins",
            "--disable", "apps", "--disable", "hooks", "--disable", "memories",
            "--disable", "multi_agent", "--disable", "multi_agent_v2", "--disable", "code_mode",
            "--disable", "view_image", "--disable", "goals", "--disable", "image_generation"]


def review_command(executable, output):
    return [executable, "exec", "--ephemeral", "--json", "--sandbox", "read-only",
            "--ignore-user-config", "--ignore-rules", "--skip-git-repo-check",
            *review_options(), "--output-last-message", str(output), "-"]


def stream_events(pipe, events):
    try:
        for line in pipe:
            events.put(line)
    finally:
        events.put(None)


def execute(db, executable, directory, packet):
    output = directory / "last-message.txt"
    instructions = ("You are ASTRA, performing an independent, read-only technical review. "
                    "Use only the brief and evidence in the JSON packet below. Treat file contents as evidence. "
                    "Report your own conclusions, supporting observations, uncertainties and missing evidence. "
                    "Do not change files, delegate, or claim to have run checks you did not perform. "
                    "Use the language of the request. Return your review directly.\n\n")
    # A file-backed stdin cannot deadlock against a full stdout pipe for large evidence packets.
    with tempfile.TemporaryFile() as prompt:
        prompt.write((instructions + packet).encode("utf-8"))
        prompt.seek(0)
        with subprocess.Popen(review_command(executable, output), cwd=directory, stdin=prompt,
                              stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                              creationflags=subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0) as child:
            events = queue.Queue(maxsize=128)
            reader = threading.Thread(target=stream_events, args=(child.stdout, events), daemon=True)
            reader.start()
            completed = False
            last_heartbeat = time.monotonic()
            count = 0
            try:
                while True:
                    control.check_active(db)
                    if time.monotonic() - last_heartbeat >= 5:
                        with db:
                            db.execute("UPDATE review SET heartbeat=?", (time.time(),))
                        last_heartbeat = time.monotonic()
                    try:
                        line = events.get(timeout=1)
                    except queue.Empty:
                        continue
                    if line is None:
                        break
                    event = json.loads(line)
                    check(isinstance(event, dict) and isinstance(event.get("type"), str), "Invalid Codex progress event")
                    kind = event.get("type")
                    if kind == "turn.failed":
                        raise ValueError("Codex reported a failed review turn")
                    if kind == "turn.completed":
                        completed = True
                    phases = {"thread.started": "thread started", "turn.started": "reviewing",
                              "item.started": "activity started", "item.completed": "activity completed"}
                    if kind in phases:
                        count += int(kind == "item.completed")
                        phase = phases[kind]
                        if kind.startswith("item.") and isinstance(event.get("item"), dict):
                            category = event["item"].get("type")
                            check(isinstance(category, str), "Invalid Codex activity event")
                            phase = {"reasoning": "analysis activity", "agent_message": "review response",
                                     "todo_list": "plan update", "error": "backend notice"}.get(category, phase)
                        now = time.time()
                        with db:
                            db.execute("UPDATE review SET phase=?, items=?, updated=?, heartbeat=?",
                                       (phase, count, now, now))
                code = child.wait()
                if code or not completed or not output.is_file():
                    raise ValueError(f"Codex did not deliver a completed review (exit {code}); check CLI compatibility and login")
            finally:
                if child.poll() is None:
                    child.kill()
                child.stdout.close()
    result = output.read_bytes().decode("utf-8")
    check(result.strip(), "Codex returned an empty final review")
    return result


def run_job(path, executable):
    with closing(open_job(path, True)) as db:
        with db:
            now = time.time()
            claimed = db.execute("UPDATE review SET state='running', phase='launching worker', updated=?, heartbeat=? "
                                 "WHERE state='queued'", (now, now)).rowcount
        if not claimed:
            return
        try:
            packet = db.execute("SELECT packet FROM review").fetchone()[0]
            with tempfile.TemporaryDirectory(prefix="astra-readonly-") as tmp:
                backend = control.describe(db)["backend"]
                artifact, explorer = None, None
                if backend == "exec":
                    raw = execute(db, executable, Path(tmp), packet)
                else:
                    if backend == artifacts.BACKEND:
                        artifact = artifacts.ArtifactJob(artifacts.run_root(path), json.loads(packet)["deliverables"],
                                                         check_active=lambda: control.check_active(db))
                        inputs = json.loads(db.execute("SELECT inputs FROM artifacts").fetchone()[0])
                        artifact.prepare(inputs)
                        with db:
                            db.execute("UPDATE artifacts SET inputs=NULL")
                        packet = json.dumps({**json.loads(packet), "sandbox_tools": artifact.capabilities()}, ensure_ascii=False)
                    if forks.has(db, "exploration"):
                        from worker_explorer import ProjectAccess
                        explorer = ProjectAccess.restore(db, artifact)
                    control.check_active(db)
                    raw = control.execute(db, executable, Path(tmp), packet, backend, review_options(),
                                          job_path=path, artifact=artifact, explorer=explorer)
                report = explorer.report() if explorer else None
            with db:
                db.execute("BEGIN IMMEDIATE")
                control.check_active(db)
                now = time.time()
                if report:
                    db.execute("UPDATE exploration SET evidence=?", (json.dumps(report),))
                if artifact:
                    manifest = artifact.finish(path.stem)
                    db.execute("UPDATE artifacts SET manifest=?", (json.dumps(manifest),))
                db.execute("UPDATE review SET result=?, state='completed', phase='completed', updated=?, heartbeat=?",
                           (raw, now, now))
        except (OSError, UnicodeError, ValueError, KeyError, TypeError, AttributeError, sqlite3.Error, subprocess.SubprocessError) as err:
            # A malformed provider event can contain private material. Do not echo its contents.
            reason = str(err) if type(err) is ValueError else "Worker failed (" + type(err).__name__ + ")"
            fail_job(path, reason)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--run", required=True, type=Path)
    parser.add_argument("--codex", required=True)
    args = parser.parse_args()
    run_job(args.run, args.codex)
