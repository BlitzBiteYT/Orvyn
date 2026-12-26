# Orvyn | Master plan

**Product and engineering specification · MIT · Phases 1–14**

[Operations runbook](docs/operations.md) · [Provider runbook](docs/provider-automation.md) · [Parallel Mode runbook](docs/parallel.md) · [Current CLI](README.md) · [Shared Relay setup](docs/shared-relay.md) · [Validation notes](docs/validation.md)

> This is the product specification. The original roadmap covers Phases 1–6. The [Phase 7 owner workspace](docs/owner-workspace.md) is now on main. Use the README and runbooks for commands supported by the current implementation.

## Proposed roadmap

Phase 8 implements Intelligent Collaboration. See its [detailed plan](docs/roadmap/phase-8-master-plan.md) and [release audit](docs/phase-8-audit.md). Phase 9 adds [Living Hub session replay](docs/dashboard.md#session-replay). See the [implementation plan](docs/roadmap/phase-9-master-plan.md) and [pre-merge audit](docs/phase-9-audit.md). Phase 10 adds the [private development environment](docs/develop.md). See the [implementation plan](docs/roadmap/phase-10-master-plan.md) and [pre-merge audit](docs/phase-10-audit.md). Phase 11 adds [Goal and Overnight Modes](docs/goals.md). See the [implementation plan](docs/roadmap/phase-11-master-plan.md) and [pre-merge audit](docs/phase-11-audit.md). Phase 12 adds [Usage and Cost Intelligence](docs/insights.md). See the [implementation plan](docs/roadmap/phase-12-master-plan.md) and [pre-merge audit](docs/phase-12-audit.md). Later phases describe future work. Their acceptance checks are targets for implementation.

| Phase | Plan | Owner outcome |
| --- | --- | --- |
| 8 | [Intelligent Collaboration](docs/roadmap/phase-8.md) | Coordinate specialists and review their decisions. [Implementation guide](docs/collaboration.md) |
| 9 | [Living Hub 2.0](docs/roadmap/phase-9.md) | Follow live activity and replay handoffs. |
| 10 | [Built-in Development Environment](docs/roadmap/phase-10.md) | Edit, preview, test and restore changes. |
| 11 | [Autonomous Development](docs/roadmap/phase-11.md) | Run approved work unattended within limits. |
| 12 | [Usage and Cost Intelligence](docs/roadmap/phase-12.md) | Compare usage and control spending. |
| 13 | [Mobile Experience](docs/roadmap/phase-13.md) | Review plans and manage work from a phone. |
| 14 | [Ecosystem](docs/roadmap/phase-14.md) | Reuse teams and manage apps, skills, plugins, MCP tools and automations in Orvyn Connect. [Detailed master plan](docs/roadmap/phase-14-master-plan.md) · [Implementation preview](docs/connect.md) |

### Shared requirements for Phases 8–14

- Keep the public dashboard read-only. Authenticate owner actions, enforce permissions on the hub and record decisions. Only explicit owner approval of the current plan authorizes dispatch.
- Emergency stops and recovery holds override schedules, retries and new assignments. At 90% context, flag the worker, let it finish its assignment and wait for the entire active team before refreshing. Never override a stop to finish work.
- Offline Mode must prevent external traffic, remote providers, remote backups and automatic sync. Keep simulation isolated and redact secrets from logs, exports and playback.
- Preserve Parallel, Relay and Context modes, real terminal mirroring and lightweight Termux operation. Test each change against the affected modes and document platform limits.

## Navigation

- [01. What Orvyn does](#01-what-orvyn-does)
- [02. First release acceptance test](#02-first-release-acceptance-test)
- [03. Architecture and hosting](#03-architecture-and-hosting)
- [04. Team and owner approvals](#04-team-and-owner-approvals)
- [05. Terminal experience and setup](#05-terminal-experience-and-setup)
- [06. Planning and research](#06-planning-and-research)
- [07. Project documents and memory](#07-project-documents-and-memory)
- [08. Worker coordination](#08-worker-coordination)
- [09. Parallel and Relay execution](#09-parallel-and-relay-execution)
- [10. Context Mode](#10-context-mode)
- [11. Session continuity](#11-session-continuity)
- [12. Handoffs and session history](#12-handoffs-and-session-history)
- [13. Sign-in and usage](#13-sign-in-and-usage)
- [14. Private dashboard](#14-private-dashboard)
- [15. Security and emergency stops](#15-security-and-emergency-stops)
- [16. Schedules and recovery](#16-schedules-and-recovery)
- [17. Git, testing and releases](#17-git-testing-and-releases)
- [18. Reports and project health](#18-reports-and-project-health)
- [19. Providers and offline operation](#19-providers-and-offline-operation)
- [20. Hub implementation contracts](#20-hub-implementation-contracts)
- [21. Distribution and roadmap](#21-distribution-and-roadmap)
- [22. Acceptance test matrix](#22-acceptance-test-matrix)
- [23. Release checks and references](#23-release-checks-and-references)

## 01. What Orvyn does

Orvyn coordinates software projects from Termux or another terminal. You describe a goal, approve a plan, watch the actual sessions side by side and decide whether to merge the result. The hub remembers where each worker stopped.

### Operating decisions

- One active hub on Termux, a computer or a VPS. A dedicated AI manager proposes the plan, delegates approved work and reviews results. Four workers execute tasks. The sixth Business seat stays in reserve.
- Owner approval is required for every proposed plan, every major change and every merge. All actions go through the authenticated hub. The private web dashboard mirrors actual terminal screens.
- By default, 90% context flags a manager or worker session for replacement after the entire current batch finishes. The worker continues. Native compaction can make room while the team works.
- Request usage for one or all connected accounts on demand. Keep selected recordings until explicitly deleted.
- Planning Mode creates an approval-ready roadmap. Project priorities and owner-defined roles guide assignment. Workers can talk directly or through M01.
- Project memory stays local with encrypted backups. Failed builds receive up to three automatic repair attempts. Themes and notification destinations are configurable.
- M01 chooses models, assigns workers and decides when to request peer review. The owner can override model and assignment choices.
- One-time and recurring schedules run approved work. After an unexpected shutdown the hub restores its records and waits for owner approval before resuming.

### Implementation status

| Phase | Status |
|---|---|
| 1 · Relay pilot | [Implemented](https://github.com/BlitzBiteYT/Orvyn/commit/2df29ca222c189814885a01e7c09694a0704f39c). A single-owner workflow supports plan approval, Codex CLI or manual work, Git verification, recovery, review and a read-only terminal monitor. |
| 2 · Shared Relay | [Implemented in v0.2.0](https://github.com/BlitzBiteYT/Orvyn/commit/5d75f1bd5c8943eea2b204985c81145fb6117b99). Restricted SSH pairing, on-demand usage requests, role checks and handoffs are available. Local tests used simulated Codex profiles. Live Business account and Cloud validation remains open. |
| 3 · Parallel pilot | **Implemented for local validation.** Opt-in priority queue, scope and dependency holds, isolated attempts, recovery, PR checks and combined candidate verification. [Local acceptance](docs/validation.md) uses simulated CI. Two live Cloud runs and a remote combined build still require pilot evidence. |
| 4 · Provider automation | **Implemented for local validation.** Authorized Codex App Server turns, capability-checked experimental Cloud CLI dispatch, result retrieval, cancellation and recovery, on-demand limits, persistent handoffs, team Context Mode and dashboard status. [Validation](docs/validation.md) separates client inspection and simulated jobs from the outstanding live Business pilot. |
| 5 · Operations | **Implemented and audited locally.** Schema 5, one-time and recurring windows, persistent global and worker stops, encrypted multi-destination snapshots and recovery, scoped grants, audit levels, budgets, health reports, themes, notification routes and restricted mobile SSH controls. See the [operations runbook](docs/operations.md) and [validation evidence](docs/validation.md). |
| 6 · Extensions | **Implemented and audited on phase-6 for local validation.** Schema 6, [permissioned plugin protocol 1, local Ollama projects, Git recovery and isolated simulation](docs/extensions.md), [Python distributions, GitHub installer, Linux executable, diagnostics and signed updates with rollback](docs/distribution.md). See [validation and open release gates](docs/validation.md). |
| 7 · Owner workspace | [Implemented for local validation](docs/owner-workspace.md) and [audited](docs/validation.md#phase-7-audit) on phase-7. Schema 8, persistent manager conversations, model and effort controls, team presets, resumable files, revision-bound owner approval and guarded dispatch. [Validation and limitations](docs/validation.md#phase-7-owner-workspace) cover the Codex fixture and local Ollama run. |

**Six-phase audit on phase-6.** [Findings, tests and remaining release gates](docs/final-audit.md) distinguish locally exercised milestones from the wider proposed roadmap. The branch adds exact Relay completion, stricter approval and snapshot checks, [private revision files](docs/planning.md), early context preparation and search, a narrow-terminal selector and a read-only dependency map. One project per hub and whole-team refresh remain deliberate operating limits.

**Phase 6 audit.** [Audit evidence](docs/validation.md#phase-6-audit) covers offline test and exact-commit enforcement, verified checkpoint history, worktree checks, network-isolated runners, plugin permissions, installer safety and rollback bound to the previous application and its encrypted snapshot.

**Phase 6 boundaries.** Offline mode is selected at initialization. Git and test runners require the Linux network filter. The trusted Ollama daemon must run on loopback with cloud disabled. File proposals and integration are owner-operated. There is no automatic synchronization. Plugins use declarative metrics and notifications. Managed updates require an independently trusted public key and an approved digest. The only standalone target exercised is Linux x86_64. Physical Termux and other architectures remain unverified. No public release or official update channel has been issued.

The hub tracks one project per state directory. Relay defaults to one active assignment. Parallel Mode starts at two slots and supports up to four. See the [runbook](docs/parallel.md). [Provider automation](docs/provider-automation.md) is opt-in. A worker confirms the isolated environment and publishes the assigned branch. When supported, Orvyn dispatches once and monitors by task ID. Cloud cancellation and publication require operator action. The dashboard keeps actual tmux content separate from provider observations.

**Operations boundaries.** One project per hub. Only approved tasks can be scheduled. Stops, uncertain runs and recovery take priority. Pauses and stopped recovery outcomes preserve pending team refreshes until a verified result, explicit handoff resolution or closure. Paired devices can report a verified return during recovery while dispatch stays blocked. Interrupted backup deliveries are tracked per destination. The dashboard only monitors. Mobile commands use separate restricted SSH keys. Cloud cancellation and checkpoint pauses can require operator confirmation. API spending comes from explicit billing readings. Live providers, remote backup destinations and physical Termux devices still require deployment validation.

**Current Context Mode scope.** A hub default of 90% and worker overrides apply to the active project. Manual flags and validated managed-turn observations hold the entire running batch. Verified handoffs and owner recovery release the hold. Only flagged Orvyn session IDs rotate. The next approved provider launch creates a fresh conversation for a refreshed worker. Manager and external sessions support manual flags. The default 80% warning starts a checkpoint recheck. Fresh samples of the same run, model and session can produce a time estimate. Automatic Cloud occupancy, arbitrary TUI introspection and cross-project scheduling remain unavailable.

## 02. First release acceptance test

**First milestone** — Demonstrate a complete project run from a goal entered in Termux to a reviewed change, including a real terminal view, verified checkpoint and owner-approved recovery.

Proposed exercise for a small test repository. Use M01 and one worker in Relay Mode so the owner can verify each step. Expand to parallel execution after this works.

| Step | What the owner can verify |
|---|---|
| 1. Plan | Ask M01 to add a small CLI feature with a test. Review the generated roadmap. Reject the first draft and verify that no worker starts. |
| 2. Approve | Approve the revised plan. Confirm the hub records its revision, task ID, worker, model, branch and starting commit. |
| 3. Watch | Start one authorized Codex task. Open the private dashboard on a phone. Confirm the worker's CLI matches the actual terminal. Label any separate Cloud job by its real status. |
| 4. Save | Push an intermediate commit with a failing test. Verify the remote SHA and record the failing command and next action. |
| 5. Recover | Interrupt the hub and restart it. Confirm the recovery report identifies any still-running task and waits for approval. After approval, reconnect or resume from the verified commit without duplicate work. |
| 6. Review | Finish the change, rerun the test and collect the result. M01 reviews the diff. Verify that a merge requires a separate approval for the current commit. |

Capture the plan revision, run reference, checkpoint SHA, test output and approval history as evidence. If a provider operation requires manual action, label that step in the pilot report. A simulated feed cannot establish that live Cloud integration works.

**First technical check** — With a small test repository, verify that a signed-in worker can start from a specified commit, publish a recoverable change, and resume it in a fresh Cloud task. Check model choice, environment isolation, concurrency and usage signals separately. Keep the manual workflow available for unsupported operations.

### What counts as a pass

The owner can trace one task from a rejected draft through approved work and recovery to a reviewed commit. No unapproved launch, duplicate attempt or stale merge approval occurs. Retain a short evidence report, including any operator-assisted steps.

## 03. Architecture and hosting

One hub owns project state. The AI manager proposes actions. The hub checks permissions, approvals, budgets and run state before applying them.

```text
Owner on Termux or a computer
  |-- CLI / SSH / authenticated mobile commands
  |        |
  |        v
  |    Orvyn hub ---- SQLite, checkpoints and audit history
  |        |-- M01 manager and project queue
  |        |-- W01 to W04 via authorized connectors
  |        |     |-- Isolated Codex Cloud tasks or CI
  |        |     +-- Local runners for offline projects
  |        +-- Git, tests and review evidence
  |
  +-- Private dashboard <--- selected screens and events
```

The hub may run directly on Termux, on a desktop or laptop, or on a VPS. Use one active writer with SQLite on local disk. To move the hub, pause dispatch, back up and restore state, retire the old writer and reconcile live sessions. If Android suspends the local hub, mark observations stale and reconcile on wake. Use SSH to a supported host for Codex CLI when native Termux support is unavailable.

Use Python, argparse, sqlite3 and the system SSH client. Start in local mode with the same commands and database on one device. For shared use, put the hub on an always-on Linux host so Android can suspend Termux without interrupting coordination. Keep SQLite on that host. Create consistent snapshots with the SQLite backup API, then encrypt them and test restoration. Only the hub writes task state. Connected projects run builds and tests in Cloud or CI.

The hub can track many repositories. Keep Orvyn's own public source separate from each project's code and private task history. Bind SSH keys to worker identities on the hub, validate project membership on each request and restrict reserve activation to the owner. Never collect ChatGPT credentials, session cookies or personal workspace data.

### Host choices

Termux suits portable operation. A desktop suits local development and capable local models. A VPS suits scheduled work while the phone sleeps. In each case the database belongs to one host. A remote client reconnects to that host and must never start a second scheduler accidentally.

## 04. Team and owner approvals

| Business seat | Role | Responsibility |
|---|---|---|
| M01 | AI manager | Propose tasks and acceptance criteria, allocate work, review evidence and summarize risks |
| W01–W04 | Four workers | Work independently on approved branches in Parallel Mode |
| R01 | Reserve | Excluded from automatic dispatch. Owner authorizes any activation |

One person also has Personal Plus. Keep workspaces separate and never count it as another Business seat. Each seat represents an authorized user. The AI manager is a role in an authorized session. Verify workspace permissions and supported integrations before delegating unattended work.

**Reserve policy.** The owner can activate R01 directly or approve a manager request with a reason, proposed assignment and end condition. Log the decision and return R01 to standby after that work. The reserve cannot bypass workspace capacity or role restrictions.

### Decisions that require the owner

1. The owner enters a goal. M01 proposes a numbered plan with scope, dependencies, expected changes, worker assignments, cost considerations and acceptance tests. The owner approves, rejects or requests edits in the hub. Every new plan revision needs approval.
2. Only approved tasks may start. In Parallel Mode allow four worker runs, subject to actual Cloud capacity. In Relay Mode serialize manager and worker activity so only one account acts at a time. The hub can continue tracking events locally.
3. Pause affected work before major changes, including architectural decisions, new services or costs, sensitive permissions, migrations, destructive operations and releases. Show the proposed change, rationale, risks and rollback. Unaffected approved work can continue.
4. M01 reviews test results and recommends merges. Require separate owner approval for each merge tied to its exact head SHA and target branch. Invalidate stale approvals. Enforce these rules in the hub and repository permissions. Record who approved what and when. A manager cannot approve its own plan.
5. Notify the owner in the CLI and dashboard inbox of blocked decisions, failures and unavailable workers. Approve through an authenticated hub command client. An optional private device notification can link to the decision ID without exposing terminal output.

**Example.** An approval to merge commit A expires when a repair produces commit B. The hub presents the new diff and test results before requesting a fresh approval.

## 05. Terminal experience and setup

### First run

Choose a guided wizard, manual configuration or an import. Preview the host, project paths, authentication, provider, backup policy and notification destinations. Validate the schema, omit secrets from exports and show migration differences before saving. Offer a simulation when no worker is connected.

Running `orvyn` in an interactive terminal opens the menu. Direct subcommands remain available for scripts and SSH. Keep the menu usable at 40 columns with number keys, arrows, Enter and Back.

```text
ORVYN                   Workspace
 1  Project             6  Usage & Context
 2  Tasks & Planning    7  Git & Recovery
 3  Live Hub            8  Operations
 4  Dashboard           9  Settings & Tools
 5  Workers & Accounts  Q  Quit menu
```

Quitting the menu leaves an independently running hub alone. Show whether the hub is running before the user exits. The hub view includes messages, approval requests and blocked builds.

### Ways to operate the hub

Beginner mode uses guided menus. Advanced mode exposes detailed controls. Minimal CLI mode uses plain text suitable for low-resource devices. Provide a searchable command palette, keyboard shortcuts and menu equivalents. The manager chat accepts natural language and slash commands such as `/plan`, `/research` and `/status`. Display the project and scope before executing a request. Every interface uses the same hub permissions and approval records. The web dashboard remains read-only.

### Example Shared Relay session

In the target checkout, run `orvyn init --target main` once, then keep `orvyn hub` running in a separate terminal. Pair the manager and workers as described in the [Shared Relay runbook](docs/shared-relay.md). This example assumes the first approved plan is P1, its task is T1 and MODEL names an available model.

```sh
orvyn plan "Restore the queue after restart"
# Inspect the draft before approving it.
orvyn approve plan 1
orvyn assign T1 W01 --model "$MODEL"
orvyn status
# Only after W01 has claimed, checkpointed and confirmed a stop.
orvyn handoff T1 W02 --model "$MODEL"
```

Each recipient claims the offer on their own device. For single-owner commands see the [pilot runbook](docs/pilot.md). Keep output compact on phones and expose plain text and JSON where useful.

## 06. Planning and research

**Brainstorming.** Open a standalone idea session or brainstorm inside Planning Mode. Compare options, capture constraints and convert a selected idea into a draft. Unselected ideas stay in the notes.

**Planning Mode** starts a discussion with M01. The owner describes the goal and constraints, attaches a repository if available and chooses project roles. M01 asks about unresolved requirements, then drafts a roadmap with milestones, dependencies, task owners, tests, risks and a definition of done. The owner can save a draft, compare revisions, request edits or approve the exact version. No implementation work starts from a draft. On approval, eligible tasks enter the priority queue. A proposed change to the approved plan returns to the owner for review.

Choose a built-in template for a website, Android app, API, game or another supported project, create a custom template, or start with a blank project. Preview inherited settings before applying them. Templates never carry credentials or prior approvals.

Choose planning depth per project. Proposed levels are Quick for goals and tasks, Standard for milestones and tests, and Detailed for architecture, interfaces, risks and recovery. Every level requires the owner to approve the plan.

Attach screenshots, design references, repositories, PDFs and other supported files. Record the source version and which attachments the manager could read. Flag unsupported files and missing pages. Treat content as reference material and avoid executing attached scripts during import.

### Research and debate

Launch Research Mode directly or let M01 request research during an approved task. Record the question, sources, relevant versions, alternatives, recommendation and uncertainties. A research result that changes the approved scope returns to the owner.

M01 can convene a debate automatically for complex choices or at the owner's request. Select participants and a budget. Each proposes an approach independently, then reviews the alternatives against the same requirements, costs, risks and tests. In Relay Mode collect viewpoints sequentially.

The manager presents the strongest option, disagreements and unresolved questions. Debate cannot approve an architectural change. A research citation should point to the relevant source or document revision so the owner can verify it.

## 07. Project documents and memory

Generate these files automatically in the project's private Orvyn workspace. Label drafts and approved revisions clearly. Preserve manual edits and show conflicts before overwriting. Publishing to a repository is separate from generating the files.

| File | Contents |
|---|---|
| `.orvyn/requirements.md` | User goals, constraints, acceptance criteria and references |
| `.orvyn/architecture.md` | Components, interfaces and design tradeoffs |
| `.orvyn/roadmap.md` | Milestones, priorities and dependencies |
| `.orvyn/tasks.json` | Versioned export of task IDs, assignments and states |
| `.orvyn/decisions.md` | Decisions, alternatives, approval status and revision IDs |
| `.orvyn/testing.md` | Verification steps and test evidence |
| `.orvyn/progress.md` | Completed work, current blockers and next steps |

### Search and editing

**Searchable memory and editor.** Index four categories locally. Filter search by access rights before showing results or snippets. The owner can inspect, correct, pin and delete knowledge in the hub. Rebuild affected index entries on edit and prevent deleted entries from resurfacing after restore. Keep historical approval records separate from editable memory.

| Scope | Contents |
|---|---|
| Global | Owner preferences and explicitly shared lessons |
| Project | Requirements, architecture, decisions and progress |
| Worker | Profile, role, experience and authorized lessons |
| Session | Current task, recent actions, checkpoint and next step |

**Knowledge base.** Capture past failures, fixes and evidence in project-local entries. Support a shared collection for authorized projects with configurable sharing. Keep private entries local by default. Remove sensitive details before sharing. Record applicable versions and allow corrections or revocation. Treat earlier solutions as suggestions to verify against the current code.

## 08. Worker coordination

Each project owns its repository, plan revisions, task queue, accepted decisions, checkpoints, permissions and message history. Worker roles are configured per project. For example, W02 can handle interface work on one project and tests on another. Switching projects loads the appropriate role and an isolated project session. Do not copy one project's private context into another.

### Profiles and temporary teams

Save reusable identities with names, role instructions, communication preferences and approved lessons. Alternatively generate a fresh profile for a project. A profile never carries login credentials or grants project access.

Give each profile a display name, avatar, color, declared capabilities, preferred model, fallback list, workspace label and context threshold. Show measured availability separately from configured preferences. Only verified permissions determine access.

M01 can form temporary teams automatically or on request. The owner configures team size. For example, assign W01 and W02 to implementation and W03 and W04 to testing. This divides the four existing slots. In Relay Mode the teams take turns. Dissolve teams after their tasks and preserve the results.

**Communication.** Workers can ask M01 to coordinate or message a teammate directly through the hub. Each message includes project, task, sender, recipient and time. M01 can review both routes. In Relay Mode leave messages in the recipient's inbox until their turn. A message cannot grant permissions, approve a change or silently expand scope.

### Models, instructions and reviews

M01 recommends a supported model for each task based on complexity and availability. Allow a manual model choice per worker or task and record the actual model used. Each worker has an ordered list of authorized fallback models. If the preferred model is unavailable, use only an eligible, preapproved fallback and record the reason. If none qualifies, wait and notify the owner. Respect a manual model lock. Changes requiring additional paid services still need owner approval.

Combine global instructions, project rules and worker-specific role or style preferences. Preview the resulting instructions and identify conflicting requirements. No instruction layer can grant access or waive an approval. Keep worker roles separate across projects.

M01 decides when a second worker should review the author's code. Record the reason and findings against the commit. In Relay Mode schedule this as a later turn. M01 still reviews evidence and the owner still approves every merge.

## 09. Parallel and Relay execution

### Priority and allocation

The priority queue considers only approved tasks with satisfied dependencies and an eligible worker. The four worker slots are shared across projects. Relay Mode retains its hub-wide one-account limit. The queue shows why each task is waiting, including dependency, approval, context refresh, worker eligibility and capacity. The owner can reprioritize from the hub.

**Automatic allocation with manual overrides.** M01 distributes eligible workers according to project priority, skills and dependencies. The owner can pin a worker to a project or task and release that assignment later. Show which choice determined each assignment. As a proposed default, apply priority changes at the next free slot and rotate between equal priorities. Never bypass approvals, access checks, the reserve setting or Relay limits.

### Parallel Mode

Start with two independent tasks. For example, agree on the format of a task record, then build the terminal display and database storage separately. Hold the integration task until both pass review. Queue overlapping file assignments unless a reviewer approves a split. Use one isolated Cloud execution per assignment and the selected project branch policy. Confirm isolation and simultaneous capacity in a pilot before increasing concurrency. Record model preferences per task and surface unavailable choices.

### Relay Mode

Allow one active assignment across the hub in Relay Mode. Drain existing parallel runs before switching. Save after each working milestone and before long builds. A limit or lost connection may prevent a final save. Recovery starts at the last verified remote commit. Flag any newer unverified work as potentially lost.

| Event | What Orvyn does |
|---|---|
| Worker reports a usage limit | Pause dispatch, show last checkpoint and record reset time only if known. |
| Worker disappears | Mark status uncertain. Reconcile with the worker or provider before starting a replacement. |
| Same worker returns | Confirm availability and resume from the verified commit. |
| Owner approves a handoff | Confirm old run stopped, close its assignment, verify the recipient's access and start a new attempt from the checkpoint. |
| Late result arrives | Preserve it for review. Never let an old attempt overwrite a newer one. |
| No verified checkpoint exists | Inspect the remote branch and any exportable diff. If none exists, restart from the recorded base and flag the gap. |

Treat the six Business seats as individually authorized users. Keep one out of routine scheduling, leaving up to five eligible people. A seat does not guarantee a simultaneous VM. Keep Personal Plus separate from Business projects. Reassign work between authorized people under workspace rules. Do not rotate logins to evade usage limits. A shared workspace limit calls for a pause or approved capacity.

## 10. Context Mode

**90% is a scheduling signal.** W01 can still edit, test, fix errors and finish its assigned task while W02–W04 work. Do not stop its turn or create a replacement session at the threshold.

**Settings.** Start with a global threshold of 90%. Allow project and worker overrides. Proposed precedence is worker within the active project, then project, then global. Display the effective threshold and its source. Prepare the handoff ten percentage points before that threshold by default. The examples below use 80% and 90%.

**Refresh strategy.** The default is to wait for the whole active team. Optional individual mode keeps unrelated dispatch open and refreshes a flagged worker only after that worker finishes its current assignment and verifies its checkpoint. M01 must finish any active review and preserve all pending decisions before replacing its session. Both strategies respect recovery holds and support manual flags.

### Default team behavior

| Event | Hub behavior |
|---|---|
| Below 80% | Keep normal milestone checkpoints. |
| 80% | Prepare a compact handoff and verify the latest remote commit. |
| First reading at or above 90% | Persist the participant ID and session ID. In one transaction record the current batch across all projects and hold new assignments hub-wide. Reconcile in-flight launches. |
| More workers cross 90% | Add them to the same refresh list. Preserve flags even if a later compaction lowers the percentage. |
| Context pressure while work remains | Use supported native compaction for that session when needed. Keep working in the same conversation. If unavailable and progress is impossible, preserve the checkpoint and ask the owner. |
| Flagged worker finishes early | Save its final result and leave the session intact until all active tasks finish. |
| Last active task finishes | Verify all results and handoffs, archive flagged conversations and start fresh sessions only for the flagged workers. |
| New sessions verified | Confirm new session IDs, repository, branch and commit. Resume approved queued work. |

**Finish condition.** All assigned tasks in the captured batch must have a verified outcome and any running manager review must finish. Waiting for a future merge or a queued task does not count as running. Never infer completion from silence or a disconnected worker. If blocked, ask the owner to resolve or explicitly close the attempt. A hard usage limit follows Relay recovery and cannot be fixed by context compaction.

## 11. Session continuity

**Manager handoff in team mode.** At 90% M01 keeps coordinating the current batch. The hub persists the active plan revisions, pending approvals, review outcomes, priority queue, retry counters and outstanding messages. Once all running work has finished, the hub itself starts the manager refresh if M01 was flagged. The outgoing manager never has to approve its own replacement. Validate restored state before allowing new dispatch. Pending owner decisions remain pending.

**Example across projects.** M01 and W02 cross 90% while W01–W02 work on Project A and W03–W04 work on Project B. A priority task arrives for Project C. All four workers finish their current assignments. The manager finishes its active review. Only M01 and W02 receive fresh sessions. The hub then considers Project C for the next eligible slot.

**Manual refresh.** The command `orvyn context refresh W02 --session "$SESSION"` adds W02 to the same list even below 90%. When idle, refresh immediately after verifying the checkpoint. Repeated flags while pending are idempotent. After replacement, the old ID is rejected. After an unexpected restart reconcile old and new sessions and wait for recovery approval before launching anything.

**Fresh session.** Retain the same worker identity and approved assignment scope. Start with the verified commit, goals, decisions, tests, unresolved issues and next action. Do not replay the entire transcript. Keep old session metadata and handoff notes. Only store terminal frames for selected recordings. M01 follows the same automatic refresh rule as W01–W04.

### Context Monitor

**Telemetry.** Use a supported reading of current context occupancy and effective window for the exact thread. The Codex App Server documents thread/tokenUsage/updated and thread/compact/start. Validate the data against the client version and thread before enabling automation. A separate App Server process may have no access to a running CLI or Cloud thread. Never use cumulative billing tokens or account quota as context. Show unknown and allow manual flags if the signal is missing. Refreshes can help manage context pressure but cannot ensure correctness.

Show the same monitor in the terminal and dashboard. Include session ID, measured occupancy, threshold, status, pending refreshes, completed refreshes and current batch count. Offer configurable early warnings and an estimated time to threshold using recent samples from the same session.

Label forecasts as estimates. Suppress them after compaction, a model change, stale readings or too few samples. Only measured occupancy or a manual flag can schedule replacement. A forecast alone cannot interrupt a worker.

## 12. Handoffs and session history

```text
Task        T12 · Restore the queue after restart
Attempt     2 · paused · branch orvyn/T12/2
Commit      97be21a (illustrative, store full SHA)
Completed   SQLite stores queued and running assignments.
Decision    Only the hub may change assignment ownership.
Tests       8 passed. test_restart_with_active_worker failed.
Next        Reproduce that failure, then keep the old assignment
            pending reconciliation until its owner confirms status.
Acceptance  Restart twice and prove no duplicate assignment occurs.
```

Store this summary privately with timestamp, owner, repository, base SHA, run reference and evidence links. Exclude secrets and raw chat histories. The next worker gets a fresh task brief including the original goal, constraints, relevant decisions, unresolved errors and next command.

### Automated verification without another AI

1. Validate required fields and match project, plan revision, assignment, participant and session IDs against the hub record.
2. Verify the referenced commit exists in the authorized repository. Check its ancestry against the recorded base and compare changed paths with the task. Identify unsaved or missing changes before marking the handoff recoverable.
3. Tie test evidence to the same commit. Keep failing or unrun tests visible. A verified checkpoint can contain a known failing test.
4. Confirm the next task is still open and allowed. A mismatch blocks automatic replacement and creates an owner decision. These checks cannot prove a free-text summary is accurate.

### Search, resume and fork

Search authorized session metadata, summaries and retained transcripts by project, worker, task, date and commit. Resume an existing session or fork a new branch of conversation when supported. Store parent and child IDs, preserve the original and never copy pending approvals into a fork.

If a provider cannot resume or fork a session, offer a fresh session from the verified handoff and label it accordingly. A historical view cannot dispatch work. Terminal playback is separate from conversation history.

## 13. Sign-in and usage

```text
Orvyn / Accounts                            Business
 M01   Manager       W01–W04   Workers       R01   Reserve
 [1] Connect an authorized worker device
 [2] Sign in on an isolated host profile
 [3] Check identity and workspace
 [4] Request usage for one account
 [5] Request usage for all connected accounts
 [6] Sign out or disconnect
```

- **Own device** — The account holder runs the official Codex browser sign-in or device-code flow where enabled. Pair that worker to the hub with a short-lived invitation and a revocable device identity. The local connector keeps credentials on the worker's device.
- **Shared host** — Each authorized person signs into a separate OS user profile with a private home and independent credential store. Use an unmirrored login screen. Verify account and selected workspace before enabling tasks. Never send passwords, tokens, login links or device codes through the manager, recordings or dashboard.
- **On demand** — Proposed commands are `orvyn usage W03` and `orvyn usage --all`. Ask each connected, authorized connector for its own Codex App Server account/rateLimits/read result. No periodic quota polling. A connected reserve can report usage without accepting work. Bound request time and return partial results when a connector is offline.
- **Display** — For each returned bucket and window show account alias, workspace, percent used, window duration, provider reset time with timezone, remaining countdown and observation time. Prefer rateLimitsByLimitId when present and fall back to rateLimits. Show only returned values. Mark stale readings, unavailable resets and disconnected accounts explicitly. At countdown zero show “Refresh to verify”. This reports available Codex rate limits, not a full history of ChatGPT or API spending.
- **Disconnect** — Revoke the hub pairing and discard cached readings. Offer official sign-out on the owner’s device separately. Never rotate credentials to bypass a limit.

### Connection diagnostics

Run checks on startup and on request. Inspect installation versions, sign-in state, workspace, available model information, repository permissions, Cloud support and worker connectivity. Use read-only checks and distinguish unavailable from untested. Do not run a paid task or fetch account usage as a side effect of startup.

Show the last requested usage in the account page and terminal pane headers with the observation time. Keep the context gauge and account limits separately labeled.

## 14. Private dashboard

Bind the viewer to loopback and use SSH forwarding for private phone and computer access. For production, optional Tailscale Serve with private HTTPS and device access rules can provide a stable URL. Keep the viewer read-only. Never forward browser input to the shell or expose the Codex App Server directly.

| View | Behavior |
|---|---|
| Sessions | Four worker TUIs in a 2 × 2 grid. Pin M01 or expand a pane. Save multiple workspace presets with draggable, resizable panes. On phones switch between swiping through sessions and a stacked list. Offer fit width or actual size. Layout controls affect only the view. Preserve color, columns, cursor and line breaks. |
| Cloud tasks | Show task status, last update, results and links separately when Cloud exposes no terminal feed. A CLI displaying Cloud progress is still a CLI view. |
| Board | Backlog, Planning, Running, Review and Done, linked to the corresponding sessions and approvals. |
| Changes and files | Live Git diffs from authorized snapshots, file explorer restricted to project paths and approved refs. Block secret files and symlink escapes. |
| Usage and metrics | Last requested account windows and reset countdowns beside separate context gauges. Show task duration, test pass rate, retries and blocked time per worker. |
| Playback | Opt in per session through the hub. Preserve selected recordings until explicitly deleted. Keep timestamps and screen dimensions for seeking. |
| Inbox | Show pending plans, major decisions, merges, failures and missing telemetry. Respond through the hub. |

**Dependencies.** Offer an interactive map and an accessible list of prerequisites, blocked tasks and affected milestones. Selecting a node opens its details. Detect cycles before scheduling.

**Terminal implementation.** The companion viewer uses tmux capture-pane and xterm.js to display the visible screen of selected local panes. It sends snapshots, so very fast changes may be missed. For separate devices and OS users, the paired worker can explicitly share a dedicated Codex CLI over the restricted SSH relay. The hub checks the active claim and expires the volatile frame after four seconds without a heartbeat. Remote recording is disabled. Do not share tmux sockets across accounts. Serve sanitized status events separately. Mask sensitive data at the source and exclude all sign-in screens. Pause recording when secrets may appear. Encrypt recordings, restrict reads, and when storage is full stop recording and notify the owner instead of silently deleting files. Deletion must remove the recording and its indexes and account for backup copies.

**Dashboard redesign implementation.** [The dashboard guide](docs/dashboard.md) describes the 17 views, guided terminal groups, legacy shortcuts and schema 7. [Living Hub](docs/dashboard.md#living-hub) shows the team as six animated robots on Overview and in a dedicated view. Select a robot for its assignment, usage, authorized CLI and checkpoint details. Codex Live follows local interactive assignments and opted-in paired workers, with two-worker split comparison, an optional M01 attachment and status for jobs without a CLI. Explicit general terminal mirroring remains available. The browser shows actual screen snapshots, task details, linked prerequisites, individual account and context readings, measured history, operational status, Git comparisons and authorized encrypted playback. Git access is pinned to explicitly selected commits. The Changes page uses green additions and red deletions with signs. Desktop layouts support rearrangement, pinning, vertical resize and named presets. Mobile layouts support stacked views and header swipes.

**Boundaries.** Capture samples visible screens roughly every 800 ms and can miss fast changes. Common sensitive patterns suppress the frame at the source. Use only dedicated non-sensitive panes. Recognition cannot guarantee redaction. Recording is opt-in per pane and viewer lifetime. Portable hub backups exclude recording files and indexes. Independently made copies require separate deletion. Automatic live Git ref tracking and provider-native session replay remain outside this implementation. The owner must explicitly enable audit sharing. No browser endpoint dispatches commands.

## 15. Security and emergency stops

### Access from a phone or computer

Configure OS authentication, a local PIN or password, and supported device authentication. Keep local hub unlock, remote identity and provider sign-in separate. Rate-limit unlock attempts, support session expiry and allow revoking a paired device.

Use Termux over SSH or a separate authenticated mobile command interface. Both submit commands through the same hub authorization checks. The dashboard has no command endpoint. Keep control credentials and browser sessions separate from monitoring credentials.

### Worker permissions

| Level | Default scope |
|---|---|
| Read-only | Inspect permitted files, task briefs and results. |
| Development | Edit assigned code in isolation and run approved tests. |
| Elevated | Perform a specifically approved operation within a limited scope and time window. |

Customize permissions by worker and project. Enforce restrictions at the execution host and repository. If a connector cannot enforce the required scope, keep that operation unavailable.

### Emergency stop

Offer a global stop and a worker stop, each with a keyboard shortcut and menu option. Persist the hold first. Block new launches and retries, request cancellation where supported and preserve available checkpoints. Show confirmed stopped, cancellation pending and unreachable separately. A local stop cannot guarantee remote cancellation.

Require explicit owner clearance and reconcile remote work before any restart. Scheduled jobs, pending refreshes and manager requests cannot clear a stop.

### Audit history

Configure summary, standard or detailed logging. Retain critical approval, privilege, stop and recovery events. Detailed logs include redacted commands and changed file paths where available. Omit credentials, sign-in codes and sensitive arguments. Restrict log access independently of terminal playback.

## 16. Schedules and recovery

Support one-time and recurring start and stop windows with an explicit time zone. Preview upcoming runs and deduplicate each occurrence across restarts. Schedules can start only previously approved work. Configure each schedule to finish active tasks or pause at the next safe checkpoint. Both choices stop new assignments at the end of the window. A paused task stays incomplete. Preserve any pending context refresh until the task finishes or the owner explicitly resolves it.

**Resource budgets.** Apply hub-wide and per-project caps on concurrent workers, task duration, usage thresholds and authorized API spending. A task must fit both budgets. Show the binding limit. Track billed API costs separately from subscription usage. Keep account lookups on demand. If a required measurement is stale or unavailable, request a reading and show the affected work as waiting. Never infer remaining credit from a context percentage.

**Recovery takes precedence over scheduling.** After an unexpected shutdown, restore the queue, assignments, retry counts, open approvals, pending refreshes and last verified checkpoints. Check remote run IDs and collect results without launching or retrying work. Remote tasks may have continued independently. Distinguish confirmed running, finished and unknown states in the recovery report.

Wait for explicit owner approval through the authenticated hub before resuming dispatch, automatic repairs or session replacement. A recurring schedule cannot clear the recovery hold. Recovery approval never approves a plan, merge or major change. Recheck each task's eligibility before starting it and resolve uncertain remote runs before reassignment.

**Example.** The hub crashes at 08:55 and restarts at 09:05 after a 09:00 schedule was due. W03 finished remotely. The hub records W03's result, shows the missed run and waits for the owner. It never starts a duplicate W03 task.

### Encrypted backups

Keep plans, roles, decisions, approvals, task history, repair counters and verified handoffs on the active hub. Encrypt consistent snapshots before transferring them to the configured destination. Keep recovery material separate from backups. Exclude credentials, pairing secrets and login screens. Treat selected recordings separately so deletion remains enforceable. On restore, verify the snapshot and reconcile running attempts with workers before dispatch. Configure multiple destinations, including local storage, Google Drive and a private remote server. Report success or failure per destination and verify restoration independently. Support both scheduled and event-triggered backups, including completed tasks and pre-update snapshots. Combine coincident triggers into one snapshot and track delivery to each destination.

**Proposed precedence.** Emergency stops take priority over recovery, approvals, schedule windows and the task queue. Clearing one hold leaves other holds intact. The hub shows all remaining blockers before resuming.

## 17. Git, testing and releases

1. After owner approval of the AI manager’s plan, the hub records the target repository, base commit, goal, acceptance tests and mode. Split the goal into tasks with dependencies and expected file paths. Show completed tasks out of total, with blocked tasks listed separately.
2. The hub assigns ready tasks in a database transaction. Each assignment gets a unique attempt ID, owner, branch, starting commit and review criteria. An authorized worker accepts the assignment and opens a separate Cloud task using the generated instructions. Record the task reference and selected model if available.
3. Workers return a pushed commit or draft PR, a short progress note and test evidence. If Cloud cannot publish directly, the worker exports the changes and pushes them from an authorized checkout. The hub verifies the remote commit before marking it recoverable.
4. Before a merge the owner must approve the exact change. A reviewer checks the diff and CI results against the acceptance tests. Merge through GitHub, then unlock dependent work. Run integration tests against the combined changes. A submitted result counts as done only after merge and required checks succeed.

### Project GitHub and release settings

- Select worker branches, task branches or task branches targeting a project integration branch. Serialize writes to a shared branch and keep each attempt tied to its exact base and result commits.
- Choose whether approved tasks automatically create GitHub issues, require a manual request or remain local. Check repository permissions and authorization before publishing. Link each task to its issue so retries do not create duplicates. Keep private handoff notes out of issues.
- Create automatic checkpoints before significant changes and manual checkpoints on demand. Show the commit, author, timestamp, tests and diff in a visual timeline. Preview a restore, preserve the current state and seek owner approval before rollback. Prefer a revert or recovery branch for shared history.
- Configure release candidates per project as automatic, on request or disabled. Build appropriate APKs, executables, archives or packages in Cloud or CI. Record source commit, tests and checksums. Require separate release approval before publication.

**Stalled work.** Look for repeated failures, equivalent changes or missing progress. Check whether a build is still running or waiting for an approval. M01 first suggests a different in-scope approach and records the intervention. If the problem persists, notify the owner with the evidence and options. Interventions never reset the three-repair limit.

### Failed builds

1. Record the original failing check and evidence. M01 investigates and assigns an in-scope fix. The initial failure does not consume a repair attempt.
2. For each repair, log the change and rerun the failing check. On success run the required regression checks. Stop early if a repair needs a major change or a revised plan.
3. If three repair attempts fail, block that task and ask the owner. Show the errors, attempted fixes and recommended next step. Reassignment, compaction, session refresh and hub restart preserve the count. Continue unrelated approved work subject to the normal scheduling rules.

## 18. Reports and project health

Generate reports after completed tasks, on configured schedules or on demand. Each report identifies the period, approved scope, merged work, pending reviews, test evidence, open risks and next decisions. Show confirmed progress separately from work awaiting review.

### Health score and raw metrics

Offer raw metrics and a configurable composite score. Explain each input, its weight, data age and effect. Keep thresholds project-specific. A favorable score cannot override a failing required test or authorize a merge.

| Signal | Evidence to display |
|---|---|
| Test reliability | Most recent test run, failed checks and coverage when available |
| Build stability | Successful builds, failures and repeated repairs over the selected period |
| Defects | Open issues by severity and unresolved blockers |
| Delivery | Accepted tasks, queued work and overdue milestones |
| Documentation | Required documents present and current against the approved revision |

**Illustrative calculation.** If tests score 80 and delivery scores 60, weights of 75% and 25% yield 75 out of 100. Show the calculation. Exclude unavailable optional inputs with an explicit warning and report insufficient data when a required source is missing.

### Themes and notifications

Include preset themes and a theme editor for terminal and dashboard colors, contrast and ASCII logos. Support preview, import and export of data-only theme files, including a high-contrast option. Preserve readable text labels for every status. Keep the original terminal color layout available in mirrored panes.

Configure terminal, dashboard, Android, Discord and Telegram notifications by project and event. External destinations require explicit setup. Route approvals, blocked tasks, exhausted retries, refreshes and completion notices separately. Group duplicates. Send only a minimal summary and reference by default. Keep approval actions in the authenticated hub.

## 19. Providers and offline operation

### Python-first hybrid architecture

Implement the initial hub in Python with SQLite and SSH. Introduce native components only where measurement or platform support warrants them. Keep provider, scheduling and storage contracts independent of the TUI.

Start with OpenAI. Each connector advertises what it can do for the selected workspace and session. Preserve the model and provider actually used. Respect explicit model locks. Never silently transfer private files to a different provider.

| Capability | If unsupported or unverified |
|---|---|
| Cloud launch and isolation | Give the authorized worker a task brief and record a manually accepted run reference. |
| Terminal output | Show genuine Cloud status only. Mirror a CLI pane only when one exists. |
| Usage or context | Mark the missing measurement unknown. Allow manual flags for context. |
| Stop or resume | Await confirmed status or offer a new task from a verified checkpoint. |
| Native session fork | Derive a new brief and preserve its parent link. |

### Fully offline projects

Add local model connectors such as Ollama. Provision models, source code, tools and dependencies in advance. In offline mode disable remote providers, GitHub calls, external notifications, remote backups, update checks and network plugins. Enforce network isolation at the runner and test it.

Use an isolated local checkout, local tests and a durable local Git reference or verified bundle for recovery. Keep changes private until explicit synchronization. Apply the same approval and recovery rules. Resource limits depend on the local machine. A low-power phone can run the hub without being required to host a large model.

### Simulation Mode

Provide configurable fake workers, simulated clocks, rate limits, failures and scripted task outcomes. Use a separate database and sandbox repository with network actions disabled. Mark every screen as simulated. Simulation tests orchestration without spending provider usage. Offline model execution runs real inference.

## 20. Hub implementation contracts

These proposed records and transitions define the behavior interfaces must share. Use one database writer, foreign keys and transactions for task ownership. Keep large artifacts separate from the queue.

| Record | Essential fields |
|---|---|
| Project and plan | Repository, revision, scope, dependencies, acceptance tests, policy and owner |
| Task and attempt | Task ID, current attempt, worker, branch, base commit, run ID, retry count and state |
| Session and refresh | Provider, participant, session and parent IDs, measured context, flag, batch and replacement ID |
| Checkpoint | Commit, evidence, remaining work, verification status and next step |
| Decision | Owner identity, action, target revision or commit, outcome, time and invalidation reason |
| Event | Sequence, actor, project, attempt, event type, timestamp and sanitized details |

### Task lifecycle

```text
Draft -> Approved -> Ready -> Assigned -> Running
   -> Result received -> Review -> Accepted -> Done
```

Waiting, paused, blocked and uncertain states carry a reason and the action needed to exit. A completed attempt may still await review. For code changes, Done requires approved merge and required checks. For a research deliverable, use the acceptance criteria in its plan.

### Duplicate prevention

In one transaction verify eligibility, claim the task and persist a unique launch request. If a response is lost, reconcile with the provider before trying again. A late result is evidence for its original attempt only. Enforce one replacement per old session ID. On reconnect, clients request events after the last sequence or reload a current snapshot.

## 21. Distribution and roadmap

**License.** Publish original Orvyn code under the MIT License. Include the copyright holder and license text in distributions. Preserve dependency notices and review redistribution rights for bundled models and third-party components separately.

Plan for a Python package, a GitHub installation script and standalone executables on supported platforms. Verify package-name availability, architecture support and Termux compatibility before publishing install commands. Provide a diagnostic command for Python, Git, tmux, Codex and optional integrations.

Check for updates and show the proposed version, release notes, source and compatibility. Install only after the owner confirms. Verify the release, back up state and provide rollback before applying migrations.

Ship built-in integrations alongside a plugin system. Show requested permissions for repositories, project files, network destinations and notifications. Require explicit configuration for extensions. Keep credentials out of plugin payloads. Disable a failing extension without stopping the core queue.

### Delivery sequence

| Milestone | What to ship | Proof it works |
|---|---|---|
| 1 · Complete pilot | Connect planning, approval, one worker, the real terminal viewer, Git verification, SQLite recovery and review | Pass all six first-run steps and record manual provider actions. |
| 2 · Shared relay | SSH access, role checks, Git verification, pause and handoff | A second authorized user resumes a real Cloud task. A stale result and an unauthorized claim are rejected. |
| 3 · Parallel pilot | Dependency checks, path overlap warnings, PR and CI tracking | Two Cloud tasks run independently. A conflicting third task waits. The combined build passes remotely. |
| 4 · Automation | Add provider integration only for documented capabilities verified in the workspace | Test launch, status, cancellation, result retrieval and uncertain network responses. Never retry an ambiguous launch blindly. |
| 5 · Operations | Scheduling, backups, permissions, audit history, reports and mobile controls | Test restoration, emergency stops and authorization boundaries. |
| 6 · Extensions | Plugins, local models, fully offline projects and distribution | Run a real local project without network access and verify package upgrades and rollback. |
| 7 · Owner workspace | Planning chat, reusable worker profiles, private attachments, versioned proposals and explicit approval before queueing | Verify exact-revision holds, rejection and edits, stop priority, resume integrity, worker routing and the read-only viewer. |

Build simulation fixtures alongside each milestone. Expand dashboard features as their underlying event sources become available. Release gates depend on evidence, with no assumed calendar dates.

## 22. Acceptance test matrix

1. **Terminal viewer.** Check two real tmux panes, screen updates, focus, phone layout, rejected unauthenticated frame access and no browser input. Repeat with actual signed-in Codex sessions on each supported host before deployment.
2. **Hub and account pilot.** Implement manager plan approval, isolated login, usage requests and one remote checkpoint. Test an offline account, missing reset time, workspace mismatch and an approval invalidated by a new commit.
3. **Context pilot.** Start four tasks and queue a fifth. W01 crosses 90%, compacts and continues. W03 later crosses 90%. Simulate a crash and restart the hub. Verify neither session resets until both the fourth result and owner recovery approval arrive. W01 and W03 get new IDs exactly once. W02 and W04 retain history. Only then release the fifth task. Repeat with a manual flag, missing checkpoint and interrupted launch.
4. **Private rollout.** Test phone access over SSH, disconnected workers, optional recording and deletion, diff permissions, playback and alerts. Verify Cloud task dispatch and telemetry separately. Keep unsupported actions manual and label missing data.

### Projects, recovery and interfaces

- Save a draft and restart the hub. Verify no work began. Approve a revision, change it, and confirm the new revision still requires approval.
- Run the three-project scenario above. Check that M01 sees direct messages, each worker receives only the correct project memory, and no approval is lost or granted during refresh.
- Fail two repairs, restore from an encrypted backup, approve recovery and fail the third. Verify a single escalation and no fourth attempt. Confirm that disabled notification channels receive nothing.
- Test menu navigation at 40 columns, a custom palette and a monochrome terminal. Verify that all statuses remain distinguishable.
- Crash during a recurring window with W03 still active remotely. Verify the schedule cannot lift the recovery hold, results remain visible and no assignment is duplicated after approval.
- Generate all seven planning files from a custom template and mixed attachments. Verify the approved revision stays intact when the next draft is edited.
- Test model and assignment overrides, optional peer review and a private knowledge entry that another project cannot retrieve.
- Restore a saved terminal layout, switch mobile views and round-trip a theme. Decline an update and verify that the installed version is unchanged. Restore from a second encrypted destination with the first offline.
- Set a project threshold of 85% and a W02 override of 88%. In team mode verify W02 waits for W01. In individual mode verify W02 refreshes once after its own result while W01 continues.
- Check both scheduled stop policies and overlapping budgets. Test an exhausted fallback list and a stalled task with a real build still running.
- Correct, pin and delete a lesson. Verify search respects project permissions after restoring a backup. Replay issue creation after a network interruption and confirm no duplicate issue or release.

## 23. Release checks and references

### Additional checks from the final planning round

- Compare standalone and in-plan brainstorming. Verify automatic and requested debates respect participant limits and retain disagreements.
- Trigger all report types. Change score weights, remove a data source and verify the owner can explain the result.
- Confirm terminal and web context readings agree. Suppress estimates after compaction. Reject a mismatched checkpoint without a second model call.
- Verify search, resume, fork and fallback behavior. Ensure a fork inherits no approval or unrelated private memory.
- Test reserve activation from both an owner command and a manager request. Confirm startup diagnostics never request quota information automatically.
- Import a configuration on a second device. Test restricted permissions, rejected dashboard commands, remote revocation and secret redaction.
- Stop one worker, then stop the whole hub with a remote runner offline. Verify the runner remains marked uncertain until reconciled.
- Exercise the graph and list against the same dependency cycle. Confirm simulation cannot alter live state. Complete a local project with networking disabled.

### What must still be verified

The existing viewer was tested with local tmux processes. Validate signed-in Codex sessions, actual concurrency, isolated Cloud execution, automated dispatch, account-specific telemetry and live mobile access in the intended environment. An available protocol method alone does not establish access to another running session.

### Repository and integration references

[Orvyn on GitHub](https://github.com/BlitzBiteYT/Orvyn) · [Codex Cloud](https://developers.openai.com/codex/cloud/) · [OpenAI Services Agreement](https://openai.com/policies/services-agreement/)

[Codex authentication](https://developers.openai.com/codex/auth/) · [Codex App Server](https://developers.openai.com/codex/app-server/) · [Codex CLI reference](https://developers.openai.com/codex/cli/reference/)

Use the documentation for the deployed client version and workspace. Record tested versions, date, permissions and results in the pilot report.
