# Gemini with Astra · v@RELEASE@

Use project context silently for ordinary work. Read only the relevant topic. Paths in examples use the project root. The project's helper is `@COORD@`.

| User intent | Reference |
| --- | --- |
| Understand the project, locate evidence, publish confirmed facts | [Project](protocols/project.md) |
| Register an address, select scope, inspect coordinator JSON | [Runtime](protocols/runtime.md) |
| Hand over work, choose roles, track progress | [Handoff](protocols/handoff.md) |
| Send a message, inspect a delivery or acknowledge an outcome | [Delivery](protocols/delivery.md) |
| Designate a main, push or check updates | [Main-session mailbox](protocols/mailbox.md) |
| Develop independent proposals, seal or reveal | [Exploration](protocols/exploration.md) |
| Verify delivery, request rework, distinguish acceptance | [Review](protocols/review.md) |
| Delegate an asynchronous review or file production | [Worker](protocols/worker.md) |
| Correct direction or exchange clarifications | [Steer](protocols/steer.md) |
| Branch an Astra review | [Fork](protocols/fork.md) |
| Resume, transfer, isolate worktrees or migrate old messages | [Recovery](protocols/recovery.md) |

Send one UTF-8 JSON object to `python -B @COORD@ --root <checkout>` on stdin. Use the current chat's private handle for authenticated operations. In a read-only workspace include `"workspace":"readonly"` on every call.
