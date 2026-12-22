# Phase 3 handoff · Parallel Mode

**Implementation update.** See the [Parallel runbook](parallel.md) for installation, migration through schema 6, rollback and commands. The [validation notes](validation.md) identify the local evidence and open live checks. The original brief follows for traceability.

**Starting point** — [v0.2.0 implementation](https://github.com/BlitzBiteYT/Orvyn/commit/5d75f1bd5c8943eea2b204985c81145fb6117b99). Check the current branch for later changes. The [master plan](../MASTER_PLAN.md) describes the whole product. This handoff covers the parallel pilot in section 21.

## Copy-ready prompt

```text
Implement Phase 3 (Parallel Mode) in https://github.com/BlitzBiteYT/Orvyn.
Read MASTER_PLAN.md, docs/phase-3.md, README.md, docs/pilot.md,
docs/shared-relay.md and docs/validation.md.
Inspect current main and run the existing tests first. Build and test the
feature, update the docs, and push a phase-3 branch for review. Do not
merge it or publish a release.

Keep Relay as the default. Add an opt-in parallel queue for one project,
with explicit task and attempt IDs, dependency checks, path-conflict
blocking, isolated branches and workspaces, and atomic worker claims.
Track PRs, CI and combined-build evidence at the exact tested commits.
Keep approvals, recovery holds, SSH permissions, reserve controls and the
read-only dashboard intact. Show all active and blocked tasks with reasons.

Prove two jobs overlap, a conflicting third waits, and dependent work
cannot start early. Test stale results, concurrent claims, target changes,
restart recovery and upgrade from v0.2.0. Run the full acceptance scenario
in this handoff. Use local fixtures where Cloud access is unavailable.
Report what ran locally, what ran remotely, any remaining live validation,
test results and the commit link. Never fabricate provider status.
```

## What to inspect first

Compare the [single-owner runbook](pilot.md) and [Shared Relay runbook](shared-relay.md). Review [the parallel execution rules](../MASTER_PLAN.md#09-parallel-and-relay-execution) and [delivery sequence](../MASTER_PLAN.md#delivery-sequence) before changing the scheduler.

| Area | Current behavior and implementation risk |
|---|---|
| [Store](../orvyn/store.py) | SQLite schema version 2. The latest plan supplies the implicit task for events, startup recovery and the hub monitor. An upgrade must preserve existing IDs, history, memberships and pending work. |
| [Workflow](../orvyn/workflow.py) | `current()` and `change()` select the latest plan. Route changes, checks, submissions, reviews and approvals to explicit task and attempt IDs. Reject ambiguous commands. |
| [SSH relay](../orvyn/relay.py) and [gateway](../orvyn/gateway.py) | Bind every offer, claim, checkpoint and result to the authenticated member and correct task. Preserve single-use tickets and late-report quarantine. Update revocation and recovery for multiple active attempts. |
| [Git](../orvyn/git.py) and [providers](../orvyn/providers.py) | `verify()` checks both branch heads. Preserve that protection. Local workers need isolated checkouts. Keep Cloud runs operator-assisted until launch and status capabilities are verified. |
| [CLI](../orvyn/cli.py), [worker commands](../orvyn/shared_cli.py) and [viewer](../orvyn/viewer.py) | Replace single-task displays with a queue and per-task detail. Retain compact phone output, cached usage, actual tmux panes and read-only web access. |

## Suggested implementation order

The following design is a starting point. Preserve the behavior and safety requirements if you choose another implementation.

1. **Separate plans, tasks and attempts.** Allow an approved plan revision to contain several tasks. Persist dependencies, declared paths, priority, branch, starting SHA, worker, run reference and evidence. Map each legacy plan to one task. Preserve old CLI behavior when exactly one task is in scope. Back up test state and verify migration with a pending offer and an interrupted run.
2. **Schedule eligible work.** Reject cycles and missing prerequisites. Normalize repository-relative paths, reject escapes and detect file, directory and ancestor overlaps. Treat unknown scope conservatively. Compare actual changed paths with declarations before integration. Show a reason for each hold. In one SQLite transaction reserve capacity, worker and scope. Keep slow Git, SSH and provider calls outside long write transactions and recheck state before accepting their results.
3. **Isolate execution.** Start the pilot at two workers, with a configurable ceiling of four ordinary worker slots. M01 manages, W01–W04 execute and R01 needs owner activation. Give each attempt its own branch and isolated Cloud task or local Git worktree. Drain parallel work before switching to Relay. Reconcile uncertain launches without duplicating them.
4. **Integrate safely.** Track PR number or URL, source and target SHAs, check runs, timestamps and evidence links. Missing or stale CI stays unverified. Build the combined candidate in isolation. If A merges while B is awaiting review, revalidate B against the new target, rerun affected checks and invalidate stale approvals. Never remove the target check simply to make B pass. Each merge still requires separate owner approval.
5. **Recover and explain.** Reconcile every active attempt after restart. Hold dispatch until owner recovery approval. Preserve independent review and merge decisions. Surface running, waiting, paused, blocked and uncertain states in terminal and dashboard views. Keep provider automation and automatic context rollover for later phases.

## Acceptance scenario

Use a disposable repository with a known base commit. For the local test, allow three slots and leave W03 free so capacity cannot explain why C waits. Hold A and B at a synchronization point and assert both are running before releasing either. Keep the live pilot at two simultaneous Cloud runs.

| Task | Declared scope | Expected behavior |
|---|---|---|
| A · API change | `src/api/` | W01 starts from the approved base. |
| B · CLI change | `src/cli/` | W02 runs concurrently on another branch. |
| C · API follow-up | `src/api/routes.py` | Waits while A owns the overlapping path, even if W03 is free. Recheck before dispatch. |
| D · Integration test | `tests/integration/` | Depends on A and B. Waits until both meet the plan's acceptance conditions. |

- Race two clients for one assignment. Exactly one wins. Reject another worker's claim and a result from an obsolete attempt without changing current progress.
- Interrupt the hub while A and B run. Verify both appear in recovery, a completed remote task is not duplicated, and no new assignment starts before approval.
- Change the target between reviews. Confirm stale checks and approvals cannot authorize the new candidate. A failing combined build must block integration.
- Run `python3 -m unittest discover -v` and `python3 -m orvyn demo`. Add repeatable parallel tests and document the exact reproduction commands. Run with tmux and OpenSSH tools available and report any skips.
- **Live pilot evidence** requires two independent Cloud task references, proof of overlap, C's recorded wait reason and a passing remote build for the combined SHA. If access is unavailable, document the unverified steps separately. Never commit credentials, private transcripts or sensitive run details.

Keep [validation notes](validation.md) current and include the Phase 3 setup, upgrade and rollback procedure in the repository.
