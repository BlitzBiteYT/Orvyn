# Parallel Mode runbook

Relay stays the default. Use one trusted owner, one foreground hub, one registered checkout and one private state directory on local storage. The owner can reserve two slots by default, up to four. Each worker can hold one running assignment or pending offer. M01 plans and reviews. R01 can fill a slot only through a paired, owner-activated, single-use claim.

## Install or upgrade

Use Python 3.10+, Git 2.38+ with `merge-tree --write-tree`, OpenSSH for paired devices and tmux for mirroring. In Termux use private home storage and `pkg install python python-pip git openssh tmux`. Install the optional GitHub CLI for direct PR observations. Use SSH to a supported host for Codex if necessary. The core uses only the standard library. See [Operations](operations.md) for optional encrypted backup dependencies.

For a new installation follow the [README](../README.md#install). From the target checkout run `orvyn init --target main` once and start `orvyn hub`. Choose a trusted disposable project for the pilot. Keep the hub state outside all project checkouts. Use the [Shared Relay runbook](shared-relay.md) for restricted SSH keys and private Business sign-in. No login, developer token or quota reading belongs in a task file.

**Before upgrading**, stop the old hub, viewer, listeners, forced-command sessions and CLI writers. Account for remote jobs separately. Keep the old package or checkout available. With no writers, copy the entire private state directory to a new private backup outside the repository. On the hub, from this source checkout, using the existing virtual environment, run

```sh
umask 077
state=${ORVYN_HOME:-"$HOME/.local/state/orvyn"}
backup="$state.pre-phase9.$(date +%s)"
cp -a "$state" "$backup"
python -m pip install --upgrade .
python -I -m orvyn --version
orvyn status --json
```

Upgrade all clients together and keep the forced command's Python path stable. The first database connection upgrades schemas 0–11 to 12 in a transaction. Existing attempts receive Orvyn session records without inferring any provider launches or context readings. Each old `plans` row remains a task with the same numeric ID. A new revision points to the same approved work. Assignment events populate attempt history. Membership, offers, checkpoints, decisions, evidence and lease history stay in place. Check the report before restarting the hub. Reconcile any recovery hold before dispatch.

**Rollback** requires stopping every writer again. Preserve the upgraded state, worker worktrees and any new remote commits separately. Finish or account for all runs and offers created since the backup. Restore the backup at the original state path with mode 700, reinstall the previous code on all hosts, and check forced commands, memberships, remote heads and provider state before resuming. Never run the previous client against schema 12. Restoring a backup loses subsequent hub decisions and can restore a revoked key or a consumed ticket. Remove invalid SSH entries and reconcile these differences before reconnecting devices.

## Approve a batch

In a second owner terminal, use `orvyn mode parallel`. Keep two slots for the live Cloud pilot. For the **local** acceptance scenario use `orvyn mode parallel --slots 3` to leave W03 free. The ceiling is four. Lower the limit only after excess reservations drain. To switch back, finish or close every task or reject the draft, then use `orvyn mode relay`.

Save this example as `$HOME/tasks.json`. The example assumes CI jobs called `unit` on both source and candidate. Substitute your actual required jobs.

```json
[
  {"name":"A","goal":"Add the route","paths":["src/api/"],"priority":10,"acceptance":"API tests pass","checks":["unit"]},
  {"name":"B","goal":"Expose a CLI flag","paths":["src/cli/"],"priority":9,"acceptance":"CLI tests pass","checks":["unit"]},
  {"name":"C","goal":"Add route validation","paths":["src/api/routes.py"],"acceptance":"Reject invalid requests"},
  {"name":"D","goal":"Exercise both changes","paths":["tests/integration/"],"depends":["A","B"],"acceptance":"End-to-end suite passes"}
]
```

Use unique names and literal repository-relative paths. Treat each path as a file or subtree. Missing or empty paths reserve the whole project. The hub rejects absolute paths, traversal, patterns, invalid dependencies and cycles. It checks actual Git changes including both sides of renames. A reservation lasts through pause, rework and review until completion or closure. Unclaimed offers also reserve a worker and scope. A cancelled offer restores its previous state. A closed prerequisite cannot satisfy a dependency.

```sh
orvyn plan "Add API and CLI support" --tasks "$HOME/tasks.json"
# Read the plan and manifest. Use the actual revision shown.
orvyn approve plan 1
orvyn status
orvyn status --task T1 --json
orvyn brief --task T1
```

Omit Codex planning by adding `--file "$HOME/plan.md"` to the plan command. The manifest and plan are approved together. Rejected drafts cannot run. New revisions use the first task ID as their revision number, so numbers can skip. Use `orvyn priority T2 12` to reprioritize a queued task. Automatic selection chooses the highest eligible priority first, then the lowest task ID. Explicit task selection overrides order only. The owner initiates dispatch or configures an explicit [work window](operations.md#authorize-a-schedule).

## Run independently

**Paired workers.** Use `orvyn assign next W01 --model "$MODEL"` or `orvyn assign T1 W01 --model "$MODEL"`, then assign B to W02. Each designated user claims their ticket on their own device using the [SSH workflow](shared-relay.md#5-offer-and-claim). The claim returns a unique run, starting SHA and branch. After a lost response use the inbox. Never repeat a launch based on silence. Each worker uses a separate Cloud task or their own isolated checkout on that branch. The authenticated device attaches a non-secret Cloud ID, checkpoints and confirms stop with the run ID. Results stay paused until the owner verifies them. Handoff still requires a verified pause.

**Owner-managed local work.** For the example's original priorities, with unpaired role labels, run

```sh
orvyn start --next --worker W01 --manual --model operator
orvyn start --task T2 --worker W02 --manual --model operator
orvyn status
orvyn watch --status-only
```

Use each printed worktree and branch. Never switch branches under another process. Use `--codex --model "$MODEL"` in place of the manual flags to open local tmux sessions. `orvyn watch` follows local Codex assignments and [opted-in remote screens](dashboard.md#paired-worker-sharing) as they change. Explicit selection and SSH forwarding work as in the [pilot](pilot.md#4-open-the-private-monitor). The viewer is read-only and [sensitive-screen detection](dashboard.md) is best effort. These local labels use one trusted OS identity. A linked worktree isolates files and indexes, shares Git metadata and provides no security sandbox. Use separate authorized users for independent accounts.

**Provider automation.** See the [Phase 4 runbook](provider-automation.md) for a managed App Server worktree or an independent Cloud launch by the assigned person. Context holds also block pending claims and new launches.

**Owner-assisted Cloud.** For an unpaired role use `orvyn start --task T1 --worker W01 --cloud --model "$MODEL"` to reserve first. Inspect the brief and confirm provider access, capacity, repository and exact commit. Start a fresh isolated Cloud job manually and record it with `orvyn attach --task T1 --run "$RUN" --cloud "$CLOUD_ID"`. Never reuse an ID. Verify actual model, concurrency and stop state in the provider. An assignment is a hub record. It cannot establish Cloud activity. Relay's existing `start --cloud ID` remains available in Relay Mode. Prefer paired workers for the Business pilot.

**Major changes.** Stop affected work and confirm a pause first. Record the proposal, rationale, risks and rollback with `orvyn major --task T1 --reason "..."`. Inspect `orvyn status --task T1`. Use `orvyn approve change 1` with the displayed decision ID or close the inactive task with `orvyn close 1 --reason "..."`. An approval never expands file scope. Replan changes to the manifest. The operator must identify and stop work requiring a decision. Orvyn cannot detect intent or stop an external process.

**Recovery.** Restart the hub, inspect all uncertain runs, then use `orvyn recover --approve --run "$RUN" --outcome running` or `stopped` once per run after checking the provider or tmux. For a paired worker that finished while the hub was down, use `--outcome finished`. The original claim stays reserved in `reporting` until that device returns its checkpoint and stopped result or confirms a pause. Unknown runs stay on hold. Use `recover --approve` alone only if there are no uncertain runs. A stopped attempt stays paused. Inspect its published work before authorizing any replacement. No recovery action launches a task or approves a merge. Use `status --task T1` to inspect workspace, model, attempt, branch and evidence. Keep worker worktrees until all changes are safe. Remove a clean retired worktree manually with `git worktree remove "$WORKSPACE"` from the registered checkout.

## Verify and integrate one change at a time

Set TASK to the displayed task ID, RUN to that attempt's run ID and SHA to the full pushed worker commit. Multi-task commands require explicit selection and attempt-bound commands require the current run. A paired device supplies its own checkpoint and result. For owner-managed work, publish the assigned branch from the isolated checkout, then run

```sh
orvyn checkpoint "$SHA" --task "$TASK" --run "$RUN" --next "Verify tests"
```

For either workflow run trusted checks, confirm the worker really stopped and submit. Replace the test commands with those approved for the project.

```sh
orvyn check --task "$TASK" --run "$RUN" -- python3 -m unittest discover -v
orvyn submit --task "$TASK" --run "$RUN" --stopped
orvyn candidate --task "$TASK" --run "$RUN"
```

The candidate is the source for a fast-forward, otherwise a local two-parent merge of the exact target and source. Conflicts block preparation. Save the printed full candidate and target SHAs as CANDIDATE and TARGET_SHA. Local checks and builds use temporary detached worktrees. The hub never publishes commits. To run remote CI, publish the exact candidate to an authorized temporary branch from the registered repository when necessary, for example `git push origin "$CANDIDATE:refs/heads/verify-$TASK-$RUN"`. Choose a new name on a rerun. Protect the target on GitHub. Use a PR from the assigned source branch to that target.

```sh
orvyn build --task "$TASK" --run "$RUN" --sha "$CANDIDATE" -- python3 -m unittest discover -v
orvyn ci --task "$TASK" --run "$RUN" --pr "$PR_NUMBER"
orvyn review --task "$TASK" --run "$RUN"
orvyn status --task "$TASK"
```

For remote test or build evidence replace the command and `--` with `--file "$REPORT" --outcome pass` and include `--sha` with the exact source or candidate respectively. Use `fail` for failures. Manual review takes `--file "$REVIEW" --sha "$SHA"` with PASS or CHANGES on line one and findings below. Review the actual diff, evidence and PR before approval.

The optional `--pr` path reads an open same-repository GitHub.com PR and latest check runs with the owner's signed-in `gh`. It verifies branch names, both heads and the exact candidate, and rechecks that snapshot before approval. It supports up to 100 runs per commit. Every returned run must succeed. Legacy commit statuses, checks on unrelated synthetic merge commits and provider branch rules are outside this adapter. Use the full trusted import below for other setups.

With `orvyn ci --task "$TASK" --run "$RUN" --file "$HOME/ci.json"`, import all required checks from a trusted source. Replace every example value. Include only one entry per job and commit when source equals candidate.

```json
{
  "pr": 42,
  "source": "FULL_SOURCE_SHA",
  "target": "FULL_TARGET_SHA",
  "candidate": "FULL_CANDIDATE_SHA",
  "checks": [
    {"name":"unit","sha":"FULL_SOURCE_SHA","status":"pass","url":"https://example.invalid/checks/1"},
    {"name":"unit","sha":"FULL_CANDIDATE_SHA","status":"pass","url":"https://example.invalid/checks/2"}
  ]
}
```

Use `pass`, `fail`, `pending` or `cancelled`. Missing coverage, missing declared job names or any non-pass blocks approval. Evidence contains the hub observation time and source. Imports rely on owner verification of completeness and freshness. Refresh immediately before merging. Mark local fixtures with `--simulated` on a disposable filesystem origin. Never use simulated evidence for real work.

```sh
orvyn approve merge "$SHA" --target main --target-sha "$TARGET_SHA" \
  --candidate "$CANDIDATE" --task "$TASK" --run "$RUN"
# Check the exact heads again and perform the approved external merge.
orvyn complete --task "$TASK" --run "$RUN"
```

In the read-only dashboard, open **Dependencies** and select a prerequisite or affected task to focus its queue entry. The queue lists the same prerequisites, blockers, build and CI observations. The hub rejects dependency cycles and ambiguous task JSON before saving a draft.

Keep the source branch until completion. Verify immediately before any other merge. Completion accepts the tested commit or an ordinary merge with the exact approved parent pair and identical tested tree. GitHub can generate different commit metadata. Squash, rebase, different parents and unrelated target changes fail verification. Only completion unlocks dependencies.

When A completes, untouched tasks advance to the verified target. B's old checks, review and approval become unusable. Recheck origin, then use `orvyn refresh --task T2 --target-sha "$NEW_TARGET_SHA"` to adopt a verified descendant and repeat checks through approval for B. Its new candidate includes A and B. Refresh also handles external target advances. Reject or close and replan for divergent history. The private `orvyn report` includes revisions, task rows, attempts, evidence, decisions and late reports. Keep it outside Git.

For conflicting checkpoints use the [Phase 8 conflict workflow](collaboration.md#resolve-conflicting-checkpoints). Staging starts disabled. After enabling it and approving the reviewed result, rerun build and CI against the new candidate before requesting merge approval.
