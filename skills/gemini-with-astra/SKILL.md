---
name: gemini-with-astra
description: Explicitly initialize, inspect, upgrade or recover Gemini–Astra collaboration in a local Git project. Initialized projects use their own resident rules for everyday work.
---

# Gemini with Astra

Resolve paths relative to this Skill. Requires Git and Python 3.9+. Read the release with `python -B scripts/setup.py --version`. Codex identifies as ASTRA and Antigravity CLI (agy) as GEMINI.

## Installation and project setup

Installing this package and initializing a checkout are separate requests. On explicit project setup, inspect the intended primary Git root, status and existing rules. Use `python -B scripts/setup.py init --root <primary> --mode local` for local-only collaboration files or `--mode private` for versionable project rules and documentation. Clarify the choice if necessary. Before using `--allow-global-bridge`, explain the exact files and get explicit permission. Preserve existing rules, settings and edits.

Use `python -B scripts/setup.py status --root <primary>` for static diagnostics. A generated project owns its own copy. Check the installed features before relying on a newer protocol. On first setup, upgrade or discovery problems, verify in fresh chats in both CLIs with the printed probe, withholding the expected code. Existing chats can explicitly reload rules. Report actual verification separately from static checks.

## Existing projects

Preview an upgrade with `python -B scripts/upgrade.py --root <primary>`. Include `--rollback` to preview restoring the backup instead. Explain differences, backups and any drift. Apply the selected operation with `--apply` only after user approval and pausing writers. Keep ambiguous legacy messages pending until the user identifies the recipients. See [recovery](assets/protocols/recovery.md).

## Everyday work

Start ordinary tasks directly in project context. Use the initialized project's resident entry and its protocol index only as needed. If the user explicitly chooses the bundled coordinator for an older compatible checkout, consult [the matching topic](assets/PROTOCOL.md) and run `python -B scripts/coord.py --root <checkout>`. Use the existing project's manifest to resolve template paths and preserve its data.
