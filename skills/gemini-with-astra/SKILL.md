---
name: gemini-with-astra
description: Explicitly initialize, diagnose or upgrade a project for local Gemini–Codex collaboration on user request. Initialized projects use their resident rules. Ordinary tasks do not trigger initialization.
---

# gemini-with-astra · v0.2.1

Resolve script paths relative to this Skill. Requires Git and Python 3.9+ standard library. Use Python with -B to avoid bytecode files. Determine the active CLI host. Codex is ASTRA and Antigravity CLI (agy) is GEMINI, including after a model switch.

## Project setup

On explicit request only, inspect the intended Git root, existing rules and Git status. Choose private (rules and protocol may be committed) or local (excluded collaboration files). Ask if the mode is unclear. From the primary checkout use `python -B <skill>/scripts/setup.py init --root <repo> --mode private` or `--mode local`. Preserve user rules. For a local bridge explain the exact user-level paths and obtain separate consent before adding `--allow-global-bridge`. Never create a project, change global settings or launch a second CLI implicitly.

For diagnostics use `python -B <skill>/scripts/setup.py status --root <primary>`. Report static findings. Run the activation probe printed by the script in fresh CLI conversations in the same project; withhold the expected code. Discovery and natural-language behavior require actual CLI verification. Existing chat context cannot be reset by an upgrade.

## Existing projects

Replacing this Skill updates installed templates. A v0.1.1 project requires an explicit project upgrade. Run `python -B <skill>/scripts/upgrade.py --root <primary>` for a read-only preview. Identify drift and the backup location. After user approval and quiescing old writers, repeat with `--apply`. Back up and preserve old inboxes. Classifying a legacy entry under a task does not authorize delivery. An administrator can inspect selected entries and resolve them only after the user identifies exact recipients. Unknown entries remain Legacy Pending. See the protocol for scoped commands.

## After initialization

For “这是本项目的主会话”, “推送到信箱” or “查看信箱”, follow “Main-session mailbox” in `assets/PROTOCOL.md`. Older initialized projects may have generated helpers and resident rules that predate these commands. When explicitly using this updated Skill in such a chat, load the mailbox instructions from its `assets/RESIDENT.md` and use the bundled `scripts/coord.py --root <checkout>` if the project coordinator lacks `mailbox-bind`. Each designated main needs the updated instructions to stage changes across turns.

This local development build on v0.2.1 includes the optional read-only review Worker. The v0.2.1 release tag predates this feature.

For review delegation in either direction, honor the user's choice of existing peer session or fresh Worker. Ask once if unspecified. For a Worker or a correction, read “Asynchronous Astra review” and “Steer and scoped suggestions” in `assets/PROTOCOL.md`. Use the generated project coordinator if its sibling `worker_control.py` exists. Older v0.2.1 projects can use this Skill's `scripts/coord.py --root <checkout>` with their existing state.

When the user asks to branch an Astra review, read “Fork an Astra review” in `assets/PROTOCOL.md`. Use the bundled coordinator if the project's generated copy lacks `worker_fork.py`. Show the parent, boundary, inheritance and branch question before starting the child.

When Gemini is asked to delegate file production to a fresh Astra Worker, agree on inputs and deliverable filenames and use “Astra artifact Worker” in `assets/PROTOCOL.md`. Check that the selected coordinator has a sibling `worker_artifacts.py`; for older projects use the bundled coordinator. Ordinary review submissions keep their read-only behavior. Image delivery requires Pillow in the coordinator Python. Script execution uses bubblewrap on Linux or in WSL2 on Windows.

Each new CLI chat asks for L1 / L2 + task / L3 + predecessor unless already specified. Selection belongs to the current chat. Ordinary L1 work needs no session registration and never reads inboxes, including project broadcasts. Reopen or explicitly reread newly generated rules in already open chats. Use the copied project runtime and protocol for subsequent work.
