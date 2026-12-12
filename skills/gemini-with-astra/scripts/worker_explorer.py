"""Read-only, job-scoped evidence tools. The remote model never receives a host path or shell."""
import json
from itertools import islice
import os
from pathlib import Path
import re

import worker_artifacts as artifacts
from worker_artifacts import require

# Grants are explicit local paths. A broad grant does not include hidden state,
# conventional data stores, generated coordination files or private configuration.
EXCLUDED = {
    "__pycache__", "node_modules", "venv", "worker-runs", "worker-reviews",
    "agents.md", "agents.override.md", "dual-collab.md", "dual-collab.py",
    "dual-collab.json", "id_rsa", "id_dsa", "id_ed25519", "id_ecdsa",
}
DATA_DIRS = {"data", "raw", "dataset", "datasets", "weights", "checkpoints", "training-data"}
DATA_EXT = {".npy", ".npz", ".parquet", ".hdf5", ".h5", ".pth", ".ckpt", ".pt", ".edf", ".bin", ".mat"}
PRIVATE_EXT = {".pem", ".key", ".pfx", ".p12", ".kdbx", ".sqlite", ".sqlite3", ".db", ".env", ".jks"}
PRIVATE_NAME = re.compile(r"(^|[-_. ])(credentials?|secrets?|passwords?|tokens?|auth|api[_-]?keys?|service[_-]?account)([-_. ]|$)")
PRIVATE_CONTENT = re.compile(
    rb"-----BEGIN [A-Z0-9 ]*PRIVATE KEY-----|\b(?:access_token|refresh_token|"
    rb"openai_api_key|api[_-]?key|password|client_secret)['\x22]?[ \t]*[:=][ \t]*['\x22]?[^\s'\x22]{4,}",
    re.I,
)
MAX_INSPECTED = 1024
MAX_INSPECTED_BYTES = 64 * artifacts.MIB
MAX_CHILDREN = 4096
PAGE = 80
TEXT_BYTES = 16 * 1024


def tool(name, description, *, query=False, page=False):
    # app-server rejects mixed canonical and legacy formats in one thread.
    spec = artifacts.tool(name, description, "path", "Project-relative path under a granted root")
    fields = spec["inputSchema"]["properties"]
    if query:
        fields["query"] = {"type": "string", "description": "Literal search term"}
        spec["inputSchema"]["required"].append("query")
    if page:
        fields["offset"] = {"type": "integer", "description": "Start at 0. Continue with next_offset if returned."}
    return spec


TOOLS = [
    tool("project_list", "List permitted files and directories. Use '.' to see the granted roots.", page=True),
    tool("project_search", "Find first match per UTF-8 file. Search '.' for all grants. Offset counts files.",
         query=True, page=True),
    tool("project_read", "Read a page of UTF-8 text. Offset counts characters from zero.", page=True),
    tool("project_view", "Inspect an approved PNG or JPEG image."),
]
IMPORT = tool("project_import", "Copy an approved source into read-only job inputs. Use the returned /job/inputs name.")


def relative(name):
    require(isinstance(name, str) and name, "Specify a project-relative path")
    name = name.replace("\\", "/").rstrip("/")
    if name == ".":
        return Path(".")
    parts = name.removeprefix("./").split("/")
    for part in parts:
        label = artifacts.normalized(part)
        require(artifacts.portable(part) and label not in EXCLUDED and not PRIVATE_NAME.search(label)
                and Path(label).suffix not in PRIVATE_EXT, "Path excluded from exploration")
    return Path(*parts)


def canonical(code, rel):
    path = code / rel
    require(path.exists() and str(path.resolve()) == str(path), "Select an existing canonical project path")
    return artifacts.regular(path, directory=path.is_dir())


def grants(code, names):
    require(isinstance(names, list) and 1 <= len(names) <= 32, "Specify 1–32 authorized roots")
    paths = [relative(name) for name in names]
    require(len(set(paths)) == len(paths), "Duplicate project roots")
    # A file grant cannot turn into recursive access if replaced by a directory.
    return {rel: canonical(code, rel).is_dir() for rel in paths}


