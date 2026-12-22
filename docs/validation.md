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
