# Orvyn Phase 10 — Built-in Development Environment

**Master plan · Proposed for implementation · Based on [main at a994c08](https://github.com/BlitzBiteYT/Orvyn/tree/a994c08c334e78de428c475c7d0a96f5094e4bd7)**

[Phase 10 requirements](https://github.com/BlitzBiteYT/Orvyn/blob/a994c08/docs/roadmap/phase-10.md) · [Shared requirements](https://github.com/BlitzBiteYT/Orvyn/blob/a994c08/MASTER_PLAN.md#shared-requirements-for-phases-814) · [Owner workspace](https://github.com/BlitzBiteYT/Orvyn/blob/a994c08/docs/owner-workspace.md) · [Living Hub](https://github.com/BlitzBiteYT/Orvyn/blob/a994c08/docs/dashboard.md)

## 1. The owner experience

An owner should be able to answer four questions in one place. What changed? Does it work? What should the team do next? Can I safely undo it?

Add **Develop** to `orvyn workspace`. Start with the selected project and a verified revision. Let the owner open a worker contribution, edit a private copy, interact with the running application, annotate an element, compare screenshots and code, run tests, and restore a checkpoint without losing their current work.

The roadmap defines the capabilities and three acceptance scenarios. The private copy, runner design, storage layout, budgets and estimates below are implementation recommendations. Keep these decisions explicit in the first design review.

### The first complete walkthrough

Use a tiny local fixture with a checkout button, a narrow-screen layout bug and a deterministic failing test. Keep it in the test suite so each release can demonstrate the same story.

1. W02 finishes an assignment. The owner opens its verified checkpoint B against base A. The header shows project, task, worker, attempt, source branch and abbreviated commits. The diff shows the changed button.
2. The owner starts B at 390 × 844, selects the clipped button and writes “Keep the full label visible at this width.” Selection pauses input so clicking the button cannot place an order.
3. **Draft in Manager Chat** opens an editable message with the revision, route, element and comment. The owner inspects it and can discard it without contacting a provider. Sending it starts a planning conversation. Dispatch still requires approval of the current plan.
4. **Compare** renders A and B with identical settings beside their exact diff. The owner saves a CSS adjustment as C. The B preview stays labelled B until C is ready. Switching to C cannot relabel the old screenshots.
5. The owner runs the approved layout test on C. Its failure links to the source line in C, shows the exit code and elapsed time, and remains visible after switching revisions.
6. **Restore B** lists the CSS change and any new files. The owner confirms. Orvyn verifies a recovery copy of C, restores B, and offers **Open recovered C**. Opening C in another draft recovers the exact CSS and new files. W02’s checkout, task verdict and shared history are unchanged.

## 2. Build on the merged code

| Existing boundary | Phase 10 work |
| --- | --- |
| `orvyn/owner.py` and `orvyn/web/owner.*` | Extend the one-time login, in-memory bearer, CSRF checks, owner lock, expiry, challenge and optional PIN. Add a lazy-loaded Develop view and narrow handlers. Keep Stop accessible during long operations. |
| `viewer.py`, `dashboard.py`, `live.py`, `recording.py` and `timeline.py` | Reuse presentations for pinned diffs and genuine worker screens. Keep viewer routes and historical playback read-only. Never forward owner credentials or terminal input through these paths. |
| `git.py`, `workflow.py`, `integration.py` and `resolutions.py` | Reuse verified project identity, assignment scope, checkpoint ancestry, branch policy and exact-revision review. Existing checkpoint verification is distinct from restoring a working copy. Keep Phase 8 review rules intact. |
| `manager.py`, `planning.py` and `attachments.py` | Add a structured annotation draft to the existing conversation flow. Require explicit sharing of files and images. Keep generated planning documents separate from project source. |
| `store.py`, `migrations.py` and `backup.py` | Extend schema 10 through a versioned migration. Verify backup, restore, recovery and old-client rejection together. |
| `policy.py`, `sandbox.py` and `operations.py` | Reuse offline decisions, holds and process supervision where applicable. The existing network filter alone cannot isolate arbitrary applications, browsers or interactive shells. |
| `pyproject.toml` and `orvyn/web` | Preserve the Python 3.10+ dependency-free base install. Package frontend assets locally with versions and licences. Make heavier runtime components optional and detectable. |

**Scope boundary.** Phase 10 gives owners direct development tools. Defer scheduled unattended execution, automatic repair loops and autonomous quality gates to [Phase 11](https://github.com/BlitzBiteYT/Orvyn/blob/a994c08/docs/roadmap/phase-11.md). Also defer arbitrary editor extensions, public preview links, multi-user simultaneous editing and remote shell access to paired workers.

## 3. Authority and revision model

### Who can do what

| Surface | Allowed | Enforced restriction |
| --- | --- | --- |
| Public dashboard and replay | Existing authorized status, diffs, mirrors and playback | No Develop data endpoint, write action, execution ticket or private asset access |
| Authenticated owner | Inspect permitted project files and history, edit owned drafts, prepare feedback | Recheck project membership, scope, current revision and session on the hub for every operation |
| Owner performing a sensitive action | Confirm delete, terminal access, execution profile changes, publishing and restore | Bind the existing timed challenge and configured PIN to the displayed operation and inputs. Reject reuse or changed inputs |
| Worker, reserve, paired device, cloud job | Existing assignment actions only | A task claim or mirror key grants no owner rights. Unavailable source stays unavailable until verified locally |
| Preview application and project processes | Work inside a disposable project environment | No hub session, control API, provider account, worker socket or host checkout |

A login proves who opened the workspace. Execution still requires a permitted project and runner. Require an explicit launch for each approved preview or test profile. An interactive terminal gets a separate, short-lived grant because it can run arbitrary commands inside its environment.

### Source, draft and publication

- **Source** is a verified commit plus project, branch, base, target and, when applicable, task, worker and attempt. Record the observed assignment version. A moving branch name is for display and freshness checks. A historical checkpoint stays inspectable by identity.
- **Draft** is a private owner-controlled project tree. Store unchanged files by reference to pinned content and changed files as immutable objects. Each revision has a parent, tree digest, author, timestamp and operation. Give the owner a stable draft ID and a monotonically increasing version so returning to identical bytes cannot revive an old permission.
- **Save** changes the active draft revision. Keep the original worker checkout read-only even when the worker appears idle. Show “Saved to owner draft” and a persistent diff against source. A successful save survives hub restart.
- **Publish** previews the complete patch and destination, checks scope and freshness, and creates a new owner branch at the reviewed tree with the source as parent. Use a create-only ref update, refuse collisions and never move a worker ref. Keep publication local by default. Feed the branch into the existing review and integration process with fresh evidence and explicit approvals. If the existing workflow cannot accept owner contributions, add a reviewed owner-change entry point before marking publication complete.
- **Drift** includes a newer worker checkpoint, active attempt change, changed source bytes in a tracked live selection, or a second tab advancing the draft. Block stale saves and publication. Offer a three-way view of original, current and proposed text. Preserve the owner buffer, allow a fresh draft from the latest source, and require manual resolution of overlapping changes. If live source freshness cannot be established, allow only explicitly detached historical work with publication blocked until revalidation.

### Persistence and crash recovery

Propose schema 11 if still available. Keep large content outside SQLite under a private project directory in `ORVYN_HOME`. Use opaque IDs and verify project ownership on every lookup.

| Proposed records | Minimum durable fields |
| --- | --- |
| `dev_drafts` and `dev_revisions` | Project, source identity, current version, parent revision, manifest digest, provenance, creation time |
| `dev_checkpoints` | Manual, automatic or recovery kind, immutable revision, reason, actor, verified status, retention pin and related operation |
| `dev_operations` | Idempotency key, action digest, expected version, policy generation, state, result reference, safe error and timestamps |
| `dev_profiles` and `dev_runs` | Approved profile version, revision, environment identity, limits, start and end, result, exit details and output reference |
| `dev_artifacts` and `dev_annotations` | Project, revision pair or single revision, content digest, media metadata, expiry, owning draft or conversation, consent state |

Persist decisions and outcomes with redacted identifiers. Never persist live grants, PINs, bearer tokens or raw terminal input. Keep private payloads out of automatic timeline projections. Validate portable export exclusions and ensure a restored database cannot reactivate sessions, jobs or pending approvals.

For a mutation, prepare immutable objects in private staging, flush and verify them, then use a short hub write transaction to compare the expected version, policy and holds before switching the draft pointer and recording the outcome. Never hold a database lock while building, waiting for a browser or copying a large tree. Persist intent before external effects such as branch creation. On restart, reconcile the actual ref or manifest against that intent. Mark ambiguous outcomes for owner review. Retrying the same request returns its existing outcome.

Keep objects reachable from active drafts, recoveries, checkpoints and in-progress operations. Collect only unreferenced staging data after a grace period. Include private manifests and referenced objects in verified private backups. For portable exports, omit private content and dependent records together. Test restoration on a clean machine without relying on the original Git object store.

## 4. Workspace and editor

### Layout

Use a persistent project and revision bar with source freshness, draft status, run state, checkpoint and Stop. Desktop gets a collapsible file tree, central editor or comparison, preview pane and resizable bottom panel for Tests, Terminal and History. Allow one-pane focus. On phones switch between panes and preserve cursor, scroll, selected file, unsaved indicator and revision. Keep destructive actions outside swipe gestures.

Use keyboard-accessible tree navigation, labelled tabs, visible focus, a command search, text status alongside colour, and screen-reader announcements for save conflicts and completed runs. Support Ctrl/Cmd+S, undo, redo, search, line numbers, syntax highlighting, go-to-line and a plain-text fallback. Bundle a small editor such as CodeMirror 6 after measuring load and verifying its licence. Do not require Node on the owner’s machine.

### File operations

1. Resolve the root from hub-owned project metadata. List directories lazily with stable pagination. Treat filenames, source, Markdown and diff contents as untrusted text. Show binary, oversized, unsupported encoding and restricted files as explicit read-only entries.
2. Accept relative path components only. Reject absolute paths, drive prefixes, traversal, ambiguous separators, control characters, reserved Git metadata, case or normalization collisions and invalid names. Enforce the same rules for both ends of rename, imports, restore and terminal changes.
3. Read Git objects directly for pinned files. For filesystem imports walk from an already-open directory handle with no-follow protection on every component. Verify type and identity after opening. Refuse symlink traversal, unexpected hard links, devices, sockets, FIFOs, submodules and mount escapes. Disable writes on platforms without equivalent guarantees. Never rely on a resolved string followed by a separate unrestricted open.
4. Bind create to expected absence, save to the original blob digest, rename to both source identity and destination absence, and delete to a confirmed exact path and revision. Handle directory operations as one bounded manifest change with a complete affected-file count. Preserve line endings, final newline and executable mode. Avoid implicit recursive deletion.
5. Compare the source and draft again at save. A private versioned tree prevents an independent worker write from being overwritten even if it races the last check. If a worker advances immediately afterward, flag the draft as stale and block promotion. Never write through a live worktree path.
6. Warn before leaving a dirty tab. Before restore, require the owner to save pending buffers into a private recovery draft or explicitly discard them. Show quota failures before changing the active revision. Do not put project source into shared browser storage.

## 5. Run project code safely

Build one supervised runner for previews, tests and terminals. Give each run a fresh filesystem, identity, resource limits and lifetime. Start with a supported Linux host using a hardened, unprivileged container or equivalent isolation. Prove the boundary with a real application before committing to a particular runtime.

- Mount only the selected project snapshot and a disposable writable layer. Use an empty home, minimal environment, approved dependencies and no inherited descriptors. Exclude host Git configuration, credentials, SSH agents, tmux, device access, container control sockets, hub state and other projects. Prevent privilege escalation. Restrict CPU, memory, processes, output, wall time and disk.
- Default to no external networking. Give a preview browser access only to its assigned app through a controlled private path. Deny routes to the owner service, host loopback, other jobs, metadata services and external destinations. Enforce this for browser and app, including redirects and background requests. Offline Mode must also avoid runtime downloads, remote providers, external backups and automatic sync.
- Use a project-approved launch profile with executable, argument array, relative working directory, environment allowlist, dependency image digest, readiness condition and limits. A repository may suggest settings. Only an authorized owner can approve them. Recheck the profile digest and revision at launch. Never auto-install dependencies on opening a project.
- Model jobs as queued → starting → ready or running → finished, failed, timed out, cancelled or interrupted. Recheck permissions before launch and while streaming. Revoke access and terminate the entire process group on Stop, session revocation, expiry or policy withdrawal. A supervisor must clean orphaned jobs after hub failure. Reconciliation cannot silently restart them.
- If an isolation probe fails, explain which capability is missing and disable affected actions. Keep code review, safe editing and history available where supported. No fallback to a shell running under the hub account.

### Interactive preview

Run a real browser in a separate sandbox with a fresh profile and unique isolated app origin per run. The recommended first implementation streams rendered frames to the trusted owner UI. App scripts never execute in the owner page. Forward bounded pointer, keyboard, scroll and resize events to that run only. Keep the browser control interface private to the supervisor. Disable downloads, pop-ups, credential prompts, device access and clipboard bridging.

Use an authenticated, revocable stream with origin checks, short-lived single-use setup tickets, sequence numbers, bounded buffers and backpressure. Keep tokens out of URLs and logs. Avoid polling the existing rate-limited owner API for each frame. A stalled connection should drop obsolete frames, visibly pause input and leave Stop responsive.

Support static sites and one configurable local development server first. Show starting, build error, ready, stale and stopped states with sanitized diagnostics. On save, prepare the new revision and switch only after readiness succeeds. If startup fails, preserve the previous preview with a clear revision warning. Provide manual restart and a low-bandwidth still-frame mode.

### Select an element and brief M01

**Inspect** intercepts the next click in the trusted overlay. Map displayed coordinates through scaling, scroll, viewport and device pixel ratio. Ask the isolated browser for hit-test data tied to the displayed frame. Reject stale frame IDs and navigations. Highlight the returned bounds and let the owner choose a parent or draw a rectangle when an element is inaccessible.

Build a draft with project, task, exact revision, sanitized route, viewport, element role and safe label, stable selector when available, bounds, comment and optional image reference. Remove query secrets, input values and hidden DOM. Mark source locations as inferred unless verified. Treat page text as quoted untrusted evidence. Never interpret it as a command.

Show the actual outgoing text and attachments in Manager Chat. Allow edit, cancel or send. Recheck conversation, project, provider policy and attachment consent on send. Warn if the revision changed. Preserve the original reference. Prevent double submission. Offline owners can retain a local draft or use an allowed local provider.

### Before and after

Choose two immutable revisions, defaulting to task base and selected result. Render each in a fresh environment using the same route, fixture, browser build, fonts, viewport, scale, theme, locale and readiness rule. Freeze animations and time where supported. Record any uncontrolled differences. Wait for fonts and a stable layout with a bounded timeout.

Present labelled images with synchronized zoom and scroll, capture metadata and the exact two-tree Git diff. Stack on mobile. An optional overlay can highlight changed pixels. Refuse a matched-comparison label for different dimensions, settings or failed renders. Keep a missing side visible as an error and offer retry.

Use fixture data by default. Mask sensitive controls before capture, allow manual redaction and require owner review before sharing. Images can contain private information even after automated masking. Keep them private, size-limited and deletable. Show retention and backup implications. Exclude images and raw browser frames from public replay.

## 6. Project terminal and Test Centre

### Interactive terminal

Use a new PTY bound to a single owner, project, starting revision and disposable runner. Show a distinct **Owner terminal · writable copy** header. Reuse the local xterm.js renderer with a separate input transport. Worker mirrors remain one-way, including when the owner has an active terminal.

Confirm the scope and lifetime when opening a shell. Support resize, interrupt, close and limited reconnect to the same live session. Disable terminal-triggered clipboard writes, automatic link opening and unsafe escape sequences. Confirm multiline paste. Keep scrollback bounded and memory-only. Record lifecycle events without keystrokes or transcripts.

Terminal changes stay in the writable layer. **Review terminal changes** freezes the layer, enumerates tracked and untracked changes, checks file policy and shows a diff. Import selected changes into a new draft revision only after confirmation and a version check. On ordinary close warn about unimported changes. Before restore require import, private recovery capture or explicit discard. Emergency Stop always takes precedence. Document that disposable, unimported work can be lost on forced teardown.

### Test Centre

List approved profiles such as unit tests, lint and build. Show the exact approved invocation, working directory, revision and limits before Run. Reject arbitrary command text, unapproved overrides and changed profiles. The owner shell grant cannot create an approved test result.

Stream bounded, sanitized stdout and stderr with clear truncation markers. Record start time, monotonic duration, exit code or signal, failure summary, environment digest and revision. Link recognized file and line references only after validating them against the run’s tree. Distinguish assertion failures, infrastructure failures, cancellations, timeouts and interrupted jobs. A missing exit status never passes.

**Rerun** defaults to the original revision and profile if still available and approved. **Run latest** resolves a new revision explicitly. Keep historical results visible and mark stale evidence. A green local run cannot confer a worker verdict, satisfy a different candidate’s CI requirement or authorize integration.

## 7. Git history, checkpoints and rollback

Build a paginated commit graph from locally available approved refs. Show parent edges, merges, branch labels, checked-out target, worker contributions, base and result commits, manual and automatic checkpoints, author, time, tests and diff. Offer filters by branch, task, worker and date plus an accessible list. Derive contribution labels from verified assignment records. Show unknown attribution and shallow-history gaps honestly. Distinguish draft revisions from Git commits.

Create manual checkpoints on demand and automatic checkpoints before significant changes, including destructive file operations, terminal imports, publication and restore. Pin required content, including draft-only files. Keep the current target and any recovery copy independent of branch movement or Git garbage collection.

### One-click entry, explicit confirmation

1. **Restore** opens a preview for the selected checkpoint. Resolve the exact destination and current version. Show additions, changes, deletions, renames, binary or mode changes, untracked files, open buffers, running jobs and the recovery location.
2. Block active worker-owned targets, unresolved operations and incomplete snapshots. Resolve dirty tabs and terminal changes. Pause affected writers and acquire the project mutation lease. Never interrupt an unrelated assignment to make rollback possible.
3. Bind confirmation to the target, current version, manifest digests and summary. Recheck after approval. Any change invalidates the confirmation and regenerates the preview.
4. Save a separate, durable recovery checkpoint of all current in-scope content, including untracked files and modes. Verify readability, counts and hashes before proceeding. If space, permissions or verification fail, leave the current work intact. Never silently omit unsupported files.
5. Materialize and verify the requested tree separately. Switch the owner draft pointer atomically and record the recovery ID. For a shared branch, prepare a recovery branch and reviewed revert through normal integration. Clearly distinguish a proposed revert from a completed shared restore. Never force-push, clean or reset a shared checkout.
6. Reopen the restored tree, verify its digest, invalidate stale previews and test badges, and show **Open recovery copy**. Keep recovery pinned until explicit removal. After a crash inspect both manifests and the operation journal. Resume only verification or cleanup automatically. Hold ambiguous state for reconciliation.

## 8. Implementation sequence and estimates

Estimates assume one experienced engineer, an available Linux isolation runtime and a local fixture application. They include feature tests and documentation. The largest uncertainty is interactive rendering on constrained hardware. Re-estimate after milestone 1.

| Milestone | Depends on | Engineer-days | Exit evidence |
| --- | --- | ---: | --- |
| 1. Prove isolation and revision safety | Merged Phase 9 | 4–6 | Real button app streams from an isolated browser. Owner controls remain unreachable. A simulated worker race preserves both copies. Record host requirements and latency. |
| 2. Owner data and permissions | 1 | 5–8 | Schema upgrade, private backup round trip, version checks, operation recovery, permission matrix and feature switches pass. |
| 3. Explorer, editor and publication | 2 | 7–10 | All file actions, conflict UI, keyboard navigation and new-branch handoff work in a real Git fixture. |
| 4. History and recovery | 2, 3 | 6–9 | Merge graph, manual and automatic checkpoints, confirmed restore and recovery reopening survive injected crashes. |
| 5. Runner and Test Centre | 1, 2, 3 | 7–11 | Approved profiles, resource limits, failing tests, stale results, cancellation and orphan cleanup work on a supported host. |
| 6. Preview and Manager Chat | 3, 5 | 8–12 | Static and live apps render, input works, element selection survives scaling, and only explicit send reaches M01. |
| 7. Screenshots and terminal | 4, 5, 6 | 7–11 | Matched captures link to the correct diff. An independent PTY imports reviewed changes without touching worker mirrors. |
| 8. Release audit | All | 6–9 | Acceptance scenarios, platform matrix, upgrade rehearsal, resource measurements and operator guide pass review. |
| **Total** | | **50–76** | **About 10–15 full-time working weeks, excluding external review delays** |

### First three pull requests

1. Add the fixture, negative permission tests, runner capability probe and a design note comparing measured isolation, input latency and memory. Keep the prototype disabled. If the browser can reach the hub or inherit secrets, stop rollout and correct the boundary.
2. Land the migration, immutable draft service, operation journal, backup handling and test-only failure injection. Demonstrate concurrent saves, restart and owner session expiry without exposing a new public route.
3. Connect the Develop tab to a verified worker checkpoint. Ship tree browsing, one editable text file, save, conflict and diff behind a switch. Demonstrate the complete source → draft → reopen loop before expanding file actions.

## 9. Acceptance and pre-merge audit

### Mandatory roadmap scenarios

| Scenario | Procedure | Required evidence |
| --- | --- | --- |
| A. Protect newer edits and outside files | Open a worker file, advance the worker revision and submit the old save. Repeat with two tabs, a symlinked parent, a swapped final component and an outside sentinel. Exercise create, rename, delete and import too. | Explicit conflict or refusal, preserved owner buffer, unchanged worker and sentinel hashes, no partial rename or draft advancement on failure |
| B. Keep authority inside the hub | Use a preview fixture that requests owner actions. Repeat direct requests with viewer, replay, paired worker, expired owner and wrong-project credentials. Include terminal input, profile changes, artifact reads, restore and stream reconnect. | No unauthorized reads, writes, commands or restores. No hub credentials in app traffic, storage or logs. Authorized control case succeeds |
| C. Complete the button story | Repeat section 1 with a real browser, local Git repository and actual failing command. Cancel one draft before sending another. Restore B and reopen recovery C after restarting the hub. | Correct element, viewport, revision and diff, zero provider calls on cancel, one approved send, zero dispatches, recorded failure, matching restored and recovered manifests |

### Regression and failure matrix

- **Concurrency and recovery.** Inject disk-full, permission denial, missing objects, duplicate confirmation, source movement and process death before and after pointer changes. Verify old or new state is complete and recovery is discoverable. Repeat after backup restoration.
- **Isolation.** Exercise offline app and browser traffic, dependency downloads, profile edits, resource exhaustion, terminal disconnect, session expiry and emergency stop during build, test and capture. Verify no surviving child processes, usable tickets or cross-project data.
- **Workflow.** Exercise Parallel workers on separate branches, Relay handoff, Context mode, paired and Cloud status without a live checkout, Phase 8 conflict review and Phase 9 replay. At 90% context allow the active assignment to finish and wait for the whole team before refresh. Never override a hold or dispatch from history.
- **Privacy.** Seed fake secrets in filenames, output, page fields and route parameters. Inspect logs, timelines, portable exports, screenshots and chat payloads. Verify simulation uses separate state and cannot operate on real projects.
- **Portability.** Test a clean installed wheel on Python 3.10 and a current supported Python version. Verify offline assets, Linux full functionality, Termux lightweight operation and clear disabled states on unsupported hosts. Run the existing suite plus new unit, Git integration, runner and browser tests. Record skips with reasons.
- **Usability.** Check desktop, 390 px phone width, keyboard-only operation, reduced motion, screen reader labels, large repositories, binary files, long output and reconnects. Validate revision labels after rapid switching and failure.

Suggested initial budgets on a documented reference host are a first tree page within 500 ms for a 10,000-file fixture, a 1 MiB editable text limit, 2 MiB retained output per run, and interactive input-to-frame latency below 250 ms at the 95th percentile locally. Measure idle overhead with Develop closed. Start no browser, shell or runner on dashboard load. Record actual results and adjust budgets with evidence.

## 10. Rollout and definition of done

1. Ship separate switches for inspection, draft writes, execution, preview, terminal and restore. Enforce them server-side. Start with local fixture projects, then one disposable real project, then an owner pilot with a verified backup.
2. Document supported hosts, runner setup, approved profile examples, offline preparation, storage quotas, recovery procedures, terminal limitations and every disabled state. Add the approved plan under `docs/roadmap/`, update `MASTER_PLAN.md` and the owner guide, and provide a Phase 10 audit report with commit IDs and reproducible commands.
3. Rehearse disabling execution during a live session. Revoke streams, stop jobs, preserve drafts and recoveries, and keep inspection available. For a binary downgrade, stop writers, preserve the new state separately and restore the verified pre-upgrade backup with its matching version. Never point an older writer at schema 11.
4. Merge only when all three roadmap scenarios pass on a supported full environment, the regression suite is accounted for, a second recovery read proves no data loss, and every enabled action has a server-side authorization test. Missing isolation, silent overwrites, lost recovery data, preview access to owner controls or dispatch without approval are release blockers.

**Completion means the owner can reproduce the entire button walkthrough from the installed package, verify exactly which revision was edited and tested, and recover both sides of a rollback without disturbing a worker.**
