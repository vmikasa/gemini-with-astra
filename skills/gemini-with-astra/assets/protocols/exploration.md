# Independent exploration

For an informal second opinion use a fresh chat with the user's question and approved evidence. For one read of a managed neutral contract set `"blind":true` in the L2 context request. It omits results, project documents and messages. A one-off flag lasts for that request.

For a formal exploration, [register](runtime.md) each participating chat. Seal its scope before any peer content is read. Each issuer controls its own seal. Use the same task and optional workstream on both operations, or omit both for an independent project question. Choose a fresh exploration ID. While sealed, always pass the owning handle for coordination. Only the selected neutral contract, approved fixed Worker inputs and limited job metadata are available. Avoid checkpoint recovery, peer proposals and unfiltered overviews until the user explicitly authorizes reveal.

```json
{"op":"blind-begin","actor":"<own handle>","exploration":"E001","task":"T001"}
{"op":"context","actor":"<own handle>","level":"L2","task":"T001","blind":true,"workspace":"readonly"}
{"op":"blind-reveal","actor":"<own handle>","exploration":"E001","task":"T001","approved":true}
```

Only on user intent. Create `.ai/explore/<id>/` (e.g. `E001`). Establish a common `brief.md`: problem, user intent, hard constraints, relevant repo baseline/revision, success criteria, open questions. The model can distill discussion; user need not manually draft. Preserve the same input for both; no invented consensus. During blind phase, do not read the other's `gemini.md` / `astra.md`, debates, or incoming peer reasoning. Use a fresh session if prior exposure would spoil independence; report contamination rather than call it blind. Read-only repo research may run in parallel. Own proposal: recommendation, rationale, assumptions, alternatives, risks, verification. After user signals reveal, read both and focus on consequential differences; user controls rounds. Prefer evidence or a small prototype to repeated debate. Persist only approved material outcomes in the shared spec/decision log. Exploration directories are disposable.

When Gemini uses a background Astra Worker for the second proposal, follow [Asynchronous Astra review](worker.md) for submission, reveal and transfer of the originals to the comparison chat.
