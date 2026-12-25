# Orvyn Phase 9 | Living Hub 2.0

**Implementation proposal** · Based on [main at e0493aa](https://github.com/BlitzBiteYT/Orvyn/tree/e0493aa) · [Phase 9 roadmap](https://github.com/BlitzBiteYT/Orvyn/blob/e0493aa/docs/roadmap/phase-9.md) · [Shared requirements](https://github.com/BlitzBiteYT/Orvyn/blob/e0493aa/MASTER_PLAN.md#shared-requirements-for-phases-814)

## 1. What the owner should be able to do

Open Living Hub, select a task and answer four questions within one view. Who has it? What was last reported, and how recently? What passed or failed on this revision? How did it get here?

The first demonstration should follow **one real task from assignment through review**, with a question to another worker and a failed check along the way. Let the owner scrub back to the failure, replay the exchange twice, then return to the current state. The work must continue independently throughout. The strongest proof is that the task history, provider calls and Git refs are identical with and without a viewer.

**Recommended priority** — establish reliable history and permissions first. Build the scene and timeline from the same data. Add motion once every transition can be explained in the text view.

## 2. Reuse the Phase 8 foundation

| Existing behavior verified in the repository | Phase 9 change |
|---|---|
| [Living Hub](https://github.com/BlitzBiteYT/Orvyn/blob/e0493aa/orvyn/web/living.js) already supports drag, pinch, pan, zoom, three saved layouts, motion modes and an inspector. | Keep these controls and the Overview miniature. Add a synchronized list, task focus, explicit reset choices and a dedicated timeline. |
| [Avatars](https://github.com/BlitzBiteYT/Orvyn/blob/e0493aa/orvyn/web/avatars.js) use bundled SVG shapes, eyes and accessories. | Make body silhouettes distinguishable at small sizes and keep faces independently editable. Preserve existing nicknames and choices. |
| The scene infers some activity from a visible CLI progress line. Dots represent ongoing work. | Label observed hints, expire them and reserve directional message effects for actual recorded exchanges. |
| [Viewer](https://github.com/BlitzBiteYT/Orvyn/blob/e0493aa/orvyn/viewer.py) already authenticates reads, filters screens and uses query-only connections. [Live sharing](https://github.com/BlitzBiteYT/Orvyn/blob/e0493aa/orvyn/live.py) expires paired frames after four seconds. | Reuse existing capture and authorization. Show stream health independently of assignment health. |
| [Dashboard](https://github.com/BlitzBiteYT/Orvyn/blob/e0493aa/orvyn/dashboard.py) offers up to 250 audit summaries with an explicit grant. [Playback](https://github.com/BlitzBiteYT/Orvyn/blob/e0493aa/orvyn/recording.py) handles encrypted pane recordings. | Add bounded, permissioned **session replay** for state transitions. Leave existing recording grants, keys, retention and frame navigation intact. |
| [Workflow](https://github.com/BlitzBiteYT/Orvyn/blob/e0493aa/orvyn/workflow.py) updates task versions. [Threads](https://github.com/BlitzBiteYT/Orvyn/blob/e0493aa/orvyn/threads.py) emit assistance events with question and post IDs. | Capture the resulting ownership and permitted routing metadata at commit time. Current task rows cannot reliably reconstruct prior owners. |

Keep Python 3.10+, bundled browser assets, no JS build step, no external fonts, no remote analytics and no new always-running service. Retain the existing DOM/SVG scene unless profiling on a low-power device shows a real bottleneck. The Phase 10 editor, Phase 11 unattended operation, Phase 12 cost forecasting and Phase 13 mobile app stay separate.

## 3. The first end-to-end story

Use an isolated project with synthetic names, disjoint file scopes and two approved Parallel assignments. Use the normal owner workspace or CLI for all mutations.

| Step | Hub observation | Owner sees |
|---|---|---|
| 1 | M01 proposes T12 for W02 and T13 for W03. Owner approves. | Approved, awaiting start. No running animation. |
| 2 | W02 starts T12. W03 starts T13. | Separate task badges and current attempts. One handoff per confirmed assignment. |
| 3 | W02 asks W03 a blocking contract question. Retry with the same request key. | One permitted question indicator. T12 shows a submission hold. W02 retains T12. |
| 4 | W03 replies. The sender resolves the question. | A return indicator and a separate resolution entry. The reply alone cannot clear the hold. |
| 5 | T12 fails tests, then passes on a corrected checkpoint. T13 still has pending checks. | A failure marker persists in history. No project celebration. |
| 6 | T12 is submitted and independently reviewed. All applicable checks for both tasks become current and passing. | The reviewer appears separately from the author. One success indication for the verified set. Merge remains a separate decision. |
| 7 | Owner replays steps 2–6 twice while live state advances. | Identical historical task owners and positions on both passes. Return to live fetches a fresh snapshot and skips past effects. |

Repeat with Relay. Leave a nonblocking question for the next approved turn. Never start a second active Relay worker for the demonstration. Also test a real reassignment after an approved retry. A message, task submission and reassignment are three different transitions.

## 4. Data contract and history

### 4.1 Establish the sources of truth

Inventory every action in `store.event`, `workflow.change`, planning, Relay, Context, integration, operations, Phase 8 assistance and resolution paths. Record which writes occur before and after each event. Include direct SQL updates and recovery changes. An audit event may be emitted before later writes in the same transaction. Capture the final committed state at a verified boundary.

| Display fact | Authoritative source | Fallback |
|---|---|---|
| Assignment, attempt and task stage | Committed plan and attempt changes | Unknown owner until an authoritative snapshot |
| Question, reply and escalation | Validated assistance action plus allowed sender and recipient roles | Omit private or ambiguous routing |
| Coding, thinking, testing, reviewing | Explicit current provider or hub observation, then a fresh authorized CLI hint | Working, or unknown if liveness expired |
| Submission or review decision | Committed workflow or resolution event | Show the last known stage. Never invent a reviewer identity. |
| Stop, recovery, context wait and session refresh | Hub controls, session and batch state | Hold or unknown, never presumed success |
| Required checks | Current task evidence, candidate build and CI, applicable workflow policy | Pending or unknown if evidence is missing or inconsistent |

### 4.2 Recommended storage design

First prototype a replay from existing events. Compare it with actual task snapshots after each commit. In particular test reassignments, deleted or revised source data and old attempts. **Recommend an additive schema 10 projection if the audit lacks any required historical facts.** A projection here means a compact, sanitized record of the state visible after a change. Keep the canonical audit unchanged. Avoid a migration if the prototype proves equivalent coverage.

- Use a project-local history generation, ordered sequence and sub-index for multiple facts in one transaction. Store recorded UTC time, event kind, task number, attempt number, previous and current slot, stage, typed check status and safe flags as needed. Sequence determines order even for equal or reversed clocks.
- Record the first known state at upgrade. Label earlier intervals unavailable unless a fixture proves exact reconstruction. Never repair old history by guessing from the latest worker.
- Persist safe deltas in the same transaction as their source. No second writer, background scraper or writes from browser requests. Store a resumable snapshot at boundaries and provisionally every 100 visible changes. Deduplicate by source identity. Do not write every poll, screen frame or animation.
- Define a replay session as one hub lifetime with an opaque ID. Worker session refresh and retries are markers inside it. A crash leaves an interrupted end. Start a new segment on restart and show unfinished assignments under recovery until reconciled.
- Prototype a limit of 10,000 deltas per project with a size cap of 16 MiB for the new history. Prune complete segments first and retain a valid starting snapshot for any remaining suffix. Show a truncation marker. Never prune canonical audit data for this feature. Benchmark write latency and disk growth before fixing defaults.
- If schema changes, update `migrations.py`, `store.py`, `backup.py`, restore version checks, schema validation and upgrade documentation together. Exclude derived replay rows from portable backups by default. After restore rotate the generation, start a fresh baseline and label the discontinuity. Preserve Phase 8 deletion ledgers, holds, grants and approval bindings according to existing restore rules.

### 4.3 Viewer reads and privacy

Proposed new switch `orvyn watch --share-timeline` grants sanitized activity history. Existing links keep their existing rights. Explicitly explain that timing and participant identities can themselves be sensitive. Without the grant show current authorized status only, with no historical query or private interaction effects. Keep `--share-audit`, `--playback`, `--files`, `--status-only` and worker screen selection independent. Status-only plus timeline may show safe events but never screens.

Add authenticated GET routes through `viewer.py` and `Dashboard.read`. Proposed interface follows.

| Route | Result |
|---|---|
| `/timeline/sessions` | Paginated authorized session IDs, bounds and completeness flags |
| `/timeline/snapshot?session=…&at=…` | Closest valid baseline at or before the cursor, layout-independent slot and task state, generation and upper bound |
| `/timeline/events?session=…&after=…&until=…` | At most 200 authorized deltas, next cursor, high-water mark, explicit gaps and end flag |

Bind cursors to viewer, generation, session and filter scope. Validate ranges and bound response bytes. Read snapshot and high-water mark from one consistent database view. Use opaque page cursors so filtered audit sequence numbers do not expose private event counts. A filtered event is not a gap. A missing authorized segment is a gap. Reject unauthorized reads before returning existence, counts or timing details.

Example of a permitted browser event

```json
{"v":1,"cursor":"c24","elapsed_ms":4300,"kind":"assistance.reply","task":12,"from":"W03","to":"W02"}
```

Use an allowlist of enums, validated slot IDs, numbers and booleans. Build bubbles from fixed templates such as “W03 replied on T12”. Never serialize raw event details, question text, memory, prompts, filenames, terminal output, session credentials, run tokens, provider references or free-form errors. Keep labels as text nodes. Exclude unauthorized events on the server before pagination. Test the actual network payload and browser storage as well as the rendered DOM.

## 5. Scene and interaction design

### 5.1 Layout

- Center Atlas (M01) in a fit-to-view default. Arrange W01–W04 around it and keep R01 visible with a reserve label. Show stable IDs alongside nicknames. Give each slot a consistent silhouette, face and keyboard focus target.
- Preserve wheel or button zoom, pinch, drag, fit, fullscreen, inspector and swipe. Distinguish click from drag. Clamp positions on resize, handle pointer cancellation and provide keyboard move and recenter controls. Separate **Fit view**, **Reset positions** and **Reset appearance**.
- Migrate `orvyn.living.v1` preferences defensively to a versioned local format with normalized coordinates. Namespace by an opaque project identifier. Validate shape enums and finite bounds. Fall back to in-memory defaults if storage fails. Never persist tokens, tasks or frames.
- Freeze a copy of the current layout when replay starts. Both passes use exactly that layout. Pan and zoom are temporary. Historical events never alter local preferences. Return restores live framing. This defines layout equality without recording someone's browser movements.
- Desktop uses a map, a collapsible task inspector and timeline below. At narrow widths prioritize the selected worker, task stage, age and **Return to live**. Offer a full-width list with identical details and actions. Keep the Overview miniature lightweight.

### 5.2 Activity and freshness

Keep assignment, task stage, screen connectivity and last reported activity as independent fields. A dropped screen cannot end a task. A stale heartbeat cannot put a worker to sleep.

1. Display emergency stop and recovery prominently even when telemetry is stale. Preserve last known holds with an age. Freeze affected motion immediately.
2. Show disconnected, uncertain, unshared, sensitive screen, status-only and idle as distinct labels. Honor the existing four-second paired expiry and local identity checks. Clear the frame and cached progress hint on loss, replacement or change of attempt.
3. Use a monotonic browser clock for elapsed time. Track the last successful poll separately from the last changed frame. Propose a five-second foreground timeout for missing viewer updates and a five-second lifetime for unrefreshed CLI hints. Test both against slow devices. Provider status follows its own observation policy.
4. Use a typing gesture for coding, a small thought indicator for thinking, a progress indicator for testing, a document for reviewing and a sleeping pose only for confirmed idle. Use neutral Working for an active assignment with no reliable detail. Label a CLI interpretation as an observed hint. Never archive screen-derived text.
5. A worker flagged at 90% may finish. Show waiting after completion and refresh only after the whole captured team finishes and the replacement session is observed. Preserve the configured threshold. A task blocked on assistance can still have a running process.

### 5.3 Effects and success rules

Use one short directional particle burst per permitted message and a task badge moving between actual endpoints for a confirmed handoff. A submission can move a review badge while the author remains visible. No cyclic dots that look like fresh messages. Cap bursts, collapse rapid repeats into a count and show equivalent text. Remove effects at seek, disconnect and tab hide.

**Define success on the hub.** Treat “project checks” as all applicable checks across the current approved project work, including unfinished groups. Freeze membership and evidence identities for each evaluation. Do not let a failed task disappear from the denominator because it stopped running. A superseded or explicitly cancelled scope needs a recorded disposition. Agree on the exact membership rule in milestone 9.0.

- Require a nonempty scope. Check task tests against the current attempt and checkpoint. In Parallel include the required build and CI evidence against the exact head, target and candidate using the same validation rules as `integration.py`. In Relay require its applicable checks. Further review and merge authorization remain independent.
- Any failed, missing, stale, pending, invalidated or unknown requirement suppresses success. Also suppress during stop, recovery or an unresolved blocking condition. Target drift, new work or a changed resolution invalidates the previous result.
- Emit a stable success ID only on a verified transition into all-pass. Deduplicate by scope and revision identities. Repeated identical evidence and reconnects cannot retrigger it. An initial snapshot of an already-green project shows a static badge. One short celebration per live viewer for a newly observed success. Replay shows the recorded milestone without triggering live effects.
- Reduced motion uses a static “All required checks passed” label. Keep the black-and-white theme. Green additions and red deletions retain plus and minus signs. Use text and icons for every state.

## 6. Real CLI inspection

Selecting an avatar opens its inspector with the actual authorized screen when available. **Focus CLI** opens the existing Codex Live pane for the same slot and current attempt. Revalidate before display and after capture. A replaced process, revoked device or mismatched run clears the old image. Never silently attach another pane.

| Worker type | Inspector behavior |
|---|---|
| Local interactive Codex | Reuse verified tmux capture, cursor, colors and existing sensitive-frame suppression |
| Paired SSH worker | Reuse the opted-in stream, expiry, claim and revocation checks. Show last contact and reconnection guidance. |
| Cloud, App Server, Ollama or noninteractive manager | Provider status and last observation. No fabricated terminal or simulated typing. |
| Status-only link or ungranted slot | Explain that a screen is unavailable under this link. No extra capture request. |
| Historical selection | Show recorded metadata only. Require explicit return to live before opening a current pane. |

No shell input, manager prompts, assignment, approval, merge or stop buttons in the viewer. The private owner workspace remains the control surface. Never expose paired sharing in Offline Mode.

## 7. Replay engine

Use one deterministic state transition function for live events and replay. Inputs are a known state and an ordered event. Outputs are the next state and optional presentation cues. The function cannot call a command, provider, network API, local storage or Git. Only the live presentation layer may act on live cues.

1. **Enter replay.** Select a session and optionally focus a task. Freeze its upper cursor, layout and scope. Give the player a separate state object and a prominent “Replay · recorded time” banner. Clear live screen pixels and stop updating historical nodes from live polls.
2. **Play.** Offer pause, previous and next event, 0.25×, 0.5×, 1×, 2× and 4×, a range slider, timestamp, task filter and jump to failure or handoff. Use recorded intervals. Label any user-selected compression of idle periods. Filtering changes what is highlighted, never which prerequisite events are applied.
3. **Seek.** Cancel obsolete reads, load the nearest earlier snapshot and reduce forward to the requested cursor with effects disabled. Discard late responses by request generation. At equal timestamps use recorded sequence. Step-by-step playback and direct seek must produce identical state.
4. **Handle gaps.** Show start and end bounds where known. Distinguish retention, recording interruption, incompatible event versions and clock anomalies. Do not animate across unknown ownership. Resume from the next trustworthy snapshot, or stop with an incomplete-history label.
5. **Stay isolated.** Keep a separate minimal live health indicator for stop, recovery or loss of connection. Never overwrite the replay state with current data. No recording keys, terminal frames, queued actions or automatic execution during replay. If access expires, clear cached private data and require reauthentication.
6. **Return to live.** Cancel playback timers and reads, discard buffered cues, regain a current authorized snapshot, reconcile attempt identities and restore live layout and selection if valid. On failure show disconnected. Never label replay data as live.

### Accessibility and resource targets

Support Tab, arrow navigation, Enter to inspect, Escape to close and standard keyboard slider controls. Add visible focus, accessible names with slot and task, a concise polite announcement for meaningful changes and no focus jumps on polling. Respect system reduced motion on first load and when it changes. Keep a separate scene-motion pause and replay-time pause. Test both together.

Proposed budgets to measure on baseline desktop and a named Termux phone

| Measure | Initial target |
|---|---|
| Hidden or offscreen scene | Zero ongoing animation callbacks after settling. Pause replay time and timeline prefetch. Preserve existing low-rate health checks and independent recording. |
| Visible scene | One animation loop, up to 30 fps normally and 15 in Battery mode. No continuous decorative loop in Reduced. |
| Replay memory | Keep a bounded window of pages and checkpoints. No accumulating nodes, timers or listeners after 50 enter/seek/exit cycles. |
| Seek latency | On 10,000 synthetic changes, p95 below 250 ms desktop and 750 ms on the test phone with local data. Report transport latency separately. |
| Dispatch and storage | Compare with viewer disabled. Investigate more than 10% p95 write latency regression. No extra provider calls, capture processes or external requests. |

These are design targets. Measure them before promising device support.

## 8. Implementation sequence

Estimates assume one engineer familiar with Orvyn. Each milestone includes focused tests and review. Device availability and provider access can extend elapsed time.

| Milestone | Depends on | Work and exit criterion | Engineer-days |
|---|---|---|---|
| 9.0 Baseline and decisions | Phase 8 | Record current suite, gallery and resource use. Capture one Relay and one Parallel history. Decide event coverage, success scope, retention and permissions. | 2–3 |
| 9.1 History and permissions | 9.0 | Build safe observations, baselines, gap handling and bounded authenticated reads. Demonstrate no private text or unauthorized metadata on the wire. Include upgrade and restore if needed. | 5–8 |
| 9.2 Shared state model | 9.1 | Implement pure transitions, freshness, hold precedence, duplicate suppression and evidence validation. Compare every state against fixtures. | 3–5 |
| 9.3 Scene and worker list | 9.2 | Adapt the existing SVG, inspector, local layouts, reset, small screens and keyboard navigation. All features usable without animation. | 4–6 |
| 9.4 Live inspection | 9.2, 9.3 | Verify local and paired mirrors, status-only fallback, stale cleanup, selection races and Cloud cards. | 2–4 |
| 9.5 Session replay | 9.1–9.3 | Add timeline controls, bounded seeking, gap markers and isolation. Replay the same handoff twice with no side effects. | 5–8 |
| 9.6 Motion and performance | 9.3–9.5 | Add gestures, bubbles, handoffs and one-time success. Verify Reduced, Battery, hidden tabs and device budgets. | 3–5 |
| 9.7 Release rehearsal | All prior | Run cross-mode, migration, permission and physical device checks. Publish results, screenshots, limitations and rollback steps. | 3–5 |

**Total estimate — 27–44 engineer-days**, roughly 6–9 working weeks. Re-estimate after 9.0. The largest uncertainty is reconstructing historical ownership and check validity across modes. If historical reconstruction is incomplete, ship a clear start-of-coverage boundary.

### Suggested first pull requests

1. **Characterize current behavior.** Extend `tests/test_living.py`, `tests/test_live.py` and `scripts/dashboard_gallery.py`. Save expected state at each transition from the demonstration. Include one interrupted hub and two tasks with identical display names.
2. **Make the history contract testable.** Add proposed `orvyn/timeline.py` and `tests/test_timeline.py`. Test serialized output against an allowlist and prove permissions before adding a visible control. Include schema and backup changes in one reviewed change if required.
3. **Deliver the first usable replay.** Add proposed `orvyn/web/timeline.js` to the viewer asset map and `index.html`. Wire one task through `view.js` and `living.js` with a text list, step buttons and Return to live. Verify installed package assets, not only the source checkout.
4. **Finish the scene.** Update `avatars.js`, `living.css`, `pages.js` and the inspector. Layer the optional motion and timeline polish on top of the tested state transitions.

## 9. Acceptance and audit matrix

### A. Replay without dispatch

Capture an initial snapshot, event sequence, final per-task owner and attempt, normalized layout and check state. Record job counts, dispatch calls, approved-plan digests, Git refs, hub control rows and provider requests. Replay twice, seek backward across a reassignment and reload at the final cursor. Compare both results against the frozen history. Verify no commands or writes attributable to playback. Repeat while a real live assignment changes. Compare with the frozen endpoint until returning to live.

### B. Mirror loss and failed checks

Disconnect a paired device during work. Within its four-second expiry plus one foreground poll, remove old pixels, label the stream stale and retain the last known assignment. Replace a local process in the same pane. Confirm the new stream requires valid authorization. Fail one required check while all others pass. Repeat with absent CI, pending build, stale target, reworked source, superseded resolution, uncertain run and zero eligible tasks. Expect zero success animations. Advance a valid scope to passing and duplicate the event. Expect one live indication.

### C. Small screens, keyboard and power

Test 320, 390, 768 and 1440 CSS pixels, landscape rotation, 200% zoom, touch, keyboard-only input and system reduced motion. Select all six slots, inspect details, reset layout, replay, seek and leave without dragging. Verify focus restoration and readable labels. Hide the tab for a minute, then resume after a worker disconnects. Check callback counts, stale-screen clearing and absence of catch-up effects.

### Additional regression gates

| Area | Required proof |
|---|---|
| Phase 8 privacy | Seed unique synthetic secrets in messages, whiteboard, memory, review, terminal and prompt. Verify no secret in timeline responses, bubbles, logs, storage or saved fixtures. Test another project using the same IDs. |
| Permission combinations | Missing token, wrong link, status-only, restricted workers, timeline only, audit only, recording only and combinations. No new rights through another route. |
| Context and safety | Exercise 89% → 90%, another active worker, group refresh, emergency stop mid-animation, recovery and a late event from a previous attempt. |
| History integrity | Equal timestamps, clock reversal, page boundaries, duplicate delivery, trimmed segment, restart, restore, malformed payload and seek while a previous request is pending. |
| Offline and simulation | Deny outbound network access. Verify local-only assets, no remote sharing, clearly marked simulated events and no production state changes. |
| Existing dashboard | Preserve Overview, Codex Live, terminal recordings, Tasks, Changes, checkpoint comparisons, independent screen grants and the owner workspace. |
| Upgrade and recovery | Fresh install, existing schema 9 project, older supported snapshots, interrupted migration if applicable, restore without replay data and preservation of Phase 8 holds and revocations. |

Baseline commands for a provisioned disposable development checkout

```sh
python -m unittest tests.test_living tests.test_live tests.test_dashboard tests.test_collaboration -v
python -m unittest discover -v
ruff check orvyn tests
ruff format --check orvyn tests
for file in orvyn/web/{avatars,living,pages,view,timeline}.js; do
  if [ -f "$file" ]; then node --check "$file" || exit 1; fi
done
PYTHONPATH=. python scripts/dashboard_gallery.py "$PWD/phase9-gallery"
```

Use a fresh gallery directory and synthetic data. Record discovered, passed, skipped and failed counts with explanations. Run the new timeline tests explicitly when introduced. Include the installed wheel and a real tmux session. A desktop browser emulating phone width does not establish physical Termux performance.

## 10. Rollout, rollback and completion

**Rollout.** Start with a development flag and synthetic fixtures. Then enable the text view and opt-in history on a private project. Add interactive replay, then motion. Keep a list-only fallback if rendering fails. Leave history opt-in after release. Retain the current deployment commands and distinguish planned flags from shipped CLI in documentation.

**Rollback.** Disable timeline sharing and the enhanced renderer first. Retain current read-only monitoring and the existing recording path. Stop writers and preserve state before any database downgrade. If schema 10 is adopted, restore a verified pre-upgrade copy into a separate private home with matching clients and reconcile work completed since the backup. Never edit the schema version by hand.

**Evidence to publish.** Update README, `MASTER_PLAN.md`, `docs/roadmap/phase-9.md`, `docs/dashboard.md` and `docs/validation.md`. Replace the dashboard guide's obsolete review-branch install example and old schema guidance. Include the permission matrix, annotated desktop and phone screenshots, reduced-motion example, event coverage start, retention behavior, performance measurements and field limitations.

**Completion decision.** All three roadmap scenarios must pass. Block release for unauthorized disclosure, replay-triggered actions, false ownership, stale visible terminal content or a false success indication. Record unavailable device and provider checks explicitly. Keep any unverified capability disabled on the affected platform until tested.

**First implementation task** — build the two-worker history fixture and compare its reconstructed ownership and check state with actual hub rows after every transaction. This experiment determines whether Phase 9 needs a database migration and prevents the team from designing animations around information the hub never recorded.
