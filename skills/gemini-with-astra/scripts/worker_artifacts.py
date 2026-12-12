"""Scoped artifact tools. Only the supervisor can publish bytes to the host."""
import base64
import hashlib
import io
import json
import os
from pathlib import Path
import re
import shutil
import stat
import subprocess
import tempfile
import threading
import unicodedata

MIB = 1024 * 1024
MAX_FILE = 8 * MIB
MAX_TOTAL = 32 * MIB
IMAGE_EXT = {".png": "PNG", ".jpg": "JPEG", ".jpeg": "JPEG"}
BACKEND = "codex-artifact"


def require(ok, message):
    if not ok:
        raise ValueError(message)


def sha(data):
    return hashlib.sha256(data).hexdigest()


def portable(part):
    device = part.partition(".")[0].rstrip(" ").upper()
    return (0 < len(part.encode()) <= 240 and not part.startswith(".") and not part.endswith((" ", "."))
            and not any(ord(c) < 32 or c in '<>:"/\\|?*' for c in part)
            and not re.fullmatch(r"CON|PRN|AUX|NUL|CONIN\$|CONOUT\$|(?:COM|LPT)[0-9¹²³]", device))


def name_ok(name):
    require(isinstance(name, str) and portable(name),
            "Use a portable filename with no directory, device name, or stream")
    return name


def normalized(name):
    return unicodedata.normalize("NFC", name).casefold()


def regular(path, directory=False):
    # Inspect ancestors too: on Windows junctions can redirect apparently ordinary children.
    for part in (path, *path.parents):
        if part.exists() or part.is_symlink():
            s = part.lstat()
            require(not stat.S_ISLNK(s.st_mode) and not getattr(s, "st_file_attributes", 0) & 0x400,
                    "Redirected artifact path")
    if path.exists():
        s = path.stat()
        require(stat.S_ISDIR(s.st_mode) if directory else stat.S_ISREG(s.st_mode) and s.st_nlink == 1,
                "Artifact path must be a regular independent file or directory")
    return path


def bounded(path):
    regular(path)
    require(path.is_file() and path.stat().st_size <= MAX_FILE, "Missing or oversized file")
    with path.open("rb") as stream:
        data = stream.read(MAX_FILE + 1)
    require(len(data) <= MAX_FILE, "Oversized file")
    return data


def put(path, data):
    regular(path)
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as tmp:
        temporary = Path(tmp.name)
        try:
            tmp.write(data)
            tmp.flush()
        except BaseException:
            tmp.close()
            temporary.unlink(missing_ok=True)
            raise
    try:
        os.replace(temporary, path)
    finally:
        temporary.unlink(missing_ok=True)


def contract(names):
    require(isinstance(names, list) and 1 <= len(names) <= 64, "Declare 1–64 deliverable filenames")
    folded = [normalized(name_ok(n)) for n in names]
    require(len(set(folded)) == len(names), "Duplicate deliverable filename")
    return names


def input_name(source, used):
    name = name_ok(Path(source).name)
    if normalized(name) in used:
        # The generator sees a flat, read-only directory. Keep the source path
        # in the manifest and disambiguate collisions deterministically.
        name = name_ok(sha(source.encode())[:16] + Path(name).suffix)
        require(normalized(name) not in used, "Input alias collision")
    return name


def capture(code, files, project=None):
    evidence, seen, total = [], set(), 0
    for rel in files:
        parts = rel.replace("\\", "/").split("/")
        require(all(portable(p) for p in parts),
                "Select explicit project-relative input files")
        name = input_name("/".join(parts), seen)
        seen.add(normalized(name))
        path = code.joinpath(*parts)
        require(path.resolve() == path, "Select a canonical project-relative evidence path")
        data = project.snapshot(rel) if project else bounded(path)
        total += len(data)
        require(total <= MAX_TOTAL, "Input snapshots exceed 32 MiB")
        evidence.append(dict(name=name, source=rel, sha256=sha(data), data=base64.b64encode(data).decode()))
    return evidence


def run_root(db_path, *, legacy=False):
    # The DB lives in <issuer>/<task>/<workstream>/job.sqlite. Published v0.2
    # manifests were stored under task instead of issuer. Never probe both.
    owner = db_path.parents[1 if legacy else 2].name
    return db_path.parents[4] / "worker-runs" / owner / db_path.stem


def tool(name, description, argument, help_text):
    return {"type": "function", "name": name, "description": description, "deferLoading": False,
            "inputSchema": {"type": "object", "properties": {argument: {"type": "string", "description": help_text}},
                            "required": [argument], "additionalProperties": False}}