class ProjectAccess:
    """Per-turn tools with stable first-read fingerprints and optional sandbox imports."""

    def __init__(self, code, names, artifact=None):
        self.code = code
        self.roots = grants(code, names)
        self.artifact = artifact
        self.audit = {}
        self.changed = set()
        self.bytes = 0

    def save(self, db):
        db.execute("CREATE TABLE exploration (checkout TEXT, roots TEXT, evidence TEXT)")
        roots = {p.as_posix(): directory for p, directory in self.roots.items()}
        db.execute("INSERT INTO exploration VALUES (?, ?, ?)",
                   (str(self.code), json.dumps(roots), json.dumps(list(self.audit.values()))))

    @classmethod
    def restore(cls, db, artifact):
        checkout, roots, snapshots = db.execute("SELECT checkout, roots, evidence FROM exploration").fetchone()
        saved = json.loads(roots)
        access = cls(Path(checkout), list(saved), artifact)
        require(all(saved[p.as_posix()] == directory for p, directory in access.roots.items()),
                "Approved project root type changed")
        for item in json.loads(snapshots):
            access.audit[Path(item["path"])] = item
            access.bytes += item["bytes"]
        return access

    def snapshot(self, name):
        rel = relative(name)
        data = self.read(rel)
        self.record(rel, "snapshot")
        return data

    def resolve(self, rel):
        require(any(rel == root or (directory and rel.is_relative_to(root))
                    for root, directory in self.roots.items()), "Outside the authorized project roots")
        for i, part in enumerate(rel.parts):
            if artifacts.normalized(part) in DATA_DIRS:
                store = Path(*rel.parts[:i + 1])
                require(any(root.is_relative_to(store) and rel.is_relative_to(root) for root in self.roots),
                        "This data store needs a specific grant")
        if rel.suffix.lower() in DATA_EXT:
            require(rel in self.roots, "Large binary data inputs require explicit file grants")
        path = canonical(self.code, rel)
        require(rel not in self.roots or self.roots[rel] == path.is_dir(), "Approved project root type changed")
        return path

    def children(self, rel):
        path = self.resolve(rel)
        require(path.is_dir(), "Choose a granted directory")
        children = list(islice(path.iterdir(), MAX_CHILDREN + 1))
        require(len(children) <= MAX_CHILDREN, "Large directory. Select a specific subdirectory or file")
        for child in sorted(children, key=lambda entry: entry.name):
            try:
                name = relative(child.relative_to(self.code).as_posix())
                checked = self.resolve(name)
            except (OSError, RuntimeError, ValueError):
                continue
            yield name, checked.is_dir()

    def listing(self, rel, offset):
        if rel == Path(".") and rel not in self.roots:
            entries = [(name, self.resolve(name).is_dir()) for name in self.roots]
        else:
            entries = self.children(rel)
        results = []
        for index, (name, directory) in enumerate(entries):
            if index < offset:
                continue
            if len(results) == PAGE:
                return {"entries": results, "next_offset": index}
            results.append(name.as_posix() + ("/" if directory else ""))
        return {"entries": results}

    def read(self, rel):
        path = self.resolve(rel)
        require(path.is_file() and path.stat().st_size <= artifacts.MAX_FILE, "Choose a regular file up to 8 MiB")
        before = path.stat()
        if rel not in self.audit:
            require(len(self.audit) < MAX_INSPECTED and self.bytes + before.st_size <= MAX_INSPECTED_BYTES,
                    "Evidence limit reached; narrow the job")
        with path.open("rb") as stream:
            actual = os.fstat(stream.fileno())
            require(os.path.samestat(before, actual), "Source changed while opening")
            data = stream.read(artifacts.MAX_FILE + 1)
        after = self.resolve(rel).stat()
        require(os.path.samestat(actual, after) and before.st_mtime_ns == after.st_mtime_ns
                and before.st_size == after.st_size == len(data), "Source changed while reading")
        require(not PRIVATE_CONTENT.search(data), "Private configuration is excluded")
        digest = artifacts.sha(data)
        if rel in self.audit and digest != self.audit[rel]["sha256"]:
            self.changed.add(rel)
            raise ValueError("Source changed since the first observation. Report the drift.")
        if rel not in self.audit:
            self.bytes += len(data)
            self.audit[rel] = {"path": rel.as_posix(), "sha256": digest, "bytes": len(data), "access": []}
        return data

    def record(self, rel, action):
        accesses = self.audit[rel]["access"]
        if action not in accesses:
            accesses.append(action)

    def text(self, rel, offset):
        data = self.read(rel)
        require(b"\0" not in data, "Select a UTF-8 text file")
        value = data.decode("utf-8-sig")
        part = value[offset:offset + TEXT_BYTES].encode()[:TEXT_BYTES].decode(errors="ignore")
        end = offset + len(part)
        self.record(rel, {"read": [offset, end]})
        result = {"path": rel.as_posix(), "sha256": self.audit[rel]["sha256"], "offset": offset, "text": part}
        if end < len(value):
            result["next_offset"] = end
        return result

    def files(self, rel):
        stack = list(reversed(self.roots)) if rel == Path(".") else [rel]
        visited = set()
        while stack:
            current = stack.pop()
            if current in visited:
                continue
            visited.add(current)
            require(len(visited) <= 2048, "Select a narrower directory")
            if self.resolve(current).is_file():
                yield current
            else:
                for name, directory in self.children(current):
                    if directory:
                        stack.append(name)
                    elif name not in visited:
                        visited.add(name)
                        yield name

    def search(self, rel, query, offset):
        require(isinstance(query, str) and 0 < len(query) <= 256, "Use a short, nonempty literal query")
        results = []
        scan_bytes = 0
        searched = skipped = 0
        for index, name in enumerate(self.files(rel)):
            if index < offset:
                continue
            if index - offset >= 100 or scan_bytes >= 8 * artifacts.MIB or len(results) >= 20:
                return {"matches": results, "searched": searched, "skipped": skipped, "next_offset": index}
            try:
                data = self.read(name)
                scan_bytes += len(data)
                self.record(name, "search")
                if b"\0" in data:
                    skipped += 1
                    continue
                value = data.decode("utf-8-sig")
            except (OSError, ValueError):
                skipped += 1
                continue
            searched += 1
            pos = value.find(query)
            if pos >= 0:
                results.append({"path": name.as_posix(), "line": value.count("\n", 0, pos) + 1,
                                "offset": pos, "excerpt": value[max(0, pos - 100):pos + len(query) + 100]})
        return {"matches": results, "searched": searched, "skipped": skipped}

    def call(self, name, arguments):
        try:
            rel = relative(arguments["path"])
            offset = arguments.get("offset", 0)
            require(type(offset) is int and 0 <= offset <= artifacts.MAX_FILE, "Use a valid page offset")
            if name == "project_list":
                result = self.listing(rel, offset)
            elif name == "project_search":
                result = self.search(rel, arguments["query"], offset)
            elif name == "project_read":
                result = self.text(rel, offset)
            elif name == "project_view":
                items = artifacts.image_items(rel.as_posix(), self.read(rel))
                self.record(rel, "view")
                return {"success": True, "contentItems": items}
            elif name == "project_import" and self.artifact:
                result = self.artifact.import_input(rel.as_posix(), self.read(rel))
                self.record(rel, "import")
            else:
                raise ValueError("Tool unavailable for this job")
            return {"success": True, "contentItems": [{"type": "inputText", "text": json.dumps(result, ensure_ascii=False)}]}
        except (ValueError, ImportError, TypeError, KeyError, RuntimeError, OSError) as err:
            reason = str(err) if type(err) is ValueError else "Unable to read this approved source"
            return {"success": False, "contentItems": [{"type": "inputText", "text": reason[:500]}]}

    def report(self):
        for rel in list(self.audit):
            try:
                self.read(rel)
            except (ValueError, OSError, RuntimeError):
                self.changed.add(rel)
        return {"roots": [p.as_posix() for p in self.roots], "files": list(self.audit.values()),
                "changed_sources": sorted(p.as_posix() for p in self.changed)}
