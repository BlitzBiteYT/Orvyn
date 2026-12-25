# Offline projects, simulation and extensions

[Setup and distribution](distribution.md) · [Owner operations](operations.md) · [Validation](validation.md)

## Prepare a private checkout

Use a trusted POSIX account with local storage, Git 2.38+, Python 3.10+ or the tested Linux build, and working Linux libseccomp. Provision the source and all dependencies before disconnecting. Use a complete repository with a local target commit. A remote is optional. Keep one state directory per project. A connected project cannot be switched into offline mode in place.

Run `orvyn doctor` to check the runner filter. If unavailable, offline initialization and simulation refuse to proceed. Connected operation has no libseccomp requirement. On Android, kernel policies and package availability vary. Use Termux to operate a supported isolated host if the device cannot run these tools. Do not set up forwarding from a disconnected project to a remote model.

For inference, install Ollama separately and provision the exact tag and its license while connected. Run a trusted dedicated instance on this machine with cloud disabled. The following command assumes the tag is already installed.

```sh
OLLAMA_NO_CLOUD=1 OLLAMA_HOST=127.0.0.1:11434 ollama serve
```

Orvyn checks `/api/status`, `/api/tags` and `/api/show` over fixed loopback HTTP. The server must report cloud disabled. Only simple installed `name:tag` names with a local model digest are supported. Remote aliases, unverified inventory, missing models and changed digests fail closed. There is no pull, automatic fallback, redirect, proxy or remote API key. The server is separately provisioned and trusted. For a physical air gap, disconnect the machine as well.

## Complete a local assignment

From the target repository, use the same exported state path in each terminal. Keep the hub running in the first one.

```sh
export ORVYN_HOME="$HOME/.local/state/orvyn-example"
orvyn init --offline --target main
orvyn hub
```

From a second terminal choose a listed model. The example uses a tiny model for a smoke test. A larger model may be needed for realistic programming tasks.

```sh
export ORVYN_HOME="$HOME/.local/state/orvyn-example"
orvyn local models
MODEL=smollm2:135m
printf '%s\n' 'Create answer.py with print(42). Verify the exact output.' > "$ORVYN_HOME/plan.txt"
orvyn plan "Print 42" --file "$ORVYN_HOME/plan.txt"
# Inspect the draft before approving it.
orvyn approve plan 1
orvyn start --ollama --model "$MODEL"
orvyn status --json
```

Copy the exact run ID and worktree path from status into `RUN` and `WORK`. For an operator-only run use `start --manual --model operator` and edit directly in the assigned worktree. Offline work always uses isolated Git worktrees. Local schedules support `--via manual` to reserve an approved assignment. An operator starts each model request.

```sh
orvyn local generate "$RUN" --file answer.py --instruction 'The exact Python source code is print(42). Return {"content":"print(42)"}'
cat "$WORK/answer.py"
# Inspect and correct the proposal if needed, then record it.
orvyn local save "$RUN" --file answer.py --next "Check output"
SHA=$(git -C "$WORK" rev-parse HEAD)
orvyn check -- python3 -c 'assert open("answer.py").read().strip()=="print(42)"'
orvyn check -- python3 answer.py
orvyn submit --stopped
# Write an independent review in review.txt, starting with PASS or CHANGES.
orvyn review --file "$ORVYN_HOME/review.txt" --sha "$SHA"
orvyn approve merge "$SHA" --target main
# Only after approval, integrate from a clean main checkout.
git merge --ff-only "$SHA"
orvyn complete
```

The connector sends the approved brief and instruction to Ollama. It creates one new UTF-8 file under an existing worktree directory per request, rejects symlinks and existing destinations, and never executes the response. Use `local save` to commit one inspected file. The checkout must belong to the registered repository and still point at the assigned branch and last verified commit. After manual commits, record a checkpoint first. A moved target requires review and a refresh or replan. Orvyn checks the worktree again after inference and discards stale results. A pause or submission must wait for any in-flight local request to finish. For a multi-file change, commit in the worktree and use `orvyn checkpoint "$SHA" --next "…"`. Owner-operated Git and editors run outside Orvyn's filter. Use trusted tools on a disconnected host. For local manager planning or review use `--model "$MODEL"` in place of `--file`. Review sends the diff and test evidence to that local server. Explicit plan and merge approvals remain mandatory. A failed or interrupted request needs owner inspection. No automatic inference retry or guaranteed cancellation of in-flight inference is provided.

For [Parallel Mode](parallel.md), add `--task T1 --run "$RUN"` where appropriate. After submission prepare the candidate and provide a JSON map of approved command arrays such as `{"unit":["python3","-m","unittest"]}`. Run `orvyn ci --local checks.json` to execute every named check against both distinct source and candidate commits. All required names must be present. Run `orvyn build --sha "$CANDIDATE" -- COMMAND` separately. Review and approve the exact candidate and target as in the Parallel runbook. Integrate the approved candidate locally. Offline `check` and `build` require actual commands. Imported passing reports cannot authorize offline work. If an earlier version accepted an imported pass, checkpoint the source again, run the checks locally and repeat the review. Use a fast-forward to the exact approved SHA in Relay or the approved candidate in Parallel. The source must remain at the reviewed commit. An additional target commit requires separate reconciliation.

