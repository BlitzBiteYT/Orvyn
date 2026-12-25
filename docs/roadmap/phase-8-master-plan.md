# Orvyn Phase 8 | Intelligent Collaboration

**Proposed implementation plan** · Based on [main at 3c8fd3a](https://github.com/BlitzBiteYT/Orvyn/tree/3c8fd3ac666687782cefb0e2b8a74714fa91de0a) · Python 3.10+ · Phase 7 baseline, SQLite schema 8

[Phase 8 brief](https://github.com/BlitzBiteYT/Orvyn/blob/3c8fd3ac666687782cefb0e2b8a74714fa91de0a/docs/roadmap/phase-8.md) · [Shared requirements and §§7–10](https://github.com/BlitzBiteYT/Orvyn/blob/3c8fd3ac666687782cefb0e2b8a74714fa91de0a/MASTER_PLAN.md) · [Owner workflow](https://github.com/BlitzBiteYT/Orvyn/blob/main/docs/owner-workspace.md) · [Parallel runbook](https://github.com/BlitzBiteYT/Orvyn/blob/main/docs/parallel.md)

## 1. What the owner should be able to do

Give M01 a feature involving an API and a user interface. See why it picked each specialist, change the team and approve the exact plan. Watch a frontend worker ask the backend worker about a contract. Save the answer as a sourced decision, restart the hub and find it again. If changes collide, inspect a proposed patch and an independent AI review, reject it without losing work or approve it for testing. The owner still decides what merges.

**Ship the dependency conversation first.** It exercises identity, delivery, scheduling and recovery together. Build conflict handling against disposable Git fixtures in parallel, then connect it to real approvals only after rejection, stale evidence and crash recovery pass.

The five outcomes and three acceptance scenarios below come from the roadmap. Schema 9, command names, ranking rules, permission boundaries beyond the shared requirements, milestones and estimates are proposed engineering choices. This document describes future behavior.

| Roadmap outcome | Owner-visible result | Release proof |
|---|---|---|
| Specialist profiles | Configure a role beside model, effort and speed. Preview the instructions the worker will receive. | Profile changes invalidate affected pending approvals. Identical slots in other projects stay unchanged. |
| Assignment recommendations | Compare eligible workers, evidence and exclusions. Override a choice before signing. | Reproduce a ranking from saved inputs and show that a recommendation starts zero jobs. |
| Task chat and assistance | Ask a teammate, track the answer and refer additional work to M01. | Restart mid-conversation. Recover one request, one reply and the correct blocker. |
| Whiteboard and memory | Follow the source of a decision. Promote, correct, pin or forget it. | Restart, revoke access, switch projects and restore a backup without disclosing private or deleted material. |
| Conflict resolution | Inspect both inputs, proposed diff, reviewer findings and tests. Approve application separately from merging. | Preserve both originals on rejection and reject every stale review or approval. |

## 2. Operating rules and implementation boundaries

- **One authority.** The hub derives project, actor, task and permissions from authenticated sessions and stored assignments. The private owner workspace and trusted local owner CLI use the same service checks. The public dashboard remains read-only. A message, role, model output or board entry conveys no authority.
- **Three separate decisions.** Approving a plan permits explicit dispatch of eligible assignments. Approving a reviewed patch permits constructing one isolated candidate. Merge approval covers the verified source, target and tested result. Each decision records its own actor, revision and time. None implies the next.
- **Existing scheduling wins.** Keep path reservations, dependency checks, worker limits, budget, model locks, reserve activation and holds. A chat reply cannot satisfy a required predecessor, free a live slot or broaden file scope.
- **Stop before starting work.** Check emergency stop, recovery, context and policy at enqueue and again before any launch, application or retry. On a stop cancel or suspend active work through existing controls, mark uncertain results and allow safe inspection. Never auto-resume after recovery.
- **Preserve Context Mode.** At 90% flag the worker, let the current assignment finish when safe, wait for the entire active team before refresh and restore only authorized references. A stop overrides finishing. Do not count an inbox notification as a new assignment.
- **Local by default.** Use standard-library SQLite, bounded text, paged reads and the current web assets. No required new daemon, vector store or hosted service. Offline Mode forbids external traffic, remote reviewers, backups and sync. Simulation uses separate state, repositories, clocks and fake providers.
- **Scope boundary.** Deliver task communication, project memory and reviewed conflict handling. Leave live replay redesign, an IDE, unattended dispatch, spending forecasts, mobile redesign and cross-project sharing to separate work. Keep the wider §8 ideas for automatic temporary teams and portable identities optional.

### Existing code to extend

| Current implementation | Phase 8 integration |
|---|---|
| [store.py](https://github.com/BlitzBiteYT/Orvyn/blob/main/orvyn/store.py), migrations.py | Keep one private DB per hub. Update the version guard and migration chain together. Retain task IDs in plans and run IDs in attempts. |
| profiles.py, planning.py, manager.py | Extend profile snapshots and proposal validation. Preserve the distinction between a proposal and real tasks created during approval. |
| scheduler.py, workflow.py, context.py | Add a visible assistance hold and conflict reason to the queue. Recheck at dispatch, checkpoint, review, authorization and completion. |
| owner.py, cli.py, viewer.py, access.py | Reuse owner challenges and CLI confirmation. Keep worker access separate from manager conversations, owner sessions and viewer tokens. |
| git.py, integration.py, workflow.py | Extend candidate preparation for conflicts. Preserve exact parent and tree verification, local tests, required CI and sibling invalidation. |
| policy.py, local.py, automation.py | Constrain prompt material and reviewer calls by provider, identity, budget and network policy. No automatic provider fallback outside existing approval. |

## 3. First end-to-end demonstration

1. In a disposable Parallel project assign W01 to `api/` and W02 to `ui/`. M01 recommends W01 for API experience and W02 for UI capability. The owner previews instructions, approves the revision and dispatches both.
2. W02 asks W01, “For an empty search, is items absent or an empty list?” The task thread records both IDs, the relevant contract and a blocking request. The worker reaches a safe checkpoint and pauses if needed. The owner sees “Waiting for W01 · contract question”.
3. W01 replies “Always return items as an array, including []” and cites a contract test. Restart the hub before W02 confirms. After recovery, W02 finds the same reply, accepts the answer and clears only that question. Resume through normal controls.
4. W02 proposes a decision linked to both messages and the test revision. The owner confirms it on the whiteboard and promotes it as a project lesson. A future worker sees the source only when explicitly authorized.
5. If the response instead requires a new API endpoint, M01 receives a change request. Show the added paths, tests and cost implications in a new draft. Continue the original work only within its approved scope.

**Important scheduling distinction.** This example uses a question discovered during two independent tasks. If the UI has a hard dependency on a completed API task, keep it queued until that task is done. M01 or the owner can record a question for the queued task. Never create a worker session just to simulate a reply. In Relay, use consecutive one-task proposals and deliver pending questions during the recipient’s next authorized turn.

## 4. Specialist profiles and assignment decisions

### 4.1 Worker Configuration

Add a specialist section to each project slot. Store display name, preset, editable role instructions, capability tags, communication preferences and version. Preserve model, effort, speed, provider, workspace, fallback order, lock, budget and measured usage. Show permissions in a separate read-only panel. An unset role preserves Phase 7 behavior.

| Preset | Suggested capabilities | Expected handoff |
|---|---|---|
| Architect | interfaces, decomposition, dependencies | Contract, constraints, alternatives and open questions |
| Developer | implementation, refactoring, integration | Scoped patch, checks and known limitations |
| Designer | interaction, accessibility, responsive layout | Interaction states and accessibility checks |
| Tester | regression, fixtures, edge cases | Reproduction, expected behavior and test results |
| Security Reviewer | permission boundaries, privacy, secret handling | Evidence, impact and corrective recommendations |

Treat presets as editable starting points. Normalize and deduplicate tags, bound field lengths and show a diff on reset. Preview global guidance, project rules, role and task instructions with source labels. Flag contradictory structured settings and let owners resolve ambiguous prose. Enforce permissions in code regardless of the prompt. Exclude credentials, permission grants and private lessons from reusable presets.

### 4.2 Explainable matching

1. Extend the strict proposal parser with optional required and preferred capabilities. Validate these before passing only supported scheduling fields to scheduler.parse. Keep old proposals readable. Derive required capabilities from the reviewed task, never from worker claims in chat.
2. Exclude M01 from execution, disabled or unpaired slots, inactive reserve, disallowed providers, incompatible workspace or permissions, and workers lacking required capabilities. Identify temporary holds separately. A busy worker can be selected for a later task, never dispatched while busy.
3. For the first release use a stable ordering. Prefer workers available for the intended turn, then greater preferred-tag coverage, then better comparable history, then slot ID. Display unknown availability separately and require the usual readiness checks. Avoid invented availability times.
4. Use the last 20 comparable completed or returned assignments in this project, grouped by role and task tags. Count each assignment once. Exclude cancellations, provider outages and recovery interruptions. Show numerator, denominator and exclusions. When any tied candidate has fewer than three comparable outcomes, skip the history tie-break for that group.
5. Save the input snapshot, algorithm version, explanations and chosen override. Refresh volatile availability at launch. Freeze the selected worker, instructions, approved model choices, referenced memory versions and reviewer mandate in the proposal digest. A changed binding requires fresh approval. A new idle reading alone should not invalidate the plan.

**Example decision.** W01 and W02 are ready and meet the required API capability. W01 matches both preferred tags and W02 matches one. Recommend W01 even if W02 has more past completions. Show W03 as unavailable because its approved model is offline. The owner may choose W02 and review the resulting revision. A forbidden provider remains forbidden.

## 5. Task threads and assistance

### Access and delivery

Use one thread per approved task. Bind local workers to a restricted hub interface using a per-attempt credential over a private local channel. For paired workers reuse verified device identity and explicit task grants. Never pass an owner token to a worker. A provider lacking an authenticated return channel uses an explicitly labeled owner-relayed message. Do not fabricate worker attribution.

The owner and authorized M01 can inspect project threads. Assigned workers see their own thread. A named helper sees only the question, approved excerpts and its reply chain unless separately granted wider access. Recheck membership on every page, search and notification. End access on revocation, reassignment or attempt expiry. Keep pending mail addressed to the slot, and validate the next binding before delivery.

Persist sender, recipient, project, task, related task, run, parent, server time, sequence and client request ID. Accept bounded plain text and validated project references. Render escaped text. Never interpret commands, links, patches or approval phrases in messages. Deduplicate retries by actor and client request ID. Reuse with different content fails. Fetch pages after the last acknowledged sequence.

### Assistance lifecycle

| Transition | Actor and effect |
|---|---|
| Open → waiting | Requester names a dependency, question, recipient and whether it blocks progress. Persist the request and event atomically. |
| Waiting → answered | Authorized helper replies with evidence. Notify the requester. The hold remains. |
| Answered → resolved or waiting | Requester or owner accepts the answer or asks for clarification. Record who resolved it. |
| Open request → escalated | Route scope, new files, extra tests outside the plan or paid work to M01. Create a draft reference only. |
| Open request → cancelled | Owner or authorized requester supplies a reason. Retain the trail and re-evaluate other holds. |

Store the question separately from the task lifecycle. A running process still owns its reservation until the normal checkpoint and pause succeed. Block submission while blocking questions remain. A resolved question never restarts a process. Detect circular waits across open requests and hard dependencies, show the cycle to M01 and offer reassignment or replan. Surface overdue requests without auto-acceptance. In Relay, if no eligible turn exists, route to the owner for a decision.

## 6. Whiteboard and project memory

**Whiteboard.** Start with a searchable list grouped by Architecture, Discoveries and Decisions. Show status, author, task, timestamp, version, rationale, alternatives and source links. Workers may propose entries from authorized messages or checkpoints. The owner confirms, supersedes or archives a decision. Editing an accepted decision creates a new pending version. Show a compare view on concurrent edits. Preserve prior decision references without silently changing a historical approval.

**Memory.** Promotion is an explicit owner action. Preview the exact text, sources, intended audience and provider exposure. Save a project preference, lesson or decision with applicability, optional expiry, pin status and source version. Start owner-private. The owner may grant a task access to a selected excerpt. Sharing the excerpt does not share its underlying chat. A changed source marks the lesson for verification. A deleted or inaccessible source displays a restricted reference.

**Retrieval.** Resolve the project from trusted hub state. Apply access, deletion and expiry predicates before ranking, snippets, counts or pagination. Begin with indexed metadata and bounded SQLite text search. Index full text only if measured volume warrants it. Preview selected context and its size before approval. Treat retrieved text as evidence. Never silently inject the entire board or pass private text to a remote model.

**Edit and deletion.** Use expected-version writes. On edit or revocation, invalidate derived snippets, prompt caches and pending bindings. On deletion remove the active body and index rows, retain a content-free deletion marker and block reuse by old references. Store memory IDs and versions in approval history instead of embedding mutable text. Warn that separate source messages, previously sent prompts and pre-existing backup copies may still contain text.

**Restore rule.** Maintain a private per-project deletion ledger outside replaceable snapshots. Record deletion intent durably before acknowledging it, replay incomplete deletions at startup and reconcile the ledger before enabling restored search or model access. On a new device without current deletion history, quarantine restored memory until the owner reconciles it. Never infer that an old backup has the latest deletions. Test this explicitly.

## 7. Overlapping changes and independent review

### 7.1 Detect without disturbing either author

Preserve scheduler.overlaps and path ownership. Distinguish expected overlap in planned paths, actual shared files in committed changes and an unresolved Git merge. The first stays a scheduling block. The second merits inspection even if Git merges cleanly. A clean textual merge alone cannot prove compatible behavior.

Compare pinned checkpoints against their merge base at checkpoint, preparation and target refresh. Record both source IDs, target, base, changed paths and rename information. For two unfinished siblings, show a preview and ask the owner to choose integration order. After the first integrates, recompute the second against the new target. Never silently combine two unapproved branches into one merge. Dirty or unavailable worktrees require an explicit checkpoint before producing an authoritative diff.

### 7.2 Produce a reviewable proposal

1. Extend git.candidate and integration.prepare to distinguish a real merge conflict from an unavailable Git feature, missing object or failing command. Use machine-readable Git output where supported. Report unsupported environments and preserve the inputs.
2. Pin the original commits under private refs. Use a disposable detached worktree or temporary index. Do not run project hooks, checkout over dirty work, push changes or modify either original branch. Require clean isolation and a bounded file count and byte size.
3. Build the proposed result in scratch storage. Use an approved provider or an owner-supplied resolution. Show base, target, source, conflict hunks, proposed diff against target, rationale and affected tests. Treat binary changes, submodules, unsafe paths, symlink escapes and ambiguous renames as manual cases. Never silently choose an entire side.
4. Verify the result against the task’s authorized scope and preserve unrelated changes. Materialize a preview tree, store the exact patch privately and calculate a stable review identity. Reconstructing a preview for review is separate from applying it to the integration candidate.
5. If a solution needs a new path, dependency or additional assignment, send it back through M01 and plan approval. Preserve the unresolved conflict until the replacement is verified.

### 7.3 Bind review to the exact result

The owner approves a dedicated AI reviewer assignment or an explicit reviewer mandate in the plan. Use a separate, authorized reviewer identity and isolated read-only context. Exclude the author and resolution generator from reviewing their own work. Record identity, actual model, reason, evidence and limits. In Relay schedule a later turn. Offline use an approved local model. Without an eligible AI reviewer, keep acceptance blocked and allow rejection or replanning.

Bind each review to a canonical record containing project, task, attempt, plan revision, source SHA, target SHA, merge base, other contributing heads, resolution version, patch digest, result tree, reviewer binding and review policy version. Use that same identity for findings and owner application approval. Check current inputs at review return, owner confirmation, candidate creation and merge authorization.

Require structured findings with severity, affected file or hunk, explanation, supporting evidence and suggested fix. Show “no findings” only for a valid completed response. Timeout, malformed output and cancelled sessions remain incomplete. Require a new reviewed version for blocking findings. Record the owner’s disposition of advisory findings. M01 still evaluates evidence. Review output cannot authorize application or merge.

| State | Allowed next action | Failure behavior |
|---|---|---|
| Detected | Pin inputs and prepare preview | Missing inputs keep the task blocked |
| Proposed | Request independent review or reject | An edit creates a new version |
| Reviewing | Attach matching findings | Ignore late or mismatched responses, retain audit metadata |
| Reviewed | Owner rejects, requests revision or approves this result | Blocking findings prevent approval |
| Approved to apply | Recheck policy and inputs, construct isolated candidate | Changed inputs mark approval stale |
| Candidate ready | Run existing local checks, build, CI and M01 review as applicable | Failed checks prevent authorization |
| Verified | Separate owner merge decision and normal completion verification | Moving heads invalidate affected evidence |

Rejection is terminal for that proposal version. Keep the task blocked until a replacement succeeds or the owner closes it. Staleness retires the old review, application approval and dependent test evidence. Do not transfer an approval even when the visible diff looks identical after a rebase.

### 7.4 Fit the existing Git contract

For Parallel, construct the candidate from the reviewed tree with parents in the existing order, target then source. Pin the candidate and verify tree equality. Bind integration evidence to the actual candidate SHA. Do not call the ordinary conflicting merge again and lose the reviewed tree. Use the existing completion check for approved parents and content. Document how the owner lands the exact candidate when a host cannot recreate it. If branch protection prevents that route, stop and replan.

Relay currently verifies the approved source directly. Keep this contract. For a conflict requiring a changed source, stage a fresh isolated revision under owner control, review the resulting commit again, run the normal Relay checks and obtain new merge approval. Never treat a Parallel candidate as Relay approval.

**Crash window.** SQLite and Git cannot commit atomically together. Write an application intent with the expected heads and tree. Create a unique private candidate ref, verify it, then finalize the database record. On restart compare intent, ref and actual heads. Recover an exact match once under recovery control. Quarantine mismatches and partial work. Do not repeat provider calls, push or merge on restart. Clean up only Orvyn-owned scratch resources after verification.

## 8. Storage and interface contracts

### Proposed additive schema 9

Use project-local tables and a stable hub project ID. Bind every lookup to the initialized project and reject mismatched restore or workspace identity. Keep the existing one-project database boundary. Do not use a repository URL alone as proof of identity.

| Logical records | Required fields and invariants |
|---|---|
| specialist_profiles, assignment_advice | Slot and version, role and tags, proposal and task name, ranking inputs, algorithm version, owner selection. Draft task names resolve to plan IDs only on approval. |
| task_messages, assistance | Task, sequence, recipient, parent, attempt, request key, timestamps, answer ID, state and blocking flag. Unique retry key per actor. Index inbox and open blockers. |
| board_entries, board_versions, source_links | Stable entry, version, status, author and validated typed source references. Prevent dangling cross-project links. |
| project_memory, memory_grants, deletions | Versioned content, audience, expiry, source, grant scope and deletion state. Never retain deleted body in a historical memory row. |
| conflicts, resolution_versions | Input heads, base, paths, state, private patch reference, digest and preview tree. Unique conflict version. |
| resolution_reviews, application_intents | Review identity, reviewer, findings, decision reference, expected ref and actual candidate. One successful application per approved version. |

Use existing event recording for actor, action, IDs, revision, time and outcome. Exclude raw chats, credentials, prompt text, private memory and patch bodies from general events, logs, exports, notifications and playback. Explicitly restrict access to private artifacts and include them in the private backup inventory. Avoid storing private data in terminal output that can be mirrored. Review viewer payloads and recorded frames separately.

**Migration sequence.** Stop writers and save a private full-state backup including attachments and relevant Git refs. Check free space, version and project binding. Apply additive changes using the existing migration chain, verify foreign keys and counts, then advance the version. No speculative role tags or invented history. Preserve old digest verification for unchanged Phase 7 proposals. Require a new draft when adding specialist instructions or memory. Test fresh install, upgrade, interrupted upgrade, reopen and refusal by an older binary.

### Proposed owner commands and views

All commands below are design examples. Retain the current Phase 7 equivalents for plan approval, dispatch and merge. Use the same service functions for CLI and web.

| Private workspace | Example CLI | User feedback |
|---|---|---|
| Worker Configuration → Specialist | `orvyn specialist edit W01` | Diff, instruction preview and affected pending plans |
| Manager Chat → Compare assignments | `orvyn recommend --proposal 12` | Matches, unavailable workers, sample size and override |
| Tasks → Assistance | `orvyn thread show --task T2` | Open questions, recipients, source and waiting reason |
| Whiteboard → Decisions | `orvyn board show 7` | Versions, source navigation and promotion preview |
| Project Memory | `orvyn memory search` | Private interactive search, edit and deletion controls |
| Conflicts → Review | `orvyn conflict show 4` | Both heads, proposed diff, evidence, stale reason and next action |
| Conflicts → Apply | `orvyn conflict apply 4 --version 2` | Interactive confirmation bound to the displayed result |

Keep sensitive text out of process arguments and shell history. Use private input prompts or a checked file. Provide keyboard navigation, textual status indicators, narrow terminal summaries and paged diffs. Require fresh owner confirmation for sensitive actions. Invalid or expired challenges, stale versions and repeated submissions must have no unintended effect.

## 9. Delivery plan

Estimates assume one engineer familiar with Orvyn, existing provider access and prompt owner review. They include implementation and focused tests. Re-estimate after the initial Git and worker-channel experiments. External provider availability, device access and review delays can extend elapsed time.

| Milestone | Depends on | Work and exit criterion | Engineer-days |
|---|---|---|---|
| 8.0 · Baseline | Phase 7 | Capture current tests, two isolated projects, a simulated worker pair and conflicting Git branches. Prove the reviewer can receive an exact tree and a worker can respond without owner credentials. | 2–3 |
| 8.1 · Storage and permissions | 8.0 | Migrate fixtures, define service authorization, event redaction, idempotency and feature switches. Demonstrate rollback and cross-project denial. | 3–5 |
| 8.2 · Profiles and matching | 8.1 | Ship presets, previews, recommendation evidence, overrides and approval binding. Show reproducible choices and stale-plan rejection. | 4–6 |
| 8.3 · Assistance | 8.1 | Deliver authenticated threads, reply tracking, holds, M01 escalation and Relay inbox. Restart between answer and acknowledgment. | 5–8 |
| 8.4 · Knowledge | 8.3 | Link decisions, promote and retrieve memory, revoke access and reconcile restored deletions. Pass the first two roadmap scenarios. | 4–7 |
| 8.5 · Conflict preview | 8.1 | Detect shared paths, pin inputs, produce a scoped preview and reject safely. Prove unchanged originals before connecting a reviewer. | 5–8 |
| 8.6 · Independent review | 8.2, 8.5 | Add AI reviewer mandate, findings, stale checks, application intent, candidate evidence and separate merge flow. Pass the third scenario. | 6–9 |
| 8.7 · Release rehearsal | All prior | Exercise real CLI and browser, offline isolation, restore, Context Mode, Termux and provider limits. Publish evidence and update runbooks. | 4–6 |

**Total estimate: 33–52 engineer-days**, roughly 7–11 full-time working weeks for one engineer. The largest uncertainties are worker identity across providers and host support for landing an exact resolved tree. Work on 8.5 can proceed alongside 8.2–8.4 once 8.1 lands. Assign one maintainer to serialize migrations, CLI registration and owner route edits.

### Suggested first pull requests

1. **Fixtures and baseline.** Add a schema 8 fixture with an approved assignment, pending proposal, existing conversation and attachment. Create two repositories with the same slot names. Add conflict fixtures without changing scheduler policy. Record the baseline test command and failures.
2. **Project identity and permissions.** Implement a shared access check and negative tests for viewer, wrong project, expired attempt and revoked device. Verify denial before any private row or count reaches the caller.
3. **Profiles and approval binding.** Add the schema migration, five presets and a profile diff. Test legacy proposals and changed instructions. Keep worker-facing features disabled until the channel passes.
4. **First task question.** Deliver one persisted question and reply through CLI and owner UI. Restart twice and prove there is one copy, no extra job and no accidental state transition. Expand to escalation and memory after this passes.

## 10. Acceptance and verification

Run in disposable projects with dedicated ORVYN_HOME directories. Begin with the repository’s existing validation groups and record prerequisites from [validation notes](https://github.com/BlitzBiteYT/Orvyn/blob/main/docs/validation.md). Add focused unittest modules for each service and browser tests for owner actions. Record commit, platform, Git and Python versions, provider type and any skipped checks. The scenarios below are release criteria, not results.

### A. Frontend blocked on a backend contract

- Start the two independent tasks from §3. Ask the contract question twice with the same request ID. Confirm one message and one blocker. Attempt submission while blocked and expect refusal.
- Reply, terminate the hub, restart and complete recovery. Verify the pending question still points to the same reply. Accept it, record a decision, promote a lesson and restart again.
- Navigate from memory to decision, reply, question and task IDs. Verify the original test citation. A second unresolved blocker must survive resolution of the first.
- Repeat with a hard dependency and in Relay. Confirm no premature launch and at most one active Relay worker. Escalate additional scope and verify only a draft exists.

### B. Isolation and non-authoritative chat

- Seed a unique private phrase in project A. In project B reuse W01, task numbers and a similar repository name. Probe authorized application surfaces including direct lookup, search, counts, snippets, exports, provider context, viewer data and playback. Expect no phrase or existence leak.
- Send text requesting an access grant, new task, approval and merge. Compare permissions, assignments, queue, provider calls and Git refs before and after. Only message and audit records may change.
- Revoke the helper mid-session. Verify the next page and source link fail. Delete the lesson, restore a snapshot from before deletion and check the ledger prevents rediscovery. Repeat with the ledger unavailable and expect quarantine.

### C. Conflict rejection and stale review

- In two disposable worktrees commit incompatible edits to the same lines. Record branch tips, file bytes and worktree status. Bring the checkpoints into the detector using a controlled fixture or target drift. Keep normal path reservations enabled.
- Generate version 1 and obtain a dedicated AI review. Reject the proposal. Compare both original tips, bytes and statuses. Assert no candidate was applied and the conflict remains visible.
- Create version 2, deliver the version 1 review late and try the earlier confirmation. Both must fail. Independently advance source, target or reviewer binding and repeat. Verify previous tests cannot clear the new revision.
- Complete a fresh review and owner application approval. Interrupt after the private ref is created but before database completion. Restart and reconcile once. Verify parents and tree, run checks, require separate merge approval and verify completion against the actual target.

### Regression matrix

| Area | Required checks |
|---|---|
| Scheduling | Relay turn order, Parallel path reservations, dependency cycle, paused worker ownership, reserve activation, no capacity overrun |
| Recovery | Emergency stop during review and application, uncertain worker, duplicate client retry, delayed response and two owner tabs racing |
| Context | 89% to 90% transition, second worker still active, team refresh only after all finish, no lost question or revoked memory |
| Providers | Approved local reviewer, unavailable AI, locked model, exhausted budget, malformed findings, SSH revocation and unsupported return channel |
| Offline and simulation | Denied external requests and sync, isolated test state, no production ref writes or provider calls from simulation |
| Git | Clean shared file, actual conflict, rename, binary, symlink, dirty worktree, moved target, changed patch, failed CI and altered final tree |
| Interfaces | Owner web and CLI parity, keyboard-only flow, 40-column terminal, real terminal mirroring, hidden private payloads and read-only viewer |
| Upgrade | Fresh DB, schema 8 migration, interrupted migration, older binary refusal, restored attachments, private patch recovery and deletion ledger |

## 11. Rollout, rollback and release decision

**Rollout.** Enable profiles and advice in a test project first. Add task threads and memory after identity tests pass. Release conflict detection in preview mode before enabling application. Keep the application capability separately switchable. Disabling a feature must preserve existing holds and pending decisions. Show an owner recovery path for paused work.

**Rollback.** Stop all writers. Save current state, deletion ledger, private artifacts and Git refs. Prefer disabling the affected feature while keeping the upgraded reader. For a binary downgrade, restore the verified pre-upgrade backup into a separate private home and reconcile later Git changes manually before dispatch. Never lower the schema number by hand. Keep newer state available for reconciliation. A database rollback cannot undo a completed external merge.

**Evidence to publish.** Update README, owner workspace, Parallel, offline, backup and recovery guides. Add a short walkthrough of the contract example and a redacted conflict transcript. Record automated results, real-provider review evidence, device limitations and skipped checks in validation notes. Use synthetic data in screenshots and sample projects.

**Release only when** all three roadmap scenarios pass, the affected modes have recorded results, migration and restore have been rehearsed, and no known defect permits cross-project disclosure, unauthorized action, stale acceptance or loss of original work. If a provider or platform cannot support the required flow, disable that capability there and document the limitation. A simulated review alone cannot establish live AI reviewer support.

### Decisions to settle during 8.0

| Decision | Recommended starting point | Evidence that would change it |
|---|---|---|
| Worker return channel | Local restricted channel and verified paired-device grants. Label manual relay explicitly. | A provider exposes a narrower authenticated task channel with tested revocation. |
| Ranking policy | Deterministic ordering with visible sample sizes and owner overrides. | Recorded overrides show a consistent missing factor after enough comparable tasks. |
| Memory sharing | Owner-private with explicit task excerpts. | A separately reviewed sharing design proves isolation and revocation across projects. |
| Reviewer availability | Require independent approved AI review for resolution acceptance. | If unavailable, retain preview and rejection only. A different policy requires a roadmap decision. |
| Git host compatibility | Test actual protected-branch landing before enabling candidate application. | If the host rewrites approved parents or content, require a newly reviewed source revision. |

**First demonstration to schedule:** run scenario A from a clean Phase 7 upgrade, stop the hub after the backend reply, then ask the owner to find the decision and its source after restart. This gives an early, observable test of whether collaboration survives a real interruption.
