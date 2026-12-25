# Phase 9 — Living Hub 2.0

**Implemented** · [Pre-merge audit](../phase-9-audit.md) · [Master plan](phase-9-master-plan.md) · [Usage](../dashboard.md#session-replay) · [Validation](../validation.md) · [Roadmap and shared requirements](../../MASTER_PLAN.md#proposed-roadmap)

Extend the [existing dashboard](../dashboard.md) so an owner can follow a task from assignment to review.

## Canvas and timeline

- Place the manager at the centre of a draggable, zoomable canvas. Give workers customizable faces and silhouettes. Save layout preferences locally and provide a reset control.
- Animate coding, thinking, testing, reviewing and idle sleep from reported states. Use short activity bubbles with redacted summaries. Show unknown or disconnected states when telemetry expires.
- Send particles along connections for messages and animate task handoffs between avatars. Celebrate once when all required project checks pass.
- Open the actual live Codex CLI when selecting a local or paired worker with a mirror. Show status for Cloud jobs without a CLI.
- Replay a session from recorded events with pause, speed, seek and return-to-live controls. Label missing intervals and keep playback separate from live actions.
- Keep the black-and-white theme, green additions and red deletions. Pair status colours with text or icons. Offer reduced motion and keyboard-accessible list navigation.

## Acceptance checks

- Replay a handoff twice and confirm no task is dispatched. Compare the final layout and task ownership with the live event history.
- Disconnect a mirrored worker and verify stale output is labelled. Confirm failed checks suppress celebrations.
- Verify small screens and reduced motion retain worker details and navigation. Pause unnecessary rendering in hidden tabs.