TOOLS = [
    tool("job_generate", "Save and execute a complete Python 3 generator in the isolated job. "
         "Read /job/inputs, write flat files in /job/work or declared filenames in /job/outputs. "
         "Use this tool again to revise the files. The script is retained as /job/work/generate.py.",
         "source", "Complete Python source, max 128 KiB"),
    tool("job_view", "Inspect a PNG/JPEG as an actual image. View each final raster deliverable after its last edit.",
         "path", "inputs/filename, work/filename or outputs/filename"),
    tool("job_read", "Read an explicit UTF-8 file from this job.", "path", "inputs/, work/ or outputs/filename"),
]

# Trusted guest driver. The generator has no writable host mount. Files cross back as
# bounded data, with a second independent validation by the host. The guest cannot
# choose a host path, even if it emits its own response instead of running this driver.
GUEST = r"""
import base64, json, os, pathlib, shutil, stat, subprocess, sys
from pathlib import Path
for area in ("work", "outputs"):
    for p in (Path("/seed") / area).iterdir():
        shutil.copyfile(p, Path("/job") / area / p.name)
work = Path("/job/work")
with open(work / ".log", "w+b") as log:
    result = subprocess.run([sys.executable, "-I", "-B", "/job/work/generate.py"],
                            cwd=work, stdout=log, stderr=log)
    log.seek(0, 2)
    log.seek(max(0, log.tell() - 8192))
    note = log.read().decode("utf-8", "replace")
files = {}
total = 0
if result.returncode == 0:
    for area in ("work", "outputs"):
        for p in (Path("/job") / area).iterdir():
            if p.name.startswith("."):
                continue
            s = p.lstat()
            if not stat.S_ISREG(s.st_mode) or s.st_nlink != 1 or s.st_size > 8*1024**2:
                sys.exit("Non-regular or oversized generated file")
            total += s.st_size
            if total > 32*1024**2 or len(files) >= 128:
                sys.exit("Job size or count exceeded")
            files[area + "/" + p.name] = base64.b64encode(p.read_bytes()).decode()
print(json.dumps(dict(code=result.returncode, log=note, files=files)))
"""


def guest_command(root, guest_code):
    base = []
    guest_root = str(root)
    if os.name == "nt":
        wsl = str(Path(os.environ["SystemRoot"]) / "System32/wsl.exe")
        distro = os.environ.get("ASTRA_WSL_DISTRO", "Ubuntu")
        require(re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._-]*", distro), "Invalid WSL distribution name")
        base = [wsl, "-d", distro, "--exec"]
        translated = subprocess.run([*base, "/usr/bin/wslpath", "-a", str(root)], capture_output=True, timeout=30)
        require(translated.returncode == 0, "Artifact Worker requires WSL2 with bubblewrap and Python 3")
        guest_root = translated.stdout.decode().strip()
    else:
        require(shutil.which("bwrap") and os.path.isfile("/usr/bin/bwrap"), "Artifact Worker requires bubblewrap")
    # The guest uses tmpfs, including for intermediate files. No writable Windows or
    # project directory is mounted; the authenticated app-server runs separately.
    cmd = [*base, "/usr/bin/timeout", "-k", "3", "50", "/usr/bin/bwrap", "--unshare-all",
           "--unshare-user", "--disable-userns", "--die-with-parent", "--new-session", "--clearenv", "--cap-drop", "ALL",
           "--ro-bind", "/usr", "/usr", "--symlink", "usr/bin", "/bin", "--symlink", "usr/lib", "/lib",
           "--symlink", "usr/lib64", "/lib64", "--ro-bind-try", "/etc/fonts", "/etc/fonts",
           "--dev-bind", "/dev/null", "/dev/null", "--setenv", "PATH", "/usr/bin",
           "--setenv", "HOME", "/job/work", "--setenv", "TMPDIR", "/job/work", "--setenv", "LANG", "C.UTF-8",
           "--setenv", "MPLCONFIGDIR", "/job/work/.mpl", "--setenv", "MPLBACKEND", "Agg",
           "--setenv", "XDG_CACHE_HOME", "/job/work/.cache", "--setenv", "OPENBLAS_NUM_THREADS", "1",
           "--setenv", "OMP_NUM_THREADS", "1"]
    for area, dest in (("inputs", "/job/inputs"), ("work", "/seed/work"), ("outputs", "/seed/outputs")):
        cmd += ["--ro-bind", guest_root + "/" + area, dest]
    for area in ("work", "outputs"):
        cmd += ["--size", str(64 * MIB), "--tmpfs", "/job/" + area]
    return [*cmd, "--remount-ro", "/", "--chdir", "/job/work", "--", "/usr/bin/prlimit",
            "--fsize=16777216", "--cpu=40", "--nproc=256", "--as=2147483648", "--", "/usr/bin/python3", "-I", "-B",
            "-c", "import base64;exec(base64.b64decode('" + base64.b64encode(guest_code.encode()).decode() + "'))"]


