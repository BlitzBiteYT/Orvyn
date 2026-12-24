# Phase 14 — Ecosystem

**Proposed** · [Roadmap and shared requirements](../../MASTER_PLAN.md#proposed-roadmap)

Reuse a team across devices and connect external tools without sharing credentials or expanding permissions silently.

## Templates and teams

- Provide custom worker templates and reusable project templates for roles, model settings, workflows and quality gates.
- Import and export versioned team configurations with validation, a preview of changes and conflict handling. Exclude credentials, private memory, active sessions and approvals.
- Support multiple independent AI teams with separate queues, permissions, budgets and histories. Allow authorized cross-device project management with explicit ownership transfer and stale-write protection.

## Integrations

- Build a plugin marketplace on the [extension system](../extensions.md). Show provenance, compatibility and requested permissions before installation. Review permission changes on upgrade and isolate plugin failures.
- Add AI provider adapters with explicit capability reporting. Manage Model Context Protocol (MCP) servers through per-project tool permissions, connection checks and revocation.
- Import GitHub issues as draft tasks. Require authorization for outbound updates and avoid duplicate writes on retry.
- Offer opt-in Discord and Telegram notifications with destination previews, event filters and redaction. Keep external integrations disabled in offline projects.

## Acceptance checks

- Export a team, import it on a second device and verify that credentials and approvals must be established locally. Reject unsupported versions without partial changes.
- Run two teams concurrently and verify each can access only its own tasks and memory. Transfer control and reject actions from the former owner session.
- Simulate a plugin crash, revoked MCP tool and interrupted GitHub update. Confirm the hub stays available, the tool is blocked and the retry creates no duplicate.
- Verify an offline project sends no marketplace, provider, sync or notification traffic.
