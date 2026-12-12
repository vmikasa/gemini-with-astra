# Scope and coordinator requests

Start in L1 silently. A request to work on a named task selects L2. A request to restore a specific predecessor selects L3. Resolve missing identifiers only when needed. For a first authorized handoff, register and allocate an address or task before reading it. Omit level for these administrative calls. Report only public IDs.

L2 reads one specified task and a relevant workstream. L3 reads one specified predecessor's checkpoint slice and matching work; show only scope IDs if several need selection. Do not read another stream's body to decide which one to use. A message addressed to the correct Session can still be about the wrong task. Unscoped PROJECT/SESSION notifications remain untouched until the user explicitly broadens scope. Strict read-only also forbids acknowledgement, registration, takeover, saving checkpoints or clearing a message. A fresh chat is required for strict reasoning independence after exposure. For blind review/exploration avoid peer results and inboxes until reveal; use the blind read option.

### Runtime interface

Run `python -B @COORD@ --root <code checkout>` with one UTF-8 JSON object on standard input. The helper returns JSON; errors yield a nonzero exit. JSON examples below use placeholder handles and IDs. The helper defaults to shared workspace. Pass `"workspace":"readonly"` for read-only work, or `"workspace":"isolated"` for an explicitly attached isolated worktree. Pass the chosen level on scoped requests. Never store a session handle in project records, shared chat summaries, messages or Git. Keep it only in the owning conversation or a private per-chat credential facility. Reusing an ID alone cannot authenticate as its writer. Local files are cooperative safeguards for clients sharing an OS account.

```json
{"op":"context","workspace":"readonly"}
{"op":"register","agent":"ASTRA","registration_key":"<fresh private random key for this chat>"}
{"op":"context","project_view":"overview","messages":"selected","level":"L2","task":"T001","ws":"WS-B","actor":"<own handle>"}
{"op":"checkpoint","actor":"<own handle>","task":"T001","ws":"WS-B","body":"Tested approach, observed failure, code revision and next step."}
{"op":"context","project_view":"overview","messages":"none","level":"L3","from":"C-A001","workspace":"readonly"}
{"op":"register","agent":"ASTRA","resumes_from":"C-A001"}
{"op":"context","project_view":"overview","messages":"none","level":"L3","from":"C-A001","task":"T001","ws":"WS-B","actor":"<new handle>"}
```

A context read alone does not register. Generate a private registration key once with Python secrets.token_urlsafe(32); retry registration with the same key if the response is lost. Each distinct chat generates a different key. On a writable L3 continuation select the checkpoint then register a fresh successor before acting. A strictly read-only preview may remain unregistered. Use slice=PROJECT to explicitly select a project-only checkpoint when there are several choices. A task-only checkpoint never implicitly selects a workstream. Save scoped evidence, failed attempts and next actions. Close explicitly with close and approved=true. Pending deliveries require handoff or explicit retain_pending=true. Open registrations may be offline. Closing a terminal does not close the registration.
