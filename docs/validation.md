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
