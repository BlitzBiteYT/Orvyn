# Orvyn six-phase audit

The comparison starts at [767a477](https://github.com/BlitzBiteYT/Orvyn/commit/767a47706f43699737cbd6f704f814ea0d541c99) on `phase-6`. The [master plan](../MASTER_PLAN.md) describes both the six delivery milestones in §21 and a wider product roadmap. The following assessment separates runnable behavior, local validation and the remaining acceptance work. Treat this as a development build.

## Delivery milestones

| Phase and plan sections | What the audit covered | Remaining proof or limit |
|---|---|---|
| 1 · Pilot (§§2–7, 17, 20) | Draft rejection, fresh approval, private revision files, branch verification, real terminal snapshots, failed checks, crash reconciliation and owner merge approval. Connected Relay now checks both heads and the exact integrated tree. A later commit containing the approved change cannot complete the task. | Repeat the six steps on the intended phone with signed-in Codex. Check protected-branch settings separately. |
| 2 · Shared Relay (§§3–4, 8–9, 12–13, 15) | Claims, handoffs, stale returns, device revocation, reserve, scoped file access and usage. Manager and worker reservations now exclude each other in Relay. Duplicate gateway fields, duplicate measurement windows and invalid percentages are rejected. | Account and workspace responses in the suite are fixtures. The second-user Cloud handoff and subscription telemetry need authorized Business seats. |
| 3 · Parallel (§§9, 14, 17) | Four-slot ceiling, dependency cycles, path conflicts, isolated worktrees, stale CI, candidate builds and exact integration. Duplicate task fields, dependencies and CI keys are rejected. The read-only queue and dependency map share task IDs and state. | Two concurrent hosted tasks and a remote combined build are unverified. Imported CI depends on the operator. |
| 4 · Automation (§§10–14, 19–20) | Turn and workspace identity, ambiguous launches, cancellation, recovery and retrieval. Early warnings, handoff verification, estimates and filtered session history now use stored observations. The four-worker crash test keeps worker five waiting and rotates only the flagged sessions after completion and recovery. | Live Cloud dispatch, cancellation, native resume, compaction and occupancy remain provider-dependent. No automatic Cloud or arbitrary TUI context readings. |
| 5 · Operations (§§14–18) | Stops, overlapping holds, time zones, window conflicts, budgets, repair exhaustion, alerts, audit levels, reports, themes and mobile commands. Stops guard approvals and completion. Restore checks declared indexes, triggers and residual capabilities. The tests restore a second encrypted copy after losing the first destination. | Verify on-device background operation, production SSH restrictions, Google Drive, remote SFTP, and the intended external notification destinations. |
| 6 · Extensions (§§19–23) | Permission-bound plugins, isolated simulation, offline Git and inference, diagnostics, wheel installation, signed updates, migration and rollback. Plugin delivery rechecks authorization. Ambiguous local model JSON and unexpected proposal fields are rejected. | Trusted loopback Ollama and Linux libseccomp are required for local inference and isolated jobs. Standalone verification is limited to Linux x86_64. No production update signer or release channel was used. |

## Operating decisions

- Use one active hub and one repository per private state directory. The hub records owner decisions and verifies Git evidence. Publishing, repository permissions and external merge actions remain under operator control.
- The default warning at 80% prepares the handoff. A measured 90% reading or manual flag holds new assignments. Every worker in the captured batch must finish or be explicitly resolved by the owner. A checkpoint, silence, compaction or a schedule boundary cannot release a pending refresh. A stop or recovery hold still takes precedence. See [Context Mode](provider-automation.md).
- See [Codex Live](dashboard.md#codex-live) for run-bound local screens and opt-in SSH sharing. Keep mirrored panes free of sensitive input. No sign-in pages should be mirrored. The loopback viewer has no command endpoint. Layout settings are optional browser preferences. Use the separate [authenticated SSH commands](operations.md) for control.
- Use the [planning runbook](planning.md) for private revision files, supported reference formats and manual conflicts. Generation never publishes to Git. The [dashboard update](dashboard.md) advances the hub to schema 7. Extensions to the monitor use bounded, per-worker settings and the existing session and attempt records.

## Roadmap items still open

The extended acceptance matrix in §§22–23 is only partially exercised. In particular, the following capabilities are still outside the current implementation.

- A shared scheduler across repositories, cross-project manager memory, direct team messages, reusable worker profiles, skills-based allocation and manager-requested reserve activation.
- A complete setup/import wizard, brainstorming and research debates, semantic screenshot or PDF reading, editable shared lessons with restore-safe deletion, automated peer review and ordered fallback models.
- Independent per-worker refresh, provider-native conversation forks and remote pane streaming. This build deliberately keeps the required team barrier.
- Guaranteed source-level redaction, remote screen connectors and management of independently made recording copies remain open. The redesign adds a filtered snapshot explorer, draggable presets and encrypted playback. Avoid recording or displaying sensitive material.
- Automatic GitHub issue and release creation, retries for external publication, and automated diagnosis of stalls during live builds.

The [validation log](validation.md) records test conditions and distinguishes actual local runs from simulated services. No live customer workspace, production webhook, public release or repository merge is needed to repeat the local checks.
