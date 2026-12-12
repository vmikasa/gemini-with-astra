# Delivery

When changing an approved contract, use revise with the expected revision, new contract body, user approval and reason. The former record stays under the task's history directory, the contract revision increases, and prior acceptance is invalidated. Use progress with IN_PROGRESS for a scoped interim update. Use blind=true on a context read for independent review; the helper excludes peer results, reviews and message bodies.

The target determines recipients. The task and optional ws determine which context may open the body. For SESSION or PROJECT use an unscoped message only if the content is truly unscoped. A task broadcast gets the union of direct and workstream participants; a workstream route includes its participants. Explicit AGENT routes default to one matching session in the supplied task/stream, or project if none is supplied. Zero matches reports no recipient; multiple matches require exact selection or explicit all=true. PROJECT snapshots all registered open sessions, including the sender if eligible. Persist user-approved project facts before notification. Never promote proposals because they arrived with a broadcast.

```json
{"op":"send","actor":"<sender handle>","key":"interface-change-1","target":"TASK","task":"T001","type":"UPDATE","body":"Why: approved schema change. Message: see current spec. Action: recheck your interface."}
{"op":"send","actor":"<sender handle>","key":"handoff-2","target":"SESSION:C-A002","task":"T001","ws":"WS-B","type":"HANDOFF","body":"See the confirmed T001 / WS-B contract. Candidate from Gemini: key requests by export ID. Repeated clicks were observed; check whether duplicate requests actually reach the service."}
{"op":"send","actor":"<sender handle>","key":"stream-3","target":"WORKSTREAM","task":"T001","ws":"WS-B","body":"Review the revised contract."}
{"op":"send","actor":"<sender handle>","key":"project-4","target":"PROJECT","body":"Confirmed project standard is recorded in DECISIONS."}
{"op":"send","actor":"<sender handle>","key":"astra-5","target":"AGENT:ASTRA","task":"T001","all":true,"body":"Explicit user-requested fan-out."}
{"op":"notifications","actor":"<own handle>","level":"L2","explicit_notifications":true}
{"op":"ack","actor":"<own handle>","level":"L2","task":"T001","ws":"WS-B","delivery":"<delivery ID>","outcome":"Recorded approved impact in T001 revision 3."}
```

Use a stable send key per logical action; on timeout retry the same key and payload. Send metadata freezes recipient IDs and per-recipient delivery IDs. Independent copies live under each recipient's inbox, partitioned by task/stream or unscoped bucket. Ordinary L2 never opens the unscoped bucket. Acknowledging an unscoped notification also requires explicit_notifications=true and explicit scope expansion. Read first, persist relevant effects with an idempotency key or durable evidence, then acknowledge. Each receiver clears only their own body. Receipt tombstones and send snapshots support retries. A delivered file never proves a person or CLI has read it. External shell actions cannot be made exactly-once by a file receipt. The helper serializes state operations and recovers interrupted batches. Read-only operations refuse pending recovery. With user authorization in a writable context run {"op":"recover"} to finish it.
