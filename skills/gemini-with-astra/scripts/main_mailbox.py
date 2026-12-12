"""Durable, opt-in updates between two project main sessions."""

import json

import coord
from coord import area, header, ident, inbox, packed, require, sha, snapshot_id, tfile, utc


POLICIES = ("on-demand", "staged", "off")
KINDS = ("change", "decision", "proposal", "finding", "question", "withdrawal")
BATCH_SIZE = 8


def page(items, request):
    offset, limit = request.get("offset", 0), request.get("limit", 10)
    require(type(offset) is int and offset >= 0 and type(limit) is int and 1 <= limit <= 50,
            "Use a nonnegative offset and a limit between 1 and 50")
    end = offset + limit
    return items[offset:end], end if end < len(items) else None


def preview(text):
    line = " ".join(text.split())
    return line[:160] + ("…" if len(line) > 160 else "")


def topic_key(entry):
    # Same-topic questions, hypotheses and findings can contradict each other.
    # Only a state change replaces a previous pending draft of that topic.
    if entry["kind"] == "change":
        return snapshot_id(entry["recorded_by"], entry["topic"])
    return snapshot_id(entry)


def legacy_rel(entry):
    return area(entry["task"], entry["ws"]) + "/" + snapshot_id(entry["topic"]) + ".json"


