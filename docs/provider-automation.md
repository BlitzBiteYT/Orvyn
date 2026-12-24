# Provider Automation and Context Mode

Use this runbook after [installing Orvyn](../README.md#install) or [backing up and upgrading](parallel.md#install-or-upgrade). Start with a disposable protected repository. Relay remains the default. Parallel Mode supports two to four active assignments. M01 plans and reviews, W01–W04 work independently and a paired R01 can fill a slot after the owner's single-use activation.

See [Operations](operations.md) for emergency stops, scheduled launches and recovery. Any pause or emergency interruption stays incomplete until a verified result, explicit handoff resolution or owner closure.

## Choose a connector

| Operation | Managed local | Codex Cloud | Manual or tmux |
|---|---|---|---|
| Start | An OpenAI App Server thread and turn in a dedicated worktree | One experimental CLI submission for the assigned branch and environment | Operator or local Codex TUI |
| Observe | Events for the exact thread and turn | CLI task status on demand or foreground polling | Real tmux snapshots or an operator-reported reference |
| Retrieve | Compute the worktree's Git tree when the turn completes | Fetch the task diff and apply it to a temporary Git index | Push and checkpoint the result manually |
| Stop | Request interruption on the attached turn and wait for its outcome | Cancel in the provider UI and confirm the stop | Exit the TUI or confirm externally |
| Context | Validated, opt-in per-turn telemetry or manual flag | Manual flag or operator measurement | Manual flag or operator measurement |

The [validation record](validation.md) identifies the tested protocol and the outstanding signed-in pilot. A successful probe establishes account and read access only. It cannot establish whether a paid task will launch, which Cloud model will be used, environment isolation, or simultaneous capacity.

Install the official [Codex CLI](https://developers.openai.com/codex/cli/) on the executing machine. Use a supported host over SSH when the CLI or its sandbox cannot run on Termux. Each account holder uses a private OS profile and their own official sign-in. Never share a login, copy credentials into the hub, put a token in a brief or mirror a login screen. Owner-managed roles use the current trusted profile. Separate people should use [paired devices](shared-relay.md). Git worktrees share Git metadata and OS permissions. Use trusted project settings, tools and extensions, and isolate untrusted code on a separate host.

Set WORKSPACE to the exact selected Business workspace name. Use ENV_ID from the authorized Cloud environment linked to this repository. Run these on the execution device outside the viewer.

```sh
orvyn account login
orvyn account whoami
orvyn provider probe --workspace "$WORKSPACE"
orvyn provider probe --workspace "$WORKSPACE" --env "$ENV_ID"
```

Omit the last command for local work. Missing workspace identity, incompatible command output or an inaccessible environment blocks automated launch. The Cloud probe inspects command help and reads one environment-filtered JSON list page. No automatic sign-in, account switching or quota lookup occurs. Use `orvyn account usage` for one local request. The owner can request `orvyn usage W01` or `orvyn usage --all` through [connected listeners](shared-relay.md#4-request-usage). An unavailable reading stays unknown or visibly stale.

## Reserve approved work

In the target checkout initialize once with `orvyn init --target main` and keep `orvyn hub` running. Follow the [Relay pilot](pilot.md) or [Parallel manifest](parallel.md#approve-a-batch) through owner approval. Select one procedure below per assignment. Substitute the actual task ID for T1. Use separate foreground controllers for independent workers. In Parallel Mode `--next` can replace `--task T1`.

### Managed local turn

Use an exact, authorized OpenAI model ID. Read RUN from the reservation and WORKTREE from the workspace path in the task status. Keep WORKSPACE set to the Business workspace name.

```sh
orvyn start --managed --worker W01 --task T1 --model "$MODEL"
orvyn status --task T1
orvyn provider local "$RUN" --workspace "$WORKSPACE"
```

The controller checks the clean start commit, branch, profile and returned thread configuration. It requests workspace-write with no network access and no approval escalation. It runs one turn using the approved brief. Add `--context-events` only after the telemetry check below. An eligible retry for the same task, Orvyn session and workspace can resume a previously verified thread. Other launches start independent threads. There is no automatic fallback to another model.

On completion inspect the isolated checkout with `git -C "$WORKTREE" status` and review all changes, including untracked files. Stage the approved files, commit if needed and push the assigned branch with `git -C "$WORKTREE" push origin HEAD`. Run `orvyn provider sync "$RUN" --workspace "$WORKSPACE"` to verify the published tree. The first retrieval can return a nonzero exit while waiting for publication. Do not start another turn to resolve it.

### Owner-controlled Cloud task

The inspected Cloud CLI has no model selector. The literal label `cloud-default` means the operator accepts provider selection. Use manual execution when an exact model is required. The assignment reserves capacity and records the approved brief. It does not send a prompt until the explicit dispatch command.

```sh
orvyn start --cloud --worker W01 --task T1 --model cloud-default
orvyn status --task T1
```

Copy RUN, START and BRANCH from the selected attempt. Confirm the environment points to this project, isolates the task, accepts the assigned branch, and has the required permissions. Publish the new branch at the verified start. Do not move it until the provider has checked out the intended commit.

```sh
git push origin "$START:refs/heads/$BRANCH"
orvyn provider cloud "$RUN" --workspace "$WORKSPACE" --env "$ENV_ID" --confirm-environment --watch
```

Orvyn verifies the branch and target on origin, records a single launch reservation, and pipes the brief to `codex cloud exec` with one attempt. The CLI selects a branch by name. Verify the actual starting commit in Cloud before trusting the run. The hub cannot pin a moving provider checkout. Dropping `--watch` returns after receipt. To continue, use `orvyn provider sync "$RUN" --workspace "$WORKSPACE" --watch`. An uninterrupted watch polls pending work every 15 seconds. Without `--watch`, sync checks once.

### Paired device

The owner offers `orvyn assign T1 W01 --model cloud-default`. W01 [claims the ticket](shared-relay.md#5-offer-and-claim) and uses the returned RUN, START and BRANCH in a trusted local checkout of this project. Use the actual SSH host alias. The assigned device runs Codex locally. The hub verifies the SSH binding and checks the published result independently.

```sh
git fetch origin
git push origin "$START:refs/heads/$BRANCH"
orvyn remote orvyn-hub cloud "$RUN" --workspace "$WORKSPACE" --env "$ENV_ID" --confirm-environment --watch
orvyn remote orvyn-hub sync "$RUN" --workspace "$WORKSPACE"
```

Use the last command when reconnecting or after publication. Use the same `remote orvyn-hub` prefix in place of `provider` for `bind`. A different worker or the owner's provider profile cannot sync this assignment. A paired connector reports its observation over authenticated SSH. The hub trusts that device to describe its provider response accurately.

## Retrieve, verify and review

A ready or applied Cloud status triggers `codex cloud diff`. Orvyn builds a Git tree against START, checks declared paths and saves a private patch under the execution device's ORVYN_HOME. It leaves the checkout and real index alone. The response limit is 8 MiB. A missing or unsupported diff requires manual inspection. If the assigned remote branch already matches the result, verification can finish immediately.

Otherwise use PATCH from the retrieval message. In a clean, isolated checkout where BRANCH does not already exist locally, review the patch and publish only the expected result.

```sh
git switch -c "$BRANCH" "$START"
git apply --check "$PATCH"
git apply --index "$PATCH"
git diff --cached
git commit -m "Implement approved task"
git push origin HEAD
```

Run the appropriate sync again. Orvyn fetches the Cloud diff again and rejects changes to the first recorded result tree. The hub verifies the current attempt, source ancestry, allowed paths, exact tree and target. A mismatch keeps the result unverified. A verified result pauses the assignment and records the commit and next step. It grants no test, review or merge approval. Continue with [checks and integration](parallel.md#verify-and-integrate-one-change-at-a-time) or the [Relay pilot](pilot.md), skipping the already recorded checkpoint. Automated Relay checks use a detached worktree at the verified SHA. Owner decisions on major changes and merges still apply. The hub never publishes the result or merges a branch.

## Cancel or reconnect

- `orvyn provider cancel "$RUN"` records an owner request. A connected local controller sends `turn/interrupt` only for its own thread and turn. Only a matching confirmed outcome ends the attempt. For Cloud use the provider UI. Stopping a watcher or losing connectivity proves nothing about execution.
- If a controller disconnected, use `sync` with the same workspace. A local reconnect reads the recorded thread and requires the last turn to match. It never starts a second turn. If unavailable, inspect the worktree and provider before confirming a stop. Preserve any unpublished files.
- An ambiguous dispatch keeps the original run reserved. Inspect `orvyn status --task T1` and the provider. If the existing Cloud ID was lost before persistence, independently confirm the environment, brief, branch, start and task ID. Use `orvyn provider bind "$RUN" --workspace "$WORKSPACE" --cloud "$CLOUD_ID"` on the assigned device, then sync. The status check confirms the ID is readable. Matching it to the original launch is the operator's responsibility. Never repeat the submission.
- After independently confirming termination or that no job launched, the owner can use `orvyn provider stop "$RUN" --stopped --reason "Confirmed in provider UI"`. Supply the actual reason. This ends tracking without accepting a pending result. For unsupported operations, preserve exported changes and use the manual checkpoint workflow after reconciliation. Use a new approved attempt if needed.
- After a hub interruption, restart `orvyn hub`, inspect `orvyn status`, and reconcile **each** uncertain run. Observations and retrieval can continue during recovery. A connected managed controller buffers the peak and latest context samples while the hub is offline and waits for its return after the turn. Those unsaved samples are lost if the controller also exits. Inspect the provider and flag the session manually if needed. The owner uses `orvyn recover --approve --run "$RUN" --outcome running` for active work, `finished` for a retrieved result awaiting verification or a paired report, and `stopped` for a confirmed stop. After all approvals, sync again to accept pending evidence. Recovery cannot grant plan, major change or merge approval.

## Context Mode

The threshold is 90% by default. Each state directory governs one project. A worker override takes precedence over the hub value. The next valid sample uses the configured threshold. Use `orvyn context status` to find the full SESSION ID.

```sh
orvyn context status
orvyn context set --threshold 90 --warning-offset 10
orvyn context set --worker W03 --threshold 85
orvyn context history --worker W03
orvyn context history --task T1 --commit "$SHA" --search regression
```

The default early warning is ten percentage points below the effective threshold. Use `--warning-offset` with `set` to adjust it. A warning goes to the refresh routes. The hub checks the active attempt’s saved checkpoint against the branch, target, history and scope without starting another model call. A missing checkpoint needs a handoff. Recheck with `context sync` after recording a new checkpoint. Final refresh always verifies again.

The terminal and web monitor show an estimated number of seconds to threshold after at least three recent readings with positive net growth. The last five readings within five minutes are eligible. A decreasing measurement, signal, run, model or window change starts a new series. Stale, compacted and flagged sessions have no forecast. Estimates cannot trigger refresh. Changing a threshold can flag an active session based on a fresh measured reading. An active manager review holds the session lock until it finishes.

History accepts `--session ID`, `--worker SLOT`, `--task T1`, `--date YYYY-MM-DD` (UTC last update), `--commit PREFIX` and `--search TEXT` (goal, summary or next action). Filters can be combined.

Only enable `provider local ... --context-events` after validating that the installed client and model report **current** occupancy in `thread/tokenUsage/updated` under `tokenUsage.last.totalTokens` and an effective `modelContextWindow`. Compare against the same thread before and after compaction. Events must match both thread and turn. Unavailable data stays unknown. Cumulative tokens and subscription limits are never substituted. External Cloud sessions, the one-shot manager and unrelated TUIs have no automatic occupancy feed.

If the operator has a measured reading for that exact attempt, record it with the first command below. Without a reliable reading use the second command to flag the session directly. A manager session can also be flagged manually.

```sh
orvyn context sample W03 --session "$SESSION" --run "$RUN" --used "$USED" --window "$WINDOW"
orvyn context refresh W03 --session "$SESSION"
```

1. At or above the limit, Orvyn records the flag and current running, launching and reporting attempts in one transaction. New offers, claims, starts and dispatches wait. A pending unclaimed offer stays pending. Reconcile reserved launches that have not actually started.
2. Running work continues. Native automatic compaction remains available during the turn. After a flagged managed turn finishes, the controller requests native compaction at the turn boundary and looks for a completion event. A lower reading never clears a flag. Additional flagged participants join the same batch.
3. Return verified checkpoints and confirm each attempt has finished. A pause or stopped recovery outcome requires a finished submission, `orvyn resolve "$RUN" --sha "$SHA"` for an owner-verified finished handoff, or an explicit closure. For manual work record the next action with the checkpoint. Missing or moved commits, an active manager operation or a recovery hold block refresh. Resolve the missing evidence and run `orvyn context sync`. An owner can explicitly close abandoned inactive work with a reason. Closure grants no completion credit.
4. After verifying the batch, the hub archives only flagged Orvyn sessions and creates one fresh ID per predecessor in a single transaction. Other sessions retain their IDs. The scheduler can assign eligible work again. Native threads start on the next authorized launch, so refresh itself never spends quota or claims to have started a provider conversation. For an external client open a fresh conversation from the verified brief.

`orvyn context history` and `orvyn report` are private owner data. Keep the state directory outside the checkout with mode 700. History includes attempts, branches, checkpoints, next steps, checks and provider references where available. No raw provider transcript is needed for handoff.

## Monitor safely

Use `orvyn status` in a terminal or `orvyn watch --status-only` for the private loopback dashboard. `orvyn watch` follows [interactive Codex screens](dashboard.md#codex-live) and displays provider-only jobs as status. [Forward over SSH](pilot.md#4-open-the-private-monitor) for phone use. Keep the bearer link private. The viewer exposes no command endpoint. It shows last observations, context and account windows separately. Provider activity can change between observations. After five minutes old readings are marked stale. [Screening](dashboard.md) can miss sensitive content. Select dedicated non-sensitive panes only.
