# Phase 12 — Usage and Cost Intelligence

[Release audit](../phase-12-audit.md) · [Owner guide](../insights.md) · [Implementation plan](phase-12-master-plan.md) · [Roadmap and shared requirements](../../MASTER_PLAN.md#proposed-roadmap)

Help owners decide whether to continue a run, change models or adjust a spending limit.

## Analytics and budgets

- Show per-worker token consumption and live charts with project, account and model filters. Retain daily, weekly and monthly history with explicit time zones.
- Distinguish provider measurements, local estimates and unavailable data. Display account limits and reset times only when available from an authorized source.
- Estimate project costs using dated rates, currency and billable token categories. Preserve the rate used for each estimate and explain incomplete totals.
- Compare models on similar tasks using success rate, latency and cost. Show sample sizes and explain recommendations. Leave model changes to the owner.
- Forecast completion time and context consumption with uncertainty ranges. Suppress predictions when history is insufficient or context readings are stale.
- Configure spending limits and warnings. Reserve budget before concurrent dispatch, reconcile actual usage and pause when a hard limit cannot be enforced.

## Acceptance checks

- Replay duplicate usage events across a month boundary. Verify worker totals reconcile with project history and a rate change leaves earlier estimates intact.
- Disconnect provider telemetry and check that unknown quota and cost remain visibly unavailable. Verify offline analytics make no external calls.
- Race two assignments against one remaining budget allowance. Confirm only one can reserve it and a restart preserves the reservation.