## Boundaries and recovery

[Conflict review](collaboration.md#resolve-conflicting-checkpoints) requires an independent enabled local slot and the approved offline model. If review is unavailable, keep the preview for inspection or reject it. A manual report cannot authorize candidate staging.

Offline policy persists in the project identity across restarts and encrypted restores. It blocks account and Cloud actions, SSH control and assignments, PR fetches, remote backups, outbound notifications, network plugins and update checks. Only local storage and terminal or dashboard notifications are allowed. There is no background Git sync. Use the read-only loopback dashboard locally. The hub can still issue local stop requests, verify handoffs, enforce budgets, queue work and collect manual context samples. At 90% the whole captured team must finish before flagged sessions rotate. An offline worker with an unavailable required usage reading will wait.

Git and test subprocesses receive a reduced environment with Git transports and hooks disabled. Replacement objects are ignored. The helper probes socket creation after installing the filter and exits unless the kernel denies it. A Linux kernel filter denies socket creation and connection, including in child processes. It also denies io_uring setup and several process-inspection interfaces. A missing filter stops execution. This is network isolation for trusted local projects. Processes retain the owner's filesystem privileges. Use a separate OS account or VM for untrusted code. Do not rely on this filter to secure the separate Ollama service, OS agents, externally mounted filesystems or tools run directly by the owner.

- `local history` lists durable handoffs, dates, authors and the last recorded test outcome per commit. Inspect check IDs, attempts and the patch with `orvyn local history --sha "$SHA"` in a private terminal. Historical checks do not transfer approval to another attempt. The initial target, assignment bases and verified commits are pinned under `refs/orvyn/checkpoints/<SHA>`. The project binding uses `refs/orvyn/project`.
- Preview with `orvyn local restore "$SHA"`. Add `--approve` to create a separate recovery branch and worktree. Original worktrees, approvals and dispatch holds remain intact.
- After a crash, inspect worktrees and follow [owner recovery](operations.md#stop-first). Recovering files grants no authority to dispatch. Pending context holds survive.
- Use local encrypted snapshots for hub state. Preserve the complete Git repository, including private refs, separately on trusted private media. Restore it first. A state snapshot omits Git objects and uncommitted files. Keep the private refs out of mirror pushes. Any later transfer requires a separate, deliberate owner operation outside Orvyn.

## Simulation Mode

```sh
orvyn simulate
orvyn simulate --config examples/scenario.json
```

This command starts a network-filtered child with a temporary database, local Git repository and scripted approvals. It never opens the live state. The only output is a JSON timeline marked `SIMULATED`. The workspace is discarded after the run. It uses no model or provider credentials.

Use one to four workers. `start` and `limited_until` are absolute virtual seconds. Each worker has a duration `seconds`, occupancy `context` from 0 through 100, and 1–10 outcomes. Each outcome corresponds to a new independent task. `pass` records a scripted return, `fail` records an incomplete failure, and `offline` ends the scenario under a recovery hold. Rate-limited workers wait until their deadline. The scenario uses the actual queue and context barriers. No real test or approval evidence is created for the live project.

## Plugin protocol 1

Extensions are declarative JSON rules. The host implements the operations. There is no executable entry point or third-party Python import. Inspect the [example](../examples/queue.json), then authorize the exact bytes in the owner CLI.

```sh
orvyn plugin inspect examples/queue.json
orvyn plugin install examples/queue.json --approve "$SHA256"
orvyn plugin list
orvyn plugin run waiting
orvyn plugin disable waiting
```

| Field | Contract |
|---|---|
| api, name, version | Integer 1, short lowercase identifier and three-part numeric version. Unknown fields, duplicate JSON keys and unsupported APIs are rejected. |
| on | `manual` or `completion`. Completion runs once for a batch of new completions. The cursor advances before external delivery to avoid replay after crashes. |
| metric, minimum | `tasks`, `blocked`, `done` or `file-lines`. Deliver only when the measured count reaches the integer threshold. |
| permissions.repository | Required explicit permission for this project's aggregate data. |
| permissions.files | Empty except for `file-lines`, which accepts up to eight exact reviewed regular UTF-8 files at the local target branch, up to 64 KiB each. The project binding is checked again and plugin reads cannot fetch missing objects. |
| permissions.notifications | A list containing terminal and/or dashboard. Existing completion route preferences still apply. |
| permissions.network | Empty or one credential-free HTTPS endpoint on a connected project. No redirects, query strings or credentials. Only the API number, plugin name, metric and count are sent. Use an endpoint you own. Private, loopback and mixed public/private DNS results are refused. The connection uses a vetted address with TLS verification for the approved hostname. Plugin failures stay local even when external failure alerts are enabled. |

Configuration changes require another digest approval. Global stops and recovery block execution. A failed operation disables the affected grant, records the exception type and leaves the main queue running. Inspect and reapprove to retry. Automatic processing runs separately from scheduling and control. Snapshots omit plugin manifests and grants.
