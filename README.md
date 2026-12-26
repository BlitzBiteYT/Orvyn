# Orvyn

A terminal hub for owner-approved coding tasks. Run one worker in Relay Mode or coordinate independent workers in Parallel Mode. Watch local terminals, verify pushed changes and recover the queue after a crash. The owner approves each merge.

**Phase 14 · Orvyn Connect preview · Python 3.10+ · MIT**

[Orvyn Connect](docs/connect.md) adds the private app catalog, scoped connections, worker skills and draft automations. Review the setup and provider limits before upgrading to schema 14.

[Usage and costs](docs/insights.md) adds private worker history, dated prices, spending approvals and model comparisons. Open **Usage** in the owner workspace or run `orvyn insights summary`. Hard limits block external providers without a guaranteed maximum.

[Goal and Overnight Modes](docs/goals.md) let an owner approve a bounded run, arm one window, and review isolated checks and repair attempts. Managed branches still need owner publication and merge approval. Start with `orvyn goal template` or the **Goals** tab.

[Develop](docs/develop.md) opens verified project revisions in the private owner workspace. Edit drafts, preview a page, annotate an element for Manager Chat, compare screenshots, run tests and restore checkpoints. Project execution requires a supported Linux sandbox.

[Session replay and screen permissions](docs/dashboard.md#session-replay) · [Phase 8 setup and walkthrough](docs/collaboration.md) · [Owner workspace](docs/owner-workspace.md)

Choose specialist roles in Worker Models, compare assignments before approval and use Collaboration for task questions, decisions, project memory and independent review of Git conflict resolutions. Run `orvyn collab --help` for the private CLI. Staging a reviewed patch still requires a separate merge decision.

[Dashboard installation, screenshots and menus](docs/dashboard.md) · [Six-phase audit and open requirements](docs/final-audit.md) · [Planning files and templates](docs/planning.md)

In an interactive terminal, run `orvyn`. The black-and-white menu fits 40 columns. In the live hub, scroll with j and k. Use `orvyn theme use --preset mono` to restore black and white after selecting another theme. Select a shortcut with the arrow keys and Enter, type a command, or search with `?checkpoint`. Esc backs out of the selector. Q leaves an independently running hub online. The dashboard offers a read-only dependency view, CI and build status and optional browser-local layout settings. Worker usage shows context tokens and the latest account limits for each known worker, including idle accounts. Run `orvyn usage --all` in the hub to request fresh account readings. Missing readings are unknown.

[Offline projects, plugins and simulation](docs/extensions.md) · [Installation and signed updates](docs/distribution.md)

For a local project, provision Git and your tools first. Run `orvyn doctor` to check the Linux network filter. In a separate checkout with a private, unused `ORVYN_HOME`, choose `orvyn init --offline`. Orvyn keeps checkpoints in local Git, requires local test commands and blocks remote services. Inspect a saved patch and its checks with `orvyn local history --sha "$SHA"`. Use manual assignments or an installed local Ollama model with cloud disabled. [Follow the workflow](docs/extensions.md#complete-a-local-assignment) through owner review and recovery.

Use `orvyn simulate --config examples/scenario.json` from this checkout to try failure, virtual time and Context Mode in a temporary project. Protocol 1 plugins require explicit approval of each manifest. No plugins are enabled by default.

[Operations runbook](docs/operations.md) · [Provider runbook](docs/provider-automation.md) · [Full master plan](MASTER_PLAN.md) · [Parallel runbook](docs/parallel.md) · [Validation](docs/validation.md)

## Phase 7 owner workspace

[Install and use the owner workspace](docs/owner-workspace.md). After upgrading and initializing a project, run `orvyn hub` in one terminal and `orvyn workspace --pin` in another. Open the one-time loopback link. Refresh models, configure the team and use **Manager Chat → Plan**. Review assignments and hold to approve the exact revision. Start each eligible worker from **Approvals**. Merge authorization remains separate. Use `orvyn watch` for read-only access.

## Dashboard and menus

Run `orvyn` to open the nine guided groups. Choose **4 → 2** for a private status page, or run `orvyn watch --status-only` directly. [Living Hub](docs/dashboard.md#living-hub) shows the team as six animated robots on Overview and in a dedicated view. Select a robot for its assignment, usage, authorized CLI and checkpoint details. Choose **4 → 1** or run `orvyn watch --codex` for live, read-only Codex CLI screens. Local assignments appear automatically. Paired workers opt in over SSH. Cloud jobs without a CLI show status. Use `orvyn watch --workers W01 W03` to limit the screens on Overview. Authorize Git snapshots, event history and encrypted playback separately. Changes uses green additions and red deletions with explicit signs. See the [dashboard guide](docs/dashboard.md) for the 17 views, SSH forwarding, capture safety, usage charts and named layouts.

Run `orvyn watch --share-timeline` to follow recorded handoffs in Living Hub. Add `--status-only` for a screen-free viewer. The timeline shares the timing and participants of task exchanges. Keep the link private.

This branch migrates to **schema 13**. [Back up state and stop all writers](docs/parallel.md#install-or-upgrade) before upgrading. Use `ORVYN_MENU=legacy orvyn` for the earlier numeric shortcuts.

## Operations

[Read the operations runbook](docs/operations.md) before enabling unattended dispatch. Emergency stops and recovery holds survive restarts and take precedence over every work window. The dashboard remains read-only. For phone control use a dedicated expiring SSH key.

| Command | Purpose |
|---|---|
| `orvyn stop all` or `orvyn stop W01` | Persist a hold and request cancellation. Verify remote outcomes separately. |
| `orvyn status --json` | Inspect attempts, holds, requests to pause and binding limits. |
| `orvyn schedule list` | Preview work, backup and report windows and inspect recent occurrences. |
| `orvyn backup list` | Check configured destinations and encrypted snapshot deliveries. |
| `orvyn health` | Inspect test evidence, reviews, risks and weighted project metrics. |
| `orvyn audit` and `orvyn inbox` | Review sanitized history and grouped notifications. |
| `orvyn mobile HOST status` | Use a restricted owner command over SSH. |

## Choose a mode

**Relay is the default.** Existing single-task commands still work. [Parallel Mode](docs/parallel.md) adds an approved task manifest, priority order, dependencies, file reservations, isolated Git worktrees and a combined build before each merge. Start with two worker slots. The owner can configure up to four. M01 manages and paired R01 stays on standby.

After initialization, with the hub online, run `orvyn mode parallel` and follow the [batch example](docs/parallel.md#approve-a-batch). Inspect the queue with `orvyn status` and the current attempt with `orvyn status --task T1`. Use `orvyn mode relay` after draining the revision.

## Shared Relay

[Set up the hub and worker devices](docs/shared-relay.md) to transfer an approved task between people. Each worker pairs with a dedicated restricted SSH key and signs into Codex locally. The owner controls assignment, reserve activation, handoff and merge approval. Each attempt gets a distinct branch. The next worker resumes from a verified Git commit.

| Owner command | Purpose |
|---|---|
| `orvyn accounts` | Show registered roles and cached usage |
| `orvyn usage --all` | Request new Codex readings from connected profiles |
| `orvyn assign T1 W01 --model "$MODEL"` | Offer a task to a specific paired worker |
| `orvyn handoff T1 W02 --model "$MODEL"` | Transfer a stopped task after a verified checkpoint |
| `orvyn watch --status-only` | Monitor task status and account windows privately |

Before upgrading Phases 1–5, [back up state and upgrade all clients together](docs/parallel.md#install-or-upgrade). The original single-owner workflow and offline demo are still available.

## Try it without an account

From this repository, run the following on Linux, macOS or Termux with Python and Git installed.

```sh
python3 -m orvyn demo
```

The demo creates a temporary checkout and local bare Git origin. It rejects a draft, approves a revision, records a failing test, kills its own demo hub, rejects a duplicate launch, recovers the attempt, fixes the test and verifies a merge. It uses scripted inputs, never contacts an AI service and cleans up its temporary project. It does not touch your project's branches.

## Install

This branch is a development build. For a managed install from a reviewed GitHub commit, see [prerequisites, wheel verification and rollback](docs/distribution.md). From the reviewed source directory, with the full trusted commit ID in `COMMIT`, run

```sh
sh install.sh --commit "$COMMIT"
export PATH="$HOME/.local/share/orvyn-tools/bin:$PATH"
orvyn doctor
```

On Termux, use its private home directory and install prerequisites with `pkg install python python-pip git openssh tmux`. On a desktop use a POSIX terminal. On Windows use WSL. Install from the checked-out source in a virtual environment.

```sh
python3 -m venv "$HOME/.venvs/orvyn"
. "$HOME/.venvs/orvyn/bin/activate"
python -m pip install .
orvyn --version
orvyn demo
```

Activate that environment in each terminal. Parallel Mode needs Git 2.38+ for merge candidates. Install the optional GitHub CLI for direct PR checks or import trusted evidence. Core operation uses the standard library. Encrypted backups require the optional cryptography package. Install with `python -m pip install '.[backup]'` or use Termux's python-cryptography. Install tmux for terminal mirroring. For model-assisted planning and review, install the official [Codex CLI](https://developers.openai.com/codex/cli/) on a supported host and sign in outside any mirrored pane. When native CLI support is unavailable, use SSH from Termux to that host or use the file-based workflow.

## Provider Automation and Context Mode

[Follow the Phase 4 runbook](docs/provider-automation.md) for account setup, a Cloud task, a managed local turn, verification and recovery. The official Codex CLI is optional. Each worker runs it in an authorized profile. Cloud automation requires a supported experimental CLI, a successful workspace and environment check, and an explicitly confirmed project environment. Keep the [manual workflow](docs/pilot.md) available.

| Command | Behavior |
|---|---|
| `orvyn provider probe --workspace "$WORKSPACE" --env "$ENV_ID"` | Check local account and Cloud discovery without launching |
| `orvyn provider sync "$RUN" --workspace "$WORKSPACE" --watch` | Monitor an owner-controlled Cloud assignment and retrieve its diff |
| `orvyn account usage` | Request limit windows on this device once |
| `orvyn context status` | Inspect session IDs, thresholds, readings and the active batch |
| `orvyn context history --worker W01` | See private handoffs, previous attempts and check references |

A reading of **80%** starts handoff preparation by default. Estimates are advisory. The first validated reading at **90%** holds new assignments while the whole team finishes. Only flagged sessions rotate after the entire batch has returned verified outcomes and the owner has approved any recovery. If a paused handoff is finished, confirm its exact checkpoint with `orvyn resolve "$RUN" --sha "$SHA"`. Use `orvyn context set --threshold 85` to change the default, or add `--worker W03` for a worker override. Without reliable telemetry, context stays unknown and you can request a refresh manually.

## Use a real project in Relay Mode

Choose a **trusted**, clean, disposable Git checkout with an existing origin and target branch for the first run. The hub never pushes code or merges your project. The demo pushes only to its temporary local origin. Keep credentials, plans, evidence and the viewer link private.

1. Enter your **target checkout** and run `orvyn init --target main`. Leave `orvyn hub` running in this terminal.
2. In another terminal run `orvyn plan "Add a --version switch and test it"`. Read the proposed plan. Use `orvyn approve plan 1` for revision 1 or `orvyn reject 1 --reason "Keep the existing greeting"` and request a new draft.
3. Run `orvyn brief`. Use its branch and exact start commit. Choose a local Codex TUI, [provider automation](docs/provider-automation.md), an operator-managed Cloud run or manual execution. Run `orvyn watch` for Overview with Codex Live or `orvyn watch --status-only` for task state alone.
4. Push your task commit to the assigned branch. Use `orvyn checkpoint`, `orvyn check`, `orvyn submit` and `orvyn review`. Approval requires the exact reviewed commit and target. Keep the source branch intact. Verify completion immediately after the approved fast-forward or exact two-parent merge, before any further target updates.

**[Complete pilot runbook](docs/pilot.md)** covers branch commands, recovery after a crash, a second terminal, phone access and operating without Codex. Run `orvyn` for the interactive menu or `orvyn --help` for all subcommands.

## Boundaries

- One trusted OS owner, one registered project per state directory and a single active hub. Paired workers authenticate through restricted SSH keys. Unpaired local starts still use role labels. Orvyn does not automatically switch accounts.
- Only real local tmux panes appear as terminals. Managed App Server turns and Cloud jobs show observations separately. A manually attached Cloud ID carries no live status. Operators still control publication, Cloud cancellation and merges.
- The hub executes explicitly configured schedules for approved tasks. Context refresh restores eligibility. It never starts a billable turn. Account limits are read on demand. This pilot does not enforce provider-side permissions or repository protection rules.
- Local checks run as your OS user. Treat source, test commands and the configured Codex environment as trusted. Use isolated runners or import evidence for untrusted code. Never mirror sign-in screens. The viewer does not redact visible text.
- The [validation notes](docs/validation.md) distinguish the local checks from a signed-in Cloud pilot.

## Development

```sh
python3 -m unittest discover -v
```

[Phase 6 tests](docs/validation.md) cover permissions, network isolation, simulation, checkpoints, migration, installation and signed rollback. To include real local inference, set `ORVYN_TEST_MODEL=smollm2:135m` with that tag provisioned in cloud-disabled Ollama.

The [Phase 5 operations tests](tests/test_operations.py) include crash recovery, hold precedence, scheduled provider interrupts, backup authentication and mobile controls. Install the backup extra to exercise restoration. The [Phase 4 provider tests](docs/validation.md) use a deterministic Codex stand-in and exercise failure and recovery without a live account. The [Phase 3 acceptance tests](docs/validation.md) exercise concurrent processes against a local bare Git origin and simulated CI. Shared Relay tests use ssh-keygen and isolated transport and Codex fixtures. The terminal integration test requires tmux. It places a stand-in CLI on a private test PATH and uses a separate tmux socket directory. The dashboard includes [xterm.js](https://github.com/xtermjs/xterm.js) 5.5.0 under its [bundled license](orvyn/web/LICENSE). Orvyn itself is [MIT licensed](LICENSE).
