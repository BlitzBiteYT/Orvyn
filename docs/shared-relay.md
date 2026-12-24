# Shared Relay

These instructions cover the default Relay workflow introduced in v0.2.0. See [Parallel Mode](parallel.md) for multi-task dispatch and [upgrade and rollback instructions](parallel.md#install-or-upgrade) before opening existing state.

Phase 2 lets an owner offer one approved task to a registered worker, verify a pushed commit and hand the task to a second worker. The recipient receives the approved plan, verified starting SHA, new branch, previous summary, latest check status and next step. Only the hub writes its SQLite database.

## Trust and prerequisites

- Use one trusted hub OS account per project. Hub shell access is owner access. Do not grant a worker an unrestricted login to that account. On a shared machine, use separate OS accounts with separate home directories and Codex profiles. A second device can use the same protocol.
- Use a private network, a supported OpenSSH server, Git and Python 3.10+. Give the hub read access to origin, and give each worker separate permission to push its own task branch. Protect the target branch on the Git host. Orvyn cannot enforce Git host permissions.
- The hub authenticates a dedicated SSH key. The stock worker client checks its own selected Business workspace through the Codex App Server. Workspace names are display labels. This check cannot independently attest to an OpenAI identity on a modified client. Pair only trusted people whose access you have verified separately.
- No automatic account rotation. Each person uses official Codex sign-in on their own profile. A workspace-wide limit requires waiting or approved additional capacity. The manual workflow below uses operator launch, cancellation, stop confirmation and export. [Provider automation](provider-automation.md) can dispatch and retrieve supported Cloud tasks on the assigned device. Cloud cancellation remains manual.
- Use private storage. Plans, summaries, reports, test output and account window readings are stored locally without encryption. Do not paste secrets, sign-in codes or URLs containing access tokens into these fields.

## 1. Install and initialize

Install Orvyn in a virtual environment on the owner host and worker devices. An installed package on the host is required because the restricted command runs Python in isolated mode. Keep that installation path stable.

```sh
python3 -m venv "$HOME/.venvs/orvyn"
. "$HOME/.venvs/orvyn/bin/activate"
python -m pip install .
python -I -m orvyn --version
```

On Termux, install Python, pip, Git and OpenSSH through its package manager. Use a supported computer or VPS for the hub if your device cannot run the Codex CLI or a compatible SSH server. On a new hub, run `orvyn init --target main` **inside the target checkout**. For an existing installation, stop the hub, back up the private state directory, upgrade all clients and restart. The first connection migrates state to schema 7 and preserves task IDs. Older clients must stay stopped.

Run `orvyn hub` in terminal A. Use another terminal under the same OS account and state directory for owner commands. The dashboard is read-only. For remote work use `orvyn watch --status-only` to see task metadata and cached account readings without granting shell access.

## 2. Sign in privately

On each participant's unmirrored terminal, use `orvyn account login` for browser sign-in or `orvyn account device` for device sign-in where enabled. Verify the selected workspace with `orvyn account whoami`. The output omits the account email. Use `orvyn account logout` to sign out locally. Neither pairing nor revocation changes someone else's Codex login.

The following examples use the exact workspace display name **Studio** and sample slot W01. Change them for your project. On the owner host register the manager's local profile for AI planning and review.

```sh
orvyn accounts local --workspace Studio
orvyn doctor
```

After a worker joins, native manager calls require a registered M01 profile. A plan or review imported with `--file` remains available. If a Codex version cannot report the selected workspace name or reports a personal plan, the connector rejects the check. Verify the installed CLI version, Business workspace and sign-in before proceeding.

## 3. Pair a device

The worker creates a dedicated Ed25519 key in a private SSH directory. Use a passphrase and a local SSH agent. Send only the public key to the owner and verify its fingerprint through a trusted channel.

```sh
ssh-keygen -t ed25519 -f "$HOME/.ssh/orvyn-w01"
ssh-add "$HOME/.ssh/orvyn-w01"
ssh-keygen -lf "$HOME/.ssh/orvyn-w01.pub"
```

On the hub, verify the public key, then run the following from the installed virtual environment. The command prints a single restricted entry and does **not** change SSH configuration.

```sh
orvyn accounts pair W01 --workspace Studio --key /private/w01.pub
```

The owner installs that exact line in the hub account's OpenSSH authorized keys file. Preserve the `restrict,command=...` prefix. Do not install the raw key anywhere with shell access. Use conventional private SSH directory and file permissions. Check the server supports forced commands and restricts user-controlled environment settings. Configure the worker to use a dedicated alias in their SSH config, for example

```text
Host orvyn-hub
    HostName your-private-hub.example
    User orvyn-owner
    IdentityFile ~/.ssh/orvyn-w01
    IdentitiesOnly yes
```

Verify the server host key independently and add it to the worker's known hosts before connecting. Orvyn uses strict host key checking, no terminal allocation, no connection multiplexing and no forwarding. Within ten minutes the worker runs

```sh
orvyn remote orvyn-hub pair --workspace Studio
orvyn remote orvyn-hub inbox
```

Repeat for W02 with its own key. On an expired invitation, revocation or key replacement, use `orvyn accounts revoke W01` and remove the old restricted line before pairing again. Revocation invalidates that binding on subsequent requests, including on an open connection. It cancels a pending offer and puts active work on recovery hold. It does not kill a Cloud task.

## 4. Request usage

For independent, live-only screen sharing after claiming a job, see [paired Codex Live](dashboard.md#paired-worker-sharing). The worker runs this optional usage connection in a separate terminal.

```sh
orvyn remote orvyn-hub listen --workspace Studio
```

The listener checks the hub for requests. It only calls the provider's rate-limit method on demand. It cannot execute shell commands from the hub. Restart the listener after a disconnect or hub recovery. The owner can run

```sh
orvyn accounts
orvyn usage W01
orvyn usage --all --timeout 15 --json
```

The hub returns partial results for offline workers. It displays available primary and secondary windows, percent used, duration, observation time and reset time. The account page flags readings older than five minutes or a failed refresh. An expired countdown requires another request. These are Codex quota windows, separate from context capacity, billing and model availability. `doctor` and the dashboard do not query quota.

## 5. Offer and claim

The owner creates and approves a plan as in the [pilot](pilot.md). For task T1, the owner chooses a supported model and runs

```sh
orvyn assign T1 W01 --model "$MODEL"
```

W01 reads the offer and uses its ticket. The ticket works once and only with the designated SSH key.

```sh
orvyn remote orvyn-hub inbox
orvyn remote orvyn-hub claim "$TICKET" --workspace Studio
```

Save the returned `run`, `branch` and `start` as RUN, BRANCH and START for that attempt. If the response is lost, inspect the inbox before retrying. The owner can withdraw an unclaimed offer with `orvyn cancel T1`. Once a worker claims, no other worker can claim or start that task until the run stops.

For automation, assign the model label `cloud-default` and follow the [paired device procedure](provider-automation.md#paired-device) after claiming. For manual execution, W01 opens an authorized Cloud task from the specified start commit. If the provider cannot select that commit directly, prepare the task branch at that commit first. Record the non-secret Cloud task ID after launch.

```sh
orvyn remote orvyn-hub attach "$RUN" --cloud "$CLOUD_TASK_ID"
```

For a local checkout, use `git fetch origin` and `git switch -c "$BRANCH" "$START"`. Use only the assigned branch. Do not reuse the previous worker's branch. Review, commit and push changes through the authorized checkout or export the Cloud work first.

## 6. Pause, transfer and finish

W01 publishes the current work and records a checkpoint. Use a full SHA. Include progress, decisions and remaining problems in the summary.

```sh
git push -u origin HEAD
orvyn remote orvyn-hub checkpoint "$RUN" "$(git rev-parse HEAD)" \
  --summary "Added the failing version test. Greeting must stay unchanged." \
  --next "Implement --version, then rerun the CLI tests"
```

After confirming the run has actually stopped, W01 pauses. Only work on the verified remote branch is recoverable.

```sh
orvyn remote orvyn-hub pause "$RUN" --reason usage --stopped
```

The owner checks the provider and `orvyn status`. To wait for the same person, issue a fresh `assign` to W01 when authorized capacity returns. To approve a transfer to W02, run

```sh
orvyn handoff T1 W02 --model "$MODEL"
```

W02 repeats inbox and claim. The hub checks the previous remote branch and original target again. W02 receives a **new** run and branch, starting at W01's verified commit. Use the new values for every command. Repeat the publication and checkpoint steps. After the run stops, W02 returns a short plain-text report, up to 65,536 characters.

```sh
orvyn remote orvyn-hub result "$RUN" "$(git rev-parse HEAD)" \
  --evidence /private/results.txt --stopped
```

The result leaves the task paused for owner verification. It does not mark tests as passed. Inspect the private `orvyn report`, run trusted checks or import independent test evidence at that SHA, then submit, review, approve and verify the merge as in the pilot. Stale reports from a prior authorized run go into `late_reports` without replacing current work. Any extra report for the same old run is ignored.

## 7. Exceptions

- **R01** can report usage on standby. An owner runs `orvyn accounts activate --reason "Scheduled coverage"` to allow one reserve claim. The permission is consumed on claim. Use `orvyn accounts standby --reason "Coverage cancelled"` to withdraw an unused activation.
- **Unexpected shutdown** requires owner recovery. Confirm provider state and run `orvyn recover --approve --run "$RUN" --outcome running` or use `stopped` only after confirming the stop. When there is no active attempt use `orvyn recover --approve`. Check inbox to recover the existing assignment. A missing connection is not a stop confirmation.
- **No checkpoint** means the same worker can restart from the approved base. A transfer requires a verified commit. If the worker cannot return, the owner can close the stopped task and submit a fresh plan.
- **Changed Git history** blocks a transfer. Inspect the remote heads and resolve the discrepancy or close and replan. Do not discard local changes.
- **Revoked worker** cannot reconnect with the old restricted entry. Keep the recovery hold in place until the old external run is accounted for.