def run_guest(root, program):
    limit = 4 * ((MAX_TOTAL + 2) // 3) + MIB
    with subprocess.Popen(guest_command(root, program), stdin=subprocess.DEVNULL,
                          stdout=subprocess.PIPE, stderr=subprocess.STDOUT) as proc:
        timer = threading.Timer(65, proc.kill)
        timer.daemon = True
        timer.start()
        try:
            output = proc.stdout.read(limit + 1)
            require(len(output) <= limit, "Sandbox exceeded the response limit")
            require(proc.wait() == 0, "Sandbox failed: " + output[-1500:].decode("utf-8", "replace"))
            return json.loads(output)
        finally:
            timer.cancel()
            if proc.poll() is None:
                proc.kill()


def image_items(rel, data):
    from PIL import Image
    require(Path(rel).suffix.lower() in IMAGE_EXT, "Preview accepts PNG and JPEG")
    try:
        opened = Image.open(io.BytesIO(data))
    except Image.DecompressionBombError as err:
        raise ValueError("Image dimensions exceed preview limits") from err
    with opened as img:
        require(img.format == IMAGE_EXT[Path(rel).suffix.lower()] and img.width * img.height <= 24_000_000,
                "Invalid, oversized or mislabeled image")
        img.thumbnail((1000, 1000))
        image = io.BytesIO()
        rgba = img.convert("RGBA")
        paper = Image.new("RGB", rgba.size, "white")
        paper.paste(rgba, mask=rgba.getchannel("A"))
        paper.save(image, "PNG")
    digest = sha(data)
    return [{"type": "inputText", "text": f"{rel} SHA256 {digest}"},
            {"type": "inputImage", "imageUrl": "data:image/png;base64," + base64.b64encode(image.getvalue()).decode()}]


class ArtifactJob:
    def __init__(self, root, names, *, check_active=None):
        self.root = root
        self.names = set(contract(names)) if names is not None else None
        self.viewed = {}
        self.inputs = []
        self.check_active = check_active

    def prepare(self, evidence):
        regular(self.root, directory=True)
        self.root.mkdir(parents=True, exist_ok=False)
        for area in ("inputs", "work", "outputs"):
            (self.root / area).mkdir()
        for item in evidence:
            data = base64.b64decode(item["data"], validate=True)
            require(sha(data) == item["sha256"], "Input snapshot checksum mismatch")
            self.save_input(item["name"], item["source"], data)

    def save_input(self, name, source, data):
        require(len(self.inputs) < 128 and len(data) <= MAX_FILE
                and sum(i["bytes"] for i in self.inputs) + len(data) <= MAX_TOTAL, "Input snapshot budget exceeded")
        path = self.target("inputs/" + name_ok(name))
        require(not path.exists(), "Input snapshot already exists")
        put(path, data)
        item = {"name": name, "source": source, "sha256": sha(data), "bytes": len(data)}
        self.inputs.append(item)
        return item

    def import_input(self, source, data):
        for item in self.inputs:
            if item["source"] == source:
                require(item["sha256"] == sha(data), "Input has changed since submission")
                return item
        name = input_name(source, {normalized(item["name"]) for item in self.inputs})
        return self.save_input(name, source, data)

    def capabilities(self):
        if self.names and any(Path(n).suffix.lower() in IMAGE_EXT for n in self.names):
            try:
                from PIL import Image
            except ImportError as err:
                raise ValueError("Artifact image preview requires Pillow in the coordinator Python") from err
        # Check the actual execution boundary before starting a paid native turn.
        return run_guest(self.root, "import json,shutil,importlib.util as u; "
                         "print(json.dumps({'python':'/usr/bin/python3',"
                         "'matplotlib':bool(u.find_spec('matplotlib')),'Pillow':bool(u.find_spec('PIL')),"
                         "'gdk-pixbuf-thumbnailer':bool(shutil.which('gdk-pixbuf-thumbnailer'))}))")

    def target(self, rel, writable=False):
        require(isinstance(rel, str) and rel.count("/") == 1, "Use area/filename in this job")
        area, name = rel.split("/")
        require(area in (("work", "outputs") if writable else ("inputs", "work", "outputs")), "Invalid job area")
        name_ok(name)
        if area == "outputs" and self.names is not None:
            require(name in self.names, "Output not in the agreed deliverables")
        return regular(self.root / area / name)

    def generate(self, source):
        require(isinstance(source, str) and 0 < len(source.encode()) <= 128 * 1024, "Invalid generator size")
        put(self.target("work/generate.py", True), source.encode())
        previous = set()
        for area in ("inputs", "work", "outputs"):
            directory = regular(self.root / area, directory=True)
            for path in directory.iterdir():
                checked = self.target(area + "/" + path.name)
                if area != "inputs":
                    previous.add(checked)
        response = run_guest(self.root, GUEST)
        if self.check_active:
            self.check_active()
        require(response.get("code") == 0, "Generator failed: " + str(response.get("log", ""))[-8192:])
        files = response["files"]
        require(isinstance(files, dict) and len(files) <= 128, "Too many generated files")
        staged, total, seen = [], 0, set()
        for rel, encoded in files.items():
            path = self.target(rel, True)
            require(normalized(rel) not in seen, "Colliding filenames")
            seen.add(normalized(rel))
            require(isinstance(encoded, str) and len(encoded) <= (MAX_FILE + 2) // 3 * 4, "Oversized file")
            data = base64.b64decode(encoded, validate=True)
            total += len(data)
            require(total <= MAX_TOTAL and len(data) <= MAX_FILE, "Job exceeds file limits")
            staged.append((path, data))
        for path, data in staged:
            put(path, data)
        # A successful render can retire an earlier draft. Keep the host view in sync
        # so a deleted output cannot satisfy the final contract.
        for path in previous.difference(path for path, _ in staged):
            regular(path).unlink()
        return "Generated files: " + ", ".join(sorted(files)) + "\n" + str(response.get("log", ""))[-8192:]

    def preview(self, rel):
        data = bounded(self.target(rel))
        items = image_items(rel, data)
        self.viewed[rel] = sha(data)
        return items

    def call(self, name, args):
        try:
            if name == "job_view":
                items = self.preview(args["path"])
            else:
                if name == "job_generate":
                    message = self.generate(args["source"])
                elif name == "job_read":
                    data = bounded(self.target(args["path"]))
                    require(len(data) <= 128 * 1024, "Text exceeds 128 KiB")
                    message = data.decode()
                else:
                    raise ValueError("Unknown artifact tool")
                items = [{"type": "inputText", "text": message}]
            return {"success": True, "contentItems": items}
        except (ValueError, OSError, KeyError, TypeError, ImportError, subprocess.SubprocessError) as err:
            return {"success": False, "contentItems": [{"type": "inputText", "text": str(err)[:9000]}]}

    def finish(self, job):
        entries = []
        names = self.names
        if names is None:
            directory = regular(self.root / "outputs", directory=True)
            names = contract([p.name for p in directory.iterdir()])
        for name in sorted(names):
            rel = "outputs/" + name
            data = bounded(self.target(rel))
            require(data, "Empty deliverable: " + name)
            digest = sha(data)
            viewed = self.viewed.get(rel) == digest
            if Path(name).suffix.lower() in IMAGE_EXT:
                require(viewed, "Final image was not viewed by the Worker: " + name)
            entries.append(dict(path=rel, bytes=len(data), sha256=digest, previewed_by_worker=viewed))
        verify_inputs(self.root, self.inputs)
        manifest = {"job": job, "files": entries, "inputs": self.inputs}
        put(self.root / "manifest.json", (json.dumps(manifest, indent=2) + "\n").encode())
        return manifest


def verify_inputs(root, inputs):
    for entry in inputs:
        data = bounded(root / "inputs" / name_ok(entry["name"]))
        require(len(data) == entry["bytes"] and sha(data) == entry["sha256"], "Input snapshot changed")


def verify_delivery(root, manifest):
    require(json.loads(bounded(root / "manifest.json")) == manifest, "Delivery manifest has changed since completion")
    verify_inputs(root, manifest.get("inputs", []))
    for entry in manifest["files"]:
        name = entry["path"].removeprefix("outputs/")
        require(entry["path"] == "outputs/" + name_ok(name), "Invalid delivery entry")
        data = bounded(root / "outputs" / name)
        require(len(data) == entry["bytes"] and sha(data) == entry["sha256"],
                "Delivered file has changed since completion: " + name)