class MainMailbox:
    """The caller holds the project lock. Every push commits in a single runtime transaction."""

    BASE = ".ai/sync/main"

    def __init__(self, rt):
        self.rt = rt
        self.q = rt.req
        self.agent = rt.session_meta(rt.actor)["agent"]
        other = {"ASTRA": "GEMINI", "GEMINI": "ASTRA"}[self.agent]
        self.slots_file = self.BASE + "/sessions.json"
        self.slots = self.read(self.slots_file, {})
        self.peer = self.slots.get(other)
        self.outbox = self.BASE + "/outboxes/" + self.agent
        self.history = self.BASE + "/operations/" + rt.actor
        self.policy_file = self.outbox + "/policy.json"
        # An existing binding without a policy predates on-demand sync.
        stored = self.read(self.policy_file)
        self.legacy = stored is None and self.agent in self.slots
        self.policy = "staged" if self.legacy else stored or "on-demand"
        self.effective = self.q.get("policy_override", self.policy)
        require(self.policy in POLICIES and self.effective in POLICIES, "Unknown sync policy")

    def read(self, rel, default=None):
        path = self.rt.path(rel)
        return json.loads(path.read_bytes()) if path.is_file() else default

    def dispatch(self):
        op = self.q["op"]
        if op == "mailbox-bind":
            return self.bind()
        require(self.slots.get(self.agent) == self.rt.actor, "Designate this chat as its project's main session first")
        handlers = {
            "mailbox-policy": self.set_policy, "mailbox-status": self.status,
            "mailbox-note": self.note, "mailbox-push": self.push,
            "mailbox-seen": self.seen, "mailbox-check": self.check, "mailbox-inbox": self.check,
        }
        require(op in handlers, "Unknown mailbox operation")
        return handlers[op]()

    def address(self):
        return {"agent": self.agent, "main": self.rt.actor, "peer": self.peer,
                "policy": self.policy, "legacy_staged": self.legacy}

    def bind(self):
        previous = self.slots.get(self.agent)
        if previous != self.rt.actor:
            require(self.q.get("replace") == previous,
                    f"Main {self.agent} is {previous}; replace only after an explicit user choice")
            if previous:
                pending = self.rt.path(self.outbox + "/pending")
                require(self.q.get("carry_pending") is True or not any(pending.glob("*/*.json")),
                        "Previous main has unsent updates; push first or explicitly carry_pending")
            self.slots[self.agent] = self.rt.actor
            self.rt.tx.put(self.slots_file, packed(self.slots))
            if not previous:
                self.rt.tx.put(self.policy_file, packed(self.policy))
        return self.address()

    def set_policy(self):
        policy = self.q.get("policy")
        require(policy in POLICIES, "Select on-demand, staged or off")
        self.rt.tx.put(self.policy_file, packed(policy))
        self.policy, self.legacy = policy, False
        return self.address()

    def scope(self, request):
        task, ws = request.get("task"), request.get("ws")
        bucket = area(task, ws)
        if task is not None or ws is not None:
            require(bucket != "PROJECT" and request.get("level") in ("L2", "L3"),
                    "Name the selected task/workstream with L2 or L3")
            require(self.rt.path(tfile(task, ws)).is_file(), "Unknown mailbox task/workstream")
        return bucket

    def status(self):
        scope = self.scope(self.q)
        topic = self.q.get("topic")
        sent = []
        if self.peer:
            base = self.outbox + "/sent/" + scope
            for path in self.rt.path(base).glob("*.json"):
                saved = self.last_sent(scope + "/" + path.name)
                if saved and (topic is None or saved.get("topic") == topic):
                    sent.append(saved)
        sent.sort(key=lambda item: (item.get("at", ""), item["signature"]), reverse=True)
        items, next_offset = page(sent, self.q)
        pending = self.rt.path(self.outbox + "/pending/" + scope)
        return {**self.address(), "scope": scope, "pending": sum(1 for _ in pending.glob("*.json")),
                "last_sent": items, "next_offset": next_offset}

    def last_sent(self, rel, entry=None):
        if not self.peer:
            return None
        record = self.read(self.outbox + "/sent/" + rel, {})
        if entry and self.peer not in record:
            record = self.read(self.outbox + "/sent/" + legacy_rel(entry), {})
        if record.get("recipient") == self.peer:  # v0.2 single-recipient baseline
            return record
        return record.get(self.peer)

    def save_baseline(self, rel, entry, sent, delivery):
        path = self.outbox + "/sent/" + rel
        previous = self.read(path, {})
        if "recipient" in previous:
            previous = {previous["recipient"]: previous}
        previous[self.peer] = {"signature": sha(packed(entry)), "at": sent["created_at"], "delivery": delivery,
                               "recorded_by": entry["recorded_by"],
                               "topic": entry["topic"], "kind": entry["kind"], "summary": preview(entry["body"])}
        self.rt.tx.put(path, packed(previous))

    def update(self, request):
        require(isinstance(request, dict), "Supply an update object")
        scope = self.scope(request)
        topic, body = request.get("topic"), request.get("body")
        require(isinstance(topic, str) and topic.strip() and len(topic) <= 200 and len(topic.splitlines()) == 1,
                "Supply a stable single-line topic for this artifact, decision or finding")
        require(isinstance(body, str) and body.strip() and len(body.encode()) <= 8192,
                "Supply a short, self-contained update (up to 8 KiB)")
        kind = request.get("kind", "change")
        require(kind in KINDS, "Unknown mailbox update kind")
        supersedes = request.get("supersedes", False)
        require(type(supersedes) is bool and (not supersedes or kind == "change"),
                "Only an explicitly superseding state change can collapse previous updates")
        entry = {"topic": topic.strip(), "kind": kind, "body": body.strip(), "recorded_by": self.rt.actor,
                 "task": request.get("task"), "ws": request.get("ws")}
        if supersedes:
            entry["supersedes"] = True
        return scope + "/" + topic_key(entry) + ".json", entry

    def note(self):
        require(type(self.q.get("automatic", False)) is bool, "automatic must be a boolean")
        if self.q.get("automatic") and self.effective != "staged":
            return {"state": "skipped", "policy": self.effective}
        require(self.effective != "off", "Sync is off; only a one-shot push can send a new update")
        key = ident("key", self.q.get("key"))
        rel, entry = self.update(self.q)
        signature = sha(packed(entry))
        operation = self.history + "/notes/" + snapshot_id(key) + ".json"
        prior = self.read(operation)
        if prior is not None:
            require(prior == signature, "Note key already used for a different update")
            return {"state": "already_recorded"}
        pending = self.outbox + "/pending/" + rel
        # Keep carried drafts from another author and earlier unanswered questions.
        old_rel = self.outbox + "/pending/" + legacy_rel(entry)
        old = self.read(old_rel)
        if old and topic_key(old) == topic_key(entry):
            self.rt.tx.put(old_rel, None)
        last = self.last_sent(rel, entry)
        unchanged = last is not None and last["signature"] == signature
        if not unchanged:
            self.rt.tx.put(pending, packed(entry))
        elif self.rt.path(pending).is_file():
            self.rt.tx.put(pending, None)
        self.rt.tx.put(operation, packed(signature))
        return {"state": "unchanged" if unchanged else "pending", "scope": area(entry["task"], entry["ws"])}

    def drafts(self):
        pending = self.rt.path(self.outbox + "/pending")
        result = {}
        for path in sorted(pending.glob("*/*.json")):
            rel = path.relative_to(pending).as_posix()
            entry = self.read(self.outbox + "/pending/" + rel)
            scope = area(entry["task"], entry["ws"])
            require(path.parent.name == scope and path.stem in (topic_key(entry), snapshot_id(entry["topic"])),
                    "Misfiled mailbox draft")
            result[scope + "/" + topic_key(entry) + ".json"] = entry
            self.rt.tx.put(self.outbox + "/pending/" + rel, None)
        return result

    def push(self):
        require(self.q.get("task") is None and self.q.get("ws") is None,
                "A mailbox push delivers the prepared updates across their original scopes")
        key = ident("key", self.q.get("key"))
        operation = self.history + "/pushes/" + snapshot_id(key) + ".json"
        updates = self.q.get("updates", [])
        require(isinstance(updates, list), "Provide a list of on-demand updates")
        prior = self.read(operation)
        if prior:
            require(prior.get("signature", sha(packed([]))) == sha(packed(updates)),
                    "Push key already used for a different set of updates")
            return prior.get("receipt", prior)
        require(self.effective != "off" or self.q.get("one_shot") is True,
                "Sync is off; ask the user before a one-shot push")
        drafts = self.drafts()
        for item in updates:
            rel, entry = self.update(item)
            drafts[rel] = entry
        groups = {}
        for rel, entry in drafts.items():
            last = self.last_sent(rel, entry)
            if last and last["signature"] == sha(packed(entry)):
                continue
            scope = area(entry["task"], entry["ws"])
            groups.setdefault(scope, []).append((rel, entry))
        receipt = {"state": "empty", "sender": self.rt.actor, "batches": []}
        if groups and not (self.peer and self.rt.session_meta(self.peer)["open"]):
            require(updates, "Designate an open main session in the other CLI; all updates remain pending")
            for rel, entry in drafts.items():
                self.rt.tx.put(self.outbox + "/pending/" + rel, packed(entry))
            receipt["state"] = "pending"
        elif groups:
            receipt.update(state="delivered", recipient=self.peer)
            for scope, entries in groups.items():
                for start in range(0, len(entries), BATCH_SIZE):
                    batch = self.deliver(key, scope, start, entries[start:start + BATCH_SIZE])
                    receipt["batches"].append(batch)
        self.rt.tx.put(operation, packed({"signature": sha(packed(updates)), "receipt": receipt}))
        return receipt

    def deliver(self, key, scope, start, entries):
        first = entries[0][1]
        body = "\n\n".join(f"[{e['kind']}, {e['recorded_by']}] {e['topic']}\n{e['body']}" for _, e in entries)
        request = {"target": "SESSION:" + self.peer, "type": "UPDATE", "task": first["task"],
                   "ws": first["ws"], "body": body}
        sent = self.rt.send("main:" + snapshot_id(key, scope, start), request=request, main_mail=True)
        delivery = sent["deliveries"][self.peer]
        topics = []
        for rel, entry in entries:
            self.save_baseline(rel, entry, sent, delivery)
            topic = {"topic": entry["topic"], "kind": entry["kind"], "recorded_by": entry["recorded_by"],
                     "summary": preview(entry["body"])}
            if entry["kind"] == "change":
                marker = self.replacement(self.peer, scope, self.rt.actor, topic)
                if entry.get("supersedes"):
                    self.rt.tx.put(marker, packed(delivery))
                    topic["generation"] = delivery
                else:
                    topic["generation"] = self.read(marker)
            topics.append(topic)
        self.rt.tx.put(self.BASE + "/topics/" + sent["message_id"] + ".json", packed(topics))
        return {"scope": scope, "updates": len(entries), "delivery": delivery}

    def replacement(self, recipient, scope, sender, topic):
        marker = snapshot_id(sender, topic["recorded_by"], topic["topic"])
        return f"{self.BASE}/replacements/{recipient}/{scope}/{marker}.json"

    @classmethod
    def was_seen(cls, rt, sid, did):
        return rt.path(f"{cls.BASE}/seen/{sid}/{did}.json").is_file()

    @classmethod
    def archive(cls, rt, meta, rel):
        """Keep the original of a handled main delivery, in the same atomic ack."""
        if not meta.get("main_mail"):
            if not meta["target"].startswith("SESSION:"):
                return
            mailbox = cls(rt)
            if mailbox.slots.get(mailbox.agent) != rt.actor or mailbox.peer != meta["from_session"]:
                return
        path = rt.path(rel)
        dest = f"{cls.BASE}/archive/{rt.actor}/{path.parent.name}/{path.name}"
        rt.tx.put(dest, path.read_bytes())

    def selected(self):
        scopes = {"PROJECT", self.scope(self.q)}
        if self.q.get("task"):
            scopes.add(self.q["task"])
        return scopes

    def envelopes(self, archived=False):
        folder = self.BASE + "/archive/" + self.rt.actor if archived else inbox(self.rt.actor)
        for item in sorted(self.rt.path(folder).glob("*/D-*.md")):
            path = self.rt.path(item.relative_to(self.rt.root))
            meta = header(path)
            scope = area(meta["task_id"], meta["workstream_id"])
            require(meta["to_session"] == self.rt.actor and path.parent.name == scope
                    and meta["delivery_id"] == path.stem, "Misfiled mailbox delivery")
            if not archived and not meta.get("main_mail"):
                if meta["from_session"] != self.peer or not meta["target"].startswith("SESSION:"):
                    continue
            yield scope, meta, path

    def seen(self):
        ids = self.q.get("deliveries")
        require(isinstance(ids, list) and ids, "Select the deliveries just displayed")
        selected = self.selected()
        wanted = {ident("delivery", did) for did in ids}
        found = {m["delivery_id"] for scope, m, _ in self.envelopes() if scope in selected}
        require(wanted <= found, "Select pending deliveries in the authorized scope")
        for did in wanted:
            if not self.was_seen(self.rt, self.rt.actor, did):
                self.rt.tx.put(f"{self.BASE}/seen/{self.rt.actor}/{did}.json", packed({"seen_at": utc()}))
        return {"seen": sorted(wanted)}

    def summary(self, scope, meta, state):
        topics = None
        if meta.get("main_mail"):
            topics = self.read(self.BASE + "/topics/" + meta["message_id"] + ".json")
        if topics is None:
            # Legacy deliveries have no reliable topic boundary. Never coalesce them.
            return [{"kind": meta["type"]}]
        updates = []
        for topic in topics:
            if topic["kind"] == "change" and not meta.get("transferred_from"):
                marker = self.replacement(self.rt.actor, scope, meta["from_session"], topic)
                if topic.get("generation") != self.read(marker):
                    continue
            topic.pop("generation", None)
            if state == "seen":
                topic.pop("summary", None)
            updates.append(topic)
        return updates

    def check(self):
        legacy = self.q["op"] == "mailbox-check" and "view" not in self.q
        view = self.q.get("view", "full" if legacy else "summary")
        require(view in ("summary", "full", "history"), "Choose summary, full or history")
        delivery = self.q.get("delivery")
        if delivery is not None:
            ident("delivery", delivery)
            require(view != "summary", "Select full or history to open an original")
        selected = self.selected()
        records, other = [], {}
        for archived in ([False, True] if view == "history" or delivery else [False]):
            for scope, meta, path in self.envelopes(archived):
                did = meta["delivery_id"]
                if delivery and did != delivery:
                    continue
                if scope not in selected:
                    if not archived and not delivery:
                        other[scope] = other.get(scope, 0) + 1
                    continue
                records.append((meta, scope, path, archived))
        records.sort(key=lambda row: (row[0]["created_at"], row[0]["delivery_id"]), reverse=not legacy)
        if legacy:
            return {"messages": [{"meta": m, "body": coord.content(path)} for m, _, path, _ in records],
                    "other_scopes": other}
        if delivery:
            require(records, "No such delivery in the authorized scope")
        messages = []
        folded = 0
        for meta, scope, path, archived in records:
            did = meta["delivery_id"]
            state = "handled" if archived else "seen" if self.was_seen(self.rt, self.rt.actor, did) else "delivered"
            message = {"delivery": did, "scope": scope, "state": state, "from_session": meta["from_session"]}
            if view == "summary":
                updates = self.summary(scope, meta, state)
                if not updates:
                    folded += 1
                    continue
                message["updates"] = updates
                if state != "seen" and "topic" not in updates[0]:
                    message["path"] = path
            else:
                message["meta"] = meta
                message["path"] = path
            messages.append(message)
        result, offset = page(messages, self.q)
        for item in result:
            if view != "summary":
                item["body"] = coord.content(item.pop("path"))
            elif "path" in item:
                item["updates"][0]["summary"] = preview(coord.content(item.pop("path")))
        return {"messages": result, "other_scopes": other, "next_offset": offset, "folded": folded}
