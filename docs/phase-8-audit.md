# Phase 8 implementation audit

[Master plan](roadmap/phase-8-master-plan.md) · [Owner walkthrough](collaboration.md) · [Earlier validation](validation.md)

The audit covers the Phase 7 baseline at `3c8fd3a`, the implementation through `dcd9d70` and the corrections committed with this report. Candidate staging starts **off**. Preview, independent review and rejection work with staging off.

## Milestone evidence

| Plan | Implementation and verification |
|---|---|
| 8.0 Baseline | Two private project homes, separate worker identities, real Git worktrees and the [schema 8 rehearsal](validation.md) establish the starting state. |
| 8.1 Permissions | Schema 9 retains historical snapshots. Owner operations use the existing authenticated workspace and CLI. The inbox checks assignment, device, run and current grant. Tests cover replacement, revocation, restart and stale requests. |
| 8.2 Matching | Five editable presets, availability, required and preferred capabilities, comparable assignment outcomes and explicit overrides. Changed profile bindings invalidate pending approvals. See `test_profiles_and_override`. |
| 8.3 Assistance | Request deduplication, acknowledgments, wait cycles, overdue questions, independent holds and escalation into a manager conversation. See `test_task_inbox`, `test_restart_and_whiteboard` and `test_escalation_and_role_limits`. |
| 8.4 Knowledge | Versioned decisions cite posts and checkpoints. The owner can inspect the exact shared text, withdraw a task grant or delete a lesson. Startup and export replay the private ledger. Isolation, missing ledger, interrupted deletion and old snapshots have regression tests. |
| 8.5 Preview | Isolated Git index, pinned commits, path and content checks, original sides and target-relative diff. Rejection leaves the inputs intact. Unsupported conflicts require replanning. |
| 8.6 Review | The post-review digest covers findings, criteria, required checks, roles, input heads and proposed result. Tests exercise stale reviews, late output, a context hold, changed findings, interrupted application, unexpected refs, Parallel candidate parents and Relay re-checkpointing. Staging and merge require separate owner decisions. |
| 8.7 Rehearsal | Linux CLI, Chromium at mobile width, tmux, local sockets, simulated SSH, backup recovery and live offline review. Field checks are listed below. |

## Acceptance examples

These examples use synthetic task names and abbreviated IDs. See the [step-by-step commands](collaboration.md).

1. W02 asks W03 on T1 whether an empty search returns an array. Retrying the request creates one question. W03 cites the empty-search test. After restart the owner resolves the answer, cites the reply in a confirmed decision and promotes a lesson. Follow the lesson back through the board revision, reply, question and tasks. Acknowledging the reply alone leaves the hold in place.
2. A message asking for permission stays in its thread. Another project with the same slot names cannot retrieve the lesson. An owner must select a specific version for a task. Workers request that context explicitly. After withdrawal the old grant stays withdrawn when an older snapshot is restored with the current ledger.
3. Example conflict record, with private content omitted

```text
T1 v1    source S1 + target T1    preview P1
review   independent W01         reviewed digest R1
owner    reject R1               no candidate, both tips unchanged
T1 v2    fresh preview P2        R1 refused as stale
review   independent W01         reviewed digest R2
owner    approve R2              private candidate after staging enabled
next     repeat checks           separate merge approval required
```

## Verification and limits

Run from a disposable checkout with the prerequisites in [validation](validation.md). The large upload needs free disk. The live tests require a provisioned local model with Ollama cloud disabled.

```sh
export ORVYN_LARGE_UPLOAD=1 ORVYN_TEST_MODEL=qwen2.5-coder:1.5b
python -m unittest tests.test_collaboration tests.test_workspace tests.test_relay tests.test_audit -v
python -m unittest tests.test_parallel tests.test_shared -v
python -m unittest tests.test_distribution tests.test_extensions tests.test_operations -v
python -m unittest tests.test_automation tests.test_dashboard tests.test_live tests.test_living tests.test_terminal tests.test_tui -v
ruff check orvyn tests
ruff format --check orvyn tests
node --check orvyn/web/owner.js
```

All 138 discovered tests passed across the four groups above (46, 24, 39 and 29), including the 500 MB upload. One concurrent run timed out waiting for the approval button. The approval test passed in isolation and in the complete owner group after removing an unnecessary context request. The three affected browser, Relay and Parallel tests also passed after adding the staging switch. Ruff lint, formatting and JavaScript syntax checks passed.

The test host ran Linux x86_64, Python 3.12, Chromium and Git 2.56. A real offline Ollama 0.18.3 reviewer examined an owner-authored conflict preview with qwen2.5-coder:1.5b. The test checks for a structured pass or block bound to the inputs and confirms that review alone creates no candidate. Controlled model responses exercise manager generation and deterministic rejection and approval paths.

## Rollout and recovery

- Start with a disposable project. Use owner-issued, per-attempt inbox keys on a trusted account. Use owner relay where a private channel is unavailable. The CLI groups these operations under `orvyn collab`.
- Verify provider limits, device revocation and preservation of the approved tree and parents on the intended host before enabling staging. Physical Termux, production SSH, connected Codex and protected-branch landing remain field checks. This audit does not certify every environment or every permutation of the proposed regression matrix.
- Run `orvyn collab disable-application` to suspend staging or `orvyn collab disable-resolutions` to suspend generation, review and application. Preserve existing holds. Regenerate previews from before the digest policy change.
- Stop writers before restoring. Preserve Git refs, private artifacts and the latest deletion ledger independently. Follow the [restore guide](operations.md). Use a separate home and matching pre-upgrade backup for a downgrade. Reconcile subsequent Git changes before resuming work.
