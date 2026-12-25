# Phase 10 pre-merge audit

[Roadmap](roadmap/phase-10.md) · [Master plan](roadmap/phase-10-master-plan.md) · [Operation and recovery](develop.md)

Reviewed the implementation at `81e679a` against the Phase 9 base `a994c08`. The audited code and tests are at `82fb917`. The follow-up documentation commit records the results.

## Findings and corrections

| Area | What changed | Evidence |
| --- | --- | --- |
| Source and publication | Open active worker snapshots for inspection. Block saves while ownership is active, on changed attempts and when executable bits drift. Traverse the checkout root and descendants through directory handles. Verify the source ref and create the new branch in a single Git transaction. Validate pending publication contents on retry. | Worker scope and attempt tests, live edit and outside sentinel checks, publish and clean checkout checks |
| Editor and history | Browse folders with pagination, search paths and filter commit details. Keep the local buffer during a conflicting save and offer explicit reconciliation for concurrent edits on the same root. | Browser editor and conflict service tests, local Git fixture |
| Preview and feedback | Detect navigation and changed pixels before forwarding a click, sequence input and distinguish repeated element selections. Allow periodic updates, manual mask rectangles and optional private PNG attachment. Warn on historical feedback. | Real isolated Chromium, second-page navigation, masked screenshot, cancelled draft and one explicit send through a fixture provider |
| Comparison | Show browser build and capture time. Check route, dimensions and browser build before displaying a matched pair. Clear the prior pair on failed recapture. | Two renders at 390 × 844 and the source diff |
| Execution | Probe the nested runner, persist revocation even if a stop clears between checks, revoke an approved profile and detach its old run IDs, and interrupt revoked jobs at restart. | Real PTY and test process, stop and immediate clear, disabled preview, revoked command, session expiry |
| Recovery | Preserve an exact recovery manifest. Offer a separate whole-tree revert draft against the current branch and a review handoff for the resulting local commit. | Interrupted transaction, corrupt content, private encrypted restore, verified revert parent and tree, second read after hub restart |

## Release gates

**A · Protect existing work.** The tests reject stale draft versions, changed worktree content, a moved ref, a newer attempt, disallowed assignment paths and a symlinked parent. The worker checkout and external sentinel retain their original bytes. An additional smoke test opened 133 files from an offline clone of Orvyn at the audited commit, edited README.md privately and verified a clean checkout.

**B · Enforce authority.** The owner HTTP server denied viewer credentials for every Develop operation. Sensitive operations also rejected unconfirmed calls. A changed challenge payload failed. A project process could not connect to a listening host socket. An actual preview page attempted a stop request and navigated to a new page. The hub stayed active and inspection rejected the old frame. Worker mirrors retain their existing one-way interface.

**C · Complete the owner walkthrough.** A browser edited the checkout button, inspected it, masked and attached a PNG, and cancelled the message without a provider call. The second draft reached the manager fixture once without carrying the first attachment. No work was dispatched. The test compared two renders, ran an approved command that exited 2, exercised the owner shell, restored the original revision and checked the edited recovery copy. Both trees were read again after restarting the hub. A separate encrypted backup test restored private content to an empty home under a recovery hold with command approvals cleared.

## Verification

The 160 distinct tests were exercised in groups during the audit. **158 passed and two skipped**. Both skipped tests require a provisioned local Ollama model. The large upload test ran with its 500 MB fixture enabled. The 14 Develop tests passed from a fresh wheel on both CPython 3.10.22 and 3.12. Repeated runs count once. Ruff lint, formatting and Git whitespace checks passed.

| Suite | Passed | Skipped |
| --- | ---: | ---: |
| Automation, Relay and shared work | 36 | 0 |
| Operations, Parallel and terminals | 34 | 0 |
| Audit, collaboration, dashboard, extensions, live screens, Living Hub, timeline and TUI | 56 | 2 |
| Workspace and distribution | 18 | 0 |
| Develop | 14 | 0 |

Reproduce on a disposable Linux host with the [runner prerequisites](develop.md), Git, tmux, Chromium, Playwright and the backup extra. Run the full discovery command on Python 3.12. For each wheel check, use a separate virtual environment with the preview and backup extras installed and run the copied module outside the checkout.

```sh
ORVYN_LARGE_UPLOAD=1 python -m unittest discover -v
ruff check orvyn tests
ruff format --check orvyn tests
git diff --check a994c08..82fb917
work=$(mktemp -d)
python -m pip wheel --no-deps . -w "$work"
cp tests/test_develop.py "$work/"
cd "$work"
python -m pip install --no-deps --force-reinstall ./*.whl
python -m unittest -v test_develop
```

## Operating limits and design decisions

- Draft content is deduplicated in SQLite. One transaction creates the recovery revision and switches the current draft. Screenshots remain transient unless explicitly attached. The owner page uses authenticated requests for bounded frames and input, with no public preview URL.
- Start the desired revision explicitly after a save. The previous preview stays labelled until its replacement succeeds. Review publication creates a local branch. The owner must separately approve any integration. Revert prepares the whole selected tree and can remove intervening files. Review its diff carefully.
- The Linux host supported nested Bubblewrap, Chromium and Playwright. Native Termux, dedicated assistive technology, a production provider and aggregate resource exhaustion were not exercised. The manager used a controlled response fixture. No live external project or provider credentials were needed.
- A local 10,000-file probe during the audit took 384 ms to import and 72 ms to retrieve the overview. These are single server measurements. Browser input latency at the 95th percentile was not measured. Per-process limits do not establish a host-wide memory ceiling.
- Preserve private state before upgrading to schema 11. Portable backups omit Develop content. Follow the owner guide for private snapshots, disabling execution and downgrades.
