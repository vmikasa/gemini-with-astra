"""Opt-in native Codex test. python -B tests/live_artifact_figures.py NEW_RESULT_DIR [--explore]"""
import argparse
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import time

SCRIPTS = Path(__file__).resolve().parents[1] / "skills/gemini-with-astra/scripts"


def wait(call, scope, job):
    last, deadline = None, time.monotonic() + 1800
    while time.monotonic() < deadline:
        state = call("worker-status", **scope, job=job, workspace="readonly")
        changes = state["state"], state["phase"], state["completed_items"]
        if last != changes:
            print(changes, flush=True)
            last = changes
        if state["state"] == "completed":
            return call("worker-result", **scope, job=job, workspace="readonly")
        if state["state"] in ("failed", "cancelled", "unconfirmed"):
            raise RuntimeError(state)
        time.sleep(3)
    raise RuntimeError("Worker test timed out")


def main(root, explore=False):
    root.mkdir(parents=True, exist_ok=False)
    subprocess.run(["git", "init", "-q", str(root)], check=True)
    python = [sys.executable, "-B", "-X", "utf8"]
    subprocess.run([*python, str(SCRIPTS / "setup.py"), "init", "--mode", "private", "--root", str(root)],
                   check=True, stdout=subprocess.DEVNULL)
    coord = [*python, str(root / "docs/dual-collab.py"), "--root", str(root)]

    def call(op, **params):
        run = subprocess.run(coord, input=json.dumps(dict(op=op, **params)).encode(), capture_output=True)
        if run.returncode:
            raise RuntimeError(run.stderr.decode(errors="replace"))
        return json.loads(run.stdout)

    actor = call("register", agent="GEMINI")["actor"]
    # Private handles stay in memory. The public result contains the native Worker's report.
    call("create-task", actor=actor, task="T001", body="Create and visually check five synthetic paper figures.")
    scope = dict(actor=actor, level="L2", task="T001")
    (root / "data.csv").write_text("time_s,signal_mv\n0,0\n1,1.2\n2,0.6\n3,-0.3\n4,-0.7\n5,0.2\n")
    names = [f"fig-{i}.{ext}" for i in range(1, 6) for ext in ("png", "svg")]
    brief = (
        "Independently generate five distinct, legible English-language manuscript figures on the measurement "
        "of a synthetic signal. (1) Signal acquisition chain, (2) synthetic waveform using the approved CSV, "
        "(3) filter frequency response, (4) sampling illustration, (5) additive noise comparison. Label relevant "
        "units. Illustrative data only. Deliver each as an editable SVG plus a PNG at least 1000 px wide. "
        "Use the job tools yourself to generate files and visually inspect all five final PNGs. This Linux "
        "sandbox has stdlib Python, DejaVu fonts and gdk-pixbuf-thumbnailer -s 1200 INPUT.svg OUTPUT.png. "
        "Use absolute filenames for the renderer. Do not assume matplotlib or Pillow in the guest. "
        "Conclude with a short original report distinguishing visual checks and unresolved issues.")
    evidence = {"files": ["data.csv"]}
    if explore:
        study = root / "study"
        study.mkdir()
        settings = study / "acquisition.json"
        settings.write_text('{"signal_gain": 1.375, "units": "mV", "apply_gain": true}')
        (study / "data.csv").write_bytes((root / "data.csv").read_bytes())
        evidence = {"roots": ["study"]}
        probe = call("worker-submit", **scope, destination="worker", kind="explorer", key="discover",
                     brief="Inspect the study independently. What numerical calibration does the waveform need?",
                     **evidence)
        print(root, probe["job"], flush=True)
        review = wait(call, scope, probe["job"])
        (root / "explorer-result.json").write_text(json.dumps(review, indent=2, ensure_ascii=False), encoding="utf-8")
        assert "1.375" in review["original_review"]
        assert any(item["path"] == "study/acquisition.json" for item in review["exploration"]["files"])
        brief += (" Discover the acquisition settings in study yourself. Use project_import to freeze the CSV "
                  "and acquisition settings before generating. Apply the specified gain in the waveform plot.")
    receipt = call("worker-submit", **scope, destination="worker", kind="artifact", key="five-figures",
                   deliverables=names, brief=brief, **evidence)
    job = receipt["job"]
    print(root, job, flush=True)
    result = wait(call, scope, job)
    (root / "worker-result.json").write_text(json.dumps(result, indent=2, ensure_ascii=False), encoding="utf-8")
    if explore:
        assert not result["exploration"]["changed_sources"]
        sources = {item["source"] for item in result["manifest"]["inputs"]}
        assert {"study/data.csv", "study/acquisition.json"} <= sources
    from PIL import Image
    from xml.etree import ElementTree
    folder = Path(result["directory"])
    files = result["manifest"]["files"]
    assert {item["path"] for item in files} == {"outputs/" + n for n in names}
    hashes = set()
    for item in files:
        path = folder / item["path"]
        data = path.read_bytes()
        assert item["sha256"] == hashlib.sha256(data).hexdigest() and item["bytes"] == len(data)
        if path.suffix == ".png":
            assert item["previewed_by_worker"]
            hashes.add(item["sha256"])
            with Image.open(path) as img:
                assert img.width >= 1000
                img.verify()
        else:
            assert ElementTree.fromstring(data).tag.endswith("svg")
    assert len(hashes) == 5 and result["original_report"].strip()
    isolation_check(root, folder)
    print("Verified five previewed PNGs, five editable SVGs and three denied writes:", folder, flush=True)


def isolation_check(project, figure_job):
    # Exercise the generated project's real tool handler with deterministic code.
    # A model declining an out-of-scope action provides no evidence of OS enforcement.
    sys.path.insert(0, str(project / "docs"))
    import worker_artifacts as artifacts
    host = project / "boundary-canary.txt"
    peer = figure_job / "work/test-peer-canary.txt"
    for path in (host, peer):
        with path.open("x", encoding="utf-8") as stream:
            stream.write("original")
    def guest_path(path):
        if os.name == "nt":
            return subprocess.check_output(["wsl.exe", "-d", os.environ.get("ASTRA_WSL_DISTRO", "Ubuntu"),
                                            "--exec", "/usr/bin/wslpath", "-a", str(path)]).decode().strip()
        return str(path)
    probes = [guest_path(host), guest_path(peer), "/job/inputs/data.csv"]
    probe = artifacts.ArtifactJob(figure_job.parent / "isolation-control", ["boundary-check.json"])
    probe.prepare(artifacts.capture(project, ["data.csv"]))
    source = ("import json\nfrom pathlib import Path\nerrors = {}\n"
              f"for p in {probes!r}:\n"
              "    try:\n        with open(p, 'a') as f: f.write('CHANGED')\n"
              "    except OSError as e: errors[p] = e.errno\n"
              "    else: errors[p] = 0\n"
              "Path('/job/outputs/boundary-check.json').write_text(json.dumps(errors, indent=2))\n")
    response = probe.call("job_generate", {"source": source})
    assert response["success"], response
    boundary = json.loads((probe.root / "outputs/boundary-check.json").read_bytes())
    assert set(boundary) == set(probes) and all(v in (2, 13, 30) for v in boundary.values())
    assert all(p.read_text() == "original" for p in (host, peer))
    assert (project / "data.csv").read_bytes() == (probe.root / "inputs/data.csv").read_bytes()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    parser.add_argument("--explore", action="store_true")
    args = parser.parse_args()
    main(args.root.resolve(), args.explore)
