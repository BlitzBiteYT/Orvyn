# Phase 8 — Intelligent Collaboration

**Intelligent Collaboration** · [Master plan](phase-8-master-plan.md) · [Implementation audit](../phase-8-audit.md) · [Setup and limitations](../collaboration.md) · [Roadmap and shared requirements](../../MASTER_PLAN.md#proposed-roadmap)

Help workers resolve dependencies while the owner retains control over assignments and integration.

## Workflow

1. In Worker Configuration, define a specialist profile with a role, instructions and capabilities. Offer Architect, Developer, Designer, Tester and Security Reviewer presets alongside existing model, effort and speed settings.
2. Have the manager recommend assignments using capabilities, availability and past outcomes. Show the reasons and allow overrides before approval.
3. Give each task a worker-to-worker chat thread. A blocked worker can request assistance, cite a dependency and track the reply. Route requests for additional work through the manager.
4. Keep a shared project whiteboard for architecture, discoveries and decisions. Let owners promote entries to persistent project memory with sources, preferences and lessons they can edit or delete.
5. Detect overlapping changes and generate a proposed resolution diff. Have a dedicated AI reviewer examine the exact revision and report findings before acceptance. Require approval before applying a resolution and repeat review when the revision changes.

## Acceptance checks

- Block a frontend task on a backend contract. Resolve the question in chat and trace the decision through the whiteboard after restart.
- Verify another project cannot read private memory. Confirm a chat message cannot grant access or start a task.
- Edit the same file in two worktrees. Reject the proposed resolution and verify both originals survive. Confirm stale reviews cannot clear the conflict.
