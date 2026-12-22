# Phase 3 validation

From the source checkout, with Python 3.10+, Git 2.38+, OpenSSH tools and tmux available, run

```sh
python3 -m unittest tests.test_parallel.Parallel.test_acceptance -v
python3 -m unittest tests.test_shared.Shared.test_parallel_claim_race_and_revocation tests.test_shared.Shared.test_schema_two_upgrade_with_pending_and_interrupted_work -v
python3 -m unittest discover -v
python3 -m orvyn demo
```

Local Linux validation used Python 3.12.14, Git 2.56.1 and tmux 3.5a. The full suite passed 26 tests with no skips. The Relay demo passed. A separate headless Chromium run checked the parallel queue at 390 and 1366 pixels, with two local panes, pane focus and status-only mode. See [setup and rollback](parallel.md#install-or-upgrade).

| Evidence | What the local fixture verifies |
|---|---|
| Overlap and blocking | Two independent Python processes reach a file barrier in different Git worktrees and branches before either proceeds. Three slots are configured. W03 stays free, C reports a path conflict with A, and D waits on A and B. |
| Crash | The foreground hub is killed while both workers run. A finishes and publishes to the local bare remote while the hub is down. The owner reconciles A as stopped and B as running. The hold persists until both decisions. The same attempts survive. |
| Integration | Both branches pass independent tests. A merges first. B loses its approval, refreshes its target and repeats verification. A failing build blocks approval. A passing build reads both files at the combined SHA. Completion unlocks D at that SHA. |
| Stale evidence | Moving the external target, missing required checks, stale CI, a delayed check, out-of-scope files and obsolete run IDs cannot authorize progress. The GitHub reader uses simulated API responses. PR reports use local fixture data marked as simulated. |
| Shared work | Distinct Ed25519 pairings, a simulated SSH transport and simulated Business profiles exercise simultaneous claims for one ticket, cross-worker denial, revocation, late-report quarantine and reserve controls. Exactly one racing claim succeeds. |
| Storage and visibility | Version 2 schema fixtures preserve an unclaimed offer and an interrupted claimed run across upgrades. Two real tmux panes run a stand-in CLI. The authenticated viewer includes blocked reasons and excludes private task fields. A simulated lost launch response reconnects the original pane. Existing Relay and read-only viewer tests still run. |

A separate upgrade exercise ran the original v0.2.0 source at `5d75f1b`, killed the local hub after a verified checkpoint and passing test, then resumed with the installed 0.3.0.dev0 wheel. The existing run completed through owner approval and a local merge. SQLite reported schema 3, a successful integrity check and no foreign key violations.

**Live pilot outstanding.** Use a disposable protected repository and two separately authorized Business users. Follow the [runbook](parallel.md) with two Cloud jobs. Check exact starting commits, isolation and workspace permissions in each provider session. Keep private records of two real task IDs, overlapping provider timestamps, C's file-conflict reason, each pushed SHA and PR, owner approvals, and the remote CI run URL and passing build on the combined candidate SHA. Verify recovery and export on the intended hosts, including Termux and mobile access. Record provider and client versions. No live Cloud work, account usage, GitHub Actions build or Android behavior is established by these local tests.

# Phase 2 validation

Run `python3 -m unittest discover -v` with Git, OpenSSH tools and tmux available. The shared tests use temporary keys, local Git and deterministic substitutes for the SSH transport and Codex account API. They cover the Phase 1 database upgrade, rejected claims, revocation, workspace mismatch, restricted owner operations, reserve activation, usage timeouts, interruption and stale results.

A separate local run used a temporary loopback OpenSSH server and two distinct Ed25519 keys with the installed gateway. It exercised the two-worker flow against a local bare Git remote. The sandbox root directory has nonstandard ownership, so this isolated fixture skipped sshd's filesystem ownership check. Keep normal server checks enabled in production. Browser checks used 390 and 1366 pixel widths and simulated rate windows.

**Outstanding live check.** Follow [Shared Relay](shared-relay.md) with two authorized Business users and a disposable Cloud project. Confirm workspace names, fresh quota windows, actual stop state, export, exact commit selection and a resumed Cloud task. The local tests do not establish those provider capabilities or physical Android compatibility.

# Phase 1 evidence

The CLI demo and tests use temporary repositories, local Git remotes and separate owner state. No provider credentials are needed. Run `python3 -m orvyn demo` and `python3 -m unittest discover -v` from the source checkout.

| Acceptance step | Local verification | Still needed for a live deployment |
|---|---|---|
| Plan | Reject a draft and approve its replacement. A CLI stand-in also exercises the manager subprocess. | Verify model output in an authorized project. |
| Assign | Two simultaneous requests produce one assignment. | Confirm Cloud task identity and model in the provider. |
| Watch | Real tmux pane, authenticated frames, rejected browser POST and terminated pane. | Check signed-in TUI fidelity on the intended device. |
| Save | Verify a pushed SHA, reject incorrect evidence and record a failing test. | Check export and push from a real Cloud task. |
| Recover | Force-stop the demo hub. Reconcile a run, reject duplicate starts and preserve its checkpoint. | Confirm externally running jobs after an actual disconnect. |
| Review | Check both verdicts, stale approvals, failing evidence and target ancestry. | Compare the M01 review with human review and host branch rules. |

The viewer browser checks use a local Chromium instance at 390 and 1366 pixels with real tmux output and a test CLI. They are separate from the Python test suite. Live Codex calls, physical Android testing and unattended Cloud orchestration are outside this local validation.
