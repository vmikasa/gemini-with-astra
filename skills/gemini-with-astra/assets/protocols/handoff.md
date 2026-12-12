# Directed work

### Brief for either agent

In either direction, give the receiving agent the problem to solve, the known facts, pointers to materials it can consult as needed, and the criteria for judging the result. The receiver may check or challenge the premise, choose how to investigate and carry out the work within the agreed scope, and report findings the issuer did not anticipate that materially affect the user's goal.

Infer who should propose the approach from the request. Ask about that choice only if the ambiguity would materially change the work. Preserve the user's words where interpretation matters and label the issuer's inferences.

| User's intent | What to hand over |
| --- | --- |
| Ask the peer to solve the problem or design its own version, leaving the approach open. | The receiver develops the first proposal. Keep the issuer's candidate private until the receiver forms its own judgment. When the user has authorized implementation or production, the receiver can proceed directly to delivery. |
| Ask both agents to develop alternatives. | Use [Independent exploration](exploration.md). Give both the same neutral brief and evidence. Exchange proposals after both have finished and the user authorizes reveal. |
| Implement an approach the user has chosen. | Identify the decisions the user adopted and their source. Leave remaining choices to the receiver. If evidence challenges a chosen decision, explain the conflict and let the user decide any material change. |

### Formal handoff record

Use the runtime to allocate a unique task ID, or specify an unused ID under `.ai/tasks/`. Never overwrite a task. Before work, inspect `git status --short`, the current commit and relevant spec. Use full commit IDs, record spec Git revision or content hash, not a mutable branch name. Prefer a clean, committed baseline; never clean/stash/commit existing work without authorization. An unborn branch is not a valid commit baseline: establish an authorized first commit, or explicitly use a noncommitted baseline and the limitations below. If uncommitted user changes already exist, preserve them; record their paths and starting state, take a read-only fingerprint if possible. If overlapping changes cannot be distinguished, obtain a scoped decision or use an authorized isolated branch; do not pretend to attribute all diffs to this task.

Use [Brief for either agent](handoff.md#brief-for-either-agent) in both directions, for a task or a workstream. The shared contract contains the problem both sides may read.

```markdown
# T001 — <short title>
The runtime manages owner, reviewer, participation, status and revision in the record header.
Base commit: <full SHA or UNBORN>
Base workspace: <clean or snapshot+pre-existing paths/scope>
Spec revision: <commit/content hash or none>

## Goal and confirmed requirements
<user's intended outcome and context of use, in their own words when wording matters; name the user request or approved decision that establishes each material requirement>

## Evidence and open questions
<original example, observation, reproduction steps or source; distinguish what was observed from what remains unknown>

## Hard constraints
<confirmed limits, existing public contracts and authorized scope, with their sources; include a prescribed approach here only when required by the user or an approved decision>

## Done when
<observable outcome, how to verify it, and any judgment reserved for the user>

## Result

## Review
```

When the user wants the issuer's suggestions shared, a separate task-scoped HANDOFF message can carry them at the agreed time. Label it “Candidate from <Gemini/Astra>” and give the idea, its evidence, and what still needs checking. The receiver may adopt, adapt or discard it. If the user adopts a candidate as a requirement, record the approval through the normal contract revision process.

For independent exploration, give both sides the same neutral brief. Keep candidates in the author's own proposal until reveal. A blind read still exposes the shared contract, so keep proposed solutions out of its goal, evidence and completion criteria. After reveal, attribute each side's conclusion and evidence and preserve material disagreement when explaining the result to the user.

### Task Ownership

For an authorized handoff or user-requested task tracking, follow any explicit
assignment from the user. If the user leaves a role open, choose it based on
the task context and the agents' capabilities.

- When creating the task, record the designated implementer as Owner.
  An existing assignment may be changed only with user authorization.
- Assign a Reviewer when the user requests review or when an independent
  check would add meaningful value. Otherwise, use `Reviewer: none`.
- Resolve routine role decisions without asking the user. Ask only when an
  unresolved assignment would materially affect execution, scope, authority,
  or the intended outcome.

Issuer, with user authorization, writes the contract. Owner can choose all internal design details not constrained by the contract. If the goal or done criteria need substantive change, record evidence and alternatives in Result, ask for material approval, then issuer (or user-authorized delegate) revises the contract, increments revision, records why and invalidates affected previous review. No unilateral rewriting of criteria by the implementer/reviewer. Preserve older result/review entries or label them superseded; no archive system required. Status is shared, one writer per phase. User may cancel or supersede an obsolete task (mark CANCELLED with reason).

### Implement

Owner reads full contract/current spec and checks baseline drift; re-evaluate meaningful conflicts before writes. Status `READY` or `REWORK` → `IN_PROGRESS`; use ordinary engineering judgment. Continue unaffected work; only `BLOCKED` if meaningful authorized progress is impossible, record reason, what was tried, remaining work and decision/evidence needed. If partially finished but interrupted, keep `IN_PROGRESS` with progress in Result; if genuinely blocked mark `BLOCKED`. When done, record compact technical facts: contract revision, changed paths, key decisions/why if nonobvious, exact test commands and outcomes/exit codes (failed/skipped/not run distinguished), outstanding risks/limitations, and delivered code identity. Set `IMPLEMENTED` only when the owner believes the agreed work is ready for review. Tests unavailable or unknown must be clearly flagged; if they are required and impossible, don't claim verified completion. Don't auto-commit unless the user authorizes it; never auto-push.

### Ownership and workstreams

The task header is authoritative for direct participants, integration Owner and task Reviewer, including a task with no streams. Each stream header is authoritative for its participants, Owner and Reviewer. Session metadata is authoritative for host and open/closed status. IDs in checkpoint names are recovery pointers, not routing memberships. No global hand-maintained index. Use create-task/create-stream for new work. Keep legacy tasks intact until the user confirms their adoption with adopt-task, original SHA256, roles and original status.

```json
{"op":"create-task","actor":"<own handle>","owner":"C-A001","reviewer":"C-G001","body":"User-confirmed goal and sources, original evidence, open questions, confirmed constraints, completion criteria, baseline and spec revision"}
{"op":"create-stream","actor":"<integration owner handle>","task":"T001","ws":"WS-B","owner":"C-A002","participants":["C-G001"],"body":"Boundary, shared interfaces, deliverable and completion criteria"}
{"op":"progress","actor":"<owner handle>","task":"T001","ws":"WS-B","revision":1,"status":"IN_PROGRESS","body":"Baseline and current work"}
{"op":"takeover","actor":"<successor handle>","from":"C-A001","task":"T001","ws":"WS-B","revision":2,"approved":true,"key":"approved-transfer-1"}
```

Workstream is optional. Scope IDs are local to their task. Use revision checks for updates; reread after a conflict. Takeover requires explicit approval and a successor link, transfers only that scope and its pending deliveries, and invalidates the prior writer's ownership. Task-wide takeover and individual stream ownership are separate. Formal acceptance refers to the actual tested revision. Report who accepted it as described under Reporting acceptance.

See [delivery](delivery.md) for addressing and [review](review.md) for verification and acceptance.
