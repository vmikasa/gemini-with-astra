# Main-session mailbox

When the user designates this chat as a main, [register](runtime.md) if needed and call `mailbox-bind` with its own handle. One main per CLI per project. Use the returned policy. The user can change it by describing the desired behavior. Binding, unscoped notices and syncing are dedicated requests outside ordinary L1. Omit level for those actions, then return to the prior context. Window focus alone triggers nothing. In blind work wait for explicit reveal.

## Choose how to prepare a push

- **on-demand** (new default). During ordinary work keep no automatic outbox. On “推送到信箱” use `mailbox-status` for the selected scope, compare the peer's last sent topics with visible discussion and attributable artifacts, then pass complete `updates` to `mailbox-push`. Cover all visible relevant turns. Identify missing history or an uncertain baseline. Git differences alone establish neither authorship nor user approval. Share no private exchanges or unconfirmed theories as facts.
- **staged** (including existing v0.2 bindings). Before ending each writable turn, stage only material changes using `mailbox-note` with `automatic:true`. Use a stable topic and a complete current account of the evidence, impact and open decisions. Distinguish independent items even in the same file. Push outstanding drafts when asked. Fill any known gaps within the authorized scope first.
- **off**. Stop automatic recording and delivery. If specifically requested, use `one_shot:true` on a single push. Preserve earlier drafts. For a temporary chat preference pass `policy_override` on each note and push. Use `mailbox-policy` for a persistent setting on this sending side.

```json
{"op":"mailbox-bind","actor":"<own handle>"}
{"op":"mailbox-policy","actor":"<own handle>","policy":"staged"}
{"op":"mailbox-note","actor":"<own handle>","automatic":true,"key":"edit-1","level":"L2","task":"T003","topic":"figures/01.svg","kind":"change","body":"Use the final figure at figures/01.svg. v3 replaces the earlier draft.","supersedes":true}
{"op":"mailbox-status","actor":"<own handle>","workspace":"readonly","level":"L2","task":"T003"}
{"op":"mailbox-push","actor":"<own handle>","key":"switch-1","updates":[{"topic":"source-units","kind":"finding","body":"The source table labels time in ms. Check units before reuse."}]}
```

Each update carries its own original scope (`level`, `task` and optional `ws`) or omits those for an independent notice. A push includes all prepared scopes and addresses the opposite main only. Omit `updates` to send just the drafts. Use a fresh key per new note or push. Retry a lost response with the same key and identical inputs. A pending state means there was no open peer. Designate the other main, then send the retained drafts. Report what was delivered, empty or still pending.

Use `change` for state, `decision` with the user's confirmation source, `finding` for observations, `proposal` for attributed ideas, `question` for outstanding issues and `withdrawal` for corrections. Only a complete replacement state may set `supersedes:true`. Preserve conflicting conclusions. Within pending drafts the latest change to a topic replaces the earlier one.

## Check without accepting

“查看信箱” authorizes a summary of this main's direct notices and selected task/stream. Other scopes show IDs and counts. Use `mailbox-inbox`, with level and task only for a selected scope. Use the returned `next_offset` as `offset` for more. Open a specific original with `view:full` and its delivery ID. Use `view:history` for originals including archived deliveries. Legacy `mailbox-check` defaults to full pending messages.

```json
{"op":"mailbox-inbox","actor":"<own handle>","workspace":"readonly","level":"L2","task":"T003"}
{"op":"mailbox-inbox","actor":"<own handle>","workspace":"readonly","level":"L2","task":"T003","view":"full","delivery":"<delivery ID>"}
{"op":"mailbox-seen","actor":"<own handle>","level":"L2","task":"T003","deliveries":["<displayed delivery ID>"]}
```

Only after displaying the selected updates in a writable chat, record Seen on those IDs. In strict read-only use no receipts. After actually handling a delivery, [acknowledge](delivery.md) with a durable outcome. An unscoped acknowledgement requires `level:L2` and `explicit_notifications:true`. These actions never grant task ownership or user acceptance.

To replace an occupied slot, get explicit user approval and repeat bind with `replace` set to the old public ID. Push unsent notes first or obtain permission for `carry_pending:true`. The original author's attribution survives. Already delivered mail stays with its original recipient until an approved transfer.
