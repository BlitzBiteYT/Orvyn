# Phase 13 — Mobile Experience

**Proposed** · [Roadmap and shared requirements](../../MASTER_PLAN.md#proposed-roadmap)

Extend the [owner workspace](../owner-workspace.md) so a phone can review a plan, inspect workers and stop a run.

## Mobile workflow

1. Offer an installable Progressive Web App. Cache static assets only. Pair a device using a short-lived, single-use QR challenge with owner confirmation and device revocation.
2. Support passkeys with biometric verification where available. Keep biometric data on the device and document supported browsers, secure origins and fallback authentication.
3. Offer opt-in push notifications with minimal lock-screen detail. Open the authenticated task view from a notification. Disable external push and remote speech services in Offline Mode.
4. Dictate a Manager Chat draft using voice-to-text and edit it before sending. Display the plan revision, assignments, settings and risks before a separate explicit approval gesture.
5. Swipe between live worker CLI screens or use labelled navigation buttons. Provide a narrow-screen diff viewer with line numbers, green additions and red deletions.
6. Keep an emergency stop shortcut visible. Show pending delivery until the hub acknowledges it and flag unreachable workers.

## Acceptance checks

- Reject reused or expired QR challenges, revoked sessions and stale approvals. Confirm a notification tap or dictated phrase cannot approve a plan.
- Inspect a large diff on a small screen, switch workers and reconnect after a network drop. Verify the latest state is fetched before approval.
- Stop a run with a disconnected worker and verify the UI reports uncertainty. Check that logout leaves no private content in the app cache.
