# Asynchronous Astra Workers

## Choose destination and evidence

Delegate only on request. Honor the user's destination or established project preference. Ask once when the choice between an existing main and a fresh Worker is unclear. Use [handoff](handoff.md) for an existing chat. If its address is ambiguous or a backend unavailable, report the issue before changing routes. A request to make files does not grant wider project access.

For a new Astra Worker from GEMINI, follow the user's goal and [write a neutral brief](handoff.md#brief-for-either-agent). Give the problem, evidence boundary, confirmed constraints and completion criteria. Attribute optional ideas. Leave the investigation and approach to the Worker.

| Evidence allowed | Analysis or design | File delivery |
| --- | --- | --- |
| Investigate the project | Explorer, `kind:explorer` with `roots` | `kind:artifact` with the same roots |
| Given materials only, or blind | Packet, `kind:review` with `files` | `kind:artifact` with only those files and no roots |

Honor explicit restrictions on execution or file creation. ASTRA can request a fresh GEMINI Packet using `worker_agent:GEMINI`. Report its actual backend limits. Old requests without a kind remain Packet reviews. Blind work must use fixed evidence. Never include a peer proposal in blind inputs. Do not start a Worker in a strictly read-only coordination workspace.

## Submit once

Use the requesting chat's private handle and the selected L2 task and optional `ws` on every operation. If explicitly asked to delegate before a task exists, [register](runtime.md) and create a scoped task for the issuer to deliver. A Worker needs no session registration or ownership. Send one JSON request to `@COORD@`.

```json
{"op":"worker-submit","destination":"worker","kind":"explorer","level":"L2","actor":"<own handle>","task":"T001","key":"audit-1","brief":"Independently explain the change between runs. Cite evidence and uncertainties.","roots":["experiments","src","README.md"]}
{"op":"worker-submit","destination":"worker","kind":"artifact","level":"L2","actor":"<own handle>","task":"T001","key":"plots-1","brief":"Compare the five runs. Preserve the source units and inspect each PNG.","roots":["experiments","src"],"output_goal":"Five publication figures, each in editable SVG and previewed PNG."}
{"op":"worker-submit","destination":"worker","kind":"review","level":"L2","actor":"<own handle>","task":"T001","key":"packet-1","brief":"Audit only the supplied protocol.","files":["study/protocol.md"],"blind":true}
```

- **Packet** freezes the brief and up to 128 UTF-8 files (1 MiB total). There is no implicit import of chats, mail, task text or project files.
- **Explorer** needs 1–32 project-relative file or directory grants. Choose the smallest authorized set. Use `.` only for explicit project-wide authority. Its read-only tools list, search, page through text and view PNG/JPEG. Do not grant confidential material. Hidden or redirected paths, coordination state and recognized credentials are excluded. Common dataset and weights stores require narrower explicit grants, and selected binary formats require named files. Never assume all secrets can be recognized. Any supplied initial files must also be within the grants. Investigation alone authorizes no experiments, installs or network lookup.
- **Artifact** allows isolated Python execution. Supply either a concrete `output_goal` so the Worker chooses portable filenames, or exact `deliverables` such as `["waveform.png","waveform.svg"]`. Fixed `files` can include binary inputs. When roots are granted the Worker can also import selected sources as snapshots with `project_import`. Use returned input names to disambiguate identical basenames.

## Progress, cancellation and delivery

Return the job ID, destination and scope immediately. Let the user continue other work. Reuse the same key and arguments for a retry. Only the issuer in the original scope can access a job.

```json
{"op":"worker-status","level":"L2","actor":"<own handle>","task":"T001","job":"<returned W-id>","workspace":"readonly"}
{"op":"worker-result","level":"L2","actor":"<own handle>","task":"T001","job":"<returned W-id>","workspace":"readonly"}
{"op":"worker-cancel","level":"L2","actor":"<own handle>","task":"T001","job":"<returned W-id>","approved":true}
```

Status reports observed activity without reasoning text. Use [Steer](steer.md) for authorized direction changes. Cancel only a user-approved active job. An unconfirmed supervisor has stopped reporting for an unknown reason. Never automatically resubmit a failed, cancelled or unconfirmed job. [Fork](fork.md) is limited to supported review points.

Retrieve results after explicit reveal for [independent proposals](exploration.md). Save the issuer's own proposal before reveal. Preserve `original_review` or `original_report` verbatim with the job ID. Attribute later commentary separately. For project access check `exploration.files` and `changed_sources`, report missing evidence and flag drift before relying on a result. Completion alone grants no acceptance, integration or message acknowledgement.

Each new Artifact job has `.ai/worker-runs/<issuer>/<job>/` under the primary state root. Use paths from its receipt, including legacy locations. `inputs/` contains immutable snapshots, `work/` holds generation code and intermediate files, and `outputs/` holds final files. Check the manifest, source paths, sizes and SHA256 before promotion. Each final PNG/JPEG requires a preview of those exact bytes via `job_view`. Edits invalidate previews. A receiving main can integrate chosen files only with separate authority and a conflict check.

The tools `job_generate`, `job_read` and `job_view` operate on a job's files. Generation uses a temporary Linux filesystem with read-only runtime and inputs. Only bounded, flat filenames from /job/work and /job/outputs are collected. A failed generation keeps the submitted generator and prior successful drafts. Never execute the generator on the host as a fallback.

Windows needs WSL2 with a trusted Ubuntu-compatible distribution (`ASTRA_WSL_DISTRO` defaults to Ubuntu). The Linux runtime needs a merged /usr, bubblewrap with user namespaces, util-linux, coreutils and Python 3. The coordinator needs Pillow for previews. Budget up to 128 inputs, 8 MiB each and 32 MiB total. Each generation accepts up to 128 KiB of Python source and returns up to 128 work/output files, 8 MiB each and 32 MiB combined. Exact output contracts accept 1–64 names. Report unavailable dependencies before suggesting alternatives.
