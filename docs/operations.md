# Operations runbook

Phase 5 adds opt-in operations to one active Orvyn hub. Each private `ORVYN_HOME` has one project, a local SQLite file and one process lease. Keep the directory outside the checkout, mode 700. Use the [installation instructions](../README.md#install) and [upgrade procedure](parallel.md#install-or-upgrade). Upgrade every writer and forced command together. Version 5 adds operational records in one transaction and preserves existing IDs, attempts, decisions, memberships and Context Mode flags. New installs have no schedules, external routes, caps or mobile keys.

Schema 6 adds plugin grants and local model bindings. [Offline projects](extensions.md) allow only manual scheduled launches, local backups and local notices. State backups omit plugin grants. Reinspect plugin permissions after restore. Authenticated version 5 snapshots migrate on a temporary copy before validation. For offline restores keep the full local repository with its private refs. [Managed updates](distribution.md) also save a verified local snapshot before activation.

Use a trusted OS account. A local process running as the owner can already read and change its database. Isolate untrusted users, runners, source and tests at the OS and Git host. Use SSH from Termux to an always-on host if Android suspends the hub. The scheduler uses system IANA zone data. Install `tzdata` if missing. No cron service, database server or web command listener is required.

## Stop first

```sh
orvyn stop W01
orvyn stop all
orvyn status --json
```

In the foreground terminal hub, use `!` for all, `1` through `4` for W01 through W04, `r` for R01 or `m` for M01. In the interactive menu use S or ! for all and W to select a worker. The menu shortcuts !1 through !4 also work. CLI targets include M01 and R01. Ctrl+C exits the hub process. It does **not** cancel external work.

The hub commits each stop and withdraws affected open offers before sending cancellation requests. Stops persist across shutdown. Even with the optional local PIN locked, the authenticated OS owner can assert a stop. New assignments, retries, affected provider starts and affected session replacements stay blocked. Other workers may continue under an individual stop. A launched App Server controller requests an interrupt for its exact turn. A recognized local Codex pane receives Ctrl+C. Check the pane and exit the TUI. A detached manager call, manually operated tool or remote Cloud run can continue. Cancel it at the provider and check its outcome. Inspect pending, confirmed and unreachable runs separately. An observation, a sent interrupt or silence cannot prove termination.

1. Preserve published checkpoints and collect available provider results. Use `orvyn provider sync "$RUN" --workspace "$WORKSPACE"` or the assigned device's `remote HOST sync`. A worker can inspect `pause_requested` in its inbox. An ambiguous Cloud launch requires the original ID and `bind`. Never dispatch a replacement to discover its status.
2. For a live hub with an externally confirmed stop, use `orvyn provider stop "$RUN" --stopped --reason "Confirmed in provider"`, `orvyn pause --task T1 --run "$RUN" --stopped --reason "Stopped locally"` or the assigned worker's `remote HOST pause`. A disconnected paired worker can be revoked, which holds active work for recovery. Do not claim a stop until verified.
3. After a crash restart `orvyn hub`. Inspect `orvyn status` and reconcile every uncertain run with `orvyn recover --approve --run "$RUN" --outcome stopped`. Use `running` only for confirmed live work without an applicable stop. Use `finished` for a paired result or retrieved provider result awaiting verification. With no uncertain runs use `orvyn recover --approve`. Recovery grants no plan, change or merge approval.
4. Inspect remaining holds. Clear each reconciled scope explicitly with `orvyn clear-stop W01 --approve` and `orvyn clear-stop all --approve`. Disable unwanted schedules before releasing holds. A valid open window can dispatch immediately once eligible.

During recovery a paired worker can still read the active assignment's `recovery_hold` and `pause_requested`, publish its checkpoint and report a stopped result. No new tickets are issued. For work without a managed provider, run these commands on the assigned device after pushing the commit and confirming the run has ended.

```sh
orvyn remote HOST checkpoint "$RUN" "$SHA" --next "Run checks" --summary "Implementation returned"
orvyn remote HOST result "$RUN" "$SHA" --stopped --evidence ./result.txt
```

The hub verifies the branch and records private evidence in `report`. A returned result stays under review until the owner confirms `recover --approve --run "$RUN" --outcome finished`. This rechecks the commit and leaves the task paused for checks. For a provider job, use the provider sync flow and sync again after recovery to verify the published tree. The status report treats pre-crash activity as uncertain until fresh evidence arrives. A pending Cloud job may still be queued. Neither a result nor recovery approval clears an emergency stop.

A global stop also blocks plan, change and merge approval and completion. A worker stop blocks change approval, merge approval and completion on that worker’s assignment. Rejections, stop confirmations and collecting available evidence remain separate actions.

At **90%** the first flag captures the active team and holds new assignments. Workers keep working. Subsequent lower readings never erase flags. All captured workers must finish, and M01 must finish active work. A pause or stopped recovery outcome stays incomplete even with a checkpoint. This includes a manual pause, worker interruption, window pause, duration stop and emergency stop. Submit a finished result or explicitly accept a finished paused handoff with `orvyn resolve "$RUN" --sha "$SHA"`. Only the exact verified attempt checkpoint is eligible. Close abandoned work explicitly with `orvyn close 1 --reason "..."`. Run `orvyn context sync` to retry verification. Only flagged IDs rotate. See [Context Mode](provider-automation.md).

## Authorize a schedule

Start the hub, review and approve the exact task revision first. Times below are examples. Supply local ISO timestamps with seconds, no UTC offset, plus an explicit zone.

```sh
orvyn schedule add work --task T1 --worker W01 --model "$MODEL" --via ssh \
  --start 2027-02-01T09:00:00 --end 2027-02-01T17:00:00 \
  --zone Asia/Manila --repeat daily --policy pause
orvyn schedule list
orvyn schedule disable 1
```

| Mode | What the owner authorizes |
|---|---|
| `--via ssh` | Offer to a paired worker. That person still claims and operates their account. |
| `--via manual` | Register an operator-managed attempt. Check status for its branch and workspace. |
| `--via codex` | Start the real local tmux TUI. Relay requires the assigned clean branch already checked out. |
| `--via managed --workspace "$WORKSPACE"` | Create an isolated worktree and start one supported App Server turn. May consume provider usage. Add `--context-events` only for a validated client. |

Only W01–W04 can be scheduled. Match the connector, identity, installation and repository requirements of [Parallel Mode](parallel.md) and [provider automation](provider-automation.md). Model calls, automatic publication and Cloud cancellation have different capabilities. Orvyn never publishes code or merges a scheduled task.

- Choose `once` (default), `daily` or `weekly`. Windows include their start and exclude their end. Overnight windows use the next date. Recurrences preserve local wall time, skip nonexistent local times and use the first instance of an ambiguous time. List previews up to five windows with offsets and the last 100 occurrences.
- One enabled window per task prevents contradictory policies. It also limits manual starts for that task. Disabling removes the restriction and withdraws pending offers. Active runs retain their original deadline. Competing tasks use priority then schedule ID, with fresh checks for slot, path, dependency, role, origin, context, budget, emergency and recovery holds.
- The hub polls about once per second while awake. It records reservations with the assignment transaction. A missed window remains history. An open blocked window can become eligible later. The scheduler never blindly repeats an uncertain launch. An already reserved occurrence stays consumed after a cancellation or restart. A later occurrence can resume eligible paused work. When the host sleeps across windows, the scheduler withdraws the expired SSH ticket and rechecks the queue for the current occurrence.
- Both policies close dispatch at the end. `finish` lets existing work finish. `pause` requests a cooperative halt at the next safe checkpoint. Inspect status or the worker inbox, push and verify the checkpoint and confirm the stop. Automatic interruption is reserved for emergencies and duration limits. An uncooperative external runner can continue outside the window.

## Budgets and repair limits

```sh
orvyn budget set hub --workers 3 --seconds 7200
orvyn budget set project --workers 2 --seconds 3600 --usage 85 --cents 500
orvyn usage W01
orvyn budget spent project 125
orvyn budget list
orvyn budget clear project
```

The terminal and dashboard display the shortest applicable duration cap and current schedule waits. Use `status --json` for the per-worker readings needed to release a wait. Each set replaces that scope's caps. All enabled limits apply alongside Relay's one slot or the configured Parallel slots. Pending offers consume capacity. Seconds measure elapsed time per attempt from assignment. At the earliest duration cap the hub requests cancellation and requires reconciliation. View the binding scope in status, occurrence history and budget list.

Usage is the highest used percentage of the connected worker's last requested subscription windows. A missing, erroneous, reset or five-minute-old reading blocks dispatch. Unpaired labels have no reading. Refresh explicitly with `usage`. API spending uses separate owner-attested cumulative cents for each configured scope. Obtain actual billing figures and use `budget spent` for each scope. Refresh within five minutes. At or over the cap new execution waits. These are dispatch controls. Configure provider billing limits for hard enforcement during a run. Context occupancy never supplies a budget reading.

Failed source checks and combined builds persist per task. The first failure opens repair tracking. Three more failures block further checks and launches and produce an exhausted notice. Inspect the evidence and close or replan. A counter survives reassignment and restore. This version does not independently initiate paid repair calls.

## Encrypted snapshots

Install the optional extra with `python -m pip install '.[backup]'`. On Termux use the packaged `python-cryptography` with a virtual environment that can see system packages. Use private storage for temporary files and keep a separate secure copy of the key. Set the key path in the hub's environment **before** starting it for scheduled backups. Never put the key in a checkout or backup destination.

```sh
umask 077
export ORVYN_BACKUP_KEY="$HOME/.orvyn-recovery-key"
orvyn backup keygen
orvyn backup add primary local "$HOME/private-backups"
orvyn backup add secondary drive mydrive:orvyn
orvyn backup add server sftp vault:orvyn
orvyn backup completion on
orvyn schedule add backup --start 2027-02-01T02:00:00 --end 2027-02-01T03:00:00 --zone UTC --repeat daily
orvyn backup run --reason pre-update
orvyn backup list
```

Run keygen once. Use an owner-only, regular 32-byte key file. Orvyn rejects symlinks, keys inside a Git checkout and keys under the state directory. It refuses to overwrite a file. Use `backup run` for on-demand snapshots. Pre-update is an explicit trigger before changing software. Use `backup remove NAME` to remove a destination and `backup completion off` to disable completion snapshots. Configure Google Drive and private SFTP aliases separately with rclone, verify access and pin SSH host keys. The alias determines the actual backend. Only add destinations you control. No credentials belong in arguments.

The SQLite backup API captures a consistent copy. The hub strips device access, invitations, PIN records, cached usage, raw test commands and outputs, external delivery targets and file grants, then vacuums and checks the copy. Plans, roles, decisions, approvals, checks with outcomes, attempts, repair counters, stops, audit records and verified handoffs remain. Keep secrets out of project text and evidence. No software can reliably identify arbitrary passwords pasted into a draft. Terminal screens, private keys, Codex profiles, Git objects and worktrees are outside the snapshot.

Pending backup triggers share one snapshot. AES-256-GCM authenticates the header and encrypts the database with a fresh nonce before delivery. The hub compares each delivered copy byte for byte and records failures independently. Manual partial failure returns a nonzero exit. Preparation failures mark all configured destinations failed. If the hub loses a snapshot writer, the next backup cycle marks its pending deliveries interrupted and captures a fresh snapshot with the current destinations. Verified copies remain available. The backup worker runs separately from notification delivery. Check delivery history after interruptions. Leave space for private staging and enough RAM for encryption and read-back. The portable snapshot limit is 128 MiB.

### Verify and restore

```sh
orvyn verify-backup "$HOME/private-backups/$SNAPSHOT"
orvyn verify-backup "rclone:mydrive:orvyn/$SNAPSHOT"
# In the trusted target checkout with the same origin URL, after retiring the old hub
export ORVYN_HOME="$HOME/.local/state/orvyn-restored"
orvyn restore "rclone:vault:orvyn/$SNAPSHOT" --approve
orvyn status --json
orvyn hub
```

Preserve the [Phase 8 deletion ledger and private Git refs](collaboration.md) separately. Workers need fresh inbox capabilities after restore. Use a new empty private directory. Keep the database and recovery key in separate, owner-controlled regular files without hard links or symlinks. Authentication, schema, declared indexes, lack of extra triggers, SQLite integrity, foreign keys and origin are checked before publishing the restored database. Preserve the old state for rollback. Never allow two writers to coordinate the same project. The restored hub starts on recovery hold. Inspect changes since the snapshot, including new stops, pending work and approvals on other systems. Reassert missing holds, review scheduled runs, verify remote heads and reconcile every live assignment before approval. Only published Git history is portable. Recover unpublished work separately. A restored paired assignment needs independent confirmation before marking it stopped. Remove old forced commands and revoke disabled seat records before pairing fresh keys. Reconfigure unlock, destinations, external notifications, cost readings and SSH schedules. Test a restore regularly.

## Restricted access and mobile control

OS authentication remains mandatory. Optional `orvyn lock set --ttl 900` prompts privately for a PIN or password. Use `lock unlock` in the same shell, `lock now` or `lock remove`. Failed attempts incur increasing delays up to five minutes. Unlock expires by time and is tied to the parent process and OS session. Where procfs allows it, the binding also checks the controlling terminal, process start time and boot ID. An unavailable hidden prompt fails closed. It does not suspend an already running hub or invalidate its independent viewer. Never unlock in a mirrored pane.

```sh
orvyn permission W01 read-only --task T1 --file src/api.py
orvyn permission W02 development --task T2
orvyn permission W03 elevated --task T3 --priority 10 --ttl 120
orvyn audit --level detailed
orvyn audit --after 50
```

Use [restricted worker keys](shared-relay.md). Default development preserves the existing assignment workflow. A task filter limits new work to that task. Read-only blocks dispatch. Pair the device before granting inspection access. Reissue inspection and elevated grants made before this audit update. The optional task grant is bound to that paired device and exposes selected task and result metadata through `orvyn remote HOST inspect`. The owner can explicitly include one reviewed, ordinary UTF-8 Git file up to 64 KiB at the current base or checkpoint. No directory listings, symlinks or path selection by the caller. Check content yourself before granting access. Elevation permits exactly one predefined priority change to one approved queued task for up to one hour via `orvyn remote HOST elevated`. A change to the task version invalidates a pending elevation. Using the grant or reaching its expiry also ends the accompanying inspection and file access. It confers no shell, Git, credential or approval privilege. Return to development explicitly after restricted use. Stop active work before changing its permissions. Use revocation for lost devices.

Use a **different** OpenSSH Ed25519 or hardware-backed security key for mobile owner controls. Pin the host key out of band. Keep the private key on the authenticated phone and use the public key on the hub.

```sh
orvyn device pair phone --key "$HOME/phone.pub" --ttl 86400
# Install exactly the printed restricted line in the hub user's authorized_keys.
orvyn device list
# From Termux with an SSH alias dedicated to that key
orvyn mobile my-hub status
orvyn mobile my-hub stop all
orvyn mobile my-hub schedule list
# From the local owner shell
orvyn device revoke phone
```

Remove the revoked authorized_keys line too. The fixed endpoint accepts only status, brief, inbox, stop, clear-stop, recover, approve, reject, priority, assign, cancel, schedule list and schedule disable. Review exact revision and commit IDs before approval. The gateway checks expiry and revocation for each request and again inside writes. Lifetime ranges from 60 seconds to 30 days. Never reuse a worker or interactive shell key. The read-only loopback dashboard uses a separate monitoring token. It has no command endpoint.

Audit is local-owner only. Summary retains critical decisions and privilege events, standard includes operational details and detailed adds bounded changed paths on checkpoints and recognized command names with arguments omitted. Unknown executables appear as `local`. New check and build evidence excludes command arguments. Keep credentials out of test output, imported reports and other free text. Older events are labeled legacy. Use the sequence cursor for pages of up to 1,000 records. The private pilot `report` export includes raw project evidence and requires separate protection.

## Health, notifications and themes

```sh
orvyn health --days 14
orvyn health --policy score.json --quality quality.json
orvyn schedule add report --start 2027-02-01T18:00:00 --end 2027-02-01T19:00:00 --zone UTC --repeat weekly
orvyn health --history
orvyn notify dashboard refresh on
orvyn notify android exhausted on
orvyn notify discord failure off
orvyn inbox --channel terminal
orvyn theme preview --preset contrast
orvyn theme use --preset paper
orvyn theme edit --logo "[OPS]" --accent "#064d48"
orvyn theme export my-theme.json
orvyn theme import my-theme.json
```

Completion and scheduled reports use a rolling 30-day period. History returns the last 20. Current revision scope, queue, decisions and risks are live snapshots. Merge and check evidence use the selected period. Source test and combined build scores are pass percentages. Delivery is the percentage of approved tasks marked done. Optional project quality readings come from the owner, with observation time. Supply scores from 0 to 100 for defects and documentation based on project thresholds and include raw counts when available.

Example `score.json`

```json
{"weights":{"tests":50,"builds":20,"delivery":20,"docs":5,"defects":5},"required":["tests","builds"],"threshold":75}
```

Example `quality.json`

```json
{"coverage":88,"critical":0,"major":1,"minor":4,"overdue":2,"docs":80,"defects":75}
```

To track individual required documents, replace `"docs":80` with `"documents":{"README.md":3,"docs/setup.md":2,"docs/install.md":null}` for approved revision P3. Values are the last approved revisions the owner verified, with null for a missing document. Orvyn derives the percentage current, marks outdated and missing paths, and excludes old documentation scores after a revision change until renewed. Reports include age in seconds, latest and failing evidence, outstanding approvals and period failures alongside persistent repair counters.

Missing optional metrics are listed and the remaining weights are normalized. Missing required metrics produce insufficient data. Reports include individual contributions and measurement times. Scores never authorize work.

Choose terminal, dashboard, android, discord or telegram for each of approval, blocked, failure, exhausted, refresh and completion. Terminal and dashboard default on. Duplicates within one minute are grouped. External messages contain the category and a short event reference. Separate approval stages and stop scopes have independent counts. Use Termux:API with `termux-notification` for Android. For Discord set `ORVYN_DISCORD_WEBHOOK`, or for Telegram set `ORVYN_TELEGRAM_TOKEN` and `ORVYN_TELEGRAM_CHAT` privately in the hub environment. Keep runner environments isolated. Inspect sent, pending or failed deliveries using `inbox --channel CHANNEL`. After a restart, an interrupted send becomes `unknown`. Check delivery externally before retrying. Approvals always stay in the hub.

The terminal menu uses black and white. The live hub defaults to the same palette and honors saved themes. Use `orvyn theme use --preset mono` to switch an existing custom theme to black and white. Explicit theme choices also apply to dashboard accents. The other presets are night, paper and contrast. Press j or k to scroll through the live hub while stop controls stay visible. Edit background, foreground and accent with six-digit hex colors. The minimum text contrast ratio is 4.5 to 1. Logos use 1–16 printable ASCII characters. Import accepts only these four JSON fields. Set `NO_COLOR=1` for a plain terminal. Mirrored panes preserve original terminal styles.
