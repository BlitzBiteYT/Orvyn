# Phase 11 pre-merge audit

[Roadmap](roadmap/phase-11.md) · [Master plan](roadmap/phase-11-master-plan.md) · [Owner guide](goals.md)

Reviewed `fce2114` against the Phase 10 base `0baa233`. Commit `919b4bf` contains the implementation corrections and regression tests. Commit `19bd045` adds two more crash tests. This audit covers the opt-in hub workflow. A live provider rollout is a separate operator decision.

## Findings and corrections

| Finding | Correction | Evidence |
| --- | --- | --- |
| Changing a goal could restart repair accounting | Carry forward failed attempts and prior repair starts. Show closed predecessors in the review document. Enforce backoff and the launch cutoff. Escalate a repeated failure on the same tree or the same gate profile, exit and output signature. | Revised plan, renamed successor, zero repairs and final repair tests |
| Outstanding charges could escape a later project limit | Recheck project caps and fresh readings at reservation and launch. Reject relaxed approved limits. Keep uncertain costs reserved. Retain a single settlement per returned run. | Policy, budget and final reservation tests |
| Only managed turns reached automatic checks | Add a separate zero-call window to verify a stopped, authenticated handoff. Require matching assignment, model and checkpoint. | Manual handoff and offline local Git tests, connector regression suites |
| Source evidence could survive changed inputs | Recheck gate profiles, immutable tree, task and target, runner files and selected executables. Block reuse while a newer plan controls the task. | Changed checkpoint, target, runner and revised assignment checks |
| Relay built the candidate against the owner's checkout | Run candidate builds in an isolated worktree at the requested commit. | Real Git candidate, local build, fixture CI, owner approval, push to disposable origin and completion |
| The merge path lacked a documentation decision | Generate a local changelog proposal, display it in Develop and bind the decision to the attempt, proposal and candidate. Check the decision at approval and completion. | Missing decision and wrong candidate denied before the successful integration |
| Historical evidence could look current | Show each required gate, mark replaced attempts stale, preserve diagnosis, bounded changed paths and remaining obligations. Snapshot on holds, restart, expiry, completion and owner request. | Repair, history, recovery and backup tests |

## Required scenarios

**A. Approval invalidation** — The provider fixture waits at the thread handshake after reservation. Editing the milestone supersedes the old revision. The old attempt requires reconciliation, the new draft has no approval, and the fixture receives zero turn starts. Separate tests reject stale digests, direct dispatch and changes to a confirmed browser payload. Simulation leaves the draft unchanged and creates no provider request.

**B. Stop and recovery** — A real isolated check fails and a second attempt enters dispatch. Stop and crash recovery preserve the two original attempts and refuse resume. The two boundary tests stop before the repair request and after receipt by the fixture while its reply is withheld. Both reject repeated resumes and premature settlement, preserve 100 cents of outstanding estimates and produce no replacement turn. Restored backups stay disarmed. Existing operations tests cover overlapping stops, scheduled interruption and recovery. The cost tests exercise one-time settlement and two eligible workers competing for a single funded turn.

**C. Context and exhaustion** — W02 starts a slow sandbox check before W01 reports 91% occupancy. Both join the barrier. Publishing W01 alone rotates no session. After both verified handoffs only W01 rotates. A separate final-repair drill fails the feature gate with exit 7 twice, retains both results and blocks more work.

## Permissions and execution boundaries

| Caller | Permitted surface |
| --- | --- |
| Local owner | Review, simulate, draft, approve, schedule, pause, reconcile, settle and document under existing shell access controls |
| Owner browser | Authenticated session and CSRF checks. Approval, arm, resume and documentation review require a payload-bound confirmation and any configured PIN. Settlement and resolution use the CLI. |
| Viewer, paired worker and mobile control | No goal authorization. Read-only viewers have no POST handler. Paired and mobile commands use their existing restricted command sets. |
| Hub | Start approved managed turns or verify an eligible handoff under a valid lease. A stop, recovery hold, uncertain result or invalid approval prevents automatic replacement. |
| Test subprocess | Read the selected source copy under Bubblewrap with bounded runtime and no network or hub credentials. Missing isolation blocks arming. |

## Verification and limits

The Linux checks used temporary repositories, a local Codex App Server protocol fixture, simulated CI responses, real Git operations, Chromium at 390 × 844, isolated command execution and a real hub database. The fixture made no paid calls. The installed wheel was tested outside the source checkout. Owner HTTP checks rejected viewer credentials on all 14 goal operations and rejected expired owner access. Standard-library-only CLI checks used Python with site packages disabled.

The first concurrent run exposed the Relay build issue and a test hub shutdown timeout after the final repair assertions. The installed runs below supersede those earlier results.

| Verification | Result |
| --- | --- |
| Python 3.12.14, full suite across test groups | 187 unique tests, 185 passed and 2 skipped. The skips require a provisioned local Ollama model for live inference and review. The large upload test ran. |
| Installed wheel, Python 3.10.22 and 3.12.14 | All 26 goal tests and the viewer permissions regression passed on each interpreter. The two extra crash tests ran separately against the same installed code. Counts above include each test once. |
| Source and static checks | All 76 packaged Python, HTML, CSS and JavaScript files matched the checkout. Ruff lint and formatting, both edited JavaScript syntax checks and Git whitespace checks passed. |

## Rollout

Keep publication, integration and changes to scope under owner control. A managed result waits for owner publication and sync before repair. Other connectors use their existing return paths. Automatic account creation, remote launches and provider fallback remain disabled. Turn controllers exit when their work ends. The hub preserves the worker identity and outstanding obligations.

Charges are estimates until reconciled against owner receipts. System executable fingerprints do not attest every transitive dependency. Pin the environment for the approved window. The local documentation template omits free-form instructions and raw logs. Review any proposed text before publishing.

Native Android and Termux hardware, a live paired host, paid Business and Cloud accounts and a full overnight production pilot were outside this fixture run. Before widening rollout, verify a private backup, simulate the plan, supervise one worker with zero repairs, then two with one repair. For rollback, stop and disarm, reconcile providers and spending, preserve the evidence, and restore matching code and state as described in the [owner guide](goals.md).
