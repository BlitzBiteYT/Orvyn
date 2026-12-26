# Goal Mode and Overnight Mode

[Release audit](phase-11-audit.md) · [Implementation plan](roadmap/phase-11-master-plan.md) · [Operations](operations.md) · [Managed provider](provider-automation.md) · [Integration](parallel.md)

Use this mode when you want the hub to start approved assignments, verify returned trees and attempt limited corrections during one scheduled window. A successful run leaves verified work ready for review. Only an owner can publish or authorize integration.

## Before upgrading

Stop all writers, preserve the complete private state directory and worktrees, and upgrade all clients together. Schema 12 adds goal revisions, attempt reservations, isolated gate evidence and report snapshots. Older tasks and schedules retain their existing controls. No goal is armed on upgrade. To downgrade, reconcile work and restore the matching pre-upgrade copy with the earlier code. Never edit the schema number by hand.

For managed execution use a private Linux hub with the [Develop isolation prerequisites](develop.md), a registered Git origin and a managed Codex app-server account with the expected Business workspace. Leave the hub running. The browser can disconnect. Test with a disposable project first.

## Review a goal

1. Ask M01 for a plan in [Manager Chat](owner-workspace.md), or import an owner plan with `orvyn plan`. Define literal paths, dependencies and acceptance criteria. Approve the task plan. For workspace assignments select **managed** under Worker Models first, with a fixed model, default speed and effort, and enough extra attempts for any repairs.
2. Open **Goals**. Load the current tasks and edit the JSON. Each milestone names one task by its numeric ID. Choose the outcome, worker, model and any additional milestone dependencies. Use a distinct worker for simultaneous tasks. Paths come from the underlying approved tasks. An empty path list allows the whole repository.
3. Save a revision. Review the preview, warnings, dependency list, changes and exact gate arguments. Keep credentials and private tokens out of commands, objectives and workspace names. The worker receives gate arguments. The private database and its backups retain the review document.
4. Hold **Approve plan** for two seconds and enter the workspace PIN if configured. Separately hold **Arm window**. Refresh the queue to see progress. **Stop all** remains available in the header.

The CLI uses the same revision, under local owner access and any configured shell unlock. Use a private file outside the project.

```sh
umask 077
orvyn goal template > "$HOME/overnight.json"
# Edit the file, including workspace, worker models, dates and real checks.
orvyn goal draft "$HOME/overnight.json"
orvyn goal review
orvyn goal simulate
# Set DIGEST to the complete digest of the revision you reviewed.
orvyn goal approve "$DIGEST"
orvyn goal arm "$DIGEST"
orvyn goal status
```

Simulation computes best-case waves from task paths, dependency edges, slots and spending allowances. It makes no provider calls and executes no commands. It assumes successful publication between waves. It cannot prove live availability, check duration or provider charges.

Saving a new draft supersedes a live authorization. Earlier attempts remain visible with `orvyn goal report --id 1`. If an edit interrupts work, reconcile that work before approving a fresh draft. Disarm a draft to return its idle tasks to manual scheduling.

A revision keeps the task’s repair history. When a renamed assignment continues a closed task, include its earlier numeric ID as `successor_of` on the new milestone. The preview shows the lineage. Orvyn can infer a predecessor for an exact match on objective, paths and acceptance criteria. Check the link before approval. A retry waits 2, 4 or 8 seconds, depending on the repair number. The hub blocks the retry if that delay reaches the launch cutoff.

## Limits and evidence

| Field | Meaning |
| --- | --- |
| `start`, `end`, `zone` | One local ISO interval with whole seconds and an IANA zone. Include the start, exclude the end. Nonexistent times are rejected and repeated times use the first occurrence. |
| `seconds` | Maximum elapsed run time, up to 86,400 seconds. Pauses consume this allowance. The earlier of the run deadline and window end wins. |
| `policy`, `finish_seconds` | Use `pause` with 0, or `finish` with a positive interval reserved at the end for existing work. No new turns or repairs start in that interval. Both request interruption at the hard deadline. |
| `concurrency`, `test_slots` | Relay allows one worker. Parallel allows up to the configured slot count across W01–W04. The number of simultaneous test processes is separately bounded from 1 to 4. |
| `calls`, `repairs` | Count each reserved provider turn, including uncertain launches. Allow 0–3 extra turns per task. Existing worker and project restrictions can lower this limit. The original failure opens project repair tracking. Three more failed repairs exhaust it. |
| `cents`, `reserve` | Estimated total and per-turn reservation. Set both to zero to disable this goal estimate. Provider billing can exceed estimates. Project budgets and usage freshness rules remain active. |
| `gates`, `timeout` | A list of unique gate names with executable argument arrays. Each must exit 0 within 1–120 seconds. A repair reruns the failed gate first and then the remaining gates. |
| `milestones[].depends` | Other milestone task IDs whose source verification must pass first. Existing implementation dependencies still require integration. A target move needs renewed review. |

