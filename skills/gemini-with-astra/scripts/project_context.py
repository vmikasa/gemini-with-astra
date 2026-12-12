"""Small project overviews and explicit reads of the canonical project documents."""
import json
import re


DOCUMENTS = ("PROJECT.md", "SPEC.md", "DECISIONS.md", "README.md")
HEADING = re.compile(r"^(#{1,6})[ \t]+(.+?)\s*$")


def size(value):
    return len(json.dumps(value, ensure_ascii=False, separators=(",", ":")).encode())


def project_path(rt, name):
    if name not in DOCUMENTS:
        raise ValueError("Choose PROJECT.md, SPEC.md, DECISIONS.md or README.md")
    return rt.path(name if name == "README.md" else rt.docs + name)


def summary(path, budget):
    # Limit both the prefix scanned and the bytes returned, including JSON escaping.
    with path.open(encoding="utf-8-sig") as stream:
        head = stream.read(budget * 2)
    headings = []
    for line in head.splitlines():
        match = HEADING.match(line)
        if match and len(headings) < 5:
            title = match.group(2)
            if size(headings + [title]) <= budget // 3:
                headings.append(title)
    item = {"headings": headings, "text": "", "next_offset": len(head)}
    lo, hi = 0, len(head)
    while lo < hi:
        mid = (lo + hi + 1) // 2
        item["text"] = head[:mid]
        if size(item) <= budget:
            lo = mid
        else:
            hi = mid - 1
    item.update(text=head[:lo], next_offset=lo if lo < len(head) else None)
    return item


def overview(rt):
    # Prefer a maintained research index. With no such file use the existing README.
    names = ["PROJECT.md", "SPEC.md", "DECISIONS.md"]
    if not project_path(rt, names[0]).is_file():
        names[0] = "README.md"
    paths = {name: project_path(rt, name) for name in names}
    available = [name for name, path in paths.items() if path.is_file()]
    result = {"documents": {}, "expand": "project_view=document, document=<name>, offset=<next_offset>"}
    budget = (4096 - 256) // max(len(available), 1)
    for name in available:
        result["documents"][name] = summary(paths[name], budget)
    return result


def section_text(text, heading):
    """Select an unambiguous ATX heading including subsections up to the next sibling."""
    if not isinstance(heading, str) or not heading.strip():
        raise ValueError("Give the exact Markdown heading")
    lines = text.splitlines(keepends=True)
    start, end, depth = None, len(lines), 0
    fence = None
    for index, line in enumerate(lines):
        if fence:
            if re.fullmatch(r" {0,3}" + fence[0] + "{" + str(len(fence)) + r",}\s*", line):
                fence = None
            continue
        opening = re.match(r" {0,3}(\x60{3,}|~{3,})", line)
        if opening:
            fence = opening.group(1)
            continue
        match = HEADING.match(line)
        if not match:
            continue
        if start is not None and len(match.group(1)) <= depth and end == len(lines):
            end = index
        if match.group(2) == heading:
            if start is not None:
                raise ValueError("Heading appears more than once. Select a page by offset")
            start, depth = index, len(match.group(1))
    if start is None:
        raise ValueError("Unknown heading. Select a page by offset")
    return "".join(lines[start:end])


def read_project(rt):
    q = rt.req
    if q.get("blind"):
        return {}
    view = q.get("project_view", "legacy")
    if view == "none":
        return {}
    if view == "legacy":
        return {name: rt.optional_text(rt.docs + name) for name in ("SPEC.md", "DECISIONS.md")}
    if view == "overview":
        return overview(rt)
    if view not in ("document", "full"):
        raise ValueError("Choose overview, none, document or full")
    name = q.get("document")
    path = project_path(rt, name)
    if not path.is_file():
        raise ValueError("Project document not found")
    offset = q.get("offset", 0)
    limit = q.get("limit", 4096)
    if type(offset) is not int or offset < 0 or type(limit) is not int or not 1 <= limit <= 16384:
        raise ValueError("Use a nonnegative character offset and 1–16384 characters per page")
    if view == "full" and ("offset" in q or "limit" in q):
        raise ValueError("Use document for pagination")
    if "section" in q or view == "full":
        text = path.read_text(encoding="utf-8-sig")
        if "section" in q:
            text = section_text(text, q["section"])
        if view == "full":
            return {"document": name, "text": text, "next_offset": None}
        page = text[offset:offset + limit + 1]
    else:
        with path.open(encoding="utf-8-sig") as stream:
            remaining = offset
            while remaining:
                chunk = stream.read(min(remaining, 16384))
                if not chunk:
                    raise ValueError("Offset exceeds the document length")
                remaining -= len(chunk)
            page = stream.read(limit + 1)
    return {"document": name, "text": page[:limit],
            "next_offset": offset + limit if len(page) > limit else None}
