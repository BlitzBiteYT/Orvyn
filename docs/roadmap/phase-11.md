# Phase 11 — Autonomous Development

[Pre-merge audit](../phase-11-audit.md) · [Owner guide](../goals.md) · [Implementation plan](phase-11-master-plan.md) · [Roadmap and shared requirements](../../MASTER_PLAN.md#proposed-roadmap)

Allow unattended execution of a bounded, owner-approved plan.

## Run lifecycle

1. **Goal Mode** turns a long-term objective into milestones with completion criteria. Present scope, worker pool, permitted actions, tests and limits for explicit approval.
2. **Overnight Mode** runs approved tasks inside a scheduled window. Define a deadline and stop policy. Recheck holds, approval, permissions and remaining budget before every launch or retry.
3. Start and retire workers within approved concurrency and resource limits. Retire only idle workers and preserve the team context barrier.
4. Automatically test each completed assignment. Diagnose failures and retry within configurable time, cost and attempt limits. Escalate repeated failures, changed scope or uncertain execution to the owner.
5. Require quality gates for the current revision before integration. Generate documentation updates for review and progress reports covering completed work, evidence, resource use and blocked decisions.

## Acceptance checks

- Change a milestone after approval and confirm dispatch pauses for fresh approval. Verify an overnight schedule cannot authorize an unapproved plan.
- Trigger a stop during retry and restart under a recovery hold. Confirm no scheduled launch, duplicate task or replacement worker starts.
- Flag one worker at 90% while another is testing. Verify refresh waits for both results. Exhaust the retry budget and confirm the report identifies the failed gate.