Example gate for a project with a Python unittest suite:

```json
{"name":"regression","argv":["python3","-m","unittest","discover"]}
```

Each managed turn uses an isolated worktree. Returned source passes the existing scope checks, including both sides of renames, before tests run in a fresh copy under `/work`. The nested Bubblewrap sandbox has no project write access, hub credentials or network. The same file size and type limits as Develop apply. The hub records the exact tree, gate profile digest, timing, exit code and a signature of bounded output. Raw logs stay out of the ledger. Reproduce failures in Develop to inspect output. A repeated failure, scope violation, unavailable runner or ambiguous launch needs owner review.

The hub also records the runner and selected system executable fingerprints. Changing them invalidates source evidence. Keep the rest of the toolchain and external dependencies fixed during a run. Review a new draft after changing the project budget policy. Spending and usage readings expire after five minutes where required.

## Verify an existing handoff

Only managed local turns can start automatically. For manual, tmux, paired SSH, verified Cloud or local Ollama work, use the existing connector to return a new checkpoint first. Leave the assignment paused with no prior test result. Stop the terminal session and complete any required worker authentication or Cloud retrieval. Offline projects use local Git checkpoints.

Use a separate goal with `"handoff": true` on **every** milestone. Match the assigned worker and model. Set `calls`, `reserve`, `cents` and `repairs` to zero. Review and arm as usual. This verifies the existing tree without starting a provider. A failure returns to the owner.

R01 stays on standby and cannot start scheduled turns. There is no automatic fallback. Idle turn controllers exit after their work, and attempt history stays attached to the worker. A context refresh captures outstanding checks and publication obligations. Only flagged sessions rotate after the team has verified handoffs.

## Publish and review

1. For managed turns at `publication`, inspect the assigned worktree, branch and private check result. If acceptable, commit and publish the exact returned tree on the assigned branch. Even a failing result needs a verified checkpoint before an authorized repair can start. Never publish a branch you consider unsafe.
2. For that managed turn run `orvyn provider sync "$RUN" --workspace "$WORKSPACE"`. The hub independently verifies origin and the target before using the check. It can then start an eligible repair or mark the assignment ready for submission. The hub never pushes your branch.
3. Submit the verified checkpoint. Use the existing review, candidate, build and CI commands. Goal attempts require exact candidate evidence in Relay and Parallel. Check the per-attempt table under **Goals**.
4. Inspect the proposed changelog in Develop history or run `orvyn goal report --docs`. Edit any text before publishing. If you change the tree, repeat verification. Use **Review documentation** in Goals or record one of the following decisions for the current candidate.

```sh
orvyn goal document "$RUN" --candidate "$CANDIDATE" --reviewed
# Alternatively, supply a reason specific to your change.
orvyn goal document "$RUN" --candidate "$CANDIDATE" --no-update "Internal test fixture only"
```

5. Approve the exact candidate and target separately. Orvyn rechecks the evidence at completion.

Use `orvyn goal report` to save a private report. Look up a snapshot ID under `history` in `orvyn goal status` and retrieve it with `orvyn goal report --snapshot 1`. A snapshot records what the hub knew at that point. Consult current status before acting on it.

Use `orvyn goal settle "$RUN" 42 "$RECEIPT_ID"` to record an owner-attested charge of 42 cents once for a returned attempt. Use an opaque reference, never a credential. Reconcile unknown attempts before settlement. Outstanding reservations continue to count against applicable project limits across revisions. A new revision has its own approved allowance. Review outstanding obligations in earlier reports and use a project budget for cross-run limits.

## Pause and recover

- `orvyn goal pause "$DIGEST"` revokes queued work and requests interruption. `orvyn goal resume "$DIGEST"` requires the same approval, open window and reconciled attempts. `orvyn goal disarm "$DIGEST"` ends scheduling under this approval.
- `orvyn stop all` takes precedence. Clearing a stop never rearms a goal. Inspect the provider before confirming a stop. A cancellation request alone proves nothing about execution.
- After a restart, inspect `orvyn status`, reconcile the original run through the provider and follow [recovery](operations.md). If automatic work is incomplete, pause or disarm and use `orvyn goal resolve "$RUN" --reason "Inspected the stopped turn"` only after reconciling the underlying task. This records a blocked outcome and does not create passing evidence or refund a turn.
- A restored backup is disarmed. Never restart an uncertain turn to discover whether it ran. Keep the original provider reference and reconcile costs first.
- To restrict rollout, set `ORVYN_GOAL_DISABLE` to a comma-separated subset of `planning,dispatch,tests,repairs,parallel` for the hub and owner clients. Blocking a required feature holds the plan. Develop inspection and runner restrictions also apply.
