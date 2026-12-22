# Orvyn

A terminal hub for an owner-approved coding task. Start with a draft, assign one worker, inspect a live terminal, verify a pushed checkpoint, and recover after a crash. The owner decides whether the reviewed commit can merge.

**Phase 2 · Shared Relay · Python 3.10+ · MIT**

[Full master plan](MASTER_PLAN.md) · [Phase 3 handoff and AI prompt](docs/phase-3.md)

## Shared Relay

[Set up the hub and worker devices](docs/shared-relay.md) to transfer an approved task between people. Each worker pairs with a dedicated restricted SSH key and signs into Codex locally. The owner controls assignment, reserve activation, handoff and merge approval. Each attempt gets a distinct branch. The next worker resumes from a verified Git commit.

| Owner command | Purpose |
|---|---|
| `orvyn accounts` | Show registered roles and cached usage |
| `orvyn usage --all` | Request new Codex readings from connected profiles |
| `orvyn assign T1 W01 --model "$MODEL"` | Offer a task to a specific paired worker |
| `orvyn handoff T1 W02 --model "$MODEL"` | Transfer a stopped task after a verified checkpoint |
| `orvyn watch --status-only` | Monitor task status and account windows privately |

Existing Phase 1 users should back up hub state and upgrade all clients together. The original single-owner workflow and offline demo are still available.

## Try it without an account

From this repository, run the following on Linux, macOS or Termux with Python and Git installed.

```sh
python3 -m orvyn demo
```

The demo creates a temporary checkout and local bare Git origin. It rejects a draft, approves a revision, records a failing test, kills its own demo hub, rejects a duplicate launch, recovers the attempt, fixes the test and verifies a merge. It uses scripted inputs, never contacts an AI service and cleans up its temporary project. It does not touch your project's branches.

## Install

On Termux, use its private home directory and install prerequisites with `pkg install python python-pip git tmux`. On a desktop use a POSIX terminal. On Windows use WSL. Install from the checked-out source in a virtual environment.

```sh
python3 -m venv "$HOME/.venvs/orvyn"
. "$HOME/.venvs/orvyn/bin/activate"
python -m pip install .
orvyn --version
orvyn demo
```

Activate that environment in each terminal. You can also install the wheel with `python -m pip install ./orvyn-0.2.0-py3-none-any.whl`. The hub has no third-party Python runtime dependencies. Install tmux for terminal mirroring. For model-assisted planning and review, install the official [Codex CLI](https://developers.openai.com/codex/cli/) on a supported host and sign in outside any mirrored pane. When native CLI support is unavailable, use SSH from Termux to that host or use the file-based workflow.

## Use a real project

Choose a **trusted**, clean, disposable Git checkout with an existing origin and target branch for the first run. The hub never pushes code or merges your project. The demo pushes only to its temporary local origin. Keep credentials, plans, evidence and the viewer link private.

1. Enter your **target checkout** and run `orvyn init --target main`. Leave `orvyn hub` running in this terminal.
2. In another terminal run `orvyn plan "Add a --version switch and test it"`. Read the proposed plan. Use `orvyn approve plan 1` for revision 1 or `orvyn reject 1 --reason "Keep the existing greeting"` and request a new draft.
3. Run `orvyn brief`. Use its branch and exact start commit. Choose a local Codex TUI, register an operator-managed Cloud run or use manual execution. Run `orvyn watch` for a launched local pane or `orvyn watch --status-only` for task state alone.
4. Push your task commit to the assigned branch. Use `orvyn checkpoint`, `orvyn check`, `orvyn submit` and `orvyn review`. Approval requires the exact reviewed commit and target. Verify completion after an external merge.

**[Complete pilot runbook](docs/pilot.md)** covers branch commands, recovery after a crash, a second terminal, phone access and operating without Codex. Run `orvyn` for the interactive menu or `orvyn --help` for all subcommands.

## Boundaries

- One trusted OS owner, one registered checkout and one active task per state directory. Paired workers authenticate through restricted SSH keys. Unpaired local starts still use role labels. Orvyn does not automatically switch accounts.
- A real local Codex worker runs under tmux. Cloud launch, progress confirmation, pushes and merges remain operator actions. A registered Cloud ID is a reference supplied by the owner. A local pane shows exactly what that terminal displays.
- No parallel scheduling, account usage polling, context-based rollover or automatic remote cancellation yet. This pilot does not enforce provider-side permissions or repository protection rules.
- Local checks run as your OS user. Treat source, test commands and the configured Codex environment as trusted. Use isolated runners or import evidence for untrusted code. Never mirror sign-in screens. The viewer does not redact visible text.
- The [validation notes](docs/validation.md) distinguish the local checks from a signed-in Cloud pilot.

## Development

```sh
python3 -m unittest discover -v
```

Shared Relay tests use ssh-keygen and isolated transport and Codex fixtures. The terminal integration test requires tmux. It places a stand-in CLI on a private test PATH and uses a separate tmux socket directory. The dashboard includes [xterm.js](https://github.com/xtermjs/xterm.js) 5.5.0 under its [bundled license](orvyn/web/LICENSE). Orvyn itself is [MIT licensed](LICENSE).
