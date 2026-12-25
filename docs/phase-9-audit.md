# Phase 9 pre-merge audit

[Master plan](roadmap/phase-9-master-plan.md) · [Owner guide](dashboard.md#session-replay) · [Development results](validation.md)

Reviewed the implementation at `2d6df62` against [Phase 9](roadmap/phase-9.md) and the shared requirements on top of Phase 8 at `e0493aa`. The fixes and tests described below accompany this report.

## Findings and evidence

| Plan | Finding and change | Reproduction or evidence |
|---|---|---|
| 9.0 Baseline | The hub records one self-contained observation per visible transaction. The history starts at upgrade. | Rehearsed migration from the actual Phase 8 checkout using an approved, running assignment. Checked stable IDs, attempt, version, ownership and foreign keys, a recovery hold at startup and refusal by the old reader. |
| 9.1 Permissions | Session handles are viewer-specific. Replay polls now receive only online, recovery and stop flags. Reads bound decompression, verify the saved scene fingerprint and reject malformed or unexpected event fields. | `test_permissions_and_exact_results`, `test_damaged_history_is_private`, `test_retention_and_gaps`, portable export and separate project tests. |
| 9.2 Worker state | The previous projection could attribute a pending handoff to the recipient. An accepted claim now changes the owner. A pending offer shows both parties. The captured context group, decision and pause flags, assistance holds, simulated CI and owner-relayed messages remain distinct. | `test_handoff` exercised W01 → W02 across a crash between offer and claim using separate device keys. `test_worker_pause_does_not_complete_context_batch` checked that the captured group survived a pause. |
| 9.3 Map and list | Added a list-only control and a fallback for browsers missing SVG path geometry. Hiding the map suspends its motion. | Keyboard inspector, layout position, reduced motion and widths of 320, 390, 768 and 1440 CSS pixels in `test_replay_browser`. |
| 9.4 Mirrors | The viewer discards old terminal contents and activity hints on loss. It clears screens when the tab hides or live updates expire. The inspector labels a lost stream independently of task ownership. | `test_scene`, `test_follow_and_replacement`, `test_gateway_filter_and_expiry`, `test_paired_stream` and `test_cloud_has_no_cli`. |
| 9.5 Replay | Superseded reads are aborted. A damaged page can fall back to an individual sound checkpoint. The timeline marks gaps and suppresses animation across them. Live holds remain visible while the recorded cursor stays fixed. | Replayed twice, paused at a failure, issued a live emergency stop, checked the frozen cursor and returned to fresh state. Verified unchanged task evidence, job count, layout and Git refs. The first expanded browser run exposed inconsistent quarter-speed option spelling. The normalized control passed on rerun. |
| 9.6 Motion and performance | Retained the last successful scope independently of rolling history. This suppresses repeat celebrations after pruning. A portable backup drops the local marker. | `test_live_success_once` and `test_timeline_all_required_evidence` include failed and repeated checks. A synthetic 10,000-entry Chromium run measured 116 ms p95 for 50 seeks. In a separate 50-cycle enter, seek and exit run, the live scene returned to 347 descendants every time. This count does not measure heap or battery usage. |
| 9.7 Rollout | Updated the install branch, dashboard guide and validation links. Reviewed desktop and mobile session playback with the disposable gallery. | [Desktop](images/desktop-session-replay.png) · [Phone](images/mobile-session-replay.png) · [Gallery instructions](dashboard.md#repeat-the-visual-checks) |

## Regression runs

All 146 discovered cases passed across the Linux regression groups and targeted reruns. The groups ran 73 core, 38 collaboration, storage and Relay, and 34 viewer and workspace cases. A subsequent timeline run included the new damaged-history regression. The 500 MB upload and the provisioned offline Ollama tests were enabled. Use a disposable development environment with Git, tmux, Chromium, Playwright, cryptography and a locally provisioned model with cloud disabled.

```sh
export ORVYN_LARGE_UPLOAD=1 ORVYN_TEST_MODEL=qwen2.5-coder:1.5b
python -m unittest discover -v
ruff check orvyn tests scripts/dashboard_gallery.py
ruff format --check orvyn tests scripts/dashboard_gallery.py
for file in orvyn/web/{avatars,living,pages,view,timeline}.js; do node --check "$file" || exit 1; done
```

## Operating limits

The displayed result is based on the latest hub evidence. A viewer cannot verify unreported changes on a remote branch. The paired transport tests used a simulated SSH connection. Production SSH, connected Codex accounts and physical Termux power and latency still need field verification. Desktop measurements apply to the test host only.

Before upgrading, [stop writers and back up the private state](parallel.md#install-or-upgrade). Timeline access remains opt-in. Restart the viewer without `--share-timeline` to withdraw sharing. Portable snapshots omit replay observations. An independent pre-upgrade backup and matching clients are required for a downgrade.
