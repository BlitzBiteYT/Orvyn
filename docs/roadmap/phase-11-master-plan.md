# Orvyn Phase 11 — Autonomous Development

**Master plan for implementation and release review**
Prepared against [main at 0baa233](https://github.com/BlitzBiteYT/Orvyn/tree/0baa233bd22518a0ae698292bd19abc4de5f5a0d) following the Phase 10 merge.

[Phase 11 roadmap](https://github.com/BlitzBiteYT/Orvyn/blob/0baa233/docs/roadmap/phase-11.md) · [Shared requirements](https://github.com/BlitzBiteYT/Orvyn/blob/0baa233/MASTER_PLAN.md#shared-requirements-for-phases-814) · [Operations](https://github.com/BlitzBiteYT/Orvyn/blob/0baa233/docs/operations.md) · [Provider automation](https://github.com/BlitzBiteYT/Orvyn/blob/0baa233/docs/provider-automation.md) · [Develop](https://github.com/BlitzBiteYT/Orvyn/blob/0baa233/docs/develop.md)

## 1. What the owner should be able to do

Give Orvyn a goal, approve a precise amount of work, and leave it running within a time window. On return, the owner should see what changed, which tests ran on which code, how much capacity was used, why work stopped and which decisions remain theirs.

Five outcomes define Phase 11.

1. **Goal Mode** turns an objective into reviewable milestones, tasks, dependencies and measurable completion criteria.
2. **Overnight Mode** admits only approved work during an explicit window. Every launch and retry must still be eligible when it starts.
3. **Worker management** activates the smallest useful subset of the approved team and retires only idle capacity. Context refresh waits for the whole active team, including outstanding tests.
4. **Automatic verification and repair** tests each completed assignment, diagnoses failures, retries within limits and stops when authority or evidence runs out.
5. **Review and reporting** bind quality gates to the current candidate, draft documentation and deliver an evidence-backed handoff.

### Recommended release decisions

These are proposed implementation choices. The roadmap, shared requirements and existing owner controls remain authoritative.

- Begin with one armed goal revision per project and a single non-recurring overnight window. Add recurrence only after proving restart and deduplication. Keep existing task schedules working for unrelated tasks.
- Make the first real unattended path a managed local turn in an isolated worktree with an approved verification runner. Support other connectors according to demonstrated capabilities.
- Keep integration, pushing branches, opening pull requests, publication, release and permission changes behind their existing owner controls. A run can end successfully at **Ready for owner review**. Show **Merged** only after separate approval and verified integration.
- Default to zero automatic repairs, one active worker and cooperative pause at the deadline. The owner can approve larger limits within project policy. Start every existing installation with autonomy disarmed.
- Build the job controls needed for enforcement now. Leave historical cost analytics, rate catalogues, forecasts and model comparisons to [Phase 12](https://github.com/BlitzBiteYT/Orvyn/blob/0baa233/docs/roadmap/phase-12.md).

## 2. First complete walkthrough

Use a disposable project with an order summary page. The owner enters “Make the checkout total accurate and readable on phones.” M01 drafts the following plan.

| Milestone | Assignment | Allowed changes | Evidence required |
| --- | --- | --- | --- |
| M1 · Correctness | W01 updates rounding | `src/totals` and `tests/totals` | Exact-cent fixture and regression suite pass |
| M2 · Presentation | W02 fixes clipping | `ui/summary` and `tests/layout` | Layout check passes at 390 × 844 and a screenshot is available |
| M3 · Integration | Validate both changes together | Disposable candidate only | Combined build, required CI and documentation review |

The owner approves two concurrent workers, one repair per task, a 90-minute maximum run and the specific commands. The one-time window runs from 22:00 to 23:30 in Asia/Manila on the selected date. M1 and M2 are independent. M3 waits for both verified results and any publication steps required by the integration workflow.

1. At 22:00 the hub claims the window once. It reserves W01 and W02 against separate paths and verifies each launch again at the provider boundary.
2. W01 returns a scoped result. Its first test fails on half-cent input. W02 is still testing. W01 reaches 90% measured context. Orvyn records the team, continues the already authorized checks and holds new work.
3. After both results and required handoffs are verified, only flagged sessions rotate. If a required checkpoint still needs publication, the owner sees the exact blocking action. No new model call is used to establish that fact.
4. In the fully eligible fixture, W01 gets its one approved repair. The focused check and regression suite pass on the revised tree. The earlier failure remains visible. M3 prepares the combined candidate when prerequisites permit.
5. At 23:30 no new assignment or repair starts. The report separates verified results, outstanding publication or CI, documentation proposals and pending merge approval. A second fixture deliberately fails the repair and shows the failed gate and exhausted allowance.

**First demonstration target:** the same story must work with deterministic local fixtures, a real Git repository, a real test command and an injected clock. Use a controlled provider adapter so the test cannot contact a paid account.

## 3. What is already in main

| Existing implementation | Reuse | Phase 11 gap |
| --- | --- | --- |
| `orvyn/manager.py`, `planning.py`, `owner.py` | M01 planning, canonical proposals, snapshot review, hold gesture, PIN and approval transaction | Include milestones, limits, test definitions and autonomy permissions in the reviewed revision |
| `scheduler.py`, `workflow.py`, `relay.py` | Task dependencies, paths, priorities, Relay and Parallel slots, claims and worktrees | Associate work with a goal and prevent alternate start paths from bypassing its limits |
| `windows.py` | Zoned windows, recurrence, due work, reservations and launch validation | One approved occurrence must govern multiple assignments and bounded retries |
| `operations.py`, `access.py` | Stop scopes, duration and usage controls, repair exhaustion, permissions | Persist total run limits, outstanding reservations and reasons for refusing launches |
| `automation.py`, `native.py`, `cloud.py` | Provider identity, launch, retrieval, cancellation and uncertain results | Define which steps each connector may finish unattended and where a human must intervene |
| `context.py` | Captured teams, occupancy flags, manager lock, checkpoint verification and session rotation | Keep returned assignments in the barrier until their required automatic checks settle |
| `develop.py`, `devrunner.py`, `devchild.py` | Private snapshots, approved arguments, isolation, timeouts and revocable processes | Execute verified worker snapshots under a durable run grant. Current Develop jobs require a browser session |
| `git.py`, `integration.py`, `resolutions.py` | Scope checks, candidate construction, exact CI and build evidence, conflict review | Connect automatic test evidence to the current assignment and invalidate it precisely when inputs change |
| `documents.py`, `reporting.py`, `timeline.py` | Planning documents, reports, notification routing and sanitized replay | Produce reviewable documentation changes and a reconciled run report |
| `store.py`, `migrations.py`, `backup.py`, `simulation.py` | Hub lease, SQLite writes, recovery holds, schema 11, backup and simulation | Persist run state across crashes without restoring authority to execute |

Three existing boundaries need explicit treatment. The current scheduler consumes an occurrence for one task. The managed connector can return a local tree awaiting human publication. Develop tests are private owner jobs whose lifetime follows the browser. The implementation must address all three before advertising unattended completion.

## 4. Goal Mode and approval

### Drafting

Add **Goals** to the private owner workspace. Accept an objective, constraints, desired deliverables, allowed paths, workers, deadline and acceptance criteria. Let the owner draft manually, ask M01 to propose a plan, or import a validated data-only document. All three paths use the same validation and review.

Each milestone has a stable ID, title, expected outcome, required tasks, dependencies, evidence requirements and a completion rule. Tasks retain their existing IDs and attempt history. Show the dependency graph and an accessible list. Reject cycles, missing prerequisites, duplicate IDs, unsupported actions and criteria that lack a test or named human reviewer. Serialize overlapping paths under existing rules. Show a warning when milestones cannot fit within the proposed capacity.

### What approval covers

| Field group | Freeze in the reviewed snapshot |
| --- | --- |
| Identity | Project identity, target branch and starting commit, goal ID, revision number, parent digest and approved task revision |
| Work | Milestones, task dependency graph, allowed paths, forbidden changes, acceptance rules, approved instructions and shared material digests |
| Team | Eligible identities and slots, connector and workspace, permitted model settings, explicit fallback choices, reserve use and concurrency |
| Actions | Retrieve, create private checkpoints, run named tests, diagnose, repair and draft documentation. Show each separately |
| Verification | Executable and arguments, working directory, environment identity, fixture versions, timeouts, expected outputs and required gates |
| Limits | Window and zone, end policy, absolute deadline, elapsed time, worker and test capacity, maximum provider calls, repair allowance, spending rules and telemetry requirements |
| Decisions | Which failures end only one task, which pause the whole run, and which actions always return to the owner |

Store an immutable canonical snapshot and digest. Present the exact proposed revision and a human-readable diff against its predecessor. Revalidate project identity, target, attachments, permissions, connector support and current policy inside the approval flow. Bind the timed challenge to this digest and the current hub lease. Record the approving actor and time.

**Approve plan** authorizes the reviewed work. **Arm window** enables its execution at the approved time. The owner can perform both in one explicitly labelled confirmation. A normal task approval, a calendar entry or a manager response alone cannot arm a goal.

### Changes after approval

Saving a changed milestone, test, scope, model policy, budget or approved window creates a new revision. Atomically mark the previous authorization superseded, invalidate its queued launches and retries, withdraw unclaimed offers and put the goal on hold. Preserve all completed evidence and outstanding cost reservations. Request a safe handoff from running workers. Use emergency cancellation immediately if authority was revoked or work is unsafe.

Show which evidence is still reusable and why. An edited draft cannot silently inherit approval. Cancelled edits that never became a revision leave the existing plan unchanged. A tighter live safety policy takes effect immediately. Relaxing a policy cannot enlarge a signed-off allowance.

## 5. Overnight Mode and reliable dispatch

### Run states

| State | Meaning and allowed transition |
| --- | --- |
| Draft / Awaiting approval | The owner may revise or reject. No dispatch |
| Approved / Armed | Approval exists. Only an armed occurrence can become eligible |
| Running | Validated assignments, tests and authorized repairs may proceed |
| Draining | The window ended or the owner requested a pause. Collect existing results and stop admitting new work |
| Held | Record every applicable reason, such as stale approval, context, budget or missing evidence. Clearing one reason leaves the others intact |
| Recovering | Reconcile uncertain effects under the existing recovery hold. New provider launches and replacements stay blocked |
| Ready for review / Blocked / Stopped / Completed | Persist the terminal report for this occurrence. A later run gets its own identity and cannot reset task-level limits |

Keep a run’s outcome separate from a task verdict and a milestone’s completion. An occurrence can end with two successful assignments, one blocked gate and no merged work.

### Scheduling rules

Reuse local wall-clock schedules with an explicit IANA time zone. Persist the resolved UTC start and end, original local times and zone. Include the start and exclude the end. Follow the existing daylight-saving rules for missing and repeated wall times. A missed window stays in history. Resume from sleep by checking the current instant and all holds again.

Give every occurrence a unique identity based on schedule and resolved start. A goal occurrence owns many child operations. Keep the existing single-task occurrence semantics unchanged. Prevent overlapping task schedules from competing for an armed goal’s work.

Use the earliest applicable limit among the approved end, maximum run time, per-attempt duration and project caps. Use monotonic timers while live and durable UTC deadlines across restarts. Treat clock uncertainty as a hold. Never extend time by restarting.

- **Finish** lets already started work return within its remaining hard limits. Collect the result. Defer a newly required test or repair if the authorization window has closed.
- **Pause** requests a cooperative checkpoint and records incomplete work. A missing provider response remains uncertain. Never mark the task successful from a checkpoint alone.
- **Emergency stop** persists first, blocks new work, withdraws offers, revokes affected tests and requests provider interruption. Record confirmed and unconfirmed stops separately.

### One authorization path

Implement a shared service, provisionally `orvyn/autonomy.py`, called by the existing scheduler, CLI, owner API, remote claim, managed launch, retry and replacement paths. Avoid a second scheduler racing `windows.service`.

1. Resolve the goal, current revision, occurrence, task, attempt, worker, provider and requested action on the hub. Ignore client-supplied claims of eligibility.
2. Check lease, recovery, stop scopes, revocation generation, approval digest, window, task state, dependencies, paths, worker permission, context barrier, connector capabilities and remaining capacity.
3. In one short write transaction reserve the exact task, slot, budget and operation identity. Reuse an existing result for a repeated request. Commit the intent before contacting a provider.
4. Immediately before the external effect, repeat the checks using fresh state. If anything changed, invalidate the reservation safely. Keep approval and cancellation responsive while external commands run.
5. Persist the provider reference and observed result. Reconcile by the original operation key after connection loss. If the provider cannot prove whether work started, mark it uncertain and require owner resolution. Never retry merely because a reply timed out.

Use one durable action key per logical attempt and one per gate execution. Two scheduler ticks, duplicated callbacks, manual double-clicks and competing hub processes must produce at most one effective launch. A stop followed by an immediate clear must never revive previously queued work.

## 6. Worker management, context and resource limits

### Capacity

Compute available worker capacity from the minimum of approved concurrency, current mode, hub and project caps, eligible worker identities and available host resources. Subtract active work, pending offers and unfinished reservations exactly once. Keep a separate limit for test processes so a large build cannot exhaust the host while the hub is collecting results.

Start workers only when a ready task has a compatible idle slot. Keep the existing priority and path checks. Use a stable tie-breaker and show queue reasons. Retire an idle controller after a configurable grace period only when it has no active turn, reserved task, pending offer, uncollected result, test, local work awaiting preservation or context obligation. Releasing a controller must preserve its worker identity, history, repair count and verified handoff.

Relay remains single-worker. Parallel uses W01–W04 within configured limits. M01 retains its management role. R01 remains subject to activation and pairing rules. The first release should leave R01 unavailable for scheduled starts until that path has explicit support. Scaling cannot create accounts, borrow another user’s seat or silently change provider or model.

### Context barrier

At the configured threshold, capped at 90%, capture the active team in the same transaction as the first flag. Extend participation through result retrieval and required verification. Tie each test obligation to its originating attempt before releasing the worker from active status. Otherwise a refresh can occur between a provider finishing and a test starting.

Allow captured work to finish. Already authorized checks belonging to the captured batch may complete while the context hold is active, subject to stops, recovery and deadlines. Block new assignments, repair calls, replacements and unrelated launches. If a deadline prevents verification, leave the obligation visibly incomplete until a newly authorized window or explicit owner resolution.

A failed test is a settled result. It does not make the task successful. A paused, unverified or ambiguous result cannot satisfy the barrier. Reuse `context.advance` for checkpoint verification, M01 lock checks and rotation of flagged sessions only. Store durable completion evidence so a restart or lower occupancy reading cannot discard the batch.

### Budget enforcement

Track elapsed run time, per-attempt duration, active workers, concurrent tests, provider calls, repair starts and any configured usage or spending limits. Include manager diagnosis and documentation calls when they consume resources. Reserve before launch and reconcile only once using provider evidence. Release unused capacity after a confirmed outcome. Keep uncertainty reserved until reconciled.

For example, with 500 cents approved, 340 confirmed and 100 reserved, 60 remain. Two workers requesting 50 each must race through a single transaction. Only one can reserve. If no defensible maximum cost or enforceable provider limit exists, block the requested hard monetary guarantee and explain why. Never translate elapsed time, context occupancy or subscription percentage into currency.

Respect the existing five-minute freshness rules for configured account and spend readings. Warn during preflight when an overnight run would stall after the last manual reading expires. Offer a shorter window, a supported metered connector or an owner-reviewed change to the plan. Never drop a cap automatically. Show unknown and estimated figures separately.

## 7. Automatic testing and bounded repair

### Connector contract

| Connector | First supported behavior | Hold condition |
| --- | --- | --- |
| Managed local App Server | Execute one approved turn, retrieve its exact result tree, run isolated source checks and retain evidence | Missing result, unverifiable checkpoint, unsupported resumption or required human publication |
| SSH paired worker | Offer and observe authorized work, verify the assigned device’s returned checkpoint and test when available | Unclaimed offer, disconnected identity, ambiguous return or no supported unattended execution |
| Manual or tmux | Preserve normal operator workflow and automatically verify an authenticated completed handoff | A screen, process exit or silence cannot prove completion |
| Cloud | Observe and retrieve through supported APIs where already authorized. Record local proof of the returned tree | Uncertain launch, missing external ID, cancellation requiring provider action or unavailable source |
| Offline | Run deterministic fixtures and supported local checks with prepared dependencies. Preserve existing restrictions on scheduled connectors | Any operation requiring external traffic, remote backup, automatic sync or unsupported local provider control |

Expose a capability summary before approval. A goal requiring an unavailable action cannot be advertised as fully unattended. Show the first expected manual intervention in the run preview.

### From a worker result to test evidence

1. Match the returned result to project, task, active attempt, starting commit, branch and provider reference. Verify scope, including untracked files, deletions and both ends of renames. Reject unexpected types and outside paths.
2. Freeze the verified tree. Distinguish a private result awaiting publication from a published checkpoint. Where the existing workflow requires a branch checkpoint, retain the manual publication hold until verification succeeds.
3. Extract reusable process supervision from Phase 10. Give automation a narrowly scoped, expiring hub grant bound to one approved test profile, operation and tree. Never persist browser tokens or grant the owner terminal to a background worker. Changing or revoking the profile invalidates queued tests.
4. Launch in a fresh isolated environment. Use approved argument arrays, fixtures and resource limits. Deny access to hub credentials and outside network traffic. Fail closed where isolation is unavailable. Keep the interactive owner Test Centre and autonomous evidence distinct.
5. Persist the test identity, profile digest, source tree, commit if available, environment, start and end, exit status, duration, redacted bounded output and failure category. Show the originating revision on every result. Ignore duplicate callbacks and quarantine late evidence from superseded attempts.
6. On a passing source result, advance only to the next permitted review step. Rebuild and test the combined candidate independently. A private draft, screenshot or passing worker statement cannot satisfy CI.

### Failure decision table

| Observed result | Next action |
| --- | --- |
| Reproducible, in-scope assertion or build failure | Record the failing gate and relevant evidence. Ask M01 for an in-scope correction if authorized. Recheck every limit before launching a repair |
| Same failure signature or equivalent patch repeats | Record one alternative approach if still useful and authorized. Escalate persistent repetition early |
| Infrastructure unavailable, test environment broken or runner interrupted | Preserve the result as infrastructure failure. Permit only explicitly budgeted infrastructure retries on the identical tree |
| Missing permissions, new dependency, expanded scope or major design decision | Pause the affected work and show a proposed revision for approval |
| Unknown launch, unverifiable cancellation or conflicting results | Hold execution, retain reservations and reconcile the original operation |
| Stop, deadline, exhausted allowance or missing budget evidence | Suppress retries. Report the specific binding control and next owner action |

### Repair accounting

Preserve the existing `operations.failed` and `operations.exhausted` contract. The initial failing verification opens repair tracking. It consumes no repair. The project ceiling is three repairs after that original failure. A goal or worker policy may reduce this allowance. Record repair starts independently so an interrupted paid call cannot be repeated for free.

Group multiple failed assertions from one verification cycle into one failure decision. Count each logical repair once. A repair must identify the failed test, diagnosis, changed files, previous and new tree, and proposed correction. Rerun the failed check first, then the complete required regression set. A focused pass followed by a regression failure is one unsuccessful repair.

Persist counters across handoffs, reassignment, context rotation, sleep, backup and recovery. A renamed successor task must carry forward the same unresolved defect history. Never let a fresh window or M01 intervention silently reset limits. Apply bounded backoff with a durable next-eligible time. Disallow any delay that would cross the approved deadline. Stop only the affected dependency chain unless a global hold or the reviewed plan requires stopping everything.

## 8. Quality gates, documentation and the morning report

Keep one evidence table in the owner UI with a row per requirement and a visible reason for every blocked gate.

| Gate | Required proof | When to invalidate |
| --- | --- | --- |
| Scope and provenance | Verified attempt, base, worker result and allowed paths | Any changed attempt, scope or source identity |
| Source checks | Approved test profile passed on the immutable result tree | Tree, command, fixtures or environment changed |
| Integration | Existing required CI and build evidence for the exact task, run, head, target and candidate | Head or target movement, rebuilt candidate or revoked evidence |
| Human review | Required reviewer verdicts, resolved conflicts and no unresolved major decision | New changes, obsolete review or changed approval |
| Documentation | Reviewed proposal or recorded reason no update is required | Documentation inputs or affected code changed |
| Merge | Current approvals, no blocking holds and final evidence recheck | Any intervening change before integration |

Extend `integration.require_evidence` and the existing merge path. A target change invalidates the candidate even if the task head is unchanged. Retain reusable source evidence only when all its inputs match. If the owner accepts a documentation patch into the candidate, re-evaluate affected gates on that new tree. Keep the project health score informational.

Generate documentation proposals from verified diffs, test evidence and the approved goal. Suggest a changelog entry, usage changes, configuration or migration guidance and rollback notes where relevant. Present a patch in Develop for review. Respect protected paths and keep private instructions, credentials and terminal transcripts out of generated material. Additional model use needs explicit budget and permission. Support a local template fallback.

### Example morning report

> **Checkout reliability · Window closed · Owner review needed**
> Two assignments returned. One passed verification. One is blocked. No changes merged.
> **W01** passed the rounding fixture and 42 regression tests after one repair.
> **W02** failed the 390 px layout check on its revised tree. Its single approved repair is exhausted. The combined build is waiting on M2.
> **Resources** used 67 of 90 elapsed minutes before work became blocked, two peak workers and four worker turns. Monetary cost is unavailable.
> **Decision** review the failed screenshot and choose whether to narrow the requirement, authorize a revised plan or close the task.

The report is illustrative. Production entries link to the exact result, previous attempts, diff, failure output, limits and decision history. Generate a snapshot on hold, window close, recovery, completion and owner request. Deduplicate notifications by occurrence and outcome. External channels receive only approved minimal summaries. Full actions stay in the authenticated hub.

## 9. Storage and recovery

Propose schema 12 if it remains the next available version. Keep the existing plan, attempt, provider, repair, check and integration records authoritative. New tables link them into an approved goal.

| Proposed record | Essential fields and constraints |
| --- | --- |
| `goals` and `goal_versions` | Stable goal ID, immutable body, parent, digest, linked plan revision, target and approval state |
| `milestones` and task links | Revision, dependency edges, acceptance rules, task lineage and gate references |
| `goal_grants` | Actor, approved digest, capability scope, window policy, time, revocation generation and reason |
| `goal_runs` | Unique schedule occurrence, goal version, lease, start and end, active holds and terminal outcome |
| `goal_actions` | Unique operation key, task, attempt, worker, external reference, state, timestamps and reconciliation result |
| `goal_reservations` | Operation, scope, unit, reserved amount, actual amount, evidence identity and settlement status |
| `goal_checks` and `goal_repairs` | Run, task lineage, tree, profile, gate, failure signature, sequence, linked evidence and retry time |
| `goal_reports` | Immutable report snapshot, evidence references, redacted summary, documentation patch reference and pending decisions |

Index the due queue, current holds, open reservations, active attempts and evidence lookups. Use database uniqueness for claims and settlements. Keep Git, model calls, test execution and report generation outside long write transactions.

On a hub restart, fence old controllers by lease and inspect unfinished operations. A recorded intent without a receipt requires reconciliation unless the adapter proves no execution occurred. Persist completed work and outstanding obligations before allowing an explicit resume. An owner clearing recovery cannot implicitly approve a new plan, clear a stop or replenish a budget.

Backups retain evidence, spending obligations, repair history and unresolved actions. Strip active execution grants, session secrets and reusable launch tickets. Restore disarmed under recovery hold. Require fresh authorization and reconciliation before scheduling resumes. Test upgrades from schema 11 with both clean and interrupted state. Retain the matching pre-upgrade backup for downgrade.

## 10. Owner controls and implementation order

In the workspace, add **Goals**, **Run preview**, **Live run** and **Reports**. Keep Stop visible even during a long operation. Show the next eligible action, remaining time and resources, pending decisions and the reason each worker is running or waiting. Provide keyboard navigation, compact layouts, text status and a low-refresh view.

Proposed CLI commands are `orvyn goal draft`, `goal review`, `goal approve`, `goal arm`, `goal status`, `goal pause`, `goal resume`, `goal disarm` and `goal report`. These are new interfaces to implement. Keep the established `orvyn stop all` and recovery commands authoritative. Public dashboard and replay receive only sanitized read-only projections.

### Delivery milestones

Estimates assume one experienced engineer, the current Linux test environment and one supported managed connector. Each milestone includes tests. External provider certification and waiting for owner review are outside the estimate.

| Milestone | Depends on | Engineer-days | Exit evidence |
| --- | --- | ---: | --- |
| 1. Provider and scheduler feasibility | Phase 10 | 4–6 | Deterministic clock, disposable Git fixture and capability matrix prove where automated work must pause |
| 2. Goals and revision approval | 1 | 6–9 | Schema migration, dependency validation, approval diff and immediate invalidation pass |
| 3. Overnight scheduling | 2 | 7–10 | Multiple tasks share one occurrence. Duplicate ticks, clock shifts and closed windows cannot add launches |
| 4. Capacity, budgets and recovery | 3 | 7–11 | Concurrent reservation race, stop during launch and crash reconciliation pass |
| 5. Automated verification and context | 2, 4 | 8–12 | Isolated checks run against actual returned trees. The 90% barrier includes a slow test |
| 6. Diagnosis and repair | 4, 5 | 6–9 | Focused retest, regression, repeated failure escalation and persistent ceilings pass |
| 7. Integration, documentation and reporting | 5, 6 | 6–9 | Stale candidate rejected. Owner sees reviewable documentation and a reconciled report |
| 8. Pilot and release audit | All | 6–10 | Installed-package walkthrough, migration and recovery rehearsal, mode matrix and audit report complete |
| **Total** | | **50–76** | **Approximately 10–15 working weeks** |

### First three pull requests

1. **Prove the lifecycle.** Add a fake provider that can finish, stall, return twice or lose its receipt. Pair it with a real Git fixture and controllable clock. Write the three roadmap acceptance scenarios before enabling dispatch.
2. **Store and approve the goal.** Add migration, validation, canonical snapshots, approval diff, revocation and read-only status. Demonstrate that an edited milestone invalidates every pending operation. Keep automatic launches disabled.
3. **Run one bounded occurrence.** Connect one approved goal, one managed worker and one isolated test. Exercise stop and recovery. Deliver a report with exact evidence before adding automatic repairs or worker scaling.

## 11. Acceptance and pre-merge audit

### Mandatory roadmap scenarios

| Scenario | Procedure | Required proof |
| --- | --- | --- |
| A. Approval invalidation | Approve and arm M1, reserve a task, edit the milestone before provider start, then fire the timer and try alternate start paths. Repeat with an unapproved goal | Zero new provider calls, stale reservation invalidated, visible revision diff, fresh approval required. A schedule alone grants nothing |
| B. Stop during retry | Fail a real test, queue a repair and stop immediately before launch. Repeat after provider acceptance but before receipt persistence. Restart under recovery and replay duplicate callbacks | No duplicate task, replacement, retry or scheduled launch. Original operation remains traceable. Uncertain spending stays reserved and clearing one hold leaves the others effective |
| C. Context and exhaustion | Flag W01 at 90% while W02’s test is running. Return one result first. Finish both, verify handoffs, then fail the final allowed repair | No early refresh. Only flagged sessions rotate once. The blocked report names the gate, exact revision, attempted fixes, consumed allowance and next decision |

### Additional gates

- Race two workers for the last slot, last permitted provider call and final spending allowance. Repeat after a crash between reservation and launch. Verify exactly one winner and one settlement.
- Test end-exclusive boundaries, overnight date changes, daylight-saving gaps and folds, missed windows, repeated ticks, host sleep, both end policies and a stop followed immediately by clear.
- Reject unsupported connectors, stale credentials, revoked test commands, missing quota readings, path escapes, unauthorized worker replacements and an unverified claim of completion.
- Move the source or target during testing and again immediately before merge. Verify correct evidence invalidation. Confirm the old candidate cannot be merged.
- Repeat with Relay, Parallel, Context, Offline, paired workers and an unavailable remote. Check real terminal mirrors, Phase 8 conflict review, Phase 9 replay and Phase 10 editing, terminal and restore behavior. Ensure a Develop test alone never approves integration.
- Verify that simulation uses disposable state and produces zero external calls. Seed fake secrets and inspect reports, logs, exports, playback and notification payloads. Test owner expiry and every mutation with viewer credentials.
- Build and install the wheel on Python 3.10 and a current supported Python. Test the lightweight Termux surface and disabled execution where isolation is unavailable. Record every skip, limitation and provider fixture in the audit.

### Rollout and rollback

Ship opt-in switches for planning, timed execution, automatic tests, repairs and capacity changes. First run in simulation. Then use a disposable project with one worker and no retries. Expand to two workers and one repair only after the stop, context and recovery drills pass. Finally run a supervised overnight pilot with owner-approved limits and an independently verified backup.

To roll back, disarm future occurrences, persist a stop, reconcile providers and reservations, preserve evidence and disable autonomous execution. Keep manual review and reporting accessible. For a binary downgrade, stop all writers and restore the matching earlier schema and code. Reconcile any external work completed after the backup before reopening dispatch.

**Merge decision.** Require all three mandatory scenarios on an installed build, verified recovery without duplicate effects, a complete permissions matrix, evidence that current-revision gates block stale integration, and a report that reconciles every attempt and reservation. Unapproved execution, lost work, duplicate billing risk, premature context refresh, false success or a stop that can be bypassed blocks release.

**Definition of done.** An owner can approve a bounded goal, leave the hub unattended, return to a trustworthy account of what happened and decide what to do next without reconstructing the night from terminal logs.
