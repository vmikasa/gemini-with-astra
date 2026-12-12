# Shared background

For ordinary research start with the existing README, experiment index, code, configurations and relevant results. Prefer primary evidence. If a compact overview adds value and the user authorizes maintenance, keep it in `@PROJECT@`. Update at meaningful milestones. Link the current objective and baseline to dated run IDs, configurations, reproducible observations, limitations, unresolved questions and evidence locations. Separate observations from proposed explanations. Keep peer ideas out of neutral materials. Use only expressly authorized evidence in blind work.

Use `context` without a level or actor for a short L1 overview. Supply `task` to select L2 or `from` for explicit L3 resumption. Ordinary L1 needs no registration. During a sealed exploration stay in the selected scope and skip project overviews. An overview includes available document prefixes and sampled headings, within 4 KiB. Follow `next_offset` in characters with the same document to continue. For implementation always consult the relevant constraints. Use the exact section title for an unambiguous heading. A project overview uses README.md if PROJECT.md is absent.

```json
{"op":"context","workspace":"readonly"}
{"op":"context","project_view":"document","document":"SPEC.md","section":"Constraints","offset":0,"limit":4096}
{"op":"context","project_view":"full","document":"PROJECT.md"}
{"op":"context","task":"T003","task_view":"brief","project_view":"none","messages":"none"}
```

`project_view` selects overview, none, document or full. `document` accepts PROJECT.md, README.md, SPEC.md or DECISIONS.md. Document pages allow 1–16384 characters. `task_view` selects full, brief (managed contract before results) or none. `messages` selects none or selected. A brief alone does not seal a review. Use [blind exploration](exploration.md) for that. With explicit legacy levels, specify `project_view:overview` and `messages:none` to avoid the compatibility defaults of full project facts and matching deliveries.

- Specification: `@SPEC@`. Create it only when the first user-approved baseline is worth preserving. Record confirmed goals, user experience intent, hard constraints, public contracts and major architecture; leave internal implementation choices open. If absent, treat the project spec as not yet established; do not create an empty placeholder.
- Decision log: `@DECISIONS@`. Create it only when the first consequential decision is confirmed. Record date, decision, reason, alternatives/tradeoff, approval source and affected spec/tasks. If a confirmed decision changes the current baseline, update the spec too. Pending suggestions remain proposals; never silently promote them. A user-approved direct request can change a design; preserve the approval context.
- Code, Git and observed tests describe actual implementation. They may contradict the intended spec. Investigate discrepancies rather than silently rewriting intent or reverting code. Re-read relevant files after material changes or a resumed session.
- The primary checkout's ignored `.ai/` stores local collaboration state, including open sessions and unresolved deliveries. Back it up when moving a project. A fresh Git clone will not contain that state. Avoid storing credentials, transcripts or sensitive datasets.

For published project decisions use publish-fact with file, full new body, approved=true, approval source, and expected_sha256 of the previous bytes (null for an absent file). A L1 user-approved fact edit requires no registration or message reads. If another writer changed the document, reread before merging.


Use the same guarded publish operation for PROJECT.md when maintenance is authorized. Hash the complete file bytes first, preserve concurrent edits and keep the user-approved scope of maintenance explicit.
